"""Comptes, mots de passe et sessions.

Le premier compte vient de TRICAM_USER et TRICAM_PASSWORD. Ensuite, tout se règle dans l'interface.
Changer l'une de ces deux variables rétablit ce compte : c'est le recours quand un mot de passe est oublié.
"""
import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import threading
import time
from collections import deque

from PIL import Image, ImageOps

COOKIE = "tricam_session"
SESSION_DAYS = 30
MIN_PASSWORD = 10
TRIES, TRY_SECONDS = 10, 300
PHOTO_SIZE = 256
MAX_ACCOUNTS = 50
SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, login TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL, role TEXT NOT NULL,
  password TEXT NOT NULL, language TEXT, photo BLOB, photo_at REAL, created REAL NOT NULL, seen REAL);
-- Seule l'empreinte du jeton est gardée : la base ne permet pas de reprendre une session.
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, account INTEGER NOT NULL, seen REAL NOT NULL);
"""
# scrypt occupe 32 Mo pendant le calcul : deux à la fois suffisent, même si l'on essaie beaucoup de mots de passe.
_busy = threading.Semaphore(2)


def _scrypt(password, salt):
    with _busy:
        return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=3, maxmem=2 ** 26, dklen=32)


def protect(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def matches(password, stored):
    salt, _, digest = stored.partition("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


NOBODY = "00" * 16 + "$" + "00" * 32  # un identifiant inconnu prend le même temps qu'un mauvais mot de passe


class Accounts:
    def __init__(self, library, login="admin", password=""):
        self.library = library
        self._lock = threading.RLock()  # une modification à la fois
        self._secret = secrets.token_bytes(32)
        self._basic = {}  # en-têtes déjà vérifiés : {empreinte: (compte, mot de passe protégé)}
        self._failed = {}
        with library.lock:
            library.db.executescript(SCHEMA)
            with library.db:
                library.db.execute("DELETE FROM sessions WHERE seen<?", (time.time() - SESSION_DAYS * 86400,))
        self._load()
        if password:
            self._first(login.strip() or "admin", password)

    def _load(self):
        with self.library.lock:
            rows = self.library.db.execute(
                "SELECT id,login,name,role,password,language,photo_at,created,seen FROM accounts ORDER BY id").fetchall()
            sessions = self.library.db.execute("SELECT token,account,seen FROM sessions").fetchall()
        self._accounts = {r["id"]: dict(r) for r in rows}
        self._sessions = {r["token"]: [r["account"], r["seen"]] for r in sessions if r["account"] in self._accounts}

    def _write(self, *orders):
        with self.library.lock, self.library.db:
            for sql, args in orders:
                self.library.db.execute(sql, args)
        self._load()

    def _first(self, login, password):
        """Crée le compte de la stack, ou le rétablit si l'une des deux variables a changé."""
        pair = json.dumps([login, password])
        with self.library.lock:
            row = self.library.db.execute("SELECT value FROM settings WHERE key='first_account'").fetchone()
        if row and self._accounts and matches(pair, json.loads(row["value"])):
            return
        now, known = time.time(), self._named(login)
        if known:
            orders = [("UPDATE accounts SET password=?,role='admin' WHERE id=?", (protect(password), known["id"])),
                      ("DELETE FROM sessions WHERE account=?", (known["id"],))]
        else:
            orders = [("INSERT INTO accounts(login,name,role,password,created) VALUES(?,?,'admin',?,?)",
                       (login, login, protect(password), now))]
        self._write(*orders, ("INSERT OR REPLACE INTO settings VALUES('first_account',?)", (json.dumps(protect(pair)),)))
        if row:
            self.library.log_event("settings", "Compte rétabli depuis la stack", detail=login)

    # ---------- qui demande ? ----------
    @property
    def open(self):
        """Aucun compte : TriCam est ouvert à tous."""
        return not self._accounts

    def _named(self, login):
        return next((a for a in self._accounts.values() if a["login"].casefold() == login.casefold()), None)

    @staticmethod
    def _print(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def by_session(self, token):
        known = self._sessions.get(self._print(token)) if token else None
        if not known or known[1] < time.time() - SESSION_DAYS * 86400:
            return None
        return self._accounts.get(known[0])

    def aging(self, token):
        """La session n'a pas été prolongée depuis un jour."""
        known = self._sessions.get(self._print(token)) if token else None
        return bool(known) and known[1] < time.time() - 86400

    def prolong(self, token):
        with self._lock:
            known, now = self._sessions.get(self._print(token)), time.time()
            if known:
                self._write(("UPDATE sessions SET seen=? WHERE token=?", (now, self._print(token))),
                            ("UPDATE accounts SET seen=? WHERE id=?", (now, known[0])))

    def _basic_key(self, header):
        return hmac.new(self._secret, header.encode(), "sha256").digest()

    def basic_known(self, header):
        """Compte d'un en-tête Basic déjà vérifié et toujours valable, sans refaire le calcul."""
        account, password = self._basic.get(self._basic_key(header), (None, None))
        a = self._accounts.get(account)
        return a if a and a["password"] == password else None

    def by_basic(self, header, address):
        kind, _, coded = header.partition(" ")
        try:
            login, sep, password = base64.b64decode(coded, validate=True).decode().partition(":")
        except ValueError:
            return None
        if kind.lower() != "basic" or not sep:
            return None
        a = self.check(login, password, address)
        if a:
            if len(self._basic) > 100:
                self._basic.clear()
            self._basic[self._basic_key(header)] = a["id"], a["password"]
        return a

    def blocked(self, login, address):
        """Trop d'essais ratés sur ce compte depuis cette adresse."""
        tries = self._failed.get((address, login.casefold()[:60]))
        return bool(tries) and len(tries) >= TRIES and tries[0] > time.time() - TRY_SECONDS

    def check(self, login, password, address):
        if self.blocked(login, address) or len(password) > 200:
            return None
        a = self._named(login)
        if matches(password, a["password"] if a else NOBODY) and a:
            self._failed.pop((address, login.casefold()[:60]), None)
            return a
        now = time.time()
        with self._lock:
            if len(self._failed) > 1000:
                self._failed = {k: v for k, v in self._failed.items() if v[-1] > now - TRY_SECONDS}
            self._failed.setdefault((address, login.casefold()[:60]), deque(maxlen=TRIES)).append(now)
        return None

    # ---------- sessions ----------
    def start_session(self, account):
        token, now = secrets.token_urlsafe(32), time.time()
        with self._lock:
            self._write(("INSERT INTO sessions VALUES(?,?,?)", (self._print(token), account, now)),
                        ("UPDATE accounts SET seen=? WHERE id=?", (now, account)))
        return token

    def end_session(self, token):
        with self._lock:
            self._write(("DELETE FROM sessions WHERE token=?", (self._print(token),)))

    # ---------- comptes ----------
    @staticmethod
    def shown(a):
        return {k: a[k] for k in ("id", "login", "name", "role", "created", "seen")} | {"photo": a["photo_at"]}

    def all(self):
        return [self.shown(a) for a in sorted(self._accounts.values(), key=lambda a: a["name"].casefold())]

    def get(self, account):
        a = self._accounts.get(account)
        if not a:
            raise KeyError(account)
        return a

    def _login(self, login, but=None):
        login = login.strip()
        if not re.fullmatch(r"[^\s:]{2,40}", login):
            raise ValueError("L'identifiant doit faire de 2 à 40 caractères, sans espace ni deux-points.")
        other = self._named(login)
        if other and other["id"] != but:
            raise ValueError("Cet identifiant est déjà pris.")
        return login

    @staticmethod
    def _password(password, login):
        if len(password) < MIN_PASSWORD:
            raise ValueError("Le mot de passe doit faire au moins 10 caractères.")
        if password.casefold() == login.casefold() or len(set(password)) < 4:
            raise ValueError("Ce mot de passe est trop facile à deviner.")
        return protect(password)

    def create(self, login, name, role, password):
        with self._lock:
            if len(self._accounts) >= MAX_ACCOUNTS:
                raise ValueError("Le nombre maximal de comptes est atteint.")
            login = self._login(login)
            if self.open:
                role = "admin"  # sans administrateur, plus personne ne pourrait régler TriCam
            self._write(("INSERT INTO accounts(login,name,role,password,created) VALUES(?,?,?,?,?)",
                         (login, name.strip() or login, role, self._password(password, login), time.time())))
            return self._named(login)

    def _keep_an_admin(self, account):
        if not any(a["role"] == "admin" for a in self._accounts.values() if a["id"] != account):
            raise ValueError("Il doit rester au moins un administrateur.")

    def update(self, account, login=None, name=None, role=None, language=None):
        with self._lock:
            a = self.get(account)
            login = a["login"] if login is None else self._login(login, account)
            if role and role != "admin" and a["role"] == "admin":
                self._keep_an_admin(account)
            self._write(("UPDATE accounts SET login=?,name=?,role=?,language=? WHERE id=?",
                         (login, a["name"] if name is None else name.strip() or login, role or a["role"], language or a["language"], account)))
            return self.get(account)

    def set_password(self, account, password):
        """Change le mot de passe et ferme toutes les sessions du compte."""
        with self._lock:
            a = self.get(account)
            self._write(("UPDATE accounts SET password=? WHERE id=?", (self._password(password, a["login"]), account)),
                        ("DELETE FROM sessions WHERE account=?", (account,)))

    def delete(self, account):
        with self._lock:
            self.get(account)
            self._keep_an_admin(account)
            self._write(("DELETE FROM sessions WHERE account=?", (account,)), ("DELETE FROM accounts WHERE id=?", (account,)))

    # ---------- photo ----------
    def set_photo(self, account, data):
        """Recadre en carré et réenregistre l'image : ni sa position GPS ni son contenu d'origine ne sont gardés."""
        photo = None
        if data is not None:
            try:
                with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as im:
                    if im.width * im.height > 50_000_000:
                        raise ValueError
                    im = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (PHOTO_SIZE, PHOTO_SIZE))
                    out = io.BytesIO()
                    im.save(out, "JPEG", quality=88)
                    photo = out.getvalue()
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                raise ValueError("Cette image ne peut pas être lue. Choisissez un fichier JPEG, PNG ou WebP.") from None
        with self._lock:
            self.get(account)
            self._write(("UPDATE accounts SET photo=?,photo_at=? WHERE id=?", (photo, photo and time.time(), account)))
            return self.get(account)

    def photo(self, account):
        with self.library._read() as db:
            row = db.execute("SELECT photo FROM accounts WHERE id=?", (account,)).fetchone()
        return row and row["photo"]
