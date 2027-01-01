"""Mesures de TriCam et de la machine : mémoire, disques, temps de réponse. Aucune donnée ne sort de TriCam."""
import os
import platform
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError

from . import system

EVERY = 30  # secondes entre deux mesures
KEEP = 300  # une ligne enregistrée toutes les cinq minutes : les disques ne doivent pas s'en apercevoir
DAYS = 8  # durée de l'historique
ANSWER = 3  # secondes laissées à un répertoire pour répondre


class Health:
    def __init__(self, library):
        self.library = library
        self.before = None  # compteurs de la mesure précédente
        self.now = {}
        self.rows, self.since = [], time.time()
        self._asker, self._asked, self._lock = ThreadPoolExecutor(1), None, threading.Lock()

    # ---------- mesures ----------
    def sample(self, late=0.0):
        """late : retard pris par TriCam pour s'occuper de cette mesure, en secondes. Un grand retard bloque aussi l'interface."""
        at, used, host = time.time(), system.memory(), system.host()
        counters = {"cpu": system.processor(), "disks": system.disks_read(), "own": system.own_read(), "at": time.monotonic()}
        row = {"ram": used[0] if used else None, "swap": used[1] if used else None, "free": host and host["available"],
               "wait": None, "load": None, "own": None, "all": None, "late": max(0.0, late), "scan": int(self.library.state["running"])}
        old = self.before
        if old:
            spent = counters["at"] - old["at"]
            if counters["cpu"] and old["cpu"] and (total := counters["cpu"][0] - old["cpu"][0]) > 0:
                row["wait"] = max(0.0, (counters["cpu"][1] - old["cpu"][1]) / total)
                row["load"] = max(0.0, (counters["cpu"][2] - old["cpu"][2]) / total)
            for name, key in (("own", "own"), ("all", "disks")):
                if spent > 0 and None not in (counters[key], old[key]):
                    row[name] = max(0, counters[key] - old[key]) / spent
        with self._lock:
            self.before, self.now = counters, {**row, "at": at}
            self.rows.append(row)
            if at - self.since < KEEP:
                return
            rows, self.rows, self.since = self.rows, [], at
        self._store(at, rows)

    def _store(self, at, rows):
        def over(key, how):
            found = [r[key] for r in rows if r[key] is not None]
            return how(found) if found else None
        mean = lambda v: sum(v) / len(v)
        line = (at, over("ram", max), over("swap", max), over("free", min), over("wait", mean), over("load", mean),
                over("own", mean), over("all", mean), over("late", max), over("scan", max))
        with self.library.lock, self.library.db as db:
            db.execute("INSERT OR REPLACE INTO health VALUES(?,?,?,?,?,?,?,?,?,?)", line)
            db.execute("DELETE FROM health WHERE at<?", (at - DAYS * 86400,))

    # ---------- lecture ----------
    def history(self, hours):
        """Mesures regroupées : par heure sur une journée, par tranche de six heures sur une semaine."""
        step = 3600 if hours <= 24 else 6 * 3600
        # Les tranches suivent l'heure locale : 0 h, 6 h, 12 h, 18 h.
        shift = time.localtime().tm_gmtoff
        last = int((time.time() + shift) // step)
        slots = range(last - hours * 3600 // step + 1, last + 1)
        with self.library._read() as db:
            rows = {r["slot"]: dict(r) for r in db.execute(
                """SELECT CAST((at+?)/? AS INTEGER) slot, MAX(ram) ram, MAX(swap) swap, MIN(free) free, AVG(wait) wait, AVG(load) load,
                AVG(own) own, AVG("all") "all", MAX(late) late, MAX(scan) scan FROM health WHERE at>=? GROUP BY slot""",
                (shift, step, slots[0] * step - shift))}
        return [{**rows.get(s, {}), "at": s * step - shift, "known": s in rows} for s in slots]

    def _folders(self):
        """Chaque répertoire répond-il ? Renvoie (nombre, sans réponse, durée en ms)."""
        lib = self.library
        places = [lib.root, *(lib._locate(lib._key(f) + "/")[0] for f in lib.settings()["folders"])]
        if self._asked and not self._asked.done():  # la question précédente attend encore : inutile d'en ajouter
            return {"count": len(places), "silent": len(places), "ms": None}
        begun = time.monotonic()
        self._asked = self._asker.submit(lambda: sum(not p.is_dir() for p in places))
        try:
            silent = self._asked.result(ANSWER)
        except (TimeoutError, OSError):
            return {"count": len(places), "silent": len(places), "ms": None}
        return {"count": len(places), "silent": silent, "ms": round((time.monotonic() - begun) * 1000)}

    def state(self):
        lib = self.library
        size = 0
        for name in ("tricam.db", "tricam.db-wal"):
            try:
                size += (lib.data / name).stat().st_size
            except OSError:
                pass
        try:
            room = shutil.disk_usage(lib.data).free
        except OSError:
            room = None
        files = lib.stats()
        cfg = lib.settings()
        with self._lock:
            now = dict(self.now)
        return {
            "started": system.STARTED, "now": now, "host": system.host(), "folders": self._folders(),
            "base": {"size": size, "room": room, "images": files["files"]["done"], "waiting": files["files"]["total"] - files["files"]["done"]},
            "unreadable": files["tabs"].get("error", {}).get("count", 0), "model": lib._detector is not None,
            "machine": {"cores": os.cpu_count(), "arch": platform.machine(), "system": f"{platform.system()} {platform.release()}",
                        "python": sys.version.split()[0]},
            "settings": {k: cfg[k] for k in ("model", "deep", "threads", "read_ahead", "engine", "scan_minutes", "watch_minutes", "videos",
                                             "similar", "restart_days", "restart_at", "restart_memory")},
        }
