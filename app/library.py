"""Catalogue des images : analyse, classement, corbeille."""
import errno
import io
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from collections import Counter, OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from . import learning, notify, similar, video, zones
from .detector import MODELS, Detector, load_image

log = logging.getLogger("tricam")
TRASH = ".tricam-corbeille"
SKIP_DIRS = {TRASH, "@eaDir", "#recycle", "$RECYCLE.BIN", ".git"}
PHOTOS = (".jpg", ".jpeg", ".png")
EXTENSIONS = PHOTOS + video.EXTENSIONS
EXTRA = "::"  # début du chemin des fichiers d'un répertoire ajouté : « ::nom/fichier »
NEW = "Nouveaux fichiers analysés"
MAX_TITLES = 12
MIN_AGE = 60  # secondes : ne pas lire un fichier encore en cours d'envoi FTP
MAX_EVENTS = 5000
MERGE_SECONDS = 300  # des actions identiques et rapprochées forment une seule ligne du journal
SETTING_NAMES = {
    "similar": "photos quasi identiques traitées ensemble", "similar_seconds": "durée d'une rafale (s)",
    "scan_hours": "plages horaires d'analyse", "engine": "moteur de calcul", "videos": "analyse des vidéos",
    "folders": "répertoires ajoutés", "watch_minutes": "recherche des nouveautés (min)", "alerts": "alertes",
    "model": "modèle", "deep": "analyse approfondie", "threads": "cœurs utilisés", "low": "seuil « à vérifier »", "high": "seuil « à conserver »",
    "person": "personnes", "vehicle": "véhicules", "animal": "animaux", "neighbour_seconds": "images voisines (s)",
    "scan_minutes": "intervalle d'analyse (min)", "auto_trash": "corbeille automatique", "trash_empty": "corbeille pendant l'analyse",
    "retention_days": "suppression automatique (jours)", "update_check": "vérification des mises à jour",
    "theme": "skin", "language": "langue", "thumb_size": "taille des vignettes",
    "learn": "seuils ajustés selon les corrections",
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
    "trash_empty": False,
    "retention_days": 0,
    "update_check": True,
    "theme": "auto",
    "thumb_size": "normal",
    "similar": True,
    "similar_seconds": 10,
    "scan_hours": [],
    "engine": "auto",
    "videos": True,
    "folders": [],
    "watch_minutes": 2,
    "alerts": [],
    "learn": True,
    "language": "auto",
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
CREATE TABLE IF NOT EXISTS titles(id INTEGER PRIMARY KEY, base TEXT NOT NULL, sig BLOB NOT NULL, source TEXT);
CREATE TABLE IF NOT EXISTS names(source TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback(
  path TEXT PRIMARY KEY, at REAL NOT NULL, wanted INTEGER NOT NULL, model TEXT NOT NULL,
  person REAL, vehicle REAL, animal REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# Colonnes calculées et index qui contiennent tout ce que lisent les listes et les statistiques.
DERIVED = {"kind": "TEXT GENERATED ALWAYS AS (COALESCE(override,verdict)) VIRTUAL",
           "trashed": "INTEGER GENERATED ALWAYS AS (trashed_at IS NOT NULL) VIRTUAL",
           # 1 : personne, 2 : véhicule, 4 : animal ; 0 : rien, comme le texte « Rien détecté ».
           "subjects": "INTEGER GENERATED ALWAYS AS ((COALESCE(person,0)>=0.05)+2*(COALESCE(vehicle,0)>=0.05)"
                       "+4*(COALESCE(animal,0)>=0.05)) VIRTUAL"}
# Messages montrés dans l'interface. Le détail technique, avec ses chemins, reste dans les journaux.
REASONS = {errno.EACCES: "accès refusé", errno.EPERM: "accès refusé", errno.EROFS: "partage en lecture seule",
           errno.ENOENT: "fichier introuvable", errno.ENOSPC: "disque plein",
           errno.EEXIST: "un fichier du même nom existe déjà", errno.ESTALE: "fichier modifié depuis son analyse",
           errno.ENOTDIR: "corbeille inaccessible"}
SUBJECT_BITS = {"person": 1, "vehicle": 2, "animal": 4}
# source : caméra reconnue d'après le nom du fichier, la taille de l'image et le nom incrusté.
# camera : nom affiché ; plusieurs sources peuvent porter le même.
ADDED = {"source": "TEXT", "title": "INTEGER", "same_as": "INTEGER", "media": "TEXT NOT NULL DEFAULT 'image'",
         "duration": "REAL", "moment": "REAL"}
INDEXES = """
DROP INDEX IF EXISTS by_list;
DROP INDEX IF EXISTS by_verdict;
DROP INDEX IF EXISTS by_camera;
DROP INDEX IF EXISTS by_listing;
CREATE INDEX IF NOT EXISTS by_page ON images(trashed, kind, taken, id, camera, folder, media, subjects, size);
CREATE INDEX IF NOT EXISTS by_time ON images(taken, kind, camera, size);
CREATE INDEX IF NOT EXISTS by_camera_time ON images(camera, taken);
CREATE INDEX IF NOT EXISTS by_folder ON images(folder);
CREATE INDEX IF NOT EXISTS by_source ON images(source, title);
"""


def failure(path, exc):
    log.warning("Échec pour %s : %s", path, exc)
    return f"{path} : {REASONS.get(exc.errno, 'erreur du partage')}"


def parse_name(name: str, mtime: float):
    """Extrait (préfixe caméra, horodatage) du nom ; à défaut, utilise la date du fichier."""
    for pattern, fmt in ((r"(?<!\d)20\d{12}", "%Y%m%d%H%M%S"), (r"(?<!\d)\d{12}", "%y%m%d%H%M%S"),
                         (r"(?<!\d)20\d{6}_\d{6}(?!\d)", "%Y%m%d_%H%M%S"), (r"(?<!\d)\d{6}_\d{6}(?!\d)", "%y%m%d_%H%M%S")):
        m = re.search(pattern, name)
        if m:
            try:
                return name[: m.start()].strip("-_ ") or "Caméra", datetime.strptime(m.group(), fmt).timestamp()
            except ValueError:
                pass
    return re.split(r"\d", Path(name).stem)[0].strip("-_ .") or "Caméra", mtime


class Library:
    def __init__(self, root, data, models, sources=None):
        self.root, self.data, self.models = Path(root), Path(data), Path(models)
        self.sources = Path(sources) if sources else None  # contient les répertoires que l'on peut ajouter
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
        for name, definition in ADDED.items():
            if name not in present:
                self.db.execute(f"ALTER TABLE images ADD COLUMN {name} {definition}")
        if "source" not in present:
            self.db.execute("UPDATE images SET source=camera")
        if "source" not in {r["name"] for r in self.db.execute("PRAGMA table_info(freed)")}:
            self.db.execute("ALTER TABLE freed ADD COLUMN source TEXT")
            self.db.execute("UPDATE freed SET source=camera")
        self.db.commit()
        self.db.executescript(INDEXES)
        self.titles = {}  # base -> [(id, empreinte, source)]
        for t in self.db.execute("SELECT * FROM titles ORDER BY id"):
            self.titles.setdefault(t["base"], []).append((t["id"], np.frombuffer(t["sig"], np.float32), t["source"]))
        self.cache = {}
        self.task = None  # action groupée en cours : {"label", "done", "total"}
        self.lock = threading.RLock()  # protège la base et les déplacements de fichiers
        self.scan_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.state = {"running": False, "phase": "", "done": 0, "total": 0, "message": "", "finished_at": None, "eta": None,
                      "quick": False, "paused": False, "engine": None}
        self._lists = OrderedDict()  # listes montrées récemment : jeton -> identifiants
        self._ahead = Counter()  # instants, à la seconde, des fichiers encore à analyser
        self._listed_at = 0.0  # début de la dernière lecture des dossiers
        self._refused = set()  # mises à la corbeille automatiques en échec pendant cette analyse
        self._detector = None
        self._alerted = {}  # (alerte, caméra) -> instant du dernier envoi
        self._sender = ThreadPoolExecutor(1)
        self._mp4_lock = threading.Lock()

    # ---------- répertoires ----------
    @staticmethod
    def _key(folder):
        return EXTRA + folder.replace("/", "|")

    def _locate(self, path):
        """Chemin du catalogue -> (racine, chemin relatif à cette racine)."""
        if path.startswith(EXTRA) and self.sources:
            key, _, rel = path.partition("/")
            return self.sources / key[len(EXTRA):].replace("|", "/"), rel
        return self.root, path

    def _file(self, path):
        base, rel = self._locate(path)
        return base / rel

    def _group(self, path):
        """Dossier affiché dans le filtre."""
        prefix = ""
        if path.startswith(EXTRA):
            key, _, path = path.partition("/")
            prefix = key[len(EXTRA):].replace("|", "/")
        first = path.split("/")[0] if "/" in path else ""
        return " / ".join(p for p in (prefix, first) if p)

    def subfolders(self, path=""):
        """Répertoires que l'on peut ajouter, sous le dossier prévu à cet effet."""
        if not self.sources or not self.sources.is_dir():
            return {"available": False, "folders": []}

        def inside(folder):
            with os.scandir(folder) as it:
                return {e.name: e.path for e in it if e.is_dir(follow_symlinks=False)
                        and e.name not in SKIP_DIRS and not e.name.startswith(".")}
        try:
            # Le chemin demandé n'est jamais ouvert : on ne suit que des dossiers réellement présents.
            found = inside(self.sources)
            for part in filter(None, path.split("/")):
                if part not in found:
                    raise ValueError("Répertoire introuvable.")
                found = inside(found[part])
        except OSError as exc:
            raise ValueError(f"Répertoire illisible : {exc.strerror}") from None
        return {"available": True, "folders": sorted(found)[:500]}

    def _check_folders(self, folders):
        clean = []
        for f in folders:
            parts = [p for p in f.split("/") if p]
            if not parts or any(p in (".", "..") or "|" in p or "\\" in p for p in parts):
                raise ValueError("Répertoire invalide.")
            clean.append("/".join(parts))
        for i, a in enumerate(clean):
            if any(i != j and (a + "/").startswith(b + "/") for j, b in enumerate(clean)):
                raise ValueError(f"« {a} » est déjà couvert par un autre répertoire.")
            full = self.sources / a if self.sources else None
            if not full or not full.is_dir():
                raise ValueError(f"« {a} » est introuvable.")
            main, full = self.root.resolve(), full.resolve()
            if not full.is_relative_to(self.sources.resolve()) or full.is_relative_to(main) or main.is_relative_to(full):
                raise ValueError(f"« {a} » recouvre le répertoire principal.")
        return clean

    # ---------- caméras ----------
    def _name(self, source):
        row = self.db.execute("SELECT name FROM names WHERE source=?", (source,)).fetchone()
        return row[0] if row else source

    def cameras(self):
        with self.lock:
            rows = self.db.execute(
                """SELECT source, COUNT(*) n, MAX(taken) last FROM images GROUP BY source ORDER BY source""").fetchall()
            out = []
            areas = self.zones()
            for r in rows:
                sample = self.db.execute("SELECT id,taken FROM images WHERE source=? AND error IS NULL ORDER BY taken DESC LIMIT 1",
                                         (r["source"],)).fetchone()
                name = self._name(r["source"])
                out.append({"source": r["source"], "name": "" if name == r["source"] else name, "count": r["n"],
                            "zones": len(areas.get(name, [])),
                            "sample": dict(sample) if sample else None})
        return out

    def rename_cameras(self, names):
        """names = {source: nom}. Un nom vide rétablit le nom d'origine ; deux caméras de même nom sont réunies."""
        changes = []
        with self.lock, self.db:
            for source, name in names.items():
                name = " ".join(name.split())[:60]
                old, new = self._name(source), name or source
                if old == new:
                    continue
                self.db.execute("DELETE FROM names WHERE source=?", (source,))
                if new != source:
                    self.db.execute("INSERT INTO names VALUES(?,?)", (source, new))
                for table in ("images", "freed"):
                    self.db.execute(f"UPDATE {table} SET camera=? WHERE source=?", (new, source))
                changes.append((old, new))
            # Les alertes et les zones d'une caméra suivent son nouveau nom.
            stored, areas = self.settings()["alerts"], self.zones()
            for old, new in changes:
                if old in areas:
                    areas[new] = areas.get(new, []) + [z for z in areas[old] if z not in areas.get(new, [])]
                    if not self.db.execute("SELECT 1 FROM images WHERE camera=? LIMIT 1", (old,)).fetchone():
                        del areas[old]
                for a in stored:
                    if old in a["cameras"]:
                        a["cameras"] = sorted({new if c == old else c for c in a["cameras"]})
            if changes:
                self._write_settings({"alerts": stored, "zones": areas})
        if changes:
            for name in {new for _, new in changes} if areas else ():
                self._rescore(name)
            self.classify()
            self.log_event("settings", "Caméras renommées", detail=" ; ".join(f"{a} → {b}" for a, b in changes))
        return self.cameras()

    # ---------- zones à ignorer ----------
    def zones(self):
        with self.lock:
            row = self.db.execute("SELECT value FROM settings WHERE key='zones'").fetchone()
        return json.loads(row[0]) if row else {}

    def zone_info(self, camera):
        """Zones d'une caméra, images où les dessiner et zones proposées."""
        areas = self.zones().get(camera, [])
        low = {g: v[0] for g, v in self.limits().items()}
        shown = lambda r: [b[2:6] for b in json.loads(r["boxes"]) if b[1] >= low[b[0]]]
        with self.lock:
            samples = self.db.execute(
                """SELECT id,taken FROM images WHERE camera=? AND trashed=0 AND error IS NULL
                ORDER BY strftime('%H',taken,'unixepoch','localtime') BETWEEN '09' AND '16' DESC, taken DESC LIMIT 8""",
                (camera,)).fetchall()
            corrected = self.db.execute(
                """SELECT i.taken,i.boxes,f.wanted FROM feedback f JOIN images i ON i.path=f.path
                WHERE i.camera=? ORDER BY f.at DESC LIMIT 3000""", (camera,)).fetchall()
            kept = self.db.execute(
                """SELECT taken,boxes FROM images WHERE trashed=0 AND kind IN ('keep','review') AND camera=?
                AND override IS NULL AND same_as IS NULL ORDER BY taken DESC LIMIT 3000""", (camera,)).fetchall()
        pairs = lambda rows: [(r["taken"], b) for r in rows for b in shown(r)]
        proposed = zones.suggest(pairs(r for r in corrected if not r["wanted"]), pairs(kept),
                                 [b for r in corrected if r["wanted"] for b in shown(r)], areas)
        return {"camera": camera, "zones": areas, "samples": [dict(r) for r in samples], "suggestions": proposed}

    def set_zones(self, camera, new):
        """Enregistre les zones d'une caméra, puis reclasse ses images. Renvoie le nombre d'images devenues faux positifs."""
        new = zones.clean(new)
        count = "SELECT COUNT(*) FROM images WHERE trashed=0 AND kind='false' AND camera=?"
        with self.lock, self.db:
            if not self.db.execute("SELECT 1 FROM images WHERE camera=? LIMIT 1", (camera,)).fetchone():
                raise ValueError("Caméra inconnue.")
            areas = self.zones()
            if areas.get(camera, []) == new:
                return 0
            before = self.db.execute(count, (camera,)).fetchone()[0]
            areas.pop(camera, None)
            self._write_settings({"zones": {**areas, **({camera: new} if new else {})}})
        self._rescore(camera)
        self.learn(log=False)
        self.classify()
        self.log_event("settings", "Zones à ignorer modifiées", detail=f"{camera} : {len(new)} zone(s)")
        with self.lock:
            return self.db.execute(count, (camera,)).fetchone()[0] - before

    def _rescore(self, camera):
        """Recalcule les scores des images d'une caméra d'après ses zones ; les corrections suivent.

        Une vidéo ne garde que les détections d'un seul instant, et une détection sûre dispense du zoom :
        si une zone les masque, un sujet ailleurs a pu être manqué. Ces fichiers sont donc relus (model='').
        """
        areas = self.zones().get(camera, [])
        with self.lock, self.db:
            changes, again = [], []
            for r in self.db.execute("SELECT id,path,media,person,vehicle,animal,boxes FROM images WHERE camera=? AND boxes<>'[]'", (camera,)):
                old = {g: r[g] for g in GROUP_COLUMNS}
                new = zones.adjust(old, json.loads(r["boxes"]), areas)
                if new != old:
                    changes.append((*new.values(), r["id"], r["path"]))
                    top = [max(v or 0 for v in s.values()) for s in (old, new)]
                    if top[1] < top[0] and (r["media"] == "video" or top[0] >= 0.5 > top[1]):
                        again.append((r["id"],))
            self.db.executemany("UPDATE images SET person=?,vehicle=?,animal=? WHERE id=?", [c[:4] for c in changes])
            self.db.executemany("UPDATE feedback SET person=?,vehicle=?,animal=? WHERE path=?", [(*c[:3], c[4]) for c in changes])
            self.db.executemany("UPDATE images SET model='' WHERE id=?", again)

    def _areas(self, base, title):
        areas = self.zones()
        return areas.get(self._name(self._source_of(base, title)), []) if areas else []

    def _title(self, base, sig):
        """Numéro du nom incrusté le plus ressemblant ; en crée un si besoin. 0 : aucun."""
        if not sig.any():
            return 0
        with self.lock:
            known = self.titles.setdefault(base, [])
            if known:
                scores = [float((sig * k[1].reshape(sig.shape)).sum()) for k in known]
                best = int(np.argmax(scores))
                if scores[best] >= similar.TITLE_MATCH:
                    return known[best][0]
            if len(known) >= MAX_TITLES:
                return 0
            with self.db:
                new = self.db.execute("INSERT INTO titles(base,sig) VALUES(?,?)", (base, sig.tobytes())).lastrowid
            known.append((new, sig, None))
            return new

    def _source_of(self, base, title):
        return next((s for i, _, s in self.titles.get(base, ()) if i == title and s), base)

    def _split_cameras(self):
        """Sépare les caméras dont les fichiers portent le même nom mais dont l'image affiche un nom différent."""
        with self.lock, self.db:
            for base, known in self.titles.items():
                sources = {s or base for _, _, s in known} | {base}
                marks = ",".join("?" * len(sources))
                counts = dict(self.db.execute(
                    f"SELECT title, COUNT(*) FROM images WHERE source IN ({marks}) AND title IS NOT NULL GROUP BY title",
                    (*sources,)).fetchall())
                total = sum(counts.values())
                real = [k for k in known if counts.get(k[0], 0) >= max(5, total * 0.02)]
                # Sans nom incrusté, le coin de l'image varie sans cesse : on ne sépare rien.
                if total < 20 or len(real) < 2 or sum(counts[k[0]] for k in real) < total * 0.9:
                    continue
                first = min(k[0] for k in real)
                for rank, (i, sig, source) in enumerate(known):
                    if source or not any(i == k[0] for k in real):
                        continue
                    source = base if i == first and not any(k[2] for k in known) else f"{base} · vue {rank + 1}"
                    known[rank] = (i, sig, source)
                    self.db.execute("UPDATE titles SET source=? WHERE id=?", (source, i))
                    if source != base:
                        self.db.execute("UPDATE images SET source=?,camera=? WHERE title=? AND source=?",
                                        (source, self._name(source), i, base))
                        if self.zones():  # la nouvelle caméra n'a pas les zones de l'ancienne
                            self._rescore(self._name(source))

    def _identify_older(self):
        """Lit le nom incrusté des photos analysées avant cette fonction, pour les caméras à séparer."""
        bases = [b for b, known in self.titles.items() if len({k[2] for k in known if k[2]}) > 1]
        if not bases:
            return
        with self.lock:
            rows = self.db.execute(
                f"""SELECT id,path,source FROM images WHERE title IS NULL AND trashed=0 AND error IS NULL AND media='image'
                AND source IN ({','.join('?' * len(bases))}) ORDER BY taken DESC""", bases).fetchall()
        self.state.update(phase="cameras", total=len(rows), done=0)
        with ThreadPoolExecutor(4) as pool:
            def read(r):
                if self.stop_event.is_set() or not self._allowed():
                    return r, None
                try:
                    return r, similar.title(load_image(self._file(r["path"]).read_bytes())[0])
                except Exception:
                    return r, None
            for start in range(0, len(rows), 200):
                for r, sig in pool.map(read, rows[start:start + 200]):
                    if sig is not None:
                        title = self._title(r["source"], sig)
                        source = self._source_of(r["source"], title)
                        with self.lock, self.db:
                            self.db.execute("UPDATE images SET title=?,source=?,camera=? WHERE id=?",
                                            (title, source, self._name(source), r["id"]))
                    self.state["done"] += 1
                if self.stop_event.is_set() or not self._allowed():
                    break
        for camera in {self._name(s) for b in bases for _, _, s in self.titles[b] if s} if self.zones() else ():
            self._rescore(camera)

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
                count is not None and (kind != "scan" or label == NEW) and not detail and last and not last["detail"]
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
        if merged["folders"] != old["folders"]:
            merged["folders"] = self._check_folders(merged["folders"])
        merged["alerts"] = [self.with_key(a) for a in merged["alerts"]]
        with self.lock, self.db:
            self._write_settings(merged)
        removed = [self._key(f) for f in old["folders"] if f not in merged["folders"]]
        if removed:  # retire du catalogue, sans toucher aux fichiers ni à la corbeille
            with self.lock:
                self._forget([r["id"] for r in self.db.execute("SELECT id,path FROM images WHERE trashed=0")
                              if r["path"].partition("/")[0] in removed])
        self.learn(log=False)
        self.classify()

        def show(k, v):
            if k == "alerts":  # contient des clés secrètes
                return ", ".join(a["name"] for a in v) or "aucune"
            if k == "scan_hours":
                return ", ".join(f"{h['from']}–{h['to']}" for h in v) or "toute la journée"
            return (", ".join(v) or "aucun") if isinstance(v, list) else ("non", "oui")[v] if isinstance(v, bool) else v
        changes = [f"{SETTING_NAMES[k]} : {show(k, old[k])} → {show(k, merged[k])}" for k in DEFAULTS if old[k] != merged[k]]
        if changes:
            self.log_event("settings", "Réglages modifiés", detail=" ; ".join(changes))
        return merged

    def _write_settings(self, values):
        self.db.executemany(
            "INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            [(k, json.dumps(v)) for k, v in values.items()])

    def with_key(self, alert):
        """Reprend la clé enregistrée quand l'interface n'en renvoie pas (elle ne la connaît pas)."""
        alert = dict(alert)
        if alert.pop("keep_key", False) and not alert["key"]:
            saved = next((a for a in self.settings()["alerts"] if a["id"] == alert["id"]), None)
            # Une clé ne part jamais vers une autre adresse que celle pour laquelle elle a été saisie.
            if saved and saved["url"] == alert["url"]:
                alert["key"] = saved["key"]
            elif saved and saved["key"]:
                raise ValueError(f"Alerte « {alert['name']} » : l'adresse a changé, saisissez de nouveau la clé.")
        return alert

    # ---------- alertes ----------
    def alerts_active(self):
        return any(a["enabled"] for a in self.settings()["alerts"])

    def _alert(self, camera, taken, scores, is_video, cfg):
        if not 0 <= time.time() - taken + 300 <= notify.MAX_AGE + 300:
            return
        limits = self.limits(cfg)
        subjects = [g for g in GROUP_COLUMNS if scores.get(g, 0) >= limits[g][1]]
        for a in cfg["alerts"]:
            found, slot = notify.matches(a, camera, taken, subjects), (a["id"], camera)
            if not found or abs(taken - self._alerted.get(slot, 0)) < a["pause"] * 60:
                continue
            self._alerted[slot] = taken
            self._sender.submit(self._send, a, camera, taken, found, is_video)

    def _send(self, alert, camera, taken, subjects, is_video):
        what = ", ".join(notify.NAMES[s] for s in subjects)
        try:
            notify.send(alert, camera, taken, subjects, is_video, self.settings()["language"])
            self.log_event("alert", f"Alerte « {alert['name']} » envoyée", detail=f"{camera} : {what}")
        except ValueError as exc:
            self.log_event("alert", f"Alerte « {alert['name']} » non envoyée", detail=f"{camera} : {what}. {exc}", level="error")

    # ---------- seuils et corrections ----------
    def limits(self, cfg=None):
        """Seuils en vigueur, par sujet : {"person": (bas, haut), …}."""
        cfg = cfg or self.settings()
        with self.lock:
            row = self.db.execute("SELECT value FROM settings WHERE key='learned'").fetchone()
        learned = json.loads(row[0]) if row and cfg["learn"] else {}
        return {g: tuple(learned.get(g) or (cfg["low"], cfg["high"])) for g in GROUP_COLUMNS}

    def _remember(self, row, wanted):
        """Note une correction ; à appeler dans une transaction. wanted=None l'oublie."""
        if wanted is None:
            self.db.execute("DELETE FROM feedback WHERE path=?", (row["path"],))
        elif not row["error"] and row["subjects"]:
            self.db.execute("INSERT OR REPLACE INTO feedback VALUES(?,?,?,?,?,?,?)",
                            (row["path"], time.time(), wanted, row["model"], row["person"], row["vehicle"], row["animal"]))

    def learn(self, log=True):
        """Recalcule les seuils d'après les corrections. Renvoie les changements, en clair."""
        cfg = self.settings()
        before, learned, summary = self.limits(cfg), {}, []
        with self.lock:
            # Des scores issus d'un autre modèle ne se comparent pas.
            last = self.db.execute("SELECT model FROM feedback ORDER BY at DESC LIMIT 1").fetchone()
            rows = self.db.execute("SELECT * FROM feedback WHERE model=? ORDER BY at DESC LIMIT 2000",
                                   (last["model"],)).fetchall() if last else []
            for g in GROUP_COLUMNS if cfg["learn"] and rows else ():
                floor = max(0.05, cfg["low"] - 0.10)
                rejected = [r[g] for r in rows if not r["wanted"] and (r[g] or 0) >= cfg["low"]]
                confirmed = [r[g] for r in rows if r["wanted"] and (r[g] or 0) >= floor]
                if len(rejected) + len(confirmed) < learning.MINIMUM:
                    continue
                # Images laissées en place au moment de la dernière correction : supposées justes.
                kept = [r[0] for r in self.db.execute(
                    f"""SELECT {g} FROM images WHERE trashed=0 AND kind IN ('keep','review') AND override IS NULL AND {g}>=? AND taken<=?
                    AND path NOT IN (SELECT path FROM feedback) ORDER BY taken DESC LIMIT 2000""", (cfg["high"], rows[0]["at"]))]
                learned[g] = learning.adjust(cfg["low"], cfg["high"], rejected, confirmed, kept)
            with self.db:
                self._write_settings({"learned": learned})
        after = self.limits(cfg)
        percent = lambda pair: f"{pair[0] * 100:.0f} et {pair[1] * 100:.0f} %"
        for g in GROUP_COLUMNS:
            if before[g] != after[g]:
                summary.append(f"{SETTING_NAMES[g]} : {percent(before[g])} → {percent(after[g])}")
        if summary and log:
            self.log_event("classify", "Seuils ajustés selon vos corrections", detail=" ; ".join(summary))
        return summary

    def _corrected(self):
        """À appeler après des corrections : ajuste les seuils et reclasse si besoin."""
        changes = self.learn()
        if changes:
            self.classify()
        return changes

    def corrections(self):
        cfg = self.settings()
        with self.lock:
            counts = self.db.execute("SELECT COALESCE(SUM(wanted=0),0), COALESCE(SUM(wanted=1),0) FROM feedback").fetchone()
        return {"rejected": counts[0], "confirmed": counts[1], "minimum": learning.MINIMUM, "limits": self.limits(cfg),
                "base": (cfg["low"], cfg["high"])}

    def forget_corrections(self):
        with self.lock, self.db:
            self.db.execute("DELETE FROM feedback")
        self.learn(log=False)
        self.classify()
        self.log_event("classify", "Corrections oubliées, seuils des réglages rétablis")

    # ---------- classement ----------
    def classify(self, span=None):
        """Recalcule les verdicts à partir des scores enregistrés.

        span=(début, fin) limite le calcul aux images de cette période et à leurs voisines.
        """
        cfg = self.settings()
        limits = {g: v for g, v in self.limits(cfg).items() if cfg[g]}
        window = cfg["neighbour_seconds"]
        margin = max(window, cfg["similar_seconds"])
        where, args = "1", ()
        if span:  # une voisine peut dépendre d'une image située encore une fenêtre plus loin
            where, args = "taken BETWEEN ? AND ?", (span[0] - 2 * margin, span[1] + 2 * margin)
        with self.lock, self.db:
            rows = self.db.execute(
                f"""SELECT id,camera,taken,person,vehicle,animal,error,verdict,near,same_as FROM images
                WHERE {where} ORDER BY camera,taken""", args).fetchall()
            result = []
            for r in rows:
                if r["error"]:
                    result.append("error")
                    continue
                result.append("keep" if any((r[g] or 0) >= high for g, (_, high) in limits.items()) else
                              "review" if any((r[g] or 0) >= low for g, (low, _) in limits.items()) else "false")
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
            # Les photos quasi identiques d'une rafale reçoivent toutes le même verdict.
            place = {r["id"]: i for i, r in enumerate(rows) if r["same_as"] is None}
            pairs = [(i, place[r["same_as"]]) for i, r in enumerate(rows) if r["same_as"] in place]
            for i, ref in pairs:
                near[ref] = near[ref] or (near[i] if result[ref] == "false" else 0)
            for i, ref in pairs:
                near[i] = near[ref]
            changes = []
            for r, verdict, n in zip(rows, result, near):
                verdict = "review" if n else verdict
                if span and not span[0] - margin <= r["taken"] <= span[1] + margin:
                    continue
                if (verdict, n) != (r["verdict"], r["near"]):
                    changes.append((verdict, n, r["id"]))
            self.db.executemany("UPDATE images SET verdict=?, near=? WHERE id=?", changes)

    # ---------- analyse ----------
    def _allowed(self):
        """L'analyse est-elle permise à cette heure ? Toujours vrai si elle a été demandée à la main."""
        return self._forced or notify.in_hours(self.settings()["scan_hours"])

    def _walk(self, recent=False):
        """Liste les fichiers. Renvoie (fichiers, préfixes des racines lues en entier et non vides).

        recent=True : ignore les dossiers datés d'un autre jour, pour trouver vite les nouveautés.
        """
        cfg = self.settings()
        wanted = EXTENSIONS if cfg["videos"] and video.av else PHOTOS
        days = {date.today().isoformat(), (datetime.now() - timedelta(hours=1)).date().isoformat()}
        days |= {d.replace("-", "") for d in days}
        files, complete = [], set()
        for prefix in ["", *(self._key(f) + "/" for f in cfg["folders"])]:
            root = self._locate(prefix)[0]
            stack, whole, before = [root], True, len(files)
            while stack and not self.stop_event.is_set():
                folder = stack.pop()
                try:
                    with os.scandir(folder) as it:
                        for e in it:
                            if e.is_dir(follow_symlinks=False):
                                old = recent and re.fullmatch(r"20\d{6}|20\d\d-\d\d-\d\d", e.name) and e.name not in days
                                if e.name not in SKIP_DIRS and not old:
                                    stack.append(Path(e.path))
                            elif e.name.lower().endswith(wanted) and e.is_file(follow_symlinks=False):
                                st = e.stat()
                                files.append((prefix + Path(e.path).relative_to(root).as_posix(), st.st_size, st.st_mtime))
                except OSError as exc:
                    whole = False
                    log.warning("Dossier illisible %s : %s", folder, exc)
                    if folder == self.root:
                        raise
                    if folder == root:
                        self.state["message"] = f"Répertoire « {prefix[len(EXTRA):-1].replace('|', '/')} » inaccessible."
                if not recent:
                    self.state["total"] = len(files)
            if whole and not recent and not self.stop_event.is_set() and len(files) > before:
                complete.add(prefix)
        return files, complete

    def _pending(self, files, engine, known, trashed, recent=False):
        """Fichiers à analyser : photos puis vidéos, les plus récentes d'abord."""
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
            if recent and now - self._taken(item) > notify.MAX_AGE:
                continue
            todo.append(item)
        todo.sort(key=lambda f: (self._is_video(f), -self._taken(f)))
        return todo

    @staticmethod
    def _is_video(item):
        return item[0].lower().endswith(video.EXTENSIONS)

    @staticmethod
    def _taken(item):
        return parse_name(item[0].rsplit("/", 1)[-1], item[2])[1]

    def _prepare(self, item):
        """Lit et décode une photo. Renvoie un dictionnaire ; « error » vaut None si le réseau a échoué."""
        rel, out = item[0], {"item": item, "im": None, "error": ""}
        if self._is_video(item):
            return out  # lue plus tard, image par image
        try:
            raw = self._file(rel).read_bytes()
        except FileNotFoundError:  # déplacé ou supprimé pendant l'analyse
            return out
        except OSError as exc:  # réseau ou droits : on réessaiera à la prochaine analyse
            log.warning("Lecture impossible %s : %s", rel, exc)
            return {**out, "error": None}
        try:
            im, full = load_image(raw)
            return {**out, "im": im, "full": full, "small": similar.shrink(im), "sig": similar.title(im)}
        except Exception as exc:
            return {**out, "error": f"{type(exc).__name__}: {exc}"}

    def _analyse_photo(self, got, detector, cfg, refs):
        """Complète `got` avec scores, boîtes et, pour une photo quasi identique à une autre, sa référence."""
        prefix, taken = parse_name(got["item"][0].rsplit("/", 1)[-1], got["item"][2])
        base = f"{prefix} · {got['full'][0]}×{got['full'][1]}"
        got["title"] = self._title(base, got["sig"])
        key = self._source_of(base, got["title"])
        areas = self._areas(base, got["title"])
        ref = refs.get(key) if cfg["similar"] else None
        result = None
        if ref and abs(ref["taken"] - taken) <= cfg["similar_seconds"]:
            area = similar.changed(ref["small"], got["small"])
            result = ref["result"] if area is None else detector.analyse_change(got["im"], area, ref["result"])
        if result:
            got["same_as"] = ref["id"]
        else:
            result = detector.analyse(got["im"], cfg["deep"], areas)
        got["scores"], got["boxes"] = zones.adjust(*result, areas), result[1]
        # Seule une analyse directe sert de référence : les petits écarts ne s'additionnent pas.
        return None if got.get("same_as") else (key, {"taken": taken, "small": got["small"], "result": result})

    def _analyse_video(self, item, detector, cfg):
        """Analyse environ une image par seconde et garde la meilleure."""
        path = self._file(item[0])
        got = {"item": item, "im": None, "error": ""}
        kept = [g for g in GROUP_COLUMNS if cfg[g]]
        scores, best, last, moving = dict.fromkeys(GROUP_COLUMNS, 0.0), None, None, []
        end, length = 0.0, video.duration(path)
        value = lambda s: max(s[g] for g in kept)

        areas = None

        def consider(at, im, found, boxes):
            nonlocal best
            found = zones.adjust(found, boxes, areas)
            for g in scores:
                scores[g] = max(scores[g], found[g])
            if best is None or value(found) > best[0]:
                best = (value(found), at, im, boxes)

        try:
            for at, im, full in video.frames(path):
                got["full"], end = full, at
                small = similar.shrink(im)
                area = None if last is None else similar.changed(last, small)
                if last is not None and area is None:
                    continue
                last = small
                if areas is None:
                    base = f"{parse_name(item[0].rsplit('/', 1)[-1], item[2])[0]} · {full[0]}×{full[1]}"
                    areas = self._areas(base, self._title(base, similar.title(im))) if self.zones() else []
                consider(at, im, *detector.analyse(im, False, areas))
                moving.append(((area[2] - area[0]) * (area[3] - area[1]) if area else 0, at, im))
                if self.stop_event.is_set():
                    return {**got, "error": None}
                if best[0] >= max(0.7, *(high for _, high in self.limits(cfg).values())):  # sujet certain : inutile de lire la suite
                    break
            # Rien de sûr : zoom sur les trois moments où l'image change le plus.
            if best and cfg["deep"] and best[0] < 0.5:
                for _, at, im in sorted(moving, key=lambda m: -m[0])[:3]:
                    consider(at, im, *detector.analyse(im, True, areas))
            if best is None:
                return {**got, "error": "Vidéo vide ou illisible"}
        except FileNotFoundError:
            return got
        except video.av.FFmpegError:
            return {**got, "error": "Vidéo vide ou illisible"}
        except OSError as exc:
            log.warning("Lecture impossible %s : %s", item[0], exc)
            return {**got, "error": None}
        except Exception as exc:
            return {**got, "error": f"{type(exc).__name__}: {exc}"}
        _, moment, im, boxes = best
        prefix = parse_name(item[0].rsplit("/", 1)[-1], item[2])[0]
        got.update(im=im, scores=scores, boxes=boxes, moment=moment, duration=length or end,
                   title=self._title(f"{prefix} · {got['full'][0]}×{got['full'][1]}", similar.title(im)))
        return got

    def _store(self, got, model):
        rel, size, mtime = got["item"]
        prefix, taken = parse_name(rel.rsplit("/", 1)[-1], mtime)
        im = got["im"]
        base = f"{prefix} · {got['full'][0]}×{got['full'][1]}" if im else prefix
        scores = got.get("scores", {})
        with self.lock, self.db:
            source = self._source_of(base, got.get("title"))
            camera = self._name(source)
            row = {"path": rel, "folder": self._group(rel), "source": source, "camera": camera, "taken": taken,
                   "size": size, "mtime": mtime, "model": model, **{g: scores.get(g) for g in GROUP_COLUMNS},
                   "boxes": json.dumps(got.get("boxes", [])), "error": got["error"] or None, "title": got.get("title"),
                   "same_as": got.get("same_as"), "media": "video" if self._is_video(got["item"]) else "image",
                   "duration": got.get("duration"), "moment": got.get("moment"), "verdict": "pending"}
            image_id = self.db.execute(
                f"""INSERT INTO images({','.join(row)}) VALUES({','.join('?' * len(row))}) ON CONFLICT(path) DO UPDATE SET
                {','.join(f'{c}=excluded.{c}' for c in row if c != 'path')} RETURNING id""", (*row.values(),)).fetchone()[0]
        if im:
            im.thumbnail((400, 300))
            im.save(self.thumbs / f"{image_id}.jpg", quality=72)
        return image_id, camera, taken

    def scan(self, quick=False, forced=False):
        """Analyse les nouveaux fichiers. Renvoie False si une analyse tourne déjà.

        quick : ne traite que les fichiers de la dernière heure. forced : ignore les plages horaires.
        """
        if not self.scan_lock.acquire(timeout=0 if quick else 1):
            return False
        self.stop_event.clear()
        self._forced = forced or quick
        self.state.update(running=True, quick=quick, phase="listing", done=0, total=0, message="", eta=None, paused=False)
        try:
            self._scan(quick)
        except Exception as exc:
            log.exception("Analyse interrompue")
            self.state["message"] = f"Analyse interrompue : {exc}"
            if not quick:  # sinon la même ligne reviendrait toutes les deux minutes
                self.log_event("scan", "Analyse interrompue", detail=str(exc), level="error")
        finally:
            self.state.update(running=False, phase="", eta=None)
            if not quick:
                self.state["finished_at"] = time.time()
            self.scan_lock.release()
        return True

    _forced = False

    def _known(self):
        with self.lock:
            return ({r["path"]: r for r in self.db.execute(
                "SELECT id,path,size,mtime,model,override FROM images WHERE trashed_at IS NULL")},
                {r[0] for r in self.db.execute("SELECT path FROM images WHERE trashed_at IS NOT NULL")})

    def _get_detector(self, cfg):
        wanted = (cfg["model"], cfg["threads"], cfg["engine"])
        if self._detector is None or self._detector[0] != wanted:
            self._detector = (wanted, Detector(self.models, *wanted))
            self.state["engine"] = self._detector[1].info
        return self._detector[1]

    def _scan(self, quick):
        cfg = self.settings()
        engine = cfg["model"] + ("+zoom" if cfg["deep"] else "")
        self._listed_at = time.time()
        files, complete = self._walk(recent=quick)
        known, trashed = self._known()
        todo = self._pending(files, engine, known, trashed, quick)
        # Oublie les images disparues, sauf si leur racine semble démontée ou partiellement lue.
        present, gone = {f[0] for f in files}, []
        for path, r in known.items():
            prefix = path.partition("/")[0] + "/" if path.startswith(EXTRA) else ""
            is_off = not (cfg["videos"] and video.av) and path.lower().endswith(video.EXTENSIONS)
            if prefix in complete and path not in present and not is_off:
                gone.append(r["id"])
        self._forget(gone)
        self.state.update(phase="analysing", total=len(todo), done=0)
        self._ahead = Counter(int(self._taken(i)) for i in todo)
        self._refused.clear()
        stored, unread = self._run(todo, engine, cfg, quick) if todo else (set(), 0)
        if unread:
            complete = set()
            self.state["message"] = f"{unread} fichier(s) illisible(s), nouvel essai à la prochaine analyse."
        if stored:
            self._split_cameras()
        if (stored or gone) and not quick:
            self.classify()
        stopped = self.stop_event.is_set()
        if not stopped:
            self._trash_empty(quick)
        if quick:
            if stored:
                self.log_event("scan", NEW, len(stored))
            return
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
            label = "Analyse arrêtée" if stopped else "Analyse en pause (hors plage horaire)" if self.state["paused"] else "Analyse terminée"
            self.log_event("scan", label, len(stored), None, detail or None,
                           "warning" if self.state["message"] else "info")
        if stopped:
            self.state["message"] = "Analyse arrêtée."
            return
        cfg = self.settings()
        # Tant que l'analyse n'est pas complète, une photo voisine peut encore changer un verdict.
        if complete and not self.state["paused"] and cfg["auto_trash"]:
            with self.lock:  # sauf les images à relire après un changement de zones
                unsure = {r[0] for r in self.db.execute("SELECT id FROM images WHERE model=''")}
            self.trash([i for i in self.select_ids("false") if i not in unsure], auto=True)
        if cfg["retention_days"] > 0:
            self.purge(older_than=time.time() - cfg["retention_days"] * 86400, auto=True)
        if not self.state["paused"]:
            self._identify_older()

    def _trash_empty(self, quick=False, limit=None):
        """Met à la corbeille les faux positifs où rien n'est détecté, si le réglage le demande.

        Le réglage et la liste sont relus à chaque appel : cocher la case agit même pendant une analyse,
        et un redémarrage n'oublie rien.
        """
        cfg = self.settings()
        if not cfg["trash_empty"]:
            return
        window, now = cfg["neighbour_seconds"], time.time()
        # Un fichier arrivé après la lecture des dossiers peut être le voisin d'une image très récente.
        newest = self._listed_at - window - 2 * MIN_AGE
        # Une recherche rapide ne connaît que les fichiers de la dernière heure.
        oldest = now - 3000 if quick else 0
        ready, mounted = [], {}
        with self.lock:
            rows = self.db.execute("SELECT id,taken,path FROM images WHERE trashed=0 AND kind='false' AND subjects=0 AND model<>'' "
                                   "AND taken BETWEEN ? AND ? ORDER BY taken DESC", (oldest, newest))
            for r in rows:
                # Une voisine, ou l'image elle-même, encore à analyser peut montrer un sujet : on attend.
                second = int(r["taken"])
                if r["id"] in self._refused or any(self._ahead[t] > 0 for t in range(second - window, second + window + 1)):
                    continue
                root = self._locate(r["path"])[0]
                if root not in mounted:
                    mounted[root] = root.is_dir()
                if mounted[root]:
                    ready.append(r["id"])
                    if len(ready) == limit:
                        break
        if ready:
            self.trash(ready, auto=True, quiet=limit is not None or len(ready) < 100)
            with self.lock:
                self._refused.update(i for i in ready if (r := self.get(i)) and not r["trashed_at"])

    def _run(self, todo, engine, cfg, quick):
        """Analyse une liste de fichiers. Renvoie (identifiants enregistrés, nombre de lectures impossibles)."""
        detector = self._get_detector(cfg)
        stored, unread, refs, span = set(), 0, {}, None
        started = last = watched = time.time()
        spent = {False: [0, 0.0], True: [0, 0.0]}  # par type (vidéo ?) : nombre, durée
        left = {True: sum(map(self._is_video, todo))}
        left[False] = len(todo) - left[True]
        # Lecture continue : 16 photos d'avance, pour que le réseau ne fasse pas attendre l'analyse.
        queue, waiting = deque(), deque(todo)
        with ThreadPoolExecutor(4) as pool:
            fresh = None
            while not self.stop_event.is_set():
                if not self._allowed():
                    self.state["paused"] = True
                    break
                # Pendant une longue analyse, les nouveautés passent devant pour que les alertes partent vite.
                now = time.time()
                if not quick and fresh is None and cfg["watch_minutes"] and now - watched > cfg["watch_minutes"] * 60:
                    fresh = pool.submit(self._fresh, engine)
                if fresh is not None and fresh.done():
                    seen = {i[0] for i in waiting} | {f.result()["item"][0] for f in queue}
                    new = [i for i in fresh.result() if i[0] not in seen]
                    waiting.extendleft(reversed(new))
                    for i in new:
                        left[self._is_video(i)] += 1
                        self._ahead[int(self._taken(i))] += 1
                    self.state["total"] += len(new)
                    fresh, watched = None, time.time()
                while len(queue) < 16 and waiting:
                    queue.append(pool.submit(self._prepare, waiting.popleft()))
                if not queue:
                    break
                got = queue.popleft().result()
                item, is_video, begun, ref = got["item"], self._is_video(got["item"]), time.time(), None
                if is_video:
                    got = self._analyse_video(item, detector, cfg)
                elif got["im"] is not None:
                    ref = self._analyse_photo(got, detector, cfg, refs)
                if got["im"] is not None or got["error"]:
                    image_id, camera, taken = self._store(got, engine)
                    stored.add(image_id)
                    if ref:
                        refs[ref[0]] = {**ref[1], "id": image_id}
                    span = (min(span[0], taken), max(span[1], taken)) if span else (taken, taken)
                    if got["im"] is not None and cfg["alerts"]:
                        self._alert(camera, taken, got["scores"], is_video, cfg)
                elif got["error"] is None and not self.stop_event.is_set():
                    unread += 1
                if got["im"] is not None or got["error"]:  # un fichier illisible sera relu
                    self._ahead[int(self._taken(item))] -= 1
                now = time.time()
                spent[is_video][0] += 1
                # Pour une photo, on compte aussi l'attente du réseau.
                spent[is_video][1] = spent[is_video][1] + now - begun if is_video else now - started - spent[True][1]
                left[is_video] -= 1
                pace = {k: s / n if n else None for k, (n, s) in spent.items()}
                eta = None if any(left[k] and pace[k] is None for k in left) else sum(left[k] * (pace[k] or 0) for k in left)
                self.state.update(done=self.state["done"] + 1, eta=eta)
                if span and now - last > 5:
                    self.classify(span)
                    self._trash_empty(quick, limit=100)  # par petits lots, pour ne pas retarder l'analyse
                    span, last = None, now
            for future in queue:
                future.cancel()
        if span:
            self.classify(span)
        return stored, unread

    def _fresh(self, engine):
        try:
            files, _ = self._walk(recent=True)
        except OSError:
            return []
        return self._pending(files, engine, *self._known(), recent=True)

    def _forget(self, ids):
        with self.lock, self.db:
            self.db.executemany("DELETE FROM images WHERE id=?", [(i,) for i in ids])
        for i in ids:
            (self.thumbs / f"{i}.jpg").unlink(missing_ok=True)

    # ---------- consultation ----------
    @staticmethod
    def _where(tab, camera=None, folder=None, media=None, subject=None):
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
        if media:
            clauses.append("media=?")
            args.append(media)
        if subject:
            clauses.append("subjects=0" if subject == "none" else f"subjects&{SUBJECT_BITS[subject]}")
        return " AND ".join(clauses), args

    def select_ids(self, tab, camera=None, folder=None, media=None, subject=None):
        where, args = self._where(tab, camera, folder, media, subject)
        with self.lock:
            return [r[0] for r in self.db.execute(f"SELECT id FROM images WHERE {where}", args)]

    def _remember_list(self, ids):
        """Retient les images d'une liste : une action groupée ne touchera que celles-là."""
        token = secrets.token_hex(8)
        with self.lock:
            self._lists[token] = np.array(ids, np.int64)
            while len(self._lists) > 40:
                self._lists.popitem(last=False)
        return token

    def listed(self, token, *filters):
        """Images de la liste montrée qui répondent toujours aux filtres ; None si elle est oubliée."""
        with self.lock:
            shown = self._lists.get(token)
            if shown is None:
                return None
            shown = set(shown.tolist())
            return [i for i in self.select_ids(*filters) if i in shown]

    def list(self, tab, camera=None, folder=None, offset=0, limit=100, media=None, subject=None):
        where, args = self._where(tab, camera, folder, media, subject)
        with self.lock:
            count, size = self.db.execute(f"SELECT COUNT(*),COALESCE(SUM(size),0) FROM images WHERE {where}", args).fetchone()
            rows = self.db.execute(
                f"""SELECT id,path,camera,taken,size,person,vehicle,animal,boxes,error,near,override,verdict,trashed_at,
                media,duration,moment,same_as
                FROM images WHERE id IN (SELECT id FROM images WHERE {where} ORDER BY taken DESC,id DESC LIMIT ? OFFSET ?)
                ORDER BY taken DESC,id DESC""", (*args, limit, offset)).fetchall()
            token = None
            if offset == 0 and tab in ("false", "review", "trash"):
                token = self._remember_list(self.select_ids(tab, camera, folder, media, subject))
        areas = self.zones()

        def boxes(r):  # le dernier élément indique une détection ignorée
            mine = areas.get(r["camera"], [])
            return [[*b[:6], zones.ignored(b[2:6], mine)] for b in json.loads(r["boxes"])]
        return {"count": count, "bytes": size, "list": token, "items": [{**dict(r), "boxes": boxes(r)} for r in rows]}

    def stats(self):
        cfg = self.settings()
        resumes = None
        if cfg["scan_minutes"] and not notify.in_hours(cfg["scan_hours"]):
            resumes = notify.next_start(cfg["scan_hours"])
        return {**self._cached("stats", self._stats), "scan": {**self.state, "resumes": resumes},
                "video_support": video.av is not None,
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
            limits = self.limits(cfg)
            counts = self.db.execute(f"SELECT {','.join(f'COALESCE(SUM({g}>=?),0)' for g in groups)} FROM images "
                                     f"WHERE {kept}", (*(limits[g][1] for g in groups), *args)).fetchone()
            subjects = dict(zip(groups, counts))
            latest = [dict(r) for r in self.db.execute(
                f"""SELECT id,path,taken,media FROM images WHERE {kept} AND trashed=0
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
        return self._file(row["trash_path"] if row["trashed_at"] else row["path"])

    def poster(self, row):
        """Image d'une vidéo au moment de la meilleure détection."""
        out = io.BytesIO()
        video.frame_at(self.file_of(row), row["moment"] or 0).save(out, "JPEG", quality=85)
        return out.getvalue()

    def playable(self, row):
        """Copie MP4 temporaire d'une vidéo ; seules les 10 dernières sont gardées."""
        folder = self.data / "lecture"
        folder.mkdir(exist_ok=True)
        target = folder / f"{row['id']}-{int(row['mtime'])}.mp4"
        with self._mp4_lock:
            if target.is_file():
                os.utime(target)
            else:
                video.to_mp4(self.file_of(row), target)
            for old in sorted(folder.glob("*.mp4"), key=lambda p: -p.stat().st_mtime)[10:]:
                old.unlink(missing_ok=True)
        return target

    # ---------- actions ----------
    def set_override(self, ids, value):
        with self.lock, self.db:
            self.db.executemany("UPDATE images SET override=? WHERE id=?", [(value, i) for i in ids])
            for i in ids:
                row = self.get(i)
                if row:
                    self._remember(row, None if value is None else value == "keep")
        label = {"keep": "Classement en « à conserver »", "false": "Classement en « faux positif »"}
        if ids:
            self.log_event("classify", label.get(value, "Classement automatique rétabli"), len(ids))
        return self._corrected()

    def _free_name(self, rel, image_id):
        base, rel = self._locate(rel)
        target = base / TRASH / rel
        if os.path.lexists(target):
            target = target.with_name(f"{target.stem}~{image_id}{target.suffix}")
        if os.path.lexists(target):
            raise FileExistsError(errno.EEXIST, "nom déjà pris dans la corbeille")
        return target

    def trash(self, ids, auto=False, quiet=False):
        """Déplace des images dans la corbeille, sur le même partage. quiet : sans barre d'avancement."""
        done, size, errors = 0, 0, []
        for i in ids if quiet else self._each("Mise à la corbeille", ids):
            with self.lock:
                r = self.get(i)
                if not r or r["trashed_at"]:
                    continue
                base, _ = self._locate(r["path"])
                source = self._file(r["path"])
                try:
                    st = source.stat()
                    if st.st_size != r["size"] or abs(st.st_mtime - r["mtime"]) >= 2:
                        raise OSError(errno.ESTALE, "fichier modifié depuis son analyse")
                    target = self._free_name(r["path"], r["id"])
                    prefix = r["path"].partition("/")[0] + "/" if r["path"].startswith(EXTRA) else ""
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(source, target)
                    with self.db:
                        if not auto and r["kind"] in ("keep", "review"):
                            self._remember(r, False)
                        self.db.execute("UPDATE images SET trashed_at=?,trash_path=? WHERE id=?",
                                        (time.time(), prefix + target.relative_to(base).as_posix(), i))
                    done += 1
                    size += r["size"]
                except OSError as exc:
                    errors.append(failure(r["path"], exc))
        self._log_action("trash", "Mise à la corbeille" + (" automatique" if auto else ""), done, size, errors)
        return {"done": done, "errors": errors[:20], "failed": len(errors), "adjusted": [] if auto else self._corrected()}

    def restore(self, ids):
        """Remet des images à leur place et les protège d'une nouvelle mise en corbeille automatique."""
        done, size, errors = 0, 0, []
        for i in self._each("Restauration", ids):
            with self.lock:
                r = self.get(i)
                if not r or not r["trashed_at"]:
                    continue
                target = self._file(r["path"])
                try:
                    if os.path.lexists(target):
                        raise FileExistsError(errno.EEXIST, "un fichier du même nom existe déjà")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(self._file(r["trash_path"]), target)
                    with self.db:
                        self._remember(r, None)  # la restauration annule la correction
                        self.db.execute("UPDATE images SET trashed_at=NULL,trash_path=NULL,override='keep' WHERE id=?", (i,))
                    done += 1
                    size += r["size"]
                except OSError as exc:
                    errors.append(failure(r["path"], exc))
        self._log_action("restore", "Restauration", done, size, errors)
        self._prune_trash()
        return {"done": done, "errors": errors[:20], "failed": len(errors), "adjusted": self._corrected()}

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
                    if not (self._locate(current["trash_path"])[0] / TRASH).is_dir():
                        raise OSError(errno.ENOTDIR, "corbeille inaccessible")
                    try:
                        self._file(current["trash_path"]).unlink()
                        size = current["size"]
                    except FileNotFoundError:  # déjà effacé hors de TriCam : aucun espace libéré ici
                        size = 0
                    self._forget([r["id"]])
                    done += 1
                    if size:
                        who = (current["camera"], current["source"])
                        n, b = freed.get(who, (0, 0))
                        freed[who] = (n + 1, b + size)
                except OSError as exc:
                    errors.append(failure(r["trash_path"], exc))
        with self.lock, self.db:
            self.db.executemany("INSERT INTO freed(at,camera,source,count,bytes) VALUES(?,?,?,?,?)",
                                [(time.time(), *who, n, b) for who, (n, b) in freed.items()])
        self._log_action("purge", "Suppression définitive" + (" automatique" if auto else ""), done,
                         sum(b for _, b in freed.values()), errors)
        self._prune_trash()
        return {"done": done, "errors": errors[:20], "failed": len(errors)}

    def _prune_trash(self):
        with self.lock:
            for root in [self.root, *(self._locate(self._key(f) + "/")[0] for f in self.settings()["folders"])]:
                for folder, _, _ in os.walk(root / TRASH, topdown=False):
                    try:
                        os.rmdir(folder)  # échoue, sans dommage, si le dossier n'est pas vide
                    except OSError:
                        pass
