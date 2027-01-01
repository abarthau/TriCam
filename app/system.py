"""Mémoire, priorité d'accès aux disques et redémarrage de TriCam."""
import ctypes
import os
import platform
import re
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


def _lines(path):
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return []


def host():
    """Mémoire de la machine entière, même vue d'un conteneur ; None hors de Linux."""
    found = {k: v.split()[0] for k, _, v in (line.partition(":") for line in _lines("/proc/meminfo")) if v.split()}
    try:
        value = {k: int(found[k]) * 1024 for k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")}
    except (KeyError, ValueError):
        return None
    return {"total": value["MemTotal"], "available": value["MemAvailable"], "swap": value["SwapTotal"], "swapped": value["SwapTotal"] - value["SwapFree"]}


def processor():
    """Compteurs du processeur depuis le démarrage : (total, attente des disques, occupé) ; None hors de Linux."""
    first = (_lines("/proc/stat") or [""])[0].split()
    try:
        user, nice, kernel, idle, wait, irq, soft, steal = map(int, first[1:9])
    except ValueError:
        return None
    busy = user + nice + kernel + irq + soft + steal
    return busy + idle + wait, wait, busy


# Disques entiers : ni les partitions, ni les ensembles RAID, qui compteraient deux fois les mêmes lectures.
DISK = re.compile(r"sd[a-z]+|sata\d+|sas\d+|hd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+")


def disks_read():
    """Octets lus sur tous les disques de la machine ; None s'ils ne sont pas visibles."""
    found = [int(p[5]) * 512 for p in map(str.split, _lines("/proc/diskstats")) if len(p) > 5 and DISK.fullmatch(p[2])]
    return sum(found) if found else None


def own_read():
    """Octets que TriCam a fait lire sur les disques, échanges de mémoire compris. Un partage réseau n'en fait pas partie."""
    for line in _lines("/proc/self/io"):
        if line.startswith("read_bytes:"):
            return int(line.split()[1])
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
