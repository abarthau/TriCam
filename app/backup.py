"""Sauvegardes chiffrées de TriCam : catalogue, classements, réglages, comptes et journal. Les images n'en font pas partie.

Un fichier contient la base compressée, chiffrée par AES-256-GCM en blocs de 1 Mo. Sa clé vient du mot de passe des
sauvegardes (scrypt) : on peut donc le ranger sur un partage. Un bloc modifié, déplacé ou manquant est refusé.
"""
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import struct
import threading
import time
import zlib
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import __version__, notify, smb
from .library import failure

log = logging.getLogger("tricam")
MAGIC = b"TRICAM-SAUVEGARDE-1\n"
HEAD = len(MAGIC) + 32  # sel du mot de passe, puis sel du fichier
BLOCK = 1 << 20
FOLDER = ".tricam-sauvegardes"
NAME = re.compile(r"tricam-\d{8}-\d{6}\.tricam")
DEFAULTS = {"days": 0, "hour": "03:00", "keep": 5, "place": "share"}
REMOTE = {"on": False, "address": "", "user": "", "key": "", "keep": 5}  # copie sur un serveur Samba
RETRY = 6 * 3600  # après un échec, l'essai automatique suivant
MIN_PASSWORD = 10
UNREADABLE = "Ce fichier n'est pas une sauvegarde de TriCam."
WRONG = "Mot de passe incorrect, ou sauvegarde abîmée."


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=3, maxmem=2 ** 26, dklen=32)


def _cipher(key, head):
    return AESGCM(hmac.new(key, head, "sha256").digest())


def seal(source, target, key, salt, meta):
    """Écrit la sauvegarde chiffrée de la base `source`."""
    head = MAGIC + salt + secrets.token_bytes(16)
    cipher, squeeze, waiting, n = _cipher(key, head), zlib.compressobj(6), bytearray(), 0
    notes = json.dumps(meta).encode()
    with open(source, "rb") as src, open(target, "wb") as out:
        out.write(head)

        def put(data, last=False):
            nonlocal n
            out.write(cipher.encrypt(struct.pack(">QI", n, last), data, head))
            n += 1
        waiting += squeeze.compress(struct.pack(">I", len(notes)) + notes)
        while data := src.read(BLOCK):
            waiting += squeeze.compress(data)
            while len(waiting) > BLOCK:
                put(bytes(waiting[:BLOCK]))
                del waiting[:BLOCK]
        waiting += squeeze.flush()
        while len(waiting) > BLOCK:
            put(bytes(waiting[:BLOCK]))
            del waiting[:BLOCK]
        put(bytes(waiting), True)
        out.flush()
        os.fsync(out.fileno())


def unseal(path, key):
    """Contenu déchiffré et vérifié, par morceaux. Lève ValueError si un seul octet a changé."""
    with open(path, "rb") as f:
        head, grow, n = f.read(HEAD), zlib.decompressobj(), 0
        if len(head) < HEAD or not head.startswith(MAGIC):
            raise ValueError(UNREADABLE)
        cipher, data = _cipher(key, head), f.read(BLOCK + 16)
        while True:
            following = f.read(BLOCK + 16)
            try:
                plain = cipher.decrypt(struct.pack(">QI", n, not following), data, head)
            except (InvalidTag, ValueError):
                raise ValueError(WRONG) from None
            while plain:
                yield grow.decompress(plain, BLOCK * 4)
                plain = grow.unconsumed_tail
            if not following:
                yield grow.flush()
                return
            data, n = following, n + 1


def open_base(path, key, target):
    """Déchiffre la base dans `target`, et renvoie les informations de la sauvegarde."""
    start, meta = bytearray(), None
    with open(target, "wb") as out:
        for part in unseal(path, key):
            if meta is None:
                start += part
                if len(start) < 4 or len(start) < 4 + (size := struct.unpack(">I", start[:4])[0]):
                    continue
                meta, part = json.loads(start[4:4 + size]), start[4 + size:]
            out.write(part)
    if meta is None:
        raise ValueError(UNREADABLE)
    return meta


def salt_of(path):
    with open(path, "rb") as f:
        head = f.read(HEAD)
    return head[len(MAGIC):len(MAGIC) + 16] if len(head) == HEAD and head.startswith(MAGIC) else None


class Backups:
    def __init__(self, library):
        self.library = library
        self.running = threading.Lock()
        self.tried = 0.0

    # ---------- réglages ----------
    def _get(self, name, default):
        return self.library._internal(name) or default

    def _set(self, **values):
        with self.library.lock, self.library.db:
            self.library._write_settings(values)

    def config(self):
        return {**DEFAULTS, **self._get("backup", {})}

    def ready(self):
        return bool(self._get("backup_key", None))

    def configure(self, config, password=""):
        if password:
            if len(password) < MIN_PASSWORD:
                raise ValueError("Le mot de passe doit faire au moins 10 caractères.")
            salt = secrets.token_bytes(16)
            self._set(backup_key={"salt": salt.hex(), "key": derive(password, salt).hex()})
        elif config["days"] and not self.ready():
            raise ValueError("Choisissez d'abord le mot de passe des sauvegardes.")
        self._set(backup=config)
        self.tried = 0.0

    # ---------- serveur Samba ----------
    def remote(self):
        return {**REMOTE, **self._get("backup_smb", {})}

    def with_key(self, remote):
        """Copie réglée dans l'interface, prête à servir. Le mot de passe enregistré n'est repris que pour le même serveur et le même compte."""
        remote, saved = dict(remote), self.remote()
        keep_key = remote.pop("keep_key", False)
        if remote["on"] or remote["address"].strip():
            remote["address"] = smb.clean(remote["address"])
        remote["user"] = remote["user"].strip()
        if keep_key and not remote["key"]:
            server = lambda r: (r["address"].split("/")[2:3], r["user"])
            if server(saved) == server(remote):
                remote["key"] = saved["key"]
            elif saved["key"] and remote["on"]:
                raise ValueError("Le serveur Samba ou l'identifiant a changé, saisissez de nouveau le mot de passe.")
        if remote["on"] and not (remote["user"] and remote["key"]):
            raise ValueError("Saisissez l'identifiant et le mot de passe du serveur Samba.")
        return remote

    def set_remote(self, remote):
        self._set(backup_smb=remote)

    def share(self, remote=None):
        remote = remote or self.remote()
        if not remote["address"]:
            raise ValueError("Aucun serveur Samba réglé.")
        return smb.Share(remote["address"], remote["user"], remote["key"]).open()

    def remote_files(self):
        with self.share() as s:
            found = [{"name": n, "size": size, "at": datetime.strptime(n[7:22], "%Y%m%d-%H%M%S").timestamp()} for n, size in s.names() if NAME.fullmatch(n)]
        return sorted(found, key=lambda f: -f["at"])[:100]

    def fetch(self, name, target):
        """Rapporte une sauvegarde du serveur Samba. Renvoie son sel."""
        with self.share() as s:
            s.fetch(name, target)
        return salt_of(target)

    def delete_remote(self, name):
        with self.share() as s:
            s.remove(name)
        tag = "smb:" + self.remote()["address"]
        self._set(backup_files=[m for m in self._get("backup_files", []) if m != [tag, name]])

    def _copy(self, name):
        """Copie une sauvegarde sur le serveur Samba, s'il y en a un. Renvoie la raison de l'échec."""
        remote = self.remote()
        source = next((p for place in ("share", "data") if (p := self.folder(place) / name).is_file()), None)
        if not remote["on"] or not source:
            self._note(name, None)
            return ""
        error = ""
        try:
            with self.share(remote) as s:
                s.send(source, name)
                self._thin("smb:" + remote["address"], name, remote["keep"], s.remove)
        except ValueError as exc:
            error = str(exc)
        self._note(name, {"ok": not error, "at": time.time(), "error": error})
        if error:
            self.library.log_event("system", "Copie sur le serveur Samba en échec", detail=error, level="error")
        else:
            self.library.log_event("system", "Sauvegarde copiée sur le serveur Samba", detail=name)
        return error

    def _note(self, name, copy):
        self._set(backup_last={**self.last(), "name": name, "copy": copy})

    def _copy_due(self):
        """Une copie en échec est retentée seule, sans refaire la sauvegarde."""
        last = self.last() or {}
        copy = last.get("copy")
        return bool(copy and not copy["ok"] and self.remote()["on"] and copy["at"] + RETRY <= time.time())

    def folder(self, place=None):
        share = (place or self.config()["place"]) == "share"
        return self.library.root / FOLDER if share else self.library.data / "sauvegardes"

    def last(self):
        """Dernier essai, et date de la dernière réussite dans « ok_at »."""
        return self._get("backup_last", None)

    def next_at(self):
        """Instant de la prochaine sauvegarde automatique, ou None. Dans le passé : elle est due."""
        cfg, last = self.config(), self.last()
        if not cfg["days"] or not self.ready():
            return None
        done = (last or {}).get("ok_at")
        if not done:
            due = time.time()
        else:
            hour, minute = map(int, cfg["hour"].split(":"))
            due = (datetime.fromtimestamp(done) + timedelta(days=cfg["days"])).replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()
        if last and not last["ok"]:
            due = max(due, last["at"] + RETRY)
        return due

    def due(self):
        return (self._backup_due() or self._copy_due()) and time.time() - self.tried > 60

    def _backup_due(self):
        at = self.next_at()
        return at is not None and at <= time.time()

    def files(self):
        """Sauvegardes présentes aux deux emplacements, les plus récentes d'abord."""
        mine, found = self._get("backup_key", {}).get("salt"), []
        for place in ("share", "data"):
            try:
                names = [n for n in os.listdir(self.folder(place)) if NAME.fullmatch(n)]
            except OSError:
                continue
            for n in sorted(names, reverse=True)[:100]:
                path = self.folder(place) / n
                try:
                    salt = salt_of(path)
                    found.append({"name": n, "place": place, "size": path.stat().st_size, "at": datetime.strptime(n[7:22], "%Y%m%d-%H%M%S").timestamp(),
                                  "own": bool(salt) and salt.hex() == mine})
                except (OSError, ValueError):
                    continue
        return sorted(found, key=lambda f: -f["at"])

    def path(self, place, name):
        if place not in ("share", "data") or not NAME.fullmatch(name) or not (path := self.folder(place) / name).is_file():
            raise KeyError(name)
        return path

    # ---------- sauvegarder ----------
    def run(self, auto=False):
        """Fait une sauvegarde. Renvoie False si une autre est en cours."""
        if not self.ready():
            raise ValueError("Choisissez d'abord le mot de passe des sauvegardes.")
        if not self.running.acquire(blocking=False):
            return False
        try:
            if auto and not self._backup_due() and self._copy_due():
                self.tried = time.time()
                last = self.last()
                self._tell(last["at"], last["size"], self._copy(last["name"]))
            else:
                self._run(auto)
        finally:
            self.running.release()
        return True

    def _run(self, auto):
        self.tried = now = time.time()
        before, cfg, stored = self.last() or {}, self.config(), self._get("backup_key", None)
        folder, copy = self.folder(), self.library.data / "sauvegarde-en-cours.db"
        name = f"tricam-{datetime.fromtimestamp(now):%Y%m%d-%H%M%S}.tricam"
        part, error, size = folder / (name + ".part"), "", 0
        try:
            folder.mkdir(exist_ok=True)
            copy.unlink(missing_ok=True)
            # Copie cohérente, même pendant une analyse, et sans l'empêcher d'écrire.
            db = sqlite3.connect(self.library.data / "tricam.db")
            try:
                db.execute("VACUUM INTO ?", (str(copy),))
            finally:
                db.close()
            db = sqlite3.connect(copy)
            try:
                with db:
                    db.execute("DELETE FROM sessions")
                images = db.execute("SELECT COUNT(*) FROM images").fetchone()[0]
            finally:
                db.close()
            key = bytes.fromhex(stored["key"])
            seal(copy, part, key, bytes.fromhex(stored["salt"]), {"version": __version__, "at": now, "images": images})
            for _ in unseal(part, key):  # relue en entier : une copie abîmée ne doit pas passer pour une sauvegarde
                pass
            os.replace(part, folder / name)
            size = (folder / name).stat().st_size
        except OSError as exc:
            error = failure(folder.name, exc)
        except (ValueError, sqlite3.Error) as exc:
            log.warning("Sauvegarde en échec : %s", exc)
            error = "la copie de la base a échoué" if isinstance(exc, sqlite3.Error) else "le fichier relu est abîmé"
        finally:
            for left in (copy, part):
                try:
                    left.unlink(missing_ok=True)
                except OSError:
                    pass
        self._set(backup_last={"at": now, "ok": not error, "size": size, "error": error, "auto": auto,
                               "ok_at": before.get("ok_at") if error else now})
        if error:
            self.library.log_event("system", "Sauvegarde en échec", detail=error, level="error")
        else:
            self.library.log_event("system", "Sauvegarde automatique terminée" if auto else "Sauvegarde terminée", size=size, detail=name)
            self._thin(folder.name, name, cfg["keep"], lambda n: (folder / n).unlink(missing_ok=True))
            error = self._copy(name)
        self._tell(now, size, error)

    def _thin(self, tag, name, keep, remove):
        """Ne garde que les dernières. Seuls les fichiers faits par cette installation sont effacés."""
        made = [*(m for m in self._get("backup_files", []) if m != [tag, name]), [tag, name]]
        here = [m for m in made if m[0] == tag]
        for m in here[:-keep]:
            try:
                remove(m[1])
                made.remove(m)
            except Exception as exc:  # la sauvegarde est faite : le ménage attendra la prochaine
                log.warning("Ancienne sauvegarde non effacée : %s (%s)", m[1], type(exc).__name__)
        self._set(backup_files=made)

    def _tell(self, at, size, error):
        cfg = self.library.settings()
        for a in cfg["alerts"]:
            if a["enabled"] and a.get("backup"):
                try:
                    notify.send_backup(a, at, size, error, cfg["language"])
                    self.library.log_event("alert", f"Alerte « {a['name']} » envoyée", detail="Sauvegarde")
                except ValueError as exc:
                    self.library.log_event("alert", f"Alerte « {a['name']} » non envoyée", detail=f"Sauvegarde. {exc}", level="error")

    def delete(self, place, name):
        self.path(place, name).unlink()
        folder = self.folder(place).name
        self._set(backup_files=[m for m in self._get("backup_files", []) if m != [folder, name]])

    # ---------- restaurer ----------
    def prepare(self, path, password=""):
        """Déchiffre et contrôle une sauvegarde, sans rien changer. Renvoie (base prête, informations)."""
        salt, stored = salt_of(path), self._get("backup_key", {})
        if salt is None:
            raise ValueError(UNREADABLE)
        if password:
            key = derive(password, salt)
        elif stored.get("salt") == salt.hex():
            key = bytes.fromhex(stored["key"])
        else:
            raise ValueError("Saisissez le mot de passe de cette sauvegarde.")
        target = self.library.data / "import-en-cours.db"
        try:
            meta = open_base(path, key, target)
            if version(meta["version"]) > version(__version__):
                raise ValueError(f"Cette sauvegarde vient de TriCam {meta['version']}, plus récent. Mettez d'abord TriCam à jour.")
            db = sqlite3.connect(target)
            try:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"images", "settings", "accounts", "events"} <= tables or db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError(UNREADABLE)
                # Les fichiers faits ici depuis cette sauvegarde restent à compter parmi les dernières.
                row = db.execute("SELECT value FROM settings WHERE key='backup_files'").fetchone()
                files = json.loads(row[0]) if row else []
                files += [m for m in self._get("backup_files", []) if m not in files]
                with db:
                    db.execute("INSERT OR REPLACE INTO settings VALUES('backup_files',?)", (json.dumps(sorted(files, key=lambda m: m[1])),))
            except sqlite3.DatabaseError:
                raise ValueError(UNREADABLE) from None
            finally:
                db.close()
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return target, meta


def version(text):
    return tuple(int(n) for n in re.findall(r"\d+", str(text))[:3])


def swap(library, ready):
    """Remplace la base par `ready` et repart de zéro. L'ancienne reste à côté ; elle est reprise si la nouvelle ne démarre pas."""
    base, old = library.data / "tricam.db", library.data / "tricam-avant-import.db"
    with library.lock:
        library.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    library.close()
    for path in (library.data / "tricam.db-wal", library.data / "tricam.db-shm"):
        path.unlink(missing_ok=True)
    os.replace(base, old)

    def start():
        library._closing = False
        library.__init__(library.root, library.data, library.models, library.sources)
    try:
        os.replace(ready, base)
        # Les vignettes portent le numéro des images : celles de l'ancienne base montreraient d'autres photos.
        for folder in ("thumbs", "lecture"):
            shutil.rmtree(library.data / folder, ignore_errors=True)
        start()
    except Exception:
        log.exception("Import impossible : l'ancienne base est reprise")
        try:
            library.db.close()
        except Exception:
            pass
        Path(old).replace(base)
        start()
        raise ValueError("L'import a échoué. TriCam a repris ses données d'avant.") from None
