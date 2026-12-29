"""Catalogue des images : analyse, classement, corbeille."""
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import Image

from .detector import MODELS, Detector, load_image

log = logging.getLogger("tricam")
TRASH = ".tricam-corbeille"
SKIP_DIRS = {TRASH, "@eaDir", "#recycle", "$RECYCLE.BIN", ".git"}
EXTENSIONS = (".jpg", ".jpeg", ".png")
MIN_AGE = 60  # secondes : ne pas lire un fichier encore en cours d'envoi FTP
MAX_EVENTS = 5000
MERGE_SECONDS = 300  # des actions identiques et rapprochées forment une seule ligne du journal
SETTING_NAMES = {
    "model": "modèle", "deep": "analyse approfondie", "threads": "cœurs utilisés", "low": "seuil « à vérifier »", "high": "seuil « à conserver »",
    "person": "personnes", "vehicle": "véhicules", "animal": "animaux", "neighbour_seconds": "images voisines (s)",
    "scan_minutes": "intervalle d'analyse (min)", "auto_trash": "corbeille automatique",
    "retention_days": "suppression automatique (jours)", "update_check": "vérification des mises à jour",
    "theme": "skin", "thumb_size": "taille des vignettes",
}
GROUP_COLUMNS = ("person", "vehicle", "animal")

DEFAULTS = {
    "model": "yolox_m",
    "deep": True,
    "threads": 0,
    "low": 0.20,
    "high": 0.50,
    "person": True,
    "vehicle": True,
    "animal": True,
    "neighbour_seconds": 5,
    "scan_minutes": 60,
    "auto_trash": False,
    "retention_days": 0,
    "update_check": True,
    "theme": "auto",
    "thumb_size": "normal",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS images(
  id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, folder TEXT NOT NULL, camera TEXT NOT NULL,
  taken REAL NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL, model TEXT NOT NULL,
  person REAL, vehicle REAL, animal REAL, boxes TEXT NOT NULL DEFAULT '[]', error TEXT,
  verdict TEXT NOT NULL DEFAULT 'pending', near INTEGER NOT NULL DEFAULT 0,
  override TEXT, trashed_at REAL, trash_path TEXT);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, at REAL NOT NULL, kind TEXT NOT NULL, level TEXT NOT NULL, label TEXT NOT NULL,
  count INTEGER, bytes INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS freed(at REAL NOT NULL, camera TEXT NOT NULL, count INTEGER NOT NULL, bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# Colonnes calculées et index qui contiennent tout ce que lisent les listes et les statistiques.
DERIVED = {"kind": "TEXT GENERATED ALWAYS AS (COALESCE(override,verdict)) VIRTUAL",
           "trashed": "INTEGER GENERATED ALWAYS AS (trashed_at IS NOT NULL) VIRTUAL"}
INDEXES = """
DROP INDEX IF EXISTS by_verdict;
DROP INDEX IF EXISTS by_camera;
CREATE INDEX IF NOT EXISTS by_list ON images(trashed, kind, taken, id, camera, folder, size);
CREATE INDEX IF NOT EXISTS by_time ON images(taken, kind, camera, size);
CREATE INDEX IF NOT EXISTS by_camera_time ON images(camera, taken);
CREATE INDEX IF NOT EXISTS by_folder ON images(folder);
"""


def parse_name(name: str, mtime: float):
    """Extrait (préfixe caméra, horodatage) du nom ; à défaut, utilise la date du fichier."""
    for pattern, fmt in ((r"(?<!\d)20\d{12}", "%Y%m%d%H%M%S"), (r"(?<!\d)\d{12}", "%y%m%d%H%M%S")):
        m = re.search(pattern, name)
        if m:
            try:
                return name[: m.start()].strip("-_ ") or "Caméra", datetime.strptime(m.group(), fmt).timestamp()
            except ValueError:
                pass
    return re.split(r"\d", Path(name).stem)[0].strip("-_ .") or "Caméra", mtime


class Library:
    def __init__(self, root, data, models):
        self.root, self.data, self.models = Path(root), Path(data), Path(models)
        self.thumbs = self.data / "thumbs"
        self.thumbs.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.data / "tricam.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        present = {r["name"] for r in self.db.execute("PRAGMA table_xinfo(images)")}
        for name, definition in DERIVED.items():
            if name not in present:
                self.db.execute(f"ALTER TABLE images ADD COLUMN {name} {definition}")
        self.db.executescript(INDEXES)
        self.cache = {}
        self.task = None  # action groupée en cours : {"label", "done", "total"}
        self.lock = threading.RLock()  # protège la base et les déplacements de fichiers
        self.scan_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.state = {"running": False, "phase": "", "done": 0, "total": 0, "message": "", "finished_at": None, "eta": None}
        self._detector = None

    def _cached(self, key, compute):
        """Garde un résultat tant que la base ne change pas, ou 5 s pendant une analyse ou une action groupée."""
        with self.lock:
            hit, version = self.cache.get(key), self.db.total_changes
            busy = self.state["running"] or self.task
            if hit and (hit[0] == version or (busy and time.time() - hit[1] < 5)):
                return hit[2]
            value = compute()
            if len(self.cache) > 50:
                self.cache.clear()
            self.cache[key] = (version, time.time(), value)
            return value

    def _each(self, label, ids):
        """Parcourt une sélection en publiant l'avancement."""
        task = {"label": label, "done": 0, "total": len(ids)}
        self.task = task
        try:
            for i in ids:
                yield i
                task["done"] += 1
        finally:
            if self.task is task:
                self.task = None

    # ---------- journal ----------
    def log_event(self, kind, label, count=None, size=None, detail=None, level="info"):
        now = time.time()
        with self.lock, self.db:
            last = self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 1").fetchone()
            if (
                count is not None and kind != "scan" and not detail and last and not last["detail"]
                and (last["kind"], last["label"], last["level"]) == (kind, label, level)
                and 0 <= now - last["at"] <= MERGE_SECONDS
            ):
                self.db.execute("UPDATE events SET at=?,count=count+?,bytes=COALESCE(bytes,0)+? WHERE id=?",
                                (now, count, size or 0, last["id"]))
                return
            new = self.db.execute("INSERT INTO events(at,kind,level,label,count,bytes,detail) VALUES(?,?,?,?,?,?,?)",
                                  (now, kind, level, label, count, size, detail)).lastrowid
            self.db.execute("DELETE FROM events WHERE id<=?", (new - MAX_EVENTS,))

    def events(self, kind=None, offset=0, limit=100):
        where, args = ("kind=?", [kind]) if kind else ("1", [])
        with self.lock:
            total = self.db.execute(f"SELECT COUNT(*) FROM events WHERE {where}", args).fetchone()[0]
            rows = self.db.execute(f"SELECT * FROM events WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                                   (*args, limit, offset)).fetchall()
        return {"count": total, "items": [dict(r) for r in rows]}

    def has_event(self, label):
        with self.lock:
            return self.db.execute("SELECT 1 FROM events WHERE label=? LIMIT 1", (label,)).fetchone() is not None

    def _log_action(self, kind, label, done, size, errors):
        if done or errors:
            detail = f"{len(errors)} en échec. " + " ; ".join(errors[:3]) if errors else None
            self.log_event(kind, label, done, size, detail, "warning" if errors else "info")

    # ---------- réglages ----------
    def settings(self):
        with self.lock:
            stored = {r["key"]: json.loads(r["value"]) for r in self.db.execute("SELECT * FROM settings")}
        return {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}

    def save_settings(self, new: dict):
        old = self.settings()
        merged = {**old, **new}
        if merged["low"] > merged["high"]:
            raise ValueError("Le seuil bas doit être inférieur ou égal au seuil haut.")
        if merged["model"] not in MODELS:
            raise ValueError("Modèle inconnu.")
        if not any(merged[g] for g in GROUP_COLUMNS):
            raise ValueError("Choisissez au moins un type de sujet à conserver.")
        with self.lock, self.db:
            self.db.executemany(
                "INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                [(k, json.dumps(v)) for k, v in merged.items()],
            )
        self.classify()
        show = lambda v: ("non", "oui")[v] if isinstance(v, bool) else v
        changes = [f"{SETTING_NAMES[k]} : {show(old[k])} → {show(merged[k])}" for k in DEFAULTS if old[k] != merged[k]]
        if changes:
            self.log_event("settings", "Réglages modifiés", detail=" ; ".join(changes))
        return merged

    # ---------- classement ----------
    def classify(self, span=None):
        """Recalcule les verdicts à partir des scores enregistrés.

        span=(début, fin) limite le calcul aux images de cette période et à leurs voisines.
        """
        cfg = self.settings()
        groups = [g for g in GROUP_COLUMNS if cfg[g]]
        window = cfg["neighbour_seconds"]
        where, args = "1", ()
        if span:  # une voisine peut dépendre d'une image située encore une fenêtre plus loin
            where, args = "taken BETWEEN ? AND ?", (span[0] - 2 * window, span[1] + 2 * window)
        with self.lock, self.db:
            rows = self.db.execute(
                f"""SELECT id,camera,taken,person,vehicle,animal,error,verdict,near FROM images
                WHERE {where} ORDER BY camera,taken""", args).fetchall()
            result = []
            for r in rows:
                if r["error"]:
                    result.append("error")
                    continue
                score = max(r[g] or 0 for g in groups)
                result.append("keep" if score >= cfg["high"] else "review" if score >= cfg["low"] else "false")
            near = [0] * len(rows)
            if window > 0:
                for order in (range(len(rows)), range(len(rows) - 1, -1, -1)):
                    last = None
                    for i in order:
                        if result[i] == "keep":
                            last = rows[i]
                        elif (
                            result[i] == "false" and last is not None and last["camera"] == rows[i]["camera"]
                            and abs(last["taken"] - rows[i]["taken"]) <= window
                        ):
                            near[i] = 1
            changes = []
            for r, verdict, n in zip(rows, result, near):
                verdict = "review" if n else verdict
                if span and not span[0] - window <= r["taken"] <= span[1] + window:
                    continue
                if (verdict, n) != (r["verdict"], r["near"]):
                    changes.append((verdict, n, r["id"]))
            self.db.executemany("UPDATE images SET verdict=?, near=? WHERE id=?", changes)

    # ---------- analyse ----------
    def _walk(self):
        """Liste les images. Renvoie (fichiers, liste complète ?)."""
        files, complete, stack = [], True, [self.root]
        while stack and not self.stop_event.is_set():
            folder = stack.pop()
            try:
                with os.scandir(folder) as it:
                    for e in it:
                        if e.is_dir(follow_symlinks=False):
                            if e.name not in SKIP_DIRS:
                                stack.append(Path(e.path))
                        elif e.name.lower().endswith(EXTENSIONS) and e.is_file(follow_symlinks=False):
                            st = e.stat()
                            rel = Path(e.path).relative_to(self.root).as_posix()
                            files.append((rel, st.st_size, st.st_mtime))
            except OSError as exc:
                complete = False
                log.warning("Dossier illisible %s : %s", folder, exc)
                if folder == self.root:
                    raise
            self.state["total"] = len(files)
        return files, complete and not self.stop_event.is_set()

    def _prepare(self, item):
        rel, size, mtime = item
        try:
            raw = (self.root / rel).read_bytes()
        except FileNotFoundError:  # déplacé ou supprimé pendant l'analyse
            return item, None, None, ""
        except OSError as exc:  # réseau ou droits : on réessaiera à la prochaine analyse
            log.warning("Lecture impossible %s : %s", rel, exc)
            return item, None, None, None
        try:
            im, full = load_image(raw)
            return item, im, full, None
        except Exception as exc:
            return item, None, None, f"{type(exc).__name__}: {exc}"

    def _store(self, item, model, full, scores, boxes, error, thumb):
        rel, size, mtime = item
        prefix, taken = parse_name(Path(rel).name, mtime)
        camera = f"{prefix} · {full[0]}×{full[1]}" if full else prefix
        with self.lock, self.db:
            image_id = self.db.execute(
                """INSERT INTO images(path,folder,camera,taken,size,mtime,model,person,vehicle,animal,boxes,error)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET camera=excluded.camera,
                taken=excluded.taken,size=excluded.size,mtime=excluded.mtime,model=excluded.model,
                person=excluded.person,vehicle=excluded.vehicle,animal=excluded.animal,boxes=excluded.boxes,
                error=excluded.error,verdict='pending' RETURNING id""",
                (rel, rel.split("/")[0] if "/" in rel else "", camera, taken, size, mtime, model,
                 scores.get("person"), scores.get("vehicle"), scores.get("animal"), json.dumps(boxes), error),
            ).fetchone()[0]
        if thumb:
            thumb.save(self.thumbs / f"{image_id}.jpg", quality=72)
        return image_id

    def scan(self):
        """Analyse les nouvelles images. Renvoie False si une analyse tourne déjà."""
        if not self.scan_lock.acquire(blocking=False):
            return False
        self.stop_event.clear()
        self.state.update(running=True, phase="listing", done=0, total=0, message="", eta=None)
        try:
            self._scan()
        except Exception as exc:
            log.exception("Analyse interrompue")
            self.state["message"] = f"Analyse interrompue : {exc}"
            self.log_event("scan", "Analyse interrompue", detail=str(exc), level="error")
        finally:
            self.state.update(running=False, phase="", eta=None, finished_at=time.time())
            self.scan_lock.release()
        return True

    def _scan(self):
        cfg = self.settings()
        engine = cfg["model"] + ("+zoom" if cfg["deep"] else "")
        files, complete = self._walk()
        with self.lock:
            known = {r["path"]: r for r in self.db.execute(
                "SELECT id,path,size,mtime,model,override FROM images WHERE trashed_at IS NULL")}
            trashed = {r[0] for r in self.db.execute("SELECT path FROM images WHERE trashed_at IS NOT NULL")}
        now, todo = time.time(), []
        for item in files:
            rel, size, mtime = item
            k = known.get(rel)
            unchanged = k and k["size"] == size and abs(k["mtime"] - mtime) < 2
            if unchanged and (k["model"] == engine or k["override"]):
                continue
            # Un nouveau fichier du même nom qu'une image en corbeille reste intact et non analysé.
            if rel in trashed or now - mtime < MIN_AGE:
                continue
            todo.append(item)
        # Oublie les images disparues, sauf si le partage semble démonté ou partiellement lu.
        if complete and files:
            present = {f[0] for f in files}
            gone = [r["id"] for p, r in known.items() if p not in present]
            self._forget(gone)
        else:
            gone = []
        # Les plus récentes d'abord : ce sont les plus utiles, et le classement se fait par petites périodes.
        todo.sort(key=lambda f: parse_name(f[0].rsplit("/", 1)[-1], f[2])[1], reverse=True)
        self.state.update(phase="analysing", total=len(todo), done=0)
        stored = set()
        if todo:
            wanted = (cfg["model"], cfg["threads"])
            if self._detector is None or self._detector[0] != wanted:
                self._detector = (wanted, Detector(self.models, *wanted))
            detector, unread = self._detector[1], 0
            started = last = time.time()
            span = None
            # Lecture continue : 16 images d'avance, pour que le réseau ne fasse pas attendre l'analyse.
            queue, source = deque(), iter(todo)
            with ThreadPoolExecutor(4) as pool:
                while not self.stop_event.is_set():
                    while len(queue) < 16 and (item := next(source, None)):
                        queue.append(pool.submit(self._prepare, item))
                    if not queue:
                        break
                    item, im, full, error = queue.popleft().result()
                    if im is not None:
                        scores, boxes = detector.analyse(im, cfg["deep"])
                        im.thumbnail((400, 300))
                        stored.add(self._store(item, engine, full, scores, boxes, None, im))
                    elif error:
                        stored.add(self._store(item, engine, None, {}, [], error, None))
                    elif error is None:
                        unread += 1
                    if im is not None or error:
                        at = parse_name(item[0].rsplit("/", 1)[-1], item[2])[1]
                        span = (min(span[0], at), max(span[1], at)) if span else (at, at)
                    done = self.state["done"] + 1
                    now = time.time()
                    self.state.update(done=done, eta=(now - started) / done * (len(todo) - done))
                    if span and now - last > 5:
                        self.classify(span)
                        span, last = None, now
                for future in queue:
                    future.cancel()
            if unread:
                complete = False
                self.state["message"] = f"{unread} image(s) illisible(s), nouvel essai à la prochaine analyse."
        if stored or gone:
            self.classify()
        stopped = self.stop_event.is_set()
        if stored or stopped or self.state["message"]:  # pas de ligne pour une analyse sans nouveauté
            with self.lock:
                verdicts = [r["v"] for r in self.db.execute("SELECT id,kind v FROM images")
                            if r["id"] in stored]
            parts = [f"{verdicts.count(v)} {name}" for v, name in (
                ("false", "faux positif(s)"), ("review", "à vérifier"), ("keep", "à conserver"),
                ("error", "illisible(s)")) if v in verdicts]
            detail = ", ".join(parts)
            if self.state["message"]:
                detail = f"{detail}. {self.state['message']}" if detail else self.state["message"]
            self.log_event("scan", "Analyse arrêtée" if stopped else "Analyse terminée", len(stored), None, detail or None,
                           "warning" if self.state["message"] else "info")
        if stopped:
            self.state["message"] = "Analyse arrêtée."
            return
        cfg = self.settings()
        if complete and cfg["auto_trash"]:
            self.trash(self.select_ids("false"), auto=True)
        if cfg["retention_days"] > 0:
            self.purge(older_than=time.time() - cfg["retention_days"] * 86400, auto=True)

    def _forget(self, ids):
        with self.lock, self.db:
            self.db.executemany("DELETE FROM images WHERE id=?", [(i,) for i in ids])
        for i in ids:
            (self.thumbs / f"{i}.jpg").unlink(missing_ok=True)

    # ---------- consultation ----------
    @staticmethod
    def _where(tab, camera=None, folder=None):
        clauses, args = ["trashed=1" if tab == "trash" else "trashed=0"], []
        if tab != "trash":
            clauses.append("kind=?")
            args.append(tab)
        if camera:
            clauses.append("camera=?")
            args.append(camera)
        if folder is not None:
            clauses.append("folder=?")
            args.append(folder)
        return " AND ".join(clauses), args

    def select_ids(self, tab, camera=None, folder=None):
        where, args = self._where(tab, camera, folder)
        with self.lock:
            return [r[0] for r in self.db.execute(f"SELECT id FROM images WHERE {where}", args)]

    def list(self, tab, camera=None, folder=None, offset=0, limit=100):
        where, args = self._where(tab, camera, folder)
        with self.lock:
            count, size = self.db.execute(f"SELECT COUNT(*),COALESCE(SUM(size),0) FROM images WHERE {where}", args).fetchone()
            rows = self.db.execute(
                f"""SELECT id,path,camera,taken,size,person,vehicle,animal,boxes,error,near,override,verdict,trashed_at
                FROM images WHERE id IN (SELECT id FROM images WHERE {where} ORDER BY taken DESC,id DESC LIMIT ? OFFSET ?)
                ORDER BY taken DESC,id DESC""", (*args, limit, offset)).fetchall()
        return {"count": count, "bytes": size, "items": [{**dict(r), "boxes": json.loads(r["boxes"])} for r in rows]}

    def stats(self):
        return {**self._cached("stats", self._stats), "scan": dict(self.state),
                "task": dict(self.task) if self.task else None}

    def _stats(self):
        with self.lock:
            rows = self.db.execute(
                """SELECT CASE trashed WHEN 1 THEN 'trash' ELSE kind END t, SUM(n) n, SUM(b) b FROM
                (SELECT trashed, kind, COUNT(*) n, SUM(size) b FROM images GROUP BY trashed, kind) GROUP BY t""").fetchall()
            cameras = [r[0] for r in self.db.execute("SELECT DISTINCT camera FROM images ORDER BY 1")]
            folders = [r[0] for r in self.db.execute("SELECT DISTINCT folder FROM images ORDER BY 1 DESC")]
        return {"tabs": {r["t"]: {"count": r["n"], "bytes": r["b"]} for r in rows},
                "cameras": cameras, "folders": folders}

    def dashboard(self, days=30, camera=None):
        return self._cached(("dashboard", days, camera, date.today()), lambda: self._dashboard(days, camera))

    def _dashboard(self, days, camera):
        """Statistiques par période (jour, ou mois au-delà de 92 jours), par heure et par caméra.

        Couvre toutes les images du catalogue, corbeille comprise. days=0 : tout l'historique.
        """
        today = date.today()
        cfg = self.settings()
        monthly = days == 0 or days > 92
        start = today - timedelta(days=days - 1) if days else None
        if start and monthly:
            start = start.replace(day=1)
        clauses, args = [], []
        if camera:
            clauses.append("camera=?")
            args.append(camera)
        if start:
            clauses.append("taken>=?")
            args.append(datetime.combine(start, datetime.min.time()).timestamp())
        where = " AND ".join(clauses) or "1"
        key = "%Y-%m" if monthly else "%Y-%m-%d"
        kept = f"{where} AND kind='keep'"
        with self.lock:
            # Regrouper par quart d'heure évite de convertir la date de chaque image (tous les fuseaux
            # horaires sont décalés d'un multiple de 15 minutes).
            slots = self.db.execute(
                f"""SELECT CAST(taken/900 AS INTEGER) slot, kind, camera, COUNT(*) n, SUM(size) b FROM images
                WHERE {where} AND kind IN ('false','review','keep') GROUP BY slot,kind,camera""", args).fetchall()
            # Une image peut montrer plusieurs sujets : elle compte alors dans chacun.
            groups = [g for g in GROUP_COLUMNS if cfg[g]]
            counts = self.db.execute(f"SELECT {','.join(f'COALESCE(SUM({g}>=?),0)' for g in groups)} FROM images "
                                     f"WHERE {kept}", (*[cfg["high"]] * len(groups), *args)).fetchone()
            subjects = dict(zip(groups, counts))
            latest = [dict(r) for r in self.db.execute(
                f"""SELECT id,path,taken FROM images WHERE {kept} AND trashed=0
                ORDER BY taken DESC,id DESC LIMIT 6""", args)]
            freed_rows = self.db.execute(
                f"""SELECT strftime('{key}',at,'unixepoch','localtime') k, SUM(count) n, SUM(bytes) b FROM freed
                WHERE {where.replace('taken', 'at')} GROUP BY k""", args).fetchall()
        empty = lambda k: {"key": k, "false": 0, "review": 0, "keep": 0, "bytes": 0, "false_bytes": 0}
        periods, hours, cameras = {}, {h: empty(h) for h in range(24)}, {}
        heat = [[0] * 24 for _ in range(7)]  # lundi = 0
        for r in slots:
            t = time.localtime(r["slot"] * 900)
            name = f"{t.tm_year:04d}-{t.tm_mon:02d}" + ("" if monthly else f"-{t.tm_mday:02d}")
            for table, k in ((periods, name), (hours, t.tm_hour), (cameras, r["camera"])):
                line = table.get(k) or table.setdefault(k, empty(k))
                line[r["kind"]] += r["n"]
                line["bytes"] += r["b"]
                if r["kind"] == "false":
                    line["false_bytes"] += r["b"]
            if r["kind"] == "keep":
                heat[t.tm_wday][t.tm_hour] += r["n"]

        keys = []
        if monthly:
            first = start.strftime(key) if start else min(periods, default=None)
            if first:
                y, m = map(int, first.split("-"))
                while (y, m) <= (today.year, today.month):
                    keys.append(f"{y:04d}-{m:02d}")
                    y, m = (y, m + 1) if m < 12 else (y + 1, 1)
        else:
            keys = [(start + timedelta(days=i)).isoformat() for i in range(days)]
        for k in keys:
            periods.setdefault(k, empty(k))
        freed = {k: {"key": k, "count": 0, "freed": 0} for k in keys}
        for r in freed_rows:
            freed[r["k"]] = {"key": r["k"], "count": r["n"], "freed": r["b"]}
        try:
            disk = shutil.disk_usage(self.root)
            disk = {"free": disk.free, "total": disk.total}
        except OSError:
            disk = None
        return {"monthly": monthly, "periods": [periods[k] for k in sorted(periods)],
                "hours": list(hours.values()), "cameras": sorted(cameras.values(), key=lambda c: -(c["false"] + c["review"] + c["keep"])),
                "freed": [freed[k] for k in sorted(freed)], "disk": disk,
                "subjects": subjects, "heat": heat, "latest": latest}

    def get(self, image_id):
        with self.lock:
            return self.db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()

    def file_of(self, row):
        return self.root / (row["trash_path"] if row["trashed_at"] else row["path"])

    # ---------- actions ----------
    def set_override(self, ids, value):
        with self.lock, self.db:
            self.db.executemany("UPDATE images SET override=? WHERE id=?", [(value, i) for i in ids])
        label = {"keep": "Classement en « à conserver »", "false": "Classement en « faux positif »"}
        if ids:
            self.log_event("classify", label.get(value, "Classement automatique rétabli"), len(ids))

    def _free_name(self, rel, image_id):
        target = self.root / TRASH / rel
        if os.path.lexists(target):
            target = target.with_name(f"{target.stem}~{image_id}{target.suffix}")
        if os.path.lexists(target):
            raise FileExistsError("nom déjà pris dans la corbeille")
        return target

    def trash(self, ids, auto=False):
        """Déplace des images dans la corbeille, sur le même partage."""
        done, size, errors = 0, 0, []
        for i in self._each("Mise à la corbeille", ids):
            with self.lock:
                r = self.get(i)
                if not r or r["trashed_at"]:
                    continue
                source = self.root / r["path"]
                try:
                    st = source.stat()
                    if st.st_size != r["size"] or abs(st.st_mtime - r["mtime"]) >= 2:
                        raise OSError("fichier modifié depuis son analyse")
                    target = self._free_name(r["path"], i)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(source, target)
                    with self.db:
                        self.db.execute("UPDATE images SET trashed_at=?,trash_path=? WHERE id=?",
                                        (time.time(), target.relative_to(self.root).as_posix(), i))
                    done += 1
                    size += r["size"]
                except OSError as exc:
                    errors.append(f"{r['path']} : {exc}")
        self._log_action("trash", "Mise à la corbeille" + (" automatique" if auto else ""), done, size, errors)
        return {"done": done, "errors": errors[:20], "failed": len(errors)}

    def restore(self, ids):
        """Remet des images à leur place et les protège d'une nouvelle mise en corbeille automatique."""
        done, size, errors = 0, 0, []
        for i in self._each("Restauration", ids):
            with self.lock:
                r = self.get(i)
                if not r or not r["trashed_at"]:
                    continue
                target = self.root / r["path"]
                try:
                    if os.path.lexists(target):
                        raise FileExistsError("un fichier du même nom existe déjà")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(self.root / r["trash_path"], target)
                    with self.db:
                        self.db.execute("UPDATE images SET trashed_at=NULL,trash_path=NULL,override='keep' WHERE id=?", (i,))
                    done += 1
                    size += r["size"]
                except OSError as exc:
                    errors.append(f"{r['path']} : {exc}")
        self._log_action("restore", "Restauration", done, size, errors)
        self._prune_trash()
        return {"done": done, "errors": errors[:20], "failed": len(errors)}

    def purge(self, ids=None, older_than=None, auto=False):
        """Supprime définitivement des images qui sont déjà dans la corbeille."""
        with self.lock:
            rows = self.db.execute("SELECT id,trash_path,trashed_at FROM images WHERE trashed_at IS NOT NULL").fetchall()
        wanted = None if ids is None else set(ids)
        done, errors, freed = 0, [], {}
        rows = [r for r in rows if (wanted is None or r["id"] in wanted)
                and (not older_than or r["trashed_at"] <= older_than)]
        for r in self._each("Suppression définitive", rows):
            with self.lock:
                current = self.get(r["id"])
                if not current or not current["trashed_at"]:  # restaurée entre-temps
                    continue
                try:
                    # Un partage démonté ne doit pas passer pour une suppression réussie.
                    if not (self.root / TRASH).is_dir():
                        raise OSError("corbeille inaccessible")
                    try:
                        (self.root / current["trash_path"]).unlink()
                        size = current["size"]
                    except FileNotFoundError:  # déjà effacé hors de TriCam : aucun espace libéré ici
                        size = 0
                    self._forget([r["id"]])
                    done += 1
                    if size:
                        n, b = freed.get(current["camera"], (0, 0))
                        freed[current["camera"]] = (n + 1, b + size)
                except OSError as exc:
                    errors.append(f"{r['trash_path']} : {exc}")
        with self.lock, self.db:
            self.db.executemany("INSERT INTO freed VALUES(?,?,?,?)",
                                [(time.time(), camera, n, b) for camera, (n, b) in freed.items()])
        self._log_action("purge", "Suppression définitive" + (" automatique" if auto else ""), done,
                         sum(b for _, b in freed.values()), errors)
        self._prune_trash()
        return {"done": done, "errors": errors[:20], "failed": len(errors)}

    def _prune_trash(self):
        with self.lock:
            for folder, _, _ in os.walk(self.root / TRASH, topdown=False):
                try:
                    os.rmdir(folder)  # échoue, sans dommage, si le dossier n'est pas vide
                except OSError:
                    pass
