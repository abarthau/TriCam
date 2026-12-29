"""Compare la version installée à celle publiée sur GitHub. N'envoie aucune donnée."""
import logging
import os
import re
import time
import urllib.request

from . import __version__

log = logging.getLogger("tricam")
REPO = os.getenv("TRICAM_REPO", "abarthau/TriCam")
# L'image « latest » est construite depuis main : sa version est donc celle de ce fichier.
SOURCE = f"https://raw.githubusercontent.com/{REPO}/main/app/__init__.py"
INTERVAL = 12 * 3600
state = {"latest": None, "checked_at": None, "error": None}


def parse(text):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(map(int, m.groups())) if m else None


def _download():
    request = urllib.request.Request(SOURCE, headers={"User-Agent": "TriCam"})
    with urllib.request.urlopen(request, timeout=10) as r:
        return r.read(4096).decode("utf-8", "replace")


def check():
    try:
        m = re.search(r'__version__\s*=\s*"(\d+\.\d+\.\d+)"', _download())
        if not m:
            raise ValueError("version introuvable sur GitHub")
        state.update(latest=m.group(1), error=None)
    except Exception as exc:
        log.warning("Vérification des mises à jour impossible : %s", exc)
        state["error"] = str(exc)
    state["checked_at"] = time.time()
    return info()


def due():
    return state["checked_at"] is None or time.time() - state["checked_at"] >= INTERVAL


def info():
    latest = parse(state["latest"])
    return {**state, "current": __version__, "update": bool(latest and latest > parse(__version__)),
            "repo": f"https://github.com/{REPO}"}
