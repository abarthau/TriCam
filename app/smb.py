"""Copie des sauvegardes sur un serveur Samba ou Windows (SMB 2 et 3), sans montage dans Docker."""
import errno
import hashlib
import logging
import os
import re
import socket
from contextlib import contextmanager

log = logging.getLogger("tricam")
ADDRESS = re.compile(r"(?:smb:)?//([A-Za-z0-9][A-Za-z0-9._-]{0,252})(?::(\d{1,5}))?/(.+)")
BLOCK = 1 << 20
CONNECT = 10  # secondes pour joindre le serveur
# Une coupure du réseau au milieu d'un envoi ne doit pas bloquer les sauvegardes suivantes.
os.environ.setdefault("SMB_EXPERIMENTAL_TRANSPORT_RECEIVE_TIMEOUT", "60")
UNREACHABLE, REFUSED = "serveur Samba injoignable", "identifiant ou mot de passe refusé"
STATUS = {0xC000006D: REFUSED, 0xC000006E: REFUSED, 0xC0000064: REFUSED, 0xC000006A: REFUSED, 0xC0000071: "mot de passe expiré sur le serveur",
          0xC0000072: "compte désactivé sur le serveur", 0xC0000234: "compte bloqué par le serveur", 0xC0000022: "accès refusé",
          0xC00000CC: "partage introuvable sur le serveur", 0xC000007F: "disque plein", 0xC0000044: "quota atteint sur le serveur",
          0xC00000A2: "partage en lecture seule"}


def clean(address):
    """Adresse sous la forme //serveur/partage/dossier. Accepte aussi \\\\serveur\\partage et smb://."""
    m = ADDRESS.fullmatch(address.strip().replace("\\", "/"))
    parts = [p for p in m[3].split("/") if p] if m else []
    if not parts or any(p.strip(" .") != p or re.search(r'[<>:"|?*\x00-\x1f]', p) for p in parts) or int(m[2] or 445) not in range(1, 65536):
        raise ValueError("Adresse Samba incorrecte. Exemple : //192.168.1.10/sauvegardes/tricam")
    return f"//{m[1]}{f':{m[2]}' if m[2] else ''}/{'/'.join(parts)}"


def reason(exc):
    """Explique un échec, sans jamais reprendre le texte du serveur."""
    while exc:
        status = getattr(exc, "ntstatus", None) or getattr(exc, "status", None)
        if status in STATUS:
            return STATUS[status]
        if type(exc).__module__.startswith("spnego"):
            return REFUSED
        if isinstance(exc, (socket.gaierror, TimeoutError, ConnectionError)) or type(exc).__name__ == "SMBConnectionClosed":
            return UNREACHABLE
        if isinstance(exc, OSError) and exc.errno in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.ECONNREFUSED):
            return UNREACHABLE
        exc = exc.__cause__
    return "erreur du serveur Samba"


def _client():
    import smbclient  # chargé à la première copie seulement, pour ménager la mémoire
    smbclient.ClientConfig(skip_dfs=True)  # le mot de passe ne part que vers le serveur choisi
    return smbclient


class Share:
    """Dossier distant, ouvert le temps d'un `with Share(...)`. Tout échec devient une ValueError lisible."""

    def __init__(self, address, user, password):
        m = ADDRESS.fullmatch(clean(address))
        self.root = "\\\\" + m[1] + "\\" + m[3].replace("/", "\\")
        self.cache = {}
        self.options = {"username": user, "password": password, "port": int(m[2] or 445), "connection_timeout": CONNECT, "connection_cache": self.cache}

    @contextmanager
    def open(self):
        self.smb = _client()
        try:
            yield self
        except Exception as exc:
            if isinstance(exc, Refused):
                raise ValueError(str(exc)) from None
            log.warning("Serveur Samba : %s", type(exc).__name__)
            raise ValueError(reason(exc)) from exc
        finally:
            self.smb.reset_connection_cache(fail_on_error=False, connection_cache=self.cache)

    def _at(self, name):
        return f"{self.root}\\{name}"

    def prepare(self):
        """Crée le dossier s'il manque. Le partage lui-même doit exister."""
        if self.root.count("\\") > 3:
            self.smb.makedirs(self.root, exist_ok=True, **self.options)

    def names(self):
        """Fichiers du dossier : (nom, taille)."""
        try:
            return [(e.name, e.stat().st_size) for e in self.smb.scandir(self.root, **self.options) if e.is_file()]
        except FileNotFoundError:
            return []
        except OSError as exc:
            if exc.errno == errno.ENOENT:
                return []
            raise

    def send(self, source, name):
        """Envoie un fichier, le relit en entier, puis lui donne son nom définitif."""
        part, sent, back = self._at(name + ".part"), hashlib.sha256(), hashlib.sha256()
        self.prepare()
        try:
            with open(source, "rb") as src, self.smb.open_file(part, mode="wb", **self.options) as out:
                while data := src.read(BLOCK):
                    sent.update(data)
                    out.write(data)
            with self.smb.open_file(part, mode="rb", **self.options) as f:
                while data := f.read(BLOCK):
                    back.update(data)
            if sent.digest() != back.digest():
                raise Refused("le fichier relu est abîmé")
            self.smb.replace(part, self._at(name), **self.options)
        except BaseException:
            try:
                self.smb.remove(part, **self.options)
            except Exception:  # serveur parti : le reste sera écrasé ou ignoré
                pass
            raise

    def fetch(self, name, target):
        with self.smb.open_file(self._at(name), mode="rb", **self.options) as src, open(target, "wb") as out:
            while data := src.read(BLOCK):
                out.write(data)

    def remove(self, name):
        try:
            self.smb.remove(self._at(name), **self.options)
        except OSError as exc:
            if exc.errno != errno.ENOENT:
                raise

    def test(self):
        """Écrit puis efface un petit fichier."""
        self.prepare()
        name = self._at("tricam-essai.tmp")
        with self.smb.open_file(name, mode="wb", **self.options) as f:
            f.write(b"TriCam")
        self.smb.remove(name, **self.options)


class Refused(Exception):
    """Échec déjà expliqué."""
