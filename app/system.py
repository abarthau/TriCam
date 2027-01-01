"""Mémoire, priorité d'accès aux disques et redémarrage de TriCam."""
import ctypes
import os
import platform
import sys
import time
from datetime import datetime, timedelta

STARTED = time.time()
LINUX = sys.platform == "linux"
HOLD = 6 * 3600  # secondes entre deux redémarrages dus à la mémoire : un seuil trop bas ne doit pas tourner en rond
LATE = 2 * 3600  # secondes pendant lesquelles un redémarrage prévu peut encore avoir lieu
LEAST = 500  # Mo : en dessous, une simple analyse suffirait à déclencher un redémarrage
IOPRIO_SET = {"x86_64": 251, "aarch64": 30}  # numéro de l'appel système selon le processeur


def _libc():
    return ctypes.CDLL(None, use_errno=True)


def limit_memory():
    """Deux réserves de mémoire au lieu de huit par cœur, et les images rendues au système dès qu'elles ne servent plus.

    Sans cela, chaque tâche garde pour elle jusqu'à 64 Mo : près de 800 Mo immobilisés sur un NAS à 4 cœurs.
    """
    if not LINUX:
        return False
    try:
        libc = _libc()
        return bool(libc.mallopt(-8, 2) and libc.mallopt(-3, 1 << 20))  # M_ARENA_MAX, M_MMAP_THRESHOLD
    except (OSError, AttributeError):  # autre bibliothèque C
        return False


def release_memory():
    """Rend au système la mémoire libérée, qui resterait sinon réservée à TriCam."""
    if LINUX:
        try:
            _libc().malloc_trim(0)
        except (OSError, AttributeError):
            pass


def memory():
    """Octets en mémoire vive et octets repoussés sur le disque ; None hors de Linux."""
    try:
        with open("/proc/self/status", encoding="ascii", errors="replace") as f:
            found = dict(line.split(":", 1) for line in f if ":" in line)
        return tuple(int(found[k].split()[0]) * 1024 for k in ("VmRSS", "VmSwap"))
    except (OSError, KeyError, ValueError, IndexError):
        return None


def yield_disk():
    """Fait passer les lectures du fil en cours, et des fils qu'il crée, après celles des autres programmes."""
    number = IOPRIO_SET.get(platform.machine())
    if LINUX and number:
        try:
            _libc().syscall(number, 1, 0, 2 << 13 | 7)  # ce fil, classe « au mieux », dernier rang
        except (OSError, AttributeError):
            pass


def restart_due(cfg, now, started, used):
    """Raison de redémarrer maintenant, ou None. used : octets occupés, ou None s'ils sont inconnus."""
    if cfg["restart_memory"] and used and used > cfg["restart_memory"] * 1_000_000 and now - started >= HOLD:
        return f"Mémoire au-delà de {cfg['restart_memory']} Mo"
    if cfg["restart_days"]:
        hour, minute = map(int, cfg["restart_at"].split(":"))
        current = datetime.fromtimestamp(now)
        planned = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if planned > current:  # l'heure prévue hier soir peut encore être rattrapée après minuit
            planned -= timedelta(days=1)
        days = (planned.date() - datetime.fromtimestamp(started).date()).days
        if (current - planned).total_seconds() < LATE and days >= cfg["restart_days"]:
            return "Redémarrage automatique prévu"
    return None


def start_again():
    """Remplace ce programme par une copie neuve de lui-même. Le conteneur ne s'arrête pas."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
