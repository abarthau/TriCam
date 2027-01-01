"""Catalogue des images : analyse, classement, corbeille."""
import errno
import gc
import hashlib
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
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from itertools import chain
from pathlib import Path
from queue import Empty, LifoQueue
from urllib.parse import urlsplit

import numpy as np
from PIL import Image

from . import beauty, clutter, learning, live, notify, onvif, similar, system, video, zones
from .detector import CHECK, DOUBT, MODELS, SURE, Detector, load_image

log = logging.getLogger("tricam")
TRASH = ".tricam-corbeille"
SKIP_DIRS = {TRASH, "@eaDir", "#recycle", "$RECYCLE.BIN", ".git"}
PHOTOS = (".jpg", ".jpeg", ".png")
EXTENSIONS = PHOTOS + video.EXTENSIONS
EXTRA = "::"  # début du chemin des fichiers d'un répertoire ajouté : « ::nom/fichier »
NEW = "Nouveaux fichiers analysés"
MAX_TITLES = 12
RETRY = 600  # secondes avant de retenter une mise à la corbeille automatique ratée
MIN_AGE = 60  # secondes : ne pas lire un fichier encore en cours d'envoi FTP
MAX_EVENTS = 5000
BATCH = 32  # fichiers déplacés avant d'enregistrer le résultat
ONE_VIDEO_IN = 10  # une vidéo demande à peu près le temps de dix photos
SIGHTINGS, SIGHTING_DAYS = 100, 7  # détections en direct gardées : nombre et durée
PAUSE = 2  # secondes laissées à l'interface après chaque action, entre deux images analysées
SETTLED = 3600  # secondes avant de croire illisible un fichier que la caméra a peut-être envoyé en plusieurs fois
RELIST = 900  # secondes avant de relire un dossier dont la date n'a pas changé : certains partages ne la tiennent pas à jour
IDLE = 300  # secondes sans analyse avant de retirer le modèle de la mémoire
MOVERS = 8  # déplacements simultanés : le temps se passe surtout à attendre le réseau
MERGE_SECONDS = 300  # des actions identiques et rapprochées forment une seule ligne du journal
SETTING_NAMES = {
    "similar": "photos quasi identiques traitées ensemble", "similar_seconds": "durée d'une rafale (s)",
    "scan_hours": "plages horaires d'analyse", "engine": "moteur de calcul", "videos": "analyse des vidéos",
    "folders": "répertoires ajoutés", "watch_minutes": "recherche des nouveautés (min)", "alerts": "alertes",
    "live": "caméras en direct", "live_mode": "mosaïque en direct",
    "model": "modèle", "deep": "analyse approfondie", "threads": "cœurs utilisés", "low": "seuil « à vérifier »", "high": "seuil « à conserver »",
    "person": "personnes", "vehicle": "véhicules", "animal": "animaux", "neighbour_seconds": "images voisines (s)", "min_size": "taille minimale d'un sujet",
    "scan_minutes": "intervalle d'analyse (min)", "auto_trash": "corbeille automatique", "trash_empty": "corbeille pendant l'analyse", "trash_unreadable": "corbeille des fichiers illisibles",
    "read_ahead": "photos préparées d'avance",
    "restart_days": "redémarrage automatique (jours)", "restart_at": "heure du redémarrage", "restart_memory": "redémarrage selon la mémoire (Mo)",
    "retention_days": "suppression automatique (jours)", "update_check": "vérification des mises à jour",
    "theme": "skin", "language": "langue", "thumb_size": "taille des vignettes", "split_days": "images séparées par jour",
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
    "min_size": 0.08,  # plus grand côté minimal d'une détection, en part de l'image
    "scan_minutes": 60,
    "auto_trash": False,
    "trash_empty": False,
    "trash_unreadable": False,
    "read_ahead": 4,
    "restart_days": 0,
    "restart_at": "04:00",
    "restart_memory": 0,
    "retention_days": 0,
    "update_check": True,
    "theme": "auto",
    "thumb_size": "normal",
    "split_days": True,
    "similar": True,
    "similar_seconds": 10,
    "scan_hours": [],
    "engine": "auto",
    "videos": True,
    "folders": [],
    "watch_minutes": 2,
    "alerts": [],
    "live": [],
    "live_mode": "auto",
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
CREATE TABLE IF NOT EXISTS health(at REAL PRIMARY KEY, ram REAL, swap REAL, free REAL, wait REAL, load REAL, own REAL, "all" REAL, late REAL, scan INTEGER);
CREATE TABLE IF NOT EXISTS freed(at REAL NOT NULL, camera TEXT NOT NULL, count INTEGER NOT NULL, bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS titles(id INTEGER PRIMARY KEY, base TEXT NOT NULL, sig BLOB NOT NULL, source TEXT);
CREATE TABLE IF NOT EXISTS names(source TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback(
  path TEXT PRIMARY KEY, at REAL NOT NULL, wanted INTEGER NOT NULL, model TEXT NOT NULL,
  person REAL, vehicle REAL, animal REAL);
-- Sujets vus en direct, avec une petite image. Seuls les derniers sont gardés (voir sighting).
CREATE TABLE IF NOT EXISTS sightings(
  id INTEGER PRIMARY KEY, at REAL NOT NULL, live TEXT NOT NULL, camera TEXT NOT NULL, subjects TEXT NOT NULL,
  boxes TEXT NOT NULL, jpeg BLOB NOT NULL);
-- Images retirées par le ménage : justes, mais sans intérêt. Elles restent des exemples pour l'ajustement des seuils (voir learn).
CREATE TABLE IF NOT EXISTS tidied(
  path TEXT PRIMARY KEY, source TEXT, camera TEXT NOT NULL, taken REAL NOT NULL, person REAL, vehicle REAL, animal REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- Fichiers du partage qui restent à analyser. known : 0 nouveau, 1 déjà au catalogue, 2 au catalogue mais illisible.
CREATE TABLE IF NOT EXISTS waiting(
  path TEXT PRIMARY KEY, taken REAL NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL, known INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS waiting_time ON waiting(taken);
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
# Personnes visibles en même temps sur l'image, ou sur l'image la plus peuplée d'une vidéo ; NULL : pas encore compté.
SEVERAL = "id IN (SELECT id FROM images INDEXED BY with_people WHERE people>1)"
UNJUDGED = "beauty IS NULL AND error IS NULL AND (person>=0.6 OR animal>=0.6)"
TIDY = {"tidy-keep": "keep", "tidy-archive": "archive"}  # vues de ménage, et la liste où elles cherchent
SUBJECT_BITS = {"person": 1, "vehicle": 2, "animal": 4}
# source : caméra reconnue d'après le nom du fichier, la taille de l'image et le nom incrusté.
# camera : nom affiché ; plusieurs sources peuvent porter le même.
ADDED = {"source": "TEXT", "title": "INTEGER", "same_as": "INTEGER", "media": "TEXT NOT NULL DEFAULT 'image'",
         "duration": "REAL", "moment": "REAL",
         # Aspect des détections, et avis tiré des corrections (voir learning.py).
         "marks": "BLOB", "hints": "TEXT",
         # Aspect général, groupe d'images semblables, et si l'image représente ce groupe (voir similar.py).
         "look": "BLOB", "batch": "INTEGER", "leader": "INTEGER",
         "spared": "INTEGER",  # 1 : fichier illisible sorti de la corbeille, à y laisser revenir seulement à la main
         "people": "INTEGER",
         "beauty": "REAL",  # note de beauty.py ; NULL : pas encore notée
         "declined": "INTEGER",  # 1 : à ne plus proposer en favori
         "dull": "INTEGER",  # motifs de ménage tirés des détections (voir clutter.py) ; NULL : pas encore cherchés
         "useful": "INTEGER",  # 1 : à ne plus proposer au ménage ; 2 : mise à la corbeille par le ménage
         "fav": "INTEGER"}  # 1 : favori ; le classement « archive » est une valeur de `override`
INDEXES = """
DROP INDEX IF EXISTS by_list;
DROP INDEX IF EXISTS by_verdict;
DROP INDEX IF EXISTS by_camera;
DROP INDEX IF EXISTS by_listing;
CREATE INDEX IF NOT EXISTS by_page ON images(trashed, kind, taken, id, camera, folder, media, subjects, size);
DROP INDEX IF EXISTS by_time;
DROP INDEX IF EXISTS by_camera_time;
DROP INDEX IF EXISTS by_batch;
CREATE INDEX IF NOT EXISTS by_state ON images(taken, camera, folder, media, size, batch, fav, trashed_at, override, verdict, person, vehicle, animal);
CREATE INDEX IF NOT EXISTS by_sort ON images(camera, taken, person, vehicle, animal, error, verdict, near, same_as, hints);
CREATE INDEX IF NOT EXISTS by_file ON images(path, size, mtime, model, override, error, trashed_at);
CREATE INDEX IF NOT EXISTS with_hints ON images(taken) WHERE hints IS NOT NULL;
CREATE INDEX IF NOT EXISTS by_leader ON images(camera, taken) WHERE leader=1;
CREATE INDEX IF NOT EXISTS without_batch ON images(taken) WHERE batch IS NULL AND error IS NULL;
CREATE INDEX IF NOT EXISTS by_fav ON images(taken) WHERE fav=1;
CREATE INDEX IF NOT EXISTS with_people ON images(people) WHERE people>1;
CREATE INDEX IF NOT EXISTS uncounted ON images(camera) WHERE people IS NULL AND person>=0.3;
CREATE INDEX IF NOT EXISTS with_beauty ON images(beauty) WHERE beauty>=0.45;
CREATE INDEX IF NOT EXISTS unjudged ON images(taken) WHERE beauty IS NULL AND error IS NULL AND (person>=0.6 OR animal>=0.6);
CREATE INDEX IF NOT EXISTS with_dull ON images(dull) WHERE dull IS NOT NULL;
CREATE INDEX IF NOT EXISTS with_useful ON images(useful) WHERE useful IS NOT NULL;
CREATE INDEX IF NOT EXISTS by_folder ON images(folder);
CREATE INDEX IF NOT EXISTS by_source ON images(source, title);
"""
# Le catalogue lu entièrement dans l'index by_state. Avec une colonne calculée, SQLite relirait chaque ligne de la base,
# dans le désordre : sur les disques durs d'un NAS, tout le reste attendrait. Ici, chaque formule remplace la colonne.
_FORMULAS = {name: re.search(r"AS (\(.*\)) VIRTUAL", text)[1] for name, text in DERIVED.items()}
LIGHT = ("(SELECT id,taken,camera,folder,media,size,batch,fav,person,vehicle,animal,override,"
         + ",".join(f"{formula} {name}" for name, formula in _FORMULAS.items()) + " FROM images INDEXED BY by_state)")


def failure(path, exc):
    log.warning("Échec pour %s : %s", path, exc)
    return f"{path} : {REASONS.get(exc.errno, 'erreur du partage')}"


# Date dans un nom de fichier, telle que la lit parse_name : bien plus rapide quand il y a des milliers de noms à écarter.
DATED = re.compile(r"(?<!\d)(?:20)?\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])_?(?:[01]\d|2[0-3])[0-5]\d[0-5]\d")


class Stopped(BaseException):
    """L'analyse est arrêtée pendant l'examen d'une image. Une erreur ordinaire ferait passer l'image pour illisible."""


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
        present = {r["name"] for r in self.db.execute("PRAGMA table_info(feedback)")}
        for name, definition in (("source", "TEXT"), ("taken", "REAL"), ("boxes", "TEXT"), ("marks", "BLOB")):
            if name not in present:
                self.db.execute(f"ALTER TABLE feedback ADD COLUMN {name} {definition}")
        self.db.commit()
        self.db.executescript(INDEXES)
        # Aspect enregistré par une version plus ancienne, moins précis : les groupes sont refaits à la prochaine demande.
        look = json.dumps(similar.LOOK[0] * similar.LOOK[1])
        if not self.db.execute("SELECT 1 FROM settings WHERE key='look' AND value=?", (look,)).fetchone():  # relit toute la base : une seule fois
            if self.db.execute("SELECT 1 FROM images WHERE leader=1 AND length(look)<>? LIMIT 1", (int(look),)).fetchone():
                self.db.execute("UPDATE images SET look=NULL,batch=NULL,leader=NULL WHERE batch IS NOT NULL")
            self.db.execute("INSERT OR REPLACE INTO settings VALUES('look',?)", (look,))
            self.db.commit()
        self.titles = {}  # base -> [(id, empreinte, source)]
        for t in self.db.execute("SELECT * FROM titles ORDER BY id"):
            self.titles.setdefault(t["base"], []).append((t["id"], np.frombuffer(t["sig"], np.float32), t["source"]))
        self.cache = {}
        self.task = None  # action groupée en cours : {"label", "done", "total"}
        self.lock = threading.RLock()  # protège les écritures dans la base ; les lectures passent par _read
        self._readers = LifoQueue()
        self._quick = threading.Lock()  # protège les petites listes en mémoire, jamais pendant un travail long
        self._cache_locks = {}
        self._acted = 0.0  # dernière action de l'utilisateur : les totaux gardés en mémoire ne valent plus
        self.touched = -1e9  # dernière utilisation de l'interface, voir _give_way
        self._returned = set()  # images restaurées depuis la dernière lecture des dossiers, qui ne les a pas vues
        self._claimed = set()  # images dont le fichier est en cours de déplacement
        self._moving = set()  # images d'une action en attente : absentes des listes
        self._jobs = deque(maxlen=50)  # actions terminées en arrière-plan, pour l'interface
        self._folders_lock = threading.Lock()  # un dossier de la corbeille n'est pas retiré pendant un déplacement
        self._sorting_lock = threading.Lock()  # un seul reclassement à la fois
        self._worker = ThreadPoolExecutor(1)  # actions demandées dans l'interface, l'une après l'autre
        self._lister = ThreadPoolExecutor(2)
        self.scan_lock = threading.Lock()
        self.stop_event = threading.Event()
        self._calm = {}  # dossiers sans nouveauté : date, heure de lecture, sous-dossiers
        self.state = {"running": False, "phase": "", "done": 0, "total": 0, "message": "", "finished_at": None, "eta": None,
                      "quick": False, "paused": False, "engine": None, "live": False}
        self._lists = OrderedDict()  # listes montrées récemment : jeton -> identifiants
        self._urgent = []  # fichiers d'une période à analyser en premier, demandée dans l'interface
        self._urgent_left = set()  # ceux que l'analyse en cours n'a pas encore traités
        self._listed_at = 0.0  # début de la dernière lecture des dossiers
        self._refused = {}  # mises à la corbeille automatiques en échec : image -> (moment, raison)
        self._emptying = threading.Lock()
        self._detector, self._used = None, 0.0  # dernier besoin du modèle, voir rest
        self._loading = threading.Lock()
        self._alerted = {}  # (alerte, caméra) -> instant du dernier envoi
        self._sender = ThreadPoolExecutor(1)
        self._teacher = ThreadPoolExecutor(1)  # compare les images aux corrections, en arrière-plan
        self._to_teach = set()
        self._sorter = ThreadPoolExecutor(1)  # regroupe les images d'avant cette fonction
        self._sorting = False
        self._examples = {}  # caméra -> exemples pour learning.judge
        self._mp4_lock = threading.Lock()
        self._scanner, self._waited = None, 0.0  # fil de l'analyse, et temps passé à attendre la fin du direct
        self._thumbing = threading.Semaphore(3)  # vignettes refaites en même temps, sans occuper tout le partage
        self._unreadable = set()  # vignettes que la notation des suggestions n'a pas pu lire
        self._recover()
        if self.db.execute("SELECT 1 FROM images INDEXED BY uncounted WHERE people IS NULL AND person>=0.3 LIMIT 1").fetchone():
            self._teacher.submit(self._count_people)

    _closing = False

    def close(self):
        """Attend les tâches d'arrière-plan avant de fermer la base."""
        self._closing = True
        self.stop_event.set()
        self._teacher.shutdown(cancel_futures=True)
        self._sorter.shutdown(cancel_futures=True)
        self._sender.shutdown(cancel_futures=True)
        self._worker.shutdown(cancel_futures=True)
        self._lister.shutdown()
        while self._scanner is not None:  # fermer la base sous une analyse en cours ferait planter tout le programme
            time.sleep(.01)
        while not self._readers.empty():
            self._readers.get().close()
        with self.lock:
            self.db.close()

    # ---------- lecture de la base ----------
    def _reader(self):
        """Connexion de lecture : elle voit la dernière version enregistrée, sans attendre une écriture en cours."""
        try:
            return self._readers.get_nowait()
        except Empty:
            db = sqlite3.connect(self.data / "tricam.db", check_same_thread=False, isolation_level=None)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=1")
            db.execute("PRAGMA mmap_size=268435456")  # relit la base sans la recopier : une écriture vide le cache habituel
            return db

    def _release(self, db):
        if db.in_transaction:
            db.execute("COMMIT")
        if self._closing or self._readers.qsize() >= 6:
            db.close()
        else:
            self._readers.put(db)

    @contextmanager
    def _read(self):
        db = self._reader()
        try:
            yield db
        finally:
            self._release(db)

    def _version(self):
        """Change à chaque écriture ; None pendant une écriture, dont le résultat n'est pas encore visible."""
        before = self.db.total_changes
        return None if self.db.in_transaction else before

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
        with self.lock:
            row = self.db.execute("SELECT name FROM names WHERE source=?", (source,)).fetchone()
        return row[0] if row else source

    def cameras(self):
        with self._read() as db:
            rows = db.execute(
                """SELECT source, COUNT(*) n, MAX(taken) last FROM images GROUP BY source ORDER BY source""").fetchall()
            out = []
            areas, names = self.zones(), dict(db.execute("SELECT source,name FROM names").fetchall())
            for r in rows:
                sample = db.execute("SELECT id,taken FROM images WHERE source=? AND error IS NULL ORDER BY taken DESC LIMIT 1",
                                         (r["source"],)).fetchone()
                name = names.get(r["source"], r["source"])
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
                for table in ("images", "freed", "tidied"):
                    self.db.execute(f"UPDATE {table} SET camera=? WHERE source=?", (new, source))
                changes.append((old, new))
            # Les alertes, les zones et la détection en direct d'une caméra suivent son nouveau nom.
            stored, areas, lives, streets = self.settings()["alerts"], self.zones(), self.settings()["live"], self.streets()
            for old, new in changes:
                for c in lives:
                    if c["camera"] == old:
                        c["camera"] = new
            if changes and lives:
                self._write_settings({"live": lives})
            for old, new in changes:
                for drawn in (areas, streets):
                    if old in drawn:
                        drawn[new] = drawn.get(new, []) + [z for z in drawn[old] if z not in drawn.get(new, [])]
                        if not self.db.execute("SELECT 1 FROM images WHERE camera=? LIMIT 1", (old,)).fetchone():
                            del drawn[old]
                self.db.execute("UPDATE images SET dull=NULL WHERE camera=? AND dull IS NOT NULL", (new,))
                for a in stored:
                    if old in a["cameras"]:
                        a["cameras"] = sorted({new if c == old else c for c in a["cameras"]})
            if changes:
                self._write_settings({"alerts": stored, "zones": areas, "streets": streets})
        if changes:
            for name in {new for _, new in changes} if areas else ():
                self._rescore(name)
            self._examples = {}
            self._to_teach |= {new for _, new in changes}
            self.learn(log=False)
            self._teacher.submit(self._teach)
            self.classify()
            self.log_event("settings", "Caméras renommées", detail=" ; ".join(f"{a} → {b}" for a, b in changes))
        return self.cameras()

    # ---------- zones à ignorer ----------
    def zones(self):
        with self._read() as db:
            row = db.execute("SELECT value FROM settings WHERE key='zones'").fetchone()
        return json.loads(row[0]) if row else {}

    def streets(self):
        """Parties de l'image qui montrent la rue, par caméra. Elles ne servent qu'au ménage, jamais au classement."""
        with self._read() as db:
            row = db.execute("SELECT value FROM settings WHERE key='streets'").fetchone()
        return json.loads(row[0]) if row else {}

    def set_street(self, camera, new):
        new = zones.clean(new)
        with self.lock, self.db:
            if not self.db.execute("SELECT 1 FROM images WHERE camera=? LIMIT 1", (camera,)).fetchone():
                raise ValueError("Caméra inconnue.")
            areas = self.streets()
            if areas.pop(camera, []) != new:
                self._write_settings({"streets": {**areas, **({camera: new} if new else {})}})
                self.db.execute("UPDATE images SET dull=NULL WHERE camera=? AND dull IS NOT NULL", (camera,))  # cherchés de nouveau à la demande
        return {"ok": True}

    def zone_info(self, camera):
        """Zones d'une caméra, images où les dessiner et zones proposées."""
        areas, small = self.zones().get(camera, []), self.settings()["min_size"]
        low = {g: v[0] for g, v in self.limits(camera=camera).items()}
        shown = lambda r: [b[2:6] for b in json.loads(r["boxes"]) if b[1] >= low[b[0]] and not zones.too_small(b[2:6], small)]
        with self._read() as db:
            samples = db.execute(
                """SELECT id,taken FROM images WHERE camera=? AND trashed=0 AND error IS NULL
                ORDER BY strftime('%H',taken,'unixepoch','localtime') BETWEEN '09' AND '16' DESC, taken DESC LIMIT 8""",
                (camera,)).fetchall()
            corrected = db.execute(
                """SELECT i.taken,i.boxes,f.wanted FROM feedback f JOIN images i ON i.path=f.path
                WHERE i.camera=? ORDER BY f.at DESC LIMIT 3000""", (camera,)).fetchall()
            kept = db.execute(
                """SELECT taken,boxes FROM images WHERE trashed=0 AND kind IN ('keep','review','archive') AND camera=?
                AND (override IS NULL OR override='archive') AND same_as IS NULL ORDER BY taken DESC LIMIT 3000""", (camera,)).fetchall()
        pairs = lambda rows: [(r["taken"], b) for r in rows for b in shown(r)]
        proposed = zones.suggest(pairs(r for r in corrected if not r["wanted"]), pairs(kept),
                                 [b for r in corrected if r["wanted"] for b in shown(r)], areas)
        return {"camera": camera, "zones": areas, "street": self.streets().get(camera, []), "samples": [dict(r) for r in samples], "suggestions": proposed}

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

    def _count_people(self):
        """Compte les personnes des images analysées par une version plus ancienne, d'après leurs détections enregistrées."""
        try:
            while not self._closing:
                with self.lock, self.db:
                    small, areas = self.settings()["min_size"], self.zones()
                    rows = self.db.execute("SELECT id,camera,boxes FROM images INDEXED BY uncounted WHERE people IS NULL AND person>=0.3 LIMIT 300").fetchall()
                    self.db.executemany("UPDATE images SET people=? WHERE id=?",
                                        [(zones.crowd(json.loads(r["boxes"]), zones.Rules(areas.get(r["camera"], []), small)), r["id"]) for r in rows])
                if not rows:
                    return
                time.sleep(0.05)  # laisse passer les autres
        except sqlite3.Error:  # base refermée ou remplacée : la suite au prochain démarrage
            log.info("Décompte des personnes interrompu")

    def _rescore(self, camera):
        """Recalcule les scores des images d'une caméra d'après ses zones ; les corrections suivent.

        Une vidéo ne garde que les détections d'un seul instant, et une détection sûre dispense du zoom :
        si une règle les masque, un sujet ailleurs a pu être manqué. Ces fichiers sont donc relus (model='').
        """
        areas = zones.Rules(self.zones().get(camera, []), self.settings()["min_size"])
        with self.lock, self.db:
            changes, again, crowds = [], [], []
            for r in self.db.execute("SELECT * FROM images WHERE camera=? AND boxes<>'[]'", (camera,)):
                old = {g: r[g] for g in GROUP_COLUMNS}
                new = zones.adjust(old, json.loads(r["boxes"]), areas)
                # Le décompte d'une vidéo vient parfois d'un autre instant que ces détections : il ne change que si plus rien n'en reste.
                people = zones.crowd(json.loads(r["boxes"]), areas)
                if people != r["people"] and (r["media"] == "image" or not people):
                    crowds.append((people, r["id"]))
                if new != old:
                    changes.append((*new.values(), r["id"], r["path"]))
                    top = [max(v or 0 for v in s.values()) for s in (old, new)]
                    if not r["trashed_at"] and not r["override"] and top[1] < top[0] and (r["media"] == "video" or top[0] >= 0.5 > top[1]):
                        again.append(r)
            self.db.executemany("UPDATE images SET people=? WHERE id=?", crowds)
            for note in ("beauty", "dull"):  # cherchées de nouveau à la demande
                self.db.execute(f"UPDATE images SET {note}=NULL WHERE camera=? AND {note} IS NOT NULL", (camera,))
            self.db.executemany("UPDATE images SET person=?,vehicle=?,animal=? WHERE id=?", [c[:4] for c in changes])
            self.db.executemany("UPDATE feedback SET person=?,vehicle=?,animal=? WHERE path=?", [(*c[:3], c[4]) for c in changes])
            self._read_again(again)

    def _read_again(self, rows):
        """Des images du catalogue sont à relire ; à appeler dans une transaction."""
        self.db.executemany("UPDATE images SET model='' WHERE id=?", [(r["id"],) for r in rows])
        self.db.executemany("INSERT OR REPLACE INTO waiting VALUES(?,?,?,?,?)",
                            [(r["path"], r["taken"], r["size"], r["mtime"], 2 if r["error"] else 1) for r in rows])

    def _areas(self, base, title):
        areas = self.zones()
        return zones.Rules(areas.get(self._name(self._source_of(base, title)), []) if areas else [], self.settings()["min_size"])

    def _check_older(self):
        """Une seule fois : relit les détections incertaines d'avant la vérification de près (voir Detector.check)."""
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM settings WHERE key='checked'").fetchone():
                return
            best = "MAX(COALESCE(person,0),COALESCE(animal,0),COALESCE(vehicle,0))"
            self._read_again(self.db.execute(
                f"""SELECT path,taken,size,mtime,error,id FROM images WHERE trashed=0 AND kind IN ('review','keep') AND override IS NULL
                AND error IS NULL AND {best}>=? AND {best}<?""", (DOUBT, SURE)).fetchall())
            self._write_settings({"checked": 1})

    def _retry_damaged(self):
        """Une seule fois : relit les vidéos déclarées illisibles avant que leur début abîmé puisse être sauté (1.13)."""
        with self.lock, self.db:
            if self.db.execute("SELECT 1 FROM settings WHERE key='retried'").fetchone():
                return
            self._read_again(self.db.execute(
                """SELECT path,taken,size,mtime,error,id FROM images WHERE trashed=0 AND error IS NOT NULL AND size>32768
                AND (lower(path) LIKE '%.264' OR lower(path) LIKE '%.265')""").fetchall())
            self._write_settings({"retried": 1})

    def _apply_size(self):
        """Applique la taille minimale aux images déjà analysées, si elle a changé. Renvoie True s'il faut reclasser."""
        size = self.settings()["min_size"]
        with self.lock:
            row = self.db.execute("SELECT value FROM settings WHERE key='sized'").fetchone()
            if (json.loads(row[0]) if row else 0) == size:
                return False
            cameras = [r[0] for r in self.db.execute("SELECT DISTINCT camera FROM images")]
        for camera in cameras:
            self._rescore(camera)
        with self.lock, self.db:
            self._write_settings({"sized": size})
        return True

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
                self._wait_live()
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
        with self._quick:
            lock = self._cache_locks.setdefault(key, threading.Lock())
        with lock:  # deux pages ouvertes ne font pas deux fois le même calcul
            hit, version, now = self.cache.get(key), self._version(), time.monotonic()
            busy = self.state["running"] or self.task
            if hit and ((version is not None and hit[0] == version) or (busy and now - hit[1] < 5)) and hit[1] >= self._acted:
                return hit[2]
            value = compute()
            with self._quick:
                if len(self.cache) > 50:
                    self.cache.clear()
                    self._cache_locks.clear()
                self.cache[key] = (version, now, value)
            return value

    def _each(self, label, ids, quiet=False):
        """Parcourt une sélection par lots, en publiant l'avancement sauf si `quiet`."""
        task = {"label": label, "done": 0, "total": len(ids)}
        if not quiet:
            self.task = task
        try:
            for start in range(0, len(ids), BATCH):
                if self._closing:
                    break
                part = ids[start:start + BATCH]
                yield part
                task["done"] += len(part)
        finally:
            if self.task is task:
                self.task = None

    # ---------- actions en arrière-plan ----------
    def later(self, action, ids=(), hide=True):
        """Confie une action à l'arrière-plan. Les images concernées quittent aussitôt les listes.

        Renvoie ce que l'interface doit savoir ; le résultat arrive dans `stats()["jobs"]`.
        """
        with self._quick:
            ids = [i for i in dict.fromkeys(ids) if i not in self._moving]
            if hide:
                self._moving.update(ids)
        self._acted, job = time.monotonic(), secrets.token_hex(6)

        def work():
            try:
                result = action(ids)
            except Exception as exc:
                log.exception("Action interrompue")
                result = {"done": 0, "failed": len(ids) or 1, "errors": [f"Action interrompue : {exc}"]}
            finally:
                with self._quick:
                    self._moving.difference_update(ids)
                self._acted = time.monotonic()
            self._jobs.append({"job": job, "done": 0, "failed": 0, "errors": [], "adjusted": [], **result})
        self._worker.submit(work)
        return {"job": job, "done": len(ids), "failed": 0, "errors": [], "adjusted": []}

    def adjust_later(self):
        """Ajuste les seuils et reclasse en arrière-plan, après des corrections."""
        return self.later(lambda _: {"adjusted": self._corrected()})["job"]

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
        with self._read() as db:
            total = db.execute(f"SELECT COUNT(*) FROM events WHERE {where}", args).fetchone()[0]
            rows = db.execute(f"SELECT * FROM events WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                                   (*args, limit, offset)).fetchall()
        return {"count": total, "items": [dict(r) for r in rows]}

    def has_event(self, label):
        with self._read() as db:
            return db.execute("SELECT 1 FROM events WHERE label=? LIMIT 1", (label,)).fetchone() is not None

    def _log_action(self, kind, label, done, size, errors):
        if done or errors:
            detail = f"{len(errors)} en échec. " + " ; ".join(errors[:3]) if errors else None
            self.log_event(kind, label, done, size, detail, "warning" if errors else "info")

    # ---------- réglages ----------
    def settings(self):
        with self._read() as db:
            stored = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT * FROM settings")}
        cfg = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
        cfg["live"] = [{**live.ADDED, **c} for c in cfg["live"]]
        return cfg

    def save_settings(self, new: dict):
        old = self.settings()
        merged = {**old, **new}
        if merged["low"] > merged["high"]:
            raise ValueError("Le seuil bas doit être inférieur ou égal au seuil haut.")
        if merged["model"] not in MODELS:
            raise ValueError("Modèle inconnu.")
        if 0 < merged["restart_memory"] < system.LEAST:
            raise ValueError(f"Redémarrage selon la mémoire : indiquez au moins {system.LEAST} Mo, ou 0 pour ne pas l'utiliser.")
        if not any(merged[g] for g in GROUP_COLUMNS):
            raise ValueError("Choisissez au moins un type de sujet à conserver.")
        if merged["folders"] != old["folders"]:
            merged["folders"] = self._check_folders(merged["folders"])
        merged["alerts"] = [self.with_key(a) for a in merged["alerts"]]
        merged["live"] = [self.with_login(c) for c in merged["live"]]
        with self.lock, self.db:
            self._write_settings(merged)
        removed = [self._key(f) for f in old["folders"] if f not in merged["folders"]]
        if removed:  # retire du catalogue, sans toucher aux fichiers ni à la corbeille
            with self.lock:
                self._forget([r["id"] for r in self.db.execute("SELECT id,path FROM images WHERE trashed=0")
                              if r["path"].partition("/")[0] in removed])
                with self.db:
                    self.db.executemany("DELETE FROM waiting WHERE substr(path,1,?)=?", [(len(k) + 1, k + "/") for k in removed])
        self._apply_size()
        self.learn(log=False)
        self.classify()

        def show(k, v):
            if k in ("alerts", "live"):  # contient des clés secrètes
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

    def with_login(self, cam):
        """Caméra en direct prête à enregistrer : identifiants séparés de l'adresse, ou repris s'ils sont déjà connus."""
        cam = {**live.ADDED, **cam}
        keep = cam.pop("keep_key", False)
        cam["url"], user, key = live.split_address(cam["url"])
        cam["onvif"] = onvif.clean(cam["onvif"])
        cam["low_url"] = live.split_address(cam["low_url"])[0] if cam["low_url"].strip() else ""
        if not cam["onvif"]:
            cam |= {"steer": "" if cam["steer"] == "onvif" else cam["steer"], "profile": "", "trigger": "image"}
        cam["camera"] = cam["camera"].strip()
        cam["user"], cam["key"] = cam["user"] or user, cam["key"] or key
        saved = next((c for c in self.settings()["live"] if c["id"] == cam["id"]), None)
        if keep and saved and not cam["user"] and not cam["key"]:
            # Des identifiants ne partent jamais vers une autre machine que celle pour laquelle ils ont été saisis.
            if live.host_of(saved["url"]) != live.host_of(cam["url"]) or not self._machines(cam) <= self._machines(saved):
                raise ValueError(f"Caméra « {cam['name']} » : l'adresse a changé, saisissez de nouveau les identifiants.")
            cam["user"], cam["key"] = saved["user"], saved["key"]
        return cam

    @staticmethod
    def _machines(cam):
        return {urlsplit(cam[k]).hostname for k in ("url", "onvif", "low_url") if cam.get(k)}

    def with_onvif_login(self, ask):
        """Même règle pour interroger une caméra en ONVIF, avant que l'adresse de son flux soit connue."""
        ask = {**ask, "onvif": onvif.clean(ask["onvif"])}
        saved = next((c for c in self.settings()["live"] if c["id"] == ask["id"]), None)
        if ask["keep_key"] and saved and not ask["user"] and not ask["key"]:
            if urlsplit(ask["onvif"]).hostname not in self._machines(saved):
                raise ValueError("L'adresse a changé, saisissez de nouveau les identifiants.")
            ask["user"], ask["key"] = saved["user"], saved["key"]
        return ask

    # ---------- alertes ----------
    def alerts_active(self):
        return any(a["enabled"] and a["subjects"] for a in self.settings()["alerts"])

    def _alert(self, camera, taken, got, is_video, cfg):
        if not 0 <= time.time() - taken + 300 <= notify.MAX_AGE + 300:
            return
        hints = got.get("hints") if cfg["learn"] else None
        boxes = got.get("boxes", [])
        found = self._levels(camera, got["scores"], boxes, hints or [0] * len(boxes), self.limits(cfg, camera), self.zones(), cfg["min_size"])
        self._notify(camera, taken, [g for g in GROUP_COLUMNS if found[g] == 2], cfg, "video" if is_video else "image")

    def _notify(self, camera, taken, subjects, cfg, media):
        """media : "image", "video" ou "live". La pause évite aussi un doublon entre le direct et le fichier de la même scène."""
        for a in cfg["alerts"]:
            found, slot = notify.matches(a, camera, taken, subjects), (a["id"], camera)
            if not found or abs(taken - self._alerted.get(slot, 0)) < a["pause"] * 60:
                continue
            self._alerted[slot] = taken
            self._sender.submit(self._send, a, camera, taken, found, media)

    # ---------- détection en direct ----------
    def sighting(self, live_id, camera, at, subjects, boxes, im, cfg):
        """Garde l'image d'un sujet vu en direct, puis prévient."""
        im = im.copy()
        im.thumbnail((640, 640))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=78)
        with self.lock, self.db:
            self.db.execute("INSERT INTO sightings(at,live,camera,subjects,boxes,jpeg) VALUES(?,?,?,?,?,?)",
                            (at, live_id, camera, json.dumps(subjects), json.dumps(boxes), out.getvalue()))
            self._drop_sightings(at)
        self._notify(camera, at, subjects, cfg, "live")

    def _drop_sightings(self, now):
        self.db.execute("DELETE FROM sightings WHERE at<? OR id<=(SELECT MAX(id) FROM sightings)-?", (now - SIGHTING_DAYS * 86400, SIGHTINGS))

    def sightings(self):
        with self._read() as db:
            rows = db.execute("SELECT id,at,live,camera,subjects,boxes FROM sightings WHERE at>=? ORDER BY id DESC LIMIT ?",
                              (time.time() - SIGHTING_DAYS * 86400, SIGHTINGS)).fetchall()
        return [{**dict(r), "subjects": json.loads(r["subjects"]), "boxes": json.loads(r["boxes"])} for r in rows]

    def sighting_image(self, sighting_id):
        with self._read() as db:
            row = db.execute("SELECT jpeg FROM sightings WHERE id=?", (sighting_id,)).fetchone()
        return row[0] if row else None

    def forget_sightings(self):
        with self.lock, self.db:
            count = self.db.execute("DELETE FROM sightings").rowcount
        if count:
            self.log_event("system", "Détections en direct effacées", count)

    def _send(self, alert, camera, taken, subjects, media):
        what = ", ".join(notify.NAMES[s] for s in subjects)
        try:
            notify.send(alert, camera, taken, subjects, media, self.settings()["language"])
            self.log_event("alert", f"Alerte « {alert['name']} » envoyée", detail=f"{camera} : {what}")
        except ValueError as exc:
            self.log_event("alert", f"Alerte « {alert['name']} » non envoyée", detail=f"{camera} : {what}. {exc}", level="error")

    # ---------- seuils et corrections ----------
    def limits(self, cfg=None, camera=None):
        """Seuils en vigueur, par sujet : {"person": (bas, haut), …}. Une caméra assez corrigée a les siens."""
        cfg = cfg or self.settings()
        with self._read() as db:
            row = db.execute("SELECT value FROM settings WHERE key='learned'").fetchone()
        learned = json.loads(row[0]) if row and cfg["learn"] else {}
        own = learned.get("cameras", {}).get(camera, {})
        return {g: tuple(own.get(g) or learned.get(g) or (cfg["low"], cfg["high"])) for g in GROUP_COLUMNS}

    def _remember(self, row, wanted):
        """Note une correction ; à appeler dans une transaction. wanted=None l'oublie."""
        if wanted is None:
            self.db.execute("DELETE FROM feedback WHERE path=?", (row["path"],))
        elif not row["error"] and row["subjects"]:
            self.db.execute("INSERT OR REPLACE INTO feedback(path,at,wanted,model,person,vehicle,animal,source,taken,boxes,marks) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (row["path"], time.time(), wanted, row["model"], row["person"], row["vehicle"], row["animal"],
                             row["source"], row["taken"], row["boxes"], row["marks"]))
        self._to_teach.add(row["camera"])

    def learn(self, log=True):
        """Recalcule les seuils d'après les corrections. Renvoie les changements, en clair."""
        cfg = self.settings()
        before, learned, summary = self.limits(cfg), {}, []
        with self.lock:
            row = self.db.execute("SELECT value FROM settings WHERE key='learned'").fetchone()
            old_cameras = json.loads(row[0]).get("cameras", {}) if row else {}
            before_of = {c: self.limits(cfg, c) for c in old_cameras}
            # Des scores issus d'un autre modèle ne se comparent pas.
            last = self.db.execute("SELECT model FROM feedback ORDER BY at DESC LIMIT 1").fetchone()
            rows = self.db.execute("SELECT * FROM feedback WHERE model=? ORDER BY at DESC LIMIT 2000",
                                   (last["model"],)).fetchall() if last else []
            def adjust(g, rows, camera=None):
                """Seuils d'un sujet d'après des corrections ; None s'il y en a trop peu."""
                floor = max(0.05, cfg["low"] - 0.10)
                rejected = [r[g] for r in rows if not r["wanted"] and (r[g] or 0) >= cfg["low"]]
                confirmed = [r[g] for r in rows if r["wanted"] and (r[g] or 0) >= floor]
                if len(rejected) + len(confirmed) < learning.MINIMUM:
                    return None
                # Images laissées en place au moment de la dernière correction : supposées justes.
                # Celles que le ménage a retirées comptent encore : il ne doit rien changer aux seuils.
                only = "AND camera=?" if camera else ""
                kept = [r[0] for r in self.db.execute(
                    f"""SELECT {g}, taken FROM images WHERE trashed=0 AND kind IN ('keep','review','archive') AND (override IS NULL OR override='archive') AND {g}>=? AND taken<=?
                    {only} AND path NOT IN (SELECT path FROM feedback)
                    UNION ALL SELECT {g}, taken FROM tidied WHERE {g}>=? AND taken<=? {only} AND path NOT IN (SELECT path FROM feedback)
                    ORDER BY taken DESC LIMIT 2000""", (cfg["high"], rows[0]["at"], *([camera] if camera else [])) * 2)]
                return learning.adjust(cfg["low"], cfg["high"], rejected, confirmed, kept)
            for g in GROUP_COLUMNS if cfg["learn"] and rows else ():
                by_camera, others = {}, []
                for r in rows:
                    by_camera.setdefault(self._name(r["source"]) if r["source"] else None, []).append(r)
                for camera, mine in by_camera.items():
                    own = adjust(g, mine, camera) if camera else None
                    if own:
                        learned.setdefault("cameras", {}).setdefault(camera, {})[g] = own
                    else:
                        others += mine
                # Les caméras peu corrigées partagent leurs corrections.
                shared = adjust(g, sorted(others, key=lambda r: -r["at"])) if others else None
                if shared:
                    learned[g] = shared
            with self.db:
                self._write_settings({"learned": learned})
        percent = lambda pair: f"{pair[0] * 100:.0f} et {pair[1] * 100:.0f} %"
        for camera in (None, *sorted({*old_cameras, *learned.get("cameras", {})})):
            was, after = (before if camera is None else before_of[camera] if camera in before_of else before), self.limits(cfg, camera)
            for g in GROUP_COLUMNS:
                if was[g] != after[g] and (camera is None or after[g] != self.limits(cfg)[g] or was[g] != before[g]):
                    summary.append(f"{camera + ', ' if camera else ''}{SETTING_NAMES[g]} : {percent(was[g])} → {percent(after[g])}")
        if summary and log:
            self.log_event("classify", "Seuils ajustés selon vos corrections", detail=" ; ".join(summary))
        return summary

    def _corrected(self):
        """À appeler après des corrections : ajuste les seuils et reclasse si besoin."""
        changes = self.learn()
        if changes:
            self.classify()
        if self._to_teach:
            self._teacher.submit(self._teach)
        return changes

    @staticmethod
    def _levels(camera, scores, boxes, hints, limits, areas, small=0):
        """Certitude par sujet, selon les corrections et sans les détections des zones à ignorer."""
        rules = zones.Rules(areas.get(camera, []), small)
        seen = [(b, h) for b, h in zip(boxes, hints) if not zones.hidden(b[2:6], rules)]
        return learning.levels(scores, [b for b, _ in seen], [h for _, h in seen], limits)

    def _teach(self):
        """Compare les images des caméras corrigées aux exemples, puis reclasse celles dont l'avis change."""
        try:
            with self.lock:
                cameras, self._to_teach = self._to_teach, set()
            for camera in sorted(cameras):
                changed = self._compare(camera)
                if changed:
                    self.log_event("classify", "Images reclassées selon vos corrections", changed, detail=camera)
        except Exception:
            log.exception("Comparaison aux corrections impossible")

    def _sources(self, camera):
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT DISTINCT source FROM images WHERE camera=?", (camera,))]

    def _looks(self, table, row, image_id):
        """Aspects des détections d'une image ; les calcule d'après sa miniature s'ils manquent."""
        if row["marks"]:
            return row["marks"]
        try:
            with Image.open(self.thumbs / f"{image_id}.jpg") as im:
                data = learning.marks(im, json.loads(row["boxes"]))
        except OSError:  # image supprimée depuis
            return None
        with self.lock, self.db:
            self.db.execute(f"UPDATE {table} SET marks=? WHERE path=?", (data, row["path"]))
        return data

    def _learn_examples(self, camera):
        """Exemples d'une caméra, d'après les corrections ; None s'il n'y en a pas."""
        sources = self._sources(camera)
        with self.lock, self.db:
            # Corrections d'une ancienne version, ou caméra séparée depuis.
            self.db.execute("""UPDATE feedback SET source=i.source,taken=i.taken,boxes=COALESCE(feedback.boxes,i.boxes)
                FROM images i WHERE i.path=feedback.path AND feedback.source IS NOT i.source""")
            rows = self.db.execute(
                f"""SELECT f.*,i.id FROM feedback f LEFT JOIN images i ON i.path=f.path
                WHERE f.source IN ({','.join('?' * len(sources))}) AND f.boxes IS NOT NULL ORDER BY f.at DESC LIMIT ?""",
                (*sources, learning.EXAMPLES)).fetchall()
        places, looks, moments, wanted = [], [], [], []
        low = {g: v[0] for g, v in self.limits(camera=camera).items()}
        for r in rows:
            boxes, data = json.loads(r["boxes"]), self._looks("feedback", r, r["id"])
            if not data or len(data) != len(boxes) * learning.SIZE ** 2:
                continue
            for b, look in zip(boxes, learning.unpack(data)):
                if b[1] >= (learning.WEAK if r["wanted"] else min(low[b[0]], self.settings()["low"])):
                    places.append(b[2:6]); looks.append(look); moments.append(int(r["taken"])); wanted.append(bool(r["wanted"]))
        self._examples[camera] = (np.array(places), np.array(looks), np.array(moments), np.array(wanted)) if places else None
        return self._examples[camera]

    def _hints(self, camera, boxes, data):
        """Avis sur les détections d'une nouvelle image, en JSON ; None sans avis."""
        if camera not in self._examples:
            self._learn_examples(camera)
        examples = self._examples[camera]
        if not examples or not boxes:
            return None
        found = learning.judge(np.array([b[2:6] for b in boxes]), learning.unpack(data), examples)
        return json.dumps(found.tolist()) if found.any() else None

    def _compare(self, camera):
        """Revoit l'avis sur toutes les images d'une caméra. Renvoie le nombre de classements modifiés."""
        examples = self._learn_examples(camera)
        with self.lock:
            rows = self.db.execute("""SELECT id,path,taken,boxes,marks,hints FROM images WHERE camera=? AND trashed=0
                AND error IS NULL AND boxes<>'[]'""", (camera,)).fetchall()
        owner, places, looks, hints = [], [], [], {}
        for r in rows if examples else ():
            boxes = json.loads(r["boxes"])
            near = learning.overlap(np.array([b[2:6] for b in boxes]), examples[0]) >= learning.PLACE
            data = self._looks("images", r, r["id"]) if near.any() else None  # la miniature n'est lue que si l'endroit correspond
            if data and len(data) == len(boxes) * learning.SIZE ** 2:
                hints[r["id"]] = [0] * len(boxes)
                for n, look in enumerate(learning.unpack(data)):
                    if near[n].any():
                        owner.append((r["id"], n)); places.append(boxes[n][2:6]); looks.append(look)
        if owner:
            for (i, n), h in zip(owner, learning.judge(np.array(places), np.array(looks), examples)):
                hints[i][n] = int(h)
        new = lambda r: json.dumps(hints[r["id"]]) if any(hints.get(r["id"], ())) else None
        changes = [(new(r), r["id"], r["taken"]) for r in rows if new(r) != r["hints"]]
        if not changes:
            return 0
        kinds = "SELECT id,kind FROM images WHERE camera=? AND trashed=0"
        with self._read() as db:
            before = dict(db.execute(kinds, (camera,)).fetchall())
        with self.lock, self.db:
            self.db.executemany("UPDATE images SET hints=? WHERE id=?", [c[:2] for c in changes])
        self.classify((min(c[2] for c in changes), max(c[2] for c in changes)))
        with self._read() as db:
            return sum(before.get(i) != k for i, k in db.execute(kinds, (camera,)).fetchall())

    def _teach_older(self):
        """Une seule fois : tire parti des corrections faites avant cette fonction."""
        with self.lock:
            if self.db.execute("SELECT 1 FROM settings WHERE key='taught'").fetchone():
                return
            self._to_teach |= {r[0] for r in self.db.execute(
                "SELECT DISTINCT i.camera FROM feedback f JOIN images i ON i.path=f.path")}
            with self.db:
                self._write_settings({"taught": True})
        self._corrected()

    def corrections(self):
        cfg = self.settings()
        with self._read() as db:
            counts = db.execute("SELECT COALESCE(SUM(wanted=0),0), COALESCE(SUM(wanted=1),0) FROM feedback").fetchone()
        return {"rejected": counts[0], "confirmed": counts[1], "minimum": learning.MINIMUM, "limits": self.limits(cfg),
                "base": (cfg["low"], cfg["high"]), **self._learned_by_camera(cfg)}

    def _learned_by_camera(self, cfg):
        """Pour chaque caméra corrigée : ses seuils propres et les images reclassées par ressemblance."""
        with self._read() as db:
            row = db.execute("SELECT value FROM settings WHERE key='learned'").fetchone()
            alike = dict(db.execute("SELECT camera,COUNT(*) FROM images WHERE trashed=0 AND hints IS NOT NULL GROUP BY camera").fetchall())
        own = json.loads(row[0]).get("cameras", {}) if row else {}
        if not cfg["learn"]:
            return {"cameras": []}
        return {"cameras": [{"name": c, "limits": {g: self.limits(cfg, c)[g] for g in own.get(c, {})}, "alike": alike.get(c, 0)}
                            for c in sorted({*own, *alike})]}

    def forget_corrections(self):
        with self.lock, self.db:
            self.db.execute("DELETE FROM feedback")
            self.db.execute("UPDATE images SET hints=NULL WHERE hints IS NOT NULL")
        self._examples = {}
        self.learn(log=False)
        self.classify()
        self.log_event("classify", "Corrections oubliées, seuils des réglages rétablis")

    # ---------- classement ----------
    def classify(self, span=None):
        """Recalcule les verdicts à partir des scores enregistrés.

        span=(début, fin) limite le calcul aux images de cette période et à leurs voisines.
        """
        with self._sorting_lock:
            self._classify(span)

    def _classify_around(self, instants):
        """Reclasse autour de ces instants. Photos et vidéos avancent à des dates différentes : une seule période
        allant de la plus ancienne à la plus récente ferait relire des mois de catalogue toutes les cinq secondes.
        """
        spans = []
        for t in sorted(instants):
            if spans and t - spans[-1][1] <= 3600:
                spans[-1][1] = t
            else:
                spans.append([t, t])
        for start, end in spans:
            self.classify((start, end))

    def _classify(self, span):
        cfg = self.settings()
        by_camera, areas = {}, self.zones()

        def limits_of(camera):
            if camera not in by_camera:
                by_camera[camera] = {g: v for g, v in self.limits(cfg, camera).items() if cfg[g]}
            return by_camera[camera]
        window = cfg["neighbour_seconds"]
        margin = max(window, cfg["similar_seconds"])
        where, args = "1", ()
        if span:  # une voisine peut dépendre d'une image située encore une fenêtre plus loin
            where, args = "taken BETWEEN ? AND ?", (span[0] - 2 * margin, span[1] + 2 * margin)
        with self._read() as db:
            rows = db.execute(
                f"""SELECT id,camera,taken,person,vehicle,animal,error,verdict,near,same_as,hints FROM images
                WHERE {where} ORDER BY camera,taken""", args).fetchall()
            boxes = dict(db.execute(f"SELECT id,boxes FROM images INDEXED BY with_hints WHERE hints IS NOT NULL AND {where}", args).fetchall())
        result = []
        for r in rows:
            if r["error"]:
                result.append("error")
                continue
            limits = limits_of(r["camera"])
            if r["hints"] and cfg["learn"]:
                found = self._levels(r["camera"], dict(r), json.loads(boxes.get(r["id"], "[]")), json.loads(r["hints"]), limits, areas, cfg["min_size"])
                result.append(("false", "review", "keep")[max(found.values(), default=0)])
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
                changes.append((verdict, n, r["id"], r["verdict"], r["near"]))
        # Par petits lots, pour ne pas faire attendre les autres écritures. Une image modifiée entre-temps garde son classement.
        for start in range(0, len(changes), 500):
            with self.lock, self.db:
                self.db.executemany("UPDATE images SET verdict=?, near=? WHERE id=? AND verdict IS ? AND near IS ?", changes[start:start + 500])

    # ---------- analyse ----------
    def _allowed(self):
        """L'analyse est-elle permise à cette heure ? Toujours vrai si elle a été demandée à la main."""
        return self._forced or bool(self._urgent or self._urgent_left) or notify.in_hours(self.settings()["scan_hours"])

    def _walk(self, recent=False):
        """Liste les fichiers. Renvoie (fichiers, préfixes des racines lues en entier et non vides).

        recent=True : ignore les dossiers datés d'un autre jour, pour trouver vite les nouveautés.
        """
        cfg = self.settings()
        wanted = EXTENSIONS if cfg["videos"] and video.av else PHOTOS
        days = {date.today().isoformat(), (datetime.now() - timedelta(hours=1)).date().isoformat()}
        days |= {d.replace("-", "") for d in days}
        stamps = [d[2:] for d in days if "-" not in d]
        files, complete = [], set()
        for prefix in ["", *(self._key(f) + "/" for f in cfg["folders"])]:
            root = self._locate(prefix)[0]
            stack, whole, before = [root], True, len(files)
            while stack and not self.stop_event.is_set():
                self._wait_live()
                folder = stack.pop()
                try:
                    now = time.time()
                    if recent:
                        dated = folder.stat().st_mtime_ns
                        calm = self._calm.get(folder)
                        if calm and calm[0] == dated and now - calm[1] < RELIST:
                            stack += [folder / n for n in calm[2] if not self._other_day(n, days)]
                            continue
                        self._calm.pop(folder, None)
                        subs, settled = [], now - dated / 1e9 > MIN_AGE + 5  # sinon un fichier vient d'arriver : il faudra revenir
                    with os.scandir(folder) as it:
                        for n, e in enumerate(it, 1):
                            if n % 50 == 0:  # un dossier peut contenir des dizaines de milliers de fichiers
                                self._wait_live()
                                if self.stop_event.is_set():
                                    break
                            if e.is_dir(follow_symlinks=False):
                                if e.name in SKIP_DIRS:
                                    continue
                                if recent:
                                    subs.append(e.name)
                                if not recent or not self._other_day(e.name, days):
                                    stack.append(Path(e.path))
                            elif e.name.lower().endswith(wanted) and e.is_file(follow_symlinks=False):
                                if recent and DATED.search(e.name):
                                    if not any(s in e.name for s in stamps):
                                        continue  # d'un autre jour : inutile d'aller lire sa fiche sur le disque
                                elif recent:
                                    settled = False  # sans date dans son nom, un fichier peut être remplacé sur place
                                st = e.stat()
                                if recent and now - st.st_mtime < MIN_AGE + 5:
                                    settled = False  # encore en cours d'envoi
                                files.append((prefix + Path(e.path).relative_to(root).as_posix(), st.st_size, st.st_mtime))
                    if recent and settled and not self.stop_event.is_set():
                        self._calm[folder] = (dated, now, subs)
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

    @staticmethod
    def _other_day(name, days):
        return bool(re.fullmatch(r"20\d{6}|20\d\d-\d\d-\d\d", name)) and name not in days

    def _pending(self, files, engine, known, trashed, recent=False):
        """Fichiers à analyser, les plus récents d'abord."""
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
        return self._in_turn(todo, one_in=0 if recent else ONE_VIDEO_IN)

    @classmethod
    def _in_turn(cls, items, one_in):
        """Les plus récents d'abord, avec une vidéo après chaque série de `one_in` photos.

        Des caméras actives ajoutent sans cesse des photos : placées toutes à la fin, les vidéos ne passeraient jamais.
        one_in=0 : photos puis vidéos, pour que les alertes sur les nouveaux fichiers partent au plus vite.
        """
        items = sorted(items, key=lambda f: -cls._taken(f))
        photos, videos = [f for f in items if not cls._is_video(f)], [f for f in items if cls._is_video(f)]
        if not one_in:
            return photos + videos
        out = []
        for start in range(0, len(photos), one_in):
            out += photos[start:start + one_in]
            if start // one_in < len(videos):
                out.append(videos[start // one_in])
        return out + videos[-(-len(photos) // one_in):]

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
        except MemoryError:  # le fichier n'y est pour rien : on réessaiera
            log.warning("Mémoire insuffisante pour lire %s", rel)
            return {**out, "error": None}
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
        got["people"] = zones.crowd(result[1], areas)
        # Seule une analyse directe sert de référence : les petits écarts ne s'additionnent pas.
        return None if got.get("same_as") else (key, {"taken": taken, "small": got["small"], "result": result})

    def _analyse_video(self, item, detector, cfg):
        """Analyse environ une image par seconde et garde la meilleure."""
        path = self._file(item[0])
        got = {"item": item, "im": None, "error": ""}
        kept = [g for g in GROUP_COLUMNS if cfg[g]]
        scores, best, last, moving = dict.fromkeys(GROUP_COLUMNS, 0.0), None, None, []
        end, length, people = 0.0, video.duration(path), 0
        value = lambda s: max(s[g] for g in kept)

        areas = None

        def consider(at, im, found, boxes):
            nonlocal best, people
            found = zones.adjust(found, boxes, areas)
            people = max(people, zones.crowd(boxes, areas))
            for g in scores:
                scores[g] = max(scores[g], found[g])
            if best is None or value(found) > best[0]:
                best = (value(found), at, im, boxes)

        try:
            for at, im, full in video.frames(path):
                self._wait_live()  # à chaque image, même quand rien ne bouge
                if self.stop_event.is_set():
                    return {**got, "error": None}
                got["full"], end = full, at
                small = similar.shrink(im)
                area = None if last is None else similar.changed(last, small)
                if last is not None and area is None:
                    continue
                last = small
                if areas is None:
                    base = f"{parse_name(item[0].rsplit('/', 1)[-1], item[2])[0]} · {full[0]}×{full[1]}"
                    areas = self._areas(base, self._title(base, similar.title(im))) if self.zones() else zones.Rules([], cfg["min_size"])
                consider(at, im, *detector.analyse(im, CHECK if cfg["deep"] else False, areas))
                moving.append(((area[2] - area[0]) * (area[3] - area[1]) if area else 0, at, im))
                # Trois images au plus restent en mémoire : une longue vidéo agitée en remplirait plusieurs gigaoctets.
                moving = sorted(moving, key=lambda m: -m[0])[:3]
                if best[0] >= max(0.7, *(high for _, high in self.limits(cfg).values())):  # sujet certain : inutile de lire la suite
                    break
            # Rien de sûr : zoom sur les trois moments où l'image change le plus.
            if best and cfg["deep"] and best[0] < 0.5:
                for _, at, im in moving:
                    consider(at, im, *detector.analyse(im, True, areas))
                    if self.stop_event.is_set():
                        return {**got, "error": None}
            if best is None:
                return {**got, "error": "Vidéo vide ou illisible"}
        except FileNotFoundError:
            return got
        except MemoryError:
            log.warning("Mémoire insuffisante pour lire %s", item[0])
            return {**got, "error": None}
        except video.av.FFmpegError:
            return {**got, "error": "Vidéo vide ou illisible"}
        except OSError as exc:
            log.warning("Lecture impossible %s : %s", item[0], exc)
            return {**got, "error": None}
        except Exception as exc:
            return {**got, "error": f"{type(exc).__name__}: {exc}"}
        _, moment, im, boxes = best
        prefix = parse_name(item[0].rsplit("/", 1)[-1], item[2])[0]
        got.update(im=im, scores=scores, boxes=boxes, people=people, moment=moment, duration=length or end,
                   title=self._title(f"{prefix} · {got['full'][0]}×{got['full'][1]}", similar.title(im)))
        return got

    def _store(self, got, model):
        rel, size, mtime = got["item"]
        prefix, taken = parse_name(rel.rsplit("/", 1)[-1], mtime)
        im = got["im"]
        base = f"{prefix} · {got['full'][0]}×{got['full'][1]}" if im else prefix
        scores, boxes, marks = got.get("scores", {}), got.get("boxes", []), None
        look = batch = leader = note = None
        if im:
            im.thumbnail((400, 300))
            note = beauty.judge(im, boxes, self._areas(base, got.get("title")))
            marks = learning.marks(im, boxes) if boxes else None
            look = similar.look(im)
        with self.lock, self.db:
            source = self._source_of(base, got.get("title"))
            camera = self._name(source)
            if look:
                groups = self._groups(camera, taken, taken, rel)
                batch, leader = groups.place(taken, boxes, look, secrets.randbits(48), marks)
            row = {"path": rel, "folder": self._group(rel), "source": source, "camera": camera, "taken": taken,
                   "size": size, "mtime": mtime, "model": model, **{g: scores.get(g) for g in GROUP_COLUMNS},
                   "boxes": json.dumps(boxes), "marks": marks, "hints": self._hints(camera, boxes, marks), "error": got["error"] or None, "title": got.get("title"),
                   "same_as": got.get("same_as"), "media": "video" if self._is_video(got["item"]) else "image",
                   "duration": got.get("duration"), "moment": got.get("moment"), "people": got.get("people"), "beauty": note, "verdict": "pending",
                   "dull": clutter.judge(boxes, self._areas(base, got.get("title")), self.streets().get(camera, []), got.get("people")),
                   "look": look, "batch": batch, "leader": 1 if leader else None}
            image_id = self.db.execute(
                f"""INSERT INTO images({','.join(row)}) VALUES({','.join('?' * len(row))}) ON CONFLICT(path) DO UPDATE SET
                {','.join(f'{c}=excluded.{c}' for c in row if c != 'path')} RETURNING id""", (*row.values(),)).fetchone()[0]
            self.db.execute("DELETE FROM waiting WHERE path=?", (rel,))
        if im:
            im.save(self.thumbs / f"{image_id}.jpg", quality=72)
        got["hints"] = json.loads(row["hints"]) if row["hints"] else None
        return image_id, camera, taken

    def scan(self, quick=False, forced=False, urgent=False):
        """Analyse les nouveaux fichiers. Renvoie False si une analyse tourne déjà.

        quick : ne traite que les fichiers de la dernière heure. forced : ignore les plages horaires.
        urgent : seulement la période demandée par `reanalyse`, sans relire les dossiers.
        """
        if not self.scan_lock.acquire(timeout=0 if quick else 1):
            return False
        self._scanner = threading.get_ident()
        self.stop_event.clear()
        if self._closing:
            self.stop_event.set()
            self._scanner = None
            self.scan_lock.release()
            return False
        self._forced, paused = forced or quick, self.state["paused"]
        self.state.update(running=True, quick=quick, phase="listing", done=0, total=0, message="", eta=None, paused=False)
        try:
            self._lower_priority()
            self._teach_older()
            self._scan(quick, urgent)
        except Exception as exc:
            self._urgent = []  # sans cela, la même erreur reviendrait sans fin
            log.exception("Analyse interrompue")
            self.state["message"] = f"Analyse interrompue : {exc}"
            if not quick:  # sinon la même ligne reviendrait toutes les deux minutes
                self.log_event("scan", "Analyse interrompue", detail=str(exc), level="error")
        finally:
            self._scanner = None
            if not quick or self.stop_event.is_set() or self.state["message"]:
                self._calm = {}  # un fichier récent a pu rester de côté
            self.state.update(running=False, phase="", eta=None)
            if self.stop_event.is_set():
                self._urgent = []
            self._urgent_left.clear()
            if quick or urgent:  # une grande analyse mise en pause reste à reprendre
                self.state["paused"] = self.state["paused"] or paused
            else:
                self.state["finished_at"] = time.time()
            self.scan_lock.release()
        return True

    _forced = False
    _peak = 0  # plus grande mémoire occupée pendant l'analyse

    @staticmethod
    def _lower_priority():
        """Sous Linux, l'analyse et les fils qu'elle crée passent après l'interface, pour le processeur et les disques."""
        system.yield_disk()
        if hasattr(os, "setpriority"):
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
            except OSError:
                pass

    @staticmethod
    def watched():
        """Quelqu'un regarde-t-il les caméras en direct ? Remplacé par main.py."""
        return False

    def _wait_live(self):
        """Suspend l'analyse pendant le direct, pour lui laisser le réseau et le processeur."""
        since = time.time()
        try:
            while self.watched() and not self.stop_event.is_set():
                self.state["live"] = True
                self.stop_event.wait(.3)
        finally:
            self.state["live"] = False
            if threading.get_ident() == self._scanner:
                self._waited += time.time() - since

    def _pause_scan(self):
        """Avant chaque passage du modèle. La détection en direct utilise le même et ne doit pas attendre."""
        if threading.get_ident() == self._scanner:
            self._wait_live()
            if self.stop_event.is_set():
                raise Stopped

    def _clock(self):
        """Heure sans les attentes dues au direct, pour estimer le temps restant."""
        return time.time() - self._waited

    def _give_way(self):
        """Pendant que quelqu'un utilise TriCam, l'analyse fait une courte pause entre deux images."""
        limit = time.monotonic() + PAUSE
        while time.monotonic() < min(limit, self.touched + PAUSE) and not self.stop_event.wait(0.1):
            pass

    def _known(self, paths=None):
        """Fichiers du catalogue, puis ceux de la corbeille. paths : seulement ceux-là, sans lire tout l'index."""
        with self._read() as db:
            if paths is not None:
                rows = [r for n in range(0, len(paths), 500) for r in db.execute(
                    "SELECT id,path,size,mtime,model,override,error,trashed_at FROM images WHERE path IN (SELECT value FROM json_each(?))",
                    (json.dumps(paths[n:n + 500]),))]
                return {r["path"]: r for r in rows if r["trashed_at"] is None}, {r["path"] for r in rows if r["trashed_at"] is not None}
            return ({r["path"]: r for r in db.execute(
                "SELECT id,path,size,mtime,model,override,error FROM images INDEXED BY by_file WHERE trashed_at IS NULL")},
                {r[0] for r in db.execute("SELECT path FROM images INDEXED BY by_file WHERE trashed_at IS NOT NULL")})

    def detector(self, cfg):
        """Un seul modèle en mémoire, partagé par l'analyse des fichiers et la détection en direct."""
        wanted = (cfg["model"], cfg["threads"], cfg["engine"])
        with self._loading:
            self._used = time.monotonic()
            if self._detector is None or self._detector[0] != wanted:
                self._detector = (wanted, Detector(self.models, *wanted))
                self._detector[1].pause = self._pause_scan
                self.state["engine"] = self._detector[1].info
            return self._detector[1]

    def rest(self, busy=False):
        """Retire le modèle de la mémoire quand plus rien n'en a besoin ; `detector` le recharge à la demande.

        busy : une caméra est surveillée en direct, et une alerte ne doit pas attendre le rechargement.
        """
        with self._loading:
            if busy or self.state["running"]:
                self._used = time.monotonic()
            if self._detector is None or time.monotonic() - self._used < IDLE:
                return False
            self._detector = None
        gc.collect()
        system.release_memory()
        return True

    def _set_waiting(self, todo, known, complete=()):
        """Note les fichiers à analyser. La liste des racines lues en entier (`complete`) est remplacée."""
        state = lambda path: 0 if path not in known else 2 if known[path]["error"] else 1
        rows = [(i[0], self._taken(i), i[1], i[2], state(i[0])) for i in todo]
        with self.lock, self.db:
            if complete:
                old = [(r[0],) for r in self.db.execute("SELECT path FROM waiting")
                       if (r[0].partition("/")[0] + "/" if r[0].startswith(EXTRA) else "") in complete]
                self.db.executemany("DELETE FROM waiting WHERE path=?", old)
                self._write_settings({"listed": self._listed_at or time.time()})
            self.db.executemany("INSERT OR REPLACE INTO waiting VALUES(?,?,?,?,?)", rows)

    def reanalyse(self, start, end, everything=False):
        """Analyse en premier les fichiers en attente entre deux instants ; everything : relit aussi les autres.

        Les images classées à la main et celles de la corbeille ne sont pas relues. Renvoie le nombre de fichiers.
        """
        cfg = self.settings()
        with self.lock, self.db:
            if everything:
                self._read_again(self.db.execute("SELECT id,path,taken,size,mtime,error FROM images WHERE trashed=0 AND override IS NULL AND taken>=? AND taken<?",
                                                 (start, end)).fetchall())
            items = [tuple(r) for r in self.db.execute("SELECT path,size,mtime FROM waiting WHERE taken>=? AND taken<?", (start, end))]
            if not (cfg["videos"] and video.av):
                items = [i for i in items if not self._is_video(i)]
            if not items:
                raise ValueError("Rien à analyser sur cette période.")
            asked = {i[0] for i in self._urgent}
            self._urgent = self._urgent + [i for i in items if i[0] not in asked]
        return len(items)

    def _scan(self, quick, urgent=False):
        if self._apply_size():  # première analyse après une mise à jour
            self.learn(log=False)
            self.classify()
        cfg = self.settings()
        engine = cfg["model"] + ("+zoom" if cfg["deep"] else "")
        if cfg["deep"]:
            self._check_older()
            self._retry_damaged()
        if urgent:
            self.state.update(phase="analysing", total=len(self._urgent))
            stored, unread = self._run([], engine, cfg, False)
            if unread:
                self.state["message"] = f"{unread} fichier(s) illisible(s), nouvel essai à la prochaine analyse."
            if stored:
                self._split_cameras()
                self.classify()
                self.log_event("scan", "Période analysée à votre demande", len(stored))
            if self.stop_event.is_set():
                self.state["message"] = "Analyse arrêtée."
            else:
                self._trash_empty()
            return
        if self._broken:
            self._repair()
        begun, read, self._peak = time.time(), system.own_read(), 0
        self._returned.clear()
        self._listed_at = time.time()
        files, complete = self._walk(recent=quick)
        known, trashed = self._known([f[0] for f in files] if quick else None)
        todo = self._pending(files, engine, known, trashed, quick)
        # Oublie les images disparues, sauf si leur racine semble démontée ou partiellement lue.
        present, gone = {f[0] for f in files}, []
        for path, r in known.items():
            prefix = path.partition("/")[0] + "/" if path.startswith(EXTRA) else ""
            is_off = not (cfg["videos"] and video.av) and path.lower().endswith(video.EXTENSIONS)
            if prefix in complete and path not in present and not is_off:
                gone.append(r["id"])
        gone = [i for i in gone if i not in self._returned]
        self._forget(gone)
        self._set_waiting(todo, known, () if quick else complete)
        self.state.update(phase="analysing", total=len(todo), done=0)
        stored, unread = self._run(todo, engine, cfg, quick) if todo or self._urgent else (set(), 0)
        if unread:
            complete = set()
            self.state["message"] = f"{unread} fichier(s) illisible(s), nouvel essai à la prochaine analyse."
        stopped = self.stop_event.is_set()
        if stored and not stopped:
            self._split_cameras()
        if (stored or gone) and not quick and not stopped:  # après un arrêt, chaque image est déjà classée avec ses voisines
            self.classify()
        if not stopped:
            self._trash_empty(quick)
        if quick:
            if stored:
                self.log_event("scan", NEW, len(stored))
            return
        if stored or stopped or self.state["message"]:  # pas de ligne pour une analyse sans nouveauté
            with self.lock:
                verdicts = [r["v"] for r in self.db.execute("SELECT id,kind v FROM " + LIGHT)
                            if r["id"] in stored]
            parts = [f"{verdicts.count(v)} {name}" for v, name in (
                ("false", "faux positif(s)"), ("review", "à vérifier"), ("keep", "à conserver"),
                ("error", "illisible(s)")) if v in verdicts]
            detail = ", ".join(parts)
            if self.state["message"]:
                detail = f"{detail}. {self.state['message']}" if detail else self.state["message"]
            detail = ". ".join(filter(None, (detail.rstrip("."), self._bill(time.time() - begun, read))))
            label = "Analyse arrêtée" if stopped else "Analyse en pause (hors plage horaire)" if self.state["paused"] else "Analyse terminée"
            self.log_event("scan", label, len(stored), None, detail or None,
                           "warning" if self.state["message"] else "info")
        if stopped:
            self.state["message"] = "Analyse arrêtée."
            return
        cfg = self.settings()
        # Tant que l'analyse n'est pas complète, une photo voisine peut encore changer un verdict.
        self._wait_live()
        if complete and not self.state["paused"] and cfg["auto_trash"]:
            with self.lock:  # sauf les favoris et les images à relire après un changement de zones
                unsure = {r[0] for r in self.db.execute("SELECT id FROM images WHERE model='' UNION ALL SELECT id FROM images WHERE fav=1")}
            self.trash([i for i in self.select_ids("false") if i not in unsure], auto=True)
        if cfg["retention_days"] > 0:
            self.purge(older_than=time.time() - cfg["retention_days"] * 86400, auto=True)
        if not self.state["paused"]:
            self._identify_older()

    def _measure(self):
        used = system.memory()
        self._peak = max(self._peak, sum(used)) if used else 0

    def _bill(self, seconds, read):
        """Ce qu'a coûté l'analyse, pour le journal."""
        minutes = round(seconds / 60)
        parts = ["Durée de moins d'une minute" if not minutes else f"Durée de {minutes} min" if minutes < 60 else f"Durée de {minutes // 60} h {minutes % 60:02d} min"]
        self._measure()
        if self._peak:
            parts.append(f"mémoire maximale de {round(self._peak / 1048576)} Mo")
        now = system.own_read()
        if read is not None and now is not None:
            amount = (now - read) / 1048576
            parts.append(f"lectures de {round(amount)} Mo sur les disques" if amount < 2048 else f"lectures de {round(amount / 1024)} Go sur les disques")
        return ", ".join(parts)

    def tidy(self):
        """Mise à la corbeille des images vides et des fichiers illisibles entre deux analyses, par petits lots."""
        while not self.state["running"] and not self._closing and not self.watched() and self._trash_empty(limit=100):
            pass

    def _trash_empty(self, quick=False, limit=None):
        """Renvoie le nombre d'images déplacées."""
        if not self._emptying.acquire(blocking=False):
            return 0
        try:
            return self._move_empty(quick, limit)
        finally:
            self._emptying.release()

    def _newest(self, db, cfg):
        """Une image prise après cet instant peut avoir une voisine arrivée depuis la lecture des dossiers."""
        listed = db.execute("SELECT value FROM settings WHERE key='listed'").fetchone()
        return max(self._listed_at, json.loads(listed[0]) if listed else 0) - cfg["neighbour_seconds"] - 2 * MIN_AGE

    @staticmethod
    def _beside(cfg):
        """Requête des photos encore à analyser qui peuvent changer le classement de l'image `i`, sa voisine."""
        window = cfg["neighbour_seconds"]
        if not window:
            return "SELECT 1 WHERE 0", ()
        # Les vidéos passent en dernier et un fichier illisible peut le rester : on n'attend ni l'un ni l'autre.
        # Une photo à relire dont la caméra est connue ne compte que pour sa propre caméra.
        videos = " ".join(f"AND lower(w.path) NOT LIKE '%{x}'" for x in video.EXTENSIONS)
        return ("SELECT w.path FROM waiting w WHERE w.taken BETWEEN i.taken-? AND i.taken+? AND w.known<>2 "
                f"{videos} AND NOT EXISTS (SELECT 1 FROM images o WHERE o.path=w.path AND o.camera<>i.camera) LIMIT 1", (window + 1, window + 1))

    def _held(self, db, cfg, r):
        """Pourquoi un faux positif n'est pas parti seul à la corbeille : (raison, précision). Suit les règles de `_move_empty`."""
        if r["fav"]:
            return "favorite", None
        if r["subjects"]:
            return ("end" if cfg["auto_trash"] else "weak"), None
        if not cfg["trash_empty"]:
            return ("end" if cfg["auto_trash"] else "off"), None
        if r["id"] in self._refused:
            return "refused", self._refused[r["id"]][1]
        if not r["model"] or db.execute("SELECT 1 FROM waiting WHERE path=?", (r["path"],)).fetchone():
            return "again", None
        if r["taken"] > time.time() + 60:
            return "future", None
        if r["taken"] > self._newest(db, cfg):
            return "recent" if cfg["scan_minutes"] else "manual", None
        query, args = self._beside(cfg)
        if near := db.execute(f"SELECT ({query}) FROM images i WHERE i.id=?", (*args, r["id"])).fetchone()[0]:
            return "beside", near
        return "soon", None

    def _move_empty(self, quick, limit):
        """Met à la corbeille les faux positifs où rien n'est détecté et les fichiers illisibles, si les réglages le demandent.

        Le réglage et la liste sont relus à chaque appel : cocher la case agit même pendant une analyse,
        et un redémarrage n'oublie rien.
        """
        cfg = self.settings()
        if not cfg["trash_empty"] and not cfg["trash_unreadable"]:
            self._refused.clear()
            return 0
        now = time.time()
        with self._read() as db:
            newest = self._newest(db, cfg)
        # Un déplacement raté (coupure du partage) est retenté un peu plus tard.
        self._refused = {i: v for i, v in self._refused.items() if now - v[0] < RETRY}
        # Une recherche rapide ne connaît que les fichiers de la dernière heure.
        oldest = now - 3000 if quick else 0
        ready, mounted = [], {}
        with self._read() as db:
            # Une photo voisine, ou l'image elle-même, encore à analyser peut montrer un sujet : on attend.
            beside, args = self._beside(cfg)
            empty = db.execute(f"SELECT i.id,i.path FROM {LIGHT} l CROSS JOIN images i ON i.id=l.id "
                              "WHERE l.trashed=0 AND l.kind='false' AND l.subjects=0 AND i.model<>'' AND l.fav IS NOT 1 AND l.taken BETWEEN ? AND ? AND NOT EXISTS (SELECT 1 FROM waiting w WHERE w.path=i.path) "
                              f"AND NOT EXISTS ({beside}) ORDER BY l.taken DESC", (oldest, newest, *args)) if cfg["trash_empty"] else ()
            # Un fichier à relire, encore récent ou restauré par l'utilisateur reste en place.
            broken = db.execute(f"SELECT i.id,i.path FROM {LIGHT} l CROSS JOIN images i ON i.id=l.id "
                                "WHERE l.trashed=0 AND l.kind='error' AND l.fav IS NOT 1 AND i.error IS NOT NULL AND i.model<>'' AND i.spared IS NOT 1 "
                                "AND i.mtime<? AND NOT EXISTS (SELECT 1 FROM waiting w WHERE w.path=i.path)", (now - SETTLED,)) if cfg["trash_unreadable"] and not quick else ()
            for r in chain(empty, broken):
                if r["id"] in self._refused:
                    continue
                root = self._locate(r["path"])[0]
                if root not in mounted:
                    mounted[root] = root.is_dir()
                if mounted[root]:
                    ready.append(r["id"])
                    if len(ready) == limit:
                        break
        if not ready:
            return 0
        done = self.trash(ready, auto=True, quiet=limit is not None or len(ready) < 100)
        if done["failed"]:
            reason = done["errors"][0].rpartition(" : ")[2]
            with self.lock:
                self._refused.update({i: (now, reason) for i in ready if (r := self._row(i)) and not r["trashed_at"]})
        return done["done"]

    def _run(self, todo, engine, cfg, quick):
        """Analyse une liste de fichiers. Renvoie (identifiants enregistrés, nombre de lectures impossibles)."""
        detector = self.detector(cfg)
        stored, unread, refs, instants = set(), 0, {}, []
        started, last = self._clock(), time.time()
        watched = measured = last
        spent = {False: [0, 0.0], True: [0, 0.0]}  # par type (vidéo ?) : nombre, durée
        left = {True: sum(map(self._is_video, todo))}
        left[False] = len(todo) - left[True]
        # Lecture continue : quelques photos d'avance, pour que le réseau ne fasse pas attendre l'analyse.
        queue, waiting = deque(), deque(todo)
        with ThreadPoolExecutor(4) as pool:
            fresh = None
            while not self.stop_event.is_set():
                self._wait_live()
                if not self._allowed():
                    self.state["paused"] = True
                    break
                if self._urgent:  # période demandée dans l'interface : elle passe devant
                    with self.lock:
                        first, self._urgent = self._urgent, []
                    reading = {f.result()["item"][0] for f in queue}
                    first = self._in_turn((i for i in first if i[0] not in reading), ONE_VIDEO_IN)
                    asked = {i[0] for i in first}
                    self._urgent_left |= asked
                    waiting = deque(first + [i for i in waiting if i[0] not in asked])
                    self.state["total"] = self.state["done"] + len(queue) + len(waiting)
                    left = {v: sum(self._is_video(i) == v for i in waiting) + sum(self._is_video(f.result()["item"]) == v for f in queue)
                            for v in (True, False)}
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
                    if new:
                        self._set_waiting(new, self._known([i[0] for i in new])[0])
                    self.state["total"] += len(new)
                    fresh, watched = None, time.time()
                ahead = self.settings()["read_ahead"]
                while len(queue) < ahead and waiting:
                    queue.append(pool.submit(self._prepare, waiting.popleft()))
                if not queue:
                    break
                self._give_way()
                got = queue.popleft().result()
                item, is_video, begun, ref = got["item"], self._is_video(got["item"]), self._clock(), None
                try:
                    if is_video:
                        got = self._analyse_video(item, detector, cfg)
                    elif got["im"] is not None:
                        ref = self._analyse_photo(got, detector, cfg, refs)
                except Stopped:  # cette image sera reprise à la prochaine analyse
                    break
                if got["im"] is not None or got["error"]:
                    image_id, camera, taken = self._store(got, engine)
                    stored.add(image_id)
                    if ref:
                        refs[ref[0]] = {**ref[1], "id": image_id}
                    instants.append(taken)
                    if got["im"] is not None and cfg["alerts"]:
                        self._alert(camera, taken, got, is_video, cfg)
                elif got["error"] is None and not self.stop_event.is_set():
                    unread += 1
                self._urgent_left.discard(item[0])
                now, clock = time.time(), self._clock()
                spent[is_video][0] += 1
                # Pour une photo, on compte aussi l'attente du réseau.
                spent[is_video][1] = spent[is_video][1] + clock - begun if is_video else clock - started - spent[True][1]
                left[is_video] -= 1
                pace = {k: s / n if n else None for k, (n, s) in spent.items()}
                eta = None if any(left[k] and pace[k] is None for k in left) else sum(left[k] * (pace[k] or 0) for k in left)
                self.state.update(done=self.state["done"] + 1, eta=eta)
                if now - measured > 5:
                    self._measure()
                    measured = now
                if instants and now - last > 5:
                    self._classify_around(instants)
                    self._trash_empty(quick, limit=100)  # par petits lots, pour ne pas retarder l'analyse
                    instants, last = [], now
            for future in queue:
                future.cancel()
        self._classify_around(instants)
        return stored, unread

    def _fresh(self, engine):
        try:
            files, _ = self._walk(recent=True)
        except OSError:
            return []
        return self._pending(files, engine, *self._known([f[0] for f in files]), recent=True)

    def _forget(self, ids, trashed=False):
        """Retire des images du catalogue. Celles de la corbeille, ou en route vers elle, ne partent que si `trashed`."""
        with self.lock, self.db:
            gone = [i for i in ids if i not in self._claimed or trashed]
            self.db.executemany("DELETE FROM images WHERE id=?" + ("" if trashed else " AND trashed_at IS NULL"), [(i,) for i in gone])
            gone = [i for i in gone if not self.db.execute("SELECT 1 FROM images WHERE id=?", (i,)).fetchone()]
        for i in gone:
            (self.thumbs / f"{i}.jpg").unlink(missing_ok=True)

    # ---------- consultation ----------
    @staticmethod
    def _where(tab, camera=None, folder=None, media=None, subject=None):
        clauses, args = ["trashed=1" if tab == "trash" else "trashed=0"], []
        if tab == "favorite":
            clauses.append("fav=1")
        elif tab == "suggest":  # candidates ; _best choisit parmi elles
            clauses.append("kind IN ('keep','archive') AND fav IS NOT 1 AND id IN "
                           "(SELECT id FROM images INDEXED BY with_beauty WHERE beauty>=0.45 AND declined IS NULL)")
        elif tab in TIDY:
            clauses.append("kind=? AND fav IS NOT 1")
            args.append(TIDY[tab])
        elif tab != "trash":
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
            clauses.append(SEVERAL if subject == "people" else "subjects=0" if subject == "none" else f"subjects&{SUBJECT_BITS[subject]}")
        return " AND ".join(clauses), args

    def _visible(self, where, args):
        """Écarte les images d'une action en attente : elles quittent les listes dès le clic."""
        with self._quick:
            moving = json.dumps(list(self._moving)) if self._moving else None
        return (f"{where} AND id NOT IN (SELECT value FROM json_each(?))", [*args, moving]) if moving else (where, args)

    def select_ids(self, tab, camera=None, folder=None, media=None, subject=None, why=0, older=180):
        where, args = self._visible(*self._where(tab, camera, folder, media, subject))
        with self._read() as db:
            if tab in TIDY:
                return list(self._clutter(db, where, args, why, older)[0])
            return [r[0] for r in db.execute(f"SELECT id FROM {LIGHT} WHERE {where}", args)]

    def _remember_list(self, db, where, args):
        """Retient les images d'une liste : une action groupée ne touchera que celles-là.

        Les identifiants sont relevés après la réponse, sur la même version de la base que la page affichée.
        """
        def collect():
            try:
                return np.fromiter((r[0] for r in db.execute(f"SELECT id FROM {LIGHT} WHERE {where}", args)), np.int64)
            finally:
                self._release(db)
        token = secrets.token_hex(8)
        with self._quick:
            self._lists[token] = self._lister.submit(collect)
            while len(self._lists) > 40:
                self._lists.popitem(last=False)
        return token

    def listed(self, token, *filters):
        """Images de la liste montrée qui répondent toujours aux filtres ; None si elle est oubliée."""
        with self._quick:
            shown = self._lists.get(token)
        if shown is None:
            return None
        shown = set(shown.result().tolist())
        return [i for i in self.select_ids(*filters) if i in shown]

    # ---------- groupes d'images semblables ----------
    def _groups(self, camera, start, end, but=None):
        """Groupes d'une caméra autour d'une période. but : image en cours de remplacement."""
        with self.lock:
            rows = self.db.execute("SELECT batch,taken,boxes,look,marks FROM images WHERE camera=? AND leader=1 AND taken BETWEEN ? AND ? "
                                   "AND path IS NOT ? ORDER BY taken", (camera, start - similar.SPAN, end + similar.SPAN, but)).fetchall()
        return similar.Groups((r["batch"], r["taken"], json.loads(r["boxes"]), r["look"], r["marks"]) for r in rows)

    def _ungrouped(self):
        with self._read() as db:
            return db.execute("SELECT COUNT(*) FROM images WHERE batch IS NULL AND error IS NULL").fetchone()[0]

    def group_older(self):
        """Lance, si besoin, le regroupement des images déjà analysées. Renvoie le nombre d'images restantes."""
        left = self._ungrouped()
        if left and not self._sorting:
            self._sorting = True
            self._sorter.submit(self._group_older)
        return left

    def _group_older(self):
        try:
            with self.lock:
                cameras = [r[0] for r in self.db.execute("SELECT DISTINCT camera FROM images")]
            for camera in cameras:
                while not self._closing:
                    with self.lock:
                        rows = self.db.execute("""SELECT id,taken,boxes,marks FROM images INDEXED BY without_batch WHERE batch IS NULL
                            AND error IS NULL AND camera=? ORDER BY taken DESC LIMIT 400""", (camera,)).fetchall()
                    if not rows:
                        break
                    groups, out = self._groups(camera, rows[-1]["taken"], rows[0]["taken"]), []
                    for r in rows:
                        try:
                            with Image.open(self.thumbs / f"{r['id']}.jpg") as im:
                                data = similar.look(im)
                            batch, leader = groups.place(r["taken"], json.loads(r["boxes"]), data, secrets.randbits(48), r["marks"])
                        except OSError:  # sans miniature : l'image reste seule
                            data, batch, leader = None, secrets.randbits(48), False
                        out.append((data, batch, 1 if leader else None, r["id"]))
                    with self.lock, self.db:
                        self.db.executemany("UPDATE images SET look=?,batch=?,leader=? WHERE id=? AND batch IS NULL", out)
        except Exception:
            log.exception("Regroupement impossible")
        finally:
            self._sorting = False

    def list(self, tab, camera=None, folder=None, offset=0, limit=100, media=None, subject=None, grouped=False, batch=None, why=0, older=180):
        """Images d'un onglet. grouped : une seule image par groupe, la plus récente, avec toutes les autres dans `ids`.

        batch : seulement les images de ce groupe.
        """
        where, args = self._visible(*self._where(tab, camera, folder, media, subject))
        if batch is not None:
            where, args = where + " AND batch=?", [*args, batch]
        grouped, dull = grouped and tab != "suggest" and tab not in TIDY, None
        groups, members, token, db = None, {}, None, self._reader()
        try:
            db.execute("BEGIN")  # tout ce qui suit voit la même version de la base
            best = self._best(db, where, args) if tab == "suggest" else None
            if tab in TIDY:
                dull, twins = self._clutter(db, where, args, why, older)
                best = list(dull)
            if best is not None:
                where, args = "id IN (SELECT value FROM json_each(?))", [json.dumps(best)]
            count, size = db.execute(f"SELECT COUNT(*),COALESCE(SUM(size),0) FROM {LIGHT} WHERE {where}", args).fetchone()
            favorites = db.execute(f"SELECT COUNT(*) FROM images INDEXED BY by_fav WHERE {where} AND fav=1", args).fetchone()[0]
            chosen, chosen_args = f"SELECT id FROM images WHERE {where} ORDER BY taken DESC,id DESC LIMIT ? OFFSET ?", (*args, limit, offset)
            if dull is not None:  # l'ordre du ménage n'est pas celui des dates
                best = best[offset:offset + limit]
                chosen, chosen_args = "SELECT value FROM json_each(?)", (json.dumps(best),)
            if grouped:
                by = "COALESCE(batch,-id)"
                groups = db.execute(f"SELECT COUNT(DISTINCT {by}) FROM {LIGHT} WHERE {where}", args).fetchone()[0]
                for r in db.execute(f"""SELECT id,MAX(taken) last,GROUP_CONCAT(id) ids FROM {LIGHT} WHERE {where}
                        GROUP BY {by} ORDER BY last DESC,id DESC LIMIT ? OFFSET ?""", chosen_args):
                    members[r["id"]] = [int(i) for i in r["ids"].split(",")]
                chosen, chosen_args = "SELECT value FROM json_each(?)", (json.dumps(list(members)),)
            rows = db.execute(
                f"""SELECT id,path,camera,taken,size,person,vehicle,animal,boxes,error,near,override,verdict,trashed_at,
                media,duration,moment,same_as,hints,batch,kind,COALESCE(fav,0) fav,subjects,people,model
                FROM images WHERE id IN ({chosen})
                ORDER BY taken DESC,id DESC""", chosen_args).fetchall()
            if best is not None:
                rank = {i: n for n, i in enumerate(best)}
                rows.sort(key=lambda r: rank[r["id"]])  # les plus belles, ou les moins utiles, d'abord
            cfg = self.settings()
            held = {r["id"]: self._held(db, cfg, r) for r in rows if r["kind"] == "false" and not r["trashed_at"]}
            if offset == 0 and batch is None and tab in ("false", "review", "keep", "archive", "trash", "error", *TIDY):
                token = self._remember_list(db, where, args)
        finally:
            if not token:
                self._release(db)
        areas = self.zones()

        small = cfg["min_size"]

        def boxes(r):  # le dernier élément indique une détection ignorée : 1 par une zone, 2 pour sa taille
            rules = zones.Rules(areas.get(r["camera"], []), small)
            return [[*b[:6], zones.hidden(b[2:6], rules)] for b in json.loads(r["boxes"])]
        items = [{**dict(r), "boxes": boxes(r), **({"ids": members[r["id"]]} if len(members.get(r["id"], ())) > 1 else {}),
                  **({"held": held[r["id"]]} if r["id"] in held else {}),
                  **({"dull": dull[r["id"]], "twins": twins.get(r["batch"], 1) - 1} if dull is not None else {})} for r in rows]
        return {"count": count, "bytes": size, "favorites": favorites, "list": token, "items": items, "groups": groups,
                "ungrouped": self.group_older() if grouped else 0, "unjudged": self._judge_older() if tab == "suggest" else self._search_older() + self._judge_older() if dull is not None else 0}

    # ---------- suggestions de favoris ----------
    SUGGESTED, APART = 60, 600  # nombre proposé à la fois ; secondes entre deux suggestions d'une caméra

    def _best(self, db, where, args):
        """Les plus belles images d'abord, une seule par scène, et aucune d'une scène qui a déjà un favori."""
        known = [(r["batch"], r["camera"], r["taken"]) for r in db.execute("SELECT batch,camera,taken FROM images WHERE fav=1")]
        batches, times, best = {b for b, _, _ in known if b is not None}, {}, []
        for _, camera, taken in known:
            times.setdefault(camera, []).append(taken)
        for r in db.execute(f"SELECT id,batch,camera,taken FROM images WHERE {where} ORDER BY beauty DESC,id DESC", args):
            near = times.setdefault(r["camera"], [])
            if r["batch"] in batches or any(abs(t - r["taken"]) < self.APART for t in near):
                continue
            best.append(r["id"])
            near.append(r["taken"])
            if r["batch"] is not None:
                batches.add(r["batch"])
            if len(best) == self.SUGGESTED:
                break
        return best

    _judging = False

    def _judge_older(self):
        """Lance, si besoin, la notation des images analysées par une version plus ancienne. Renvoie le nombre restant."""
        with self._read() as db:
            left = db.execute(f"SELECT COUNT(*) FROM images INDEXED BY unjudged WHERE {UNJUDGED}").fetchone()[0] - len(self._unreadable)
        if left > 0 and not self._judging and not self._closing:
            self._judging = True
            self._teacher.submit(self._judge)
        return max(0, left)

    def _judge(self):
        """Note un lot d'images d'après leur vignette, puis rend la main aux autres tâches avant le lot suivant."""
        more = False
        try:
            with self._read() as db:
                rows = db.execute(f"""SELECT id,camera,boxes FROM images INDEXED BY unjudged WHERE {UNJUDGED}
                    AND id NOT IN (SELECT value FROM json_each(?)) ORDER BY taken DESC LIMIT 50""", (json.dumps(list(self._unreadable)),)).fetchall()
            small, areas, notes = self.settings()["min_size"], self.zones(), []
            for r in rows:
                if self._closing:
                    return
                try:
                    with Image.open(self.thumbnail(r["id"])) as im:
                        notes.append((beauty.judge(im, json.loads(r["boxes"]), zones.Rules(areas.get(r["camera"], []), small)), r["id"]))
                except OSError:  # vignette absente et partage muet : nouvel essai au prochain démarrage
                    self._unreadable.add(r["id"])
            with self.lock, self.db:
                self.db.executemany("UPDATE images SET beauty=? WHERE id=?", notes)
            more = bool(rows) and not self._closing
        except Exception:
            log.exception("Suggestions interrompues")
        finally:
            self._judging = more
            if more:
                try:
                    self._teacher.submit(self._judge)
                except RuntimeError:  # TriCam s'arrête
                    self._judging = False

    def decline(self, ids, value=True):
        """Ces images ne seront plus proposées en favori."""
        with self.lock, self.db:
            self.db.executemany("UPDATE images SET declined=? WHERE id=?", [(1 if value else None, i) for i in ids])
        return {"done": len(ids)}

    # ---------- ménage ----------
    def _clutter(self, db, where, args, why=0, older=180):
        """Images de peu d'intérêt : ({image: motifs}, {groupe: nombre d'images}), les plus sûres et les plus anciennes d'abord.

        why : motifs exigés, tous à la fois ; 0 pour n'importe lequel. older : âge en jours d'une image ancienne.
        Un groupe d'images presque identiques garde toujours sa meilleure image, qu'elle soit à conserver ou archivée.
        """
        flags = {r[0]: r[1] for r in db.execute("SELECT id,dull FROM images INDEXED BY with_dull WHERE dull IS NOT NULL AND dull>0")}
        fine = {r[0]: r[1] for r in db.execute("SELECT id,beauty FROM images INDEXED BY with_beauty WHERE beauty>=0.45")}
        unsure = {r[0] for r in db.execute(f"SELECT id FROM images INDEXED BY unjudged WHERE {UNJUDGED}")}  # peut-être belles : à noter d'abord
        useful = {r[0] for r in db.execute("SELECT id FROM images INDEXED BY with_useful WHERE useful IS NOT NULL AND useful=1")}
        asked = {r[0] for r in db.execute(f"SELECT id FROM {LIGHT} WHERE {where}", args)} - useful
        limit, sizes, keepers, rows = time.time() - older * 86400, {}, {}, []
        everywhere, everywhere_args = self._visible("trashed=0 AND kind IN ('keep','archive')", [])
        for r in db.execute(f"SELECT id,batch,taken,fav,MAX(COALESCE(person,0),COALESCE(animal,0),COALESCE(vehicle,0)) sure FROM {LIGHT} WHERE {everywhere}", everywhere_args):
            i, batch, taken, fav, sure = r
            if i in asked:
                rows.append((i, batch, taken))
            if batch is not None:
                sizes[batch] = sizes.get(batch, 0) + 1
                keepers[batch] = max(keepers.get(batch, ()), (bool(fav), i in useful, fine.get(i, 0), sure, taken, i))
        found = {}
        for i, batch, taken in rows:
            bits = flags.get(i, 0)
            if sizes.get(batch, 0) > 1 and keepers[batch][-1] != i:
                bits |= clutter.TWIN
            if taken < limit and i not in fine and i not in unsure:
                bits |= clutter.OLD
            if bits and bits & why == why:
                found[i] = (bits, taken)
        order = sorted(found, key=lambda i: (-found[i][0].bit_count(), found[i][1], i))
        return {i: found[i][0] for i in order}, sizes

    _searching = False

    def _search_older(self):
        """Lance, si besoin, la recherche des motifs sur les images analysées par une version plus ancienne. Renvoie le nombre restant."""
        with self._read() as db:
            done = {r[0] for r in db.execute("SELECT id FROM images INDEXED BY with_dull WHERE dull IS NOT NULL")}
            todo = [r[0] for r in db.execute(f"SELECT id FROM {LIGHT} WHERE trashed=0 AND kind IN ('keep','archive')") if r[0] not in done]
        if todo and not self._searching and not self._closing:
            self._searching = True
            self._teacher.submit(self._search, sorted(todo))
        return len(todo)

    def _search(self, todo):
        try:
            for start in range(0, len(todo), 300):
                if self._closing:
                    return
                with self.lock, self.db:
                    small, areas, streets = self.settings()["min_size"], self.zones(), self.streets()
                    rows = self.db.execute("SELECT id,camera,boxes,people FROM images WHERE id IN (SELECT value FROM json_each(?))",
                                           (json.dumps(todo[start:start + 300]),)).fetchall()
                    self.db.executemany("UPDATE images SET dull=? WHERE id=?",
                                        [(clutter.judge(json.loads(r["boxes"]), zones.Rules(areas.get(r["camera"], []), small),
                                                        streets.get(r["camera"], []), r["people"]), r["id"]) for r in rows])
                time.sleep(0.05)  # laisse passer les autres
        except sqlite3.Error:  # base refermée ou remplacée
            log.info("Recherche du ménage interrompue")
        finally:
            self._searching = False

    def spare(self, ids, value=True):
        """Ces images ne seront plus proposées au ménage."""
        with self.lock, self.db:
            self.db.executemany("UPDATE images SET useful=? WHERE id=?", [(1 if value else None, i) for i in ids])
        return {"done": len(ids)}

    def tidy_away(self, ids):
        """Met à la corbeille des images sans intérêt. Ce n'est pas une correction : TriCam n'en apprend rien."""
        return self.trash(ids, lesson=False)

    def stats(self):
        cfg = self.settings()
        resumes = None
        if cfg["scan_minutes"] and not notify.in_hours(cfg["scan_hours"]):
            resumes = notify.next_start(cfg["scan_hours"])
        return {**self._cached("stats", self._stats), "scan": {**self.state, "resumes": resumes, "halted": self.halted(),
                                                                    "stopping": self.state["running"] and self.stop_event.is_set()},
                "video_support": video.av is not None,
                "task": dict(self.task) if self.task else None, "jobs": list(self._jobs)}

    @staticmethod
    def _distinct(db, column):
        """Valeurs différentes d'une colonne indexée, triées : saute de l'une à l'autre au lieu de lire toutes les images."""
        return [r[0] for r in db.execute(
            f"""WITH RECURSIVE t(v) AS (SELECT MIN({column}) FROM images UNION ALL
            SELECT (SELECT MIN({column}) FROM images WHERE {column}>v) FROM t WHERE v IS NOT NULL) SELECT v FROM t WHERE v IS NOT NULL""")]

    def _stats(self):
        where, args = self._visible("1", [])
        with self._read() as db:
            rows = db.execute(
                f"""SELECT CASE trashed WHEN 1 THEN 'trash' ELSE kind END t, SUM(n) n, SUM(b) b FROM
                (SELECT trashed, kind, COUNT(*) n, SUM(size) b FROM {LIGHT} WHERE {where} GROUP BY trashed, kind) GROUP BY t""", args).fetchall()
            cameras, folders = self._distinct(db, "camera"), self._distinct(db, "folder")[::-1]
            favorites = db.execute("SELECT COUNT(*),COALESCE(SUM(size),0) FROM images INDEXED BY by_fav WHERE fav=1 AND trashed=0 AND " + where, args).fetchone()
            waiting, again = db.execute("SELECT COUNT(*),COALESCE(SUM(known>0),0) FROM waiting").fetchone()
            listed = db.execute("SELECT value FROM settings WHERE key='listed'").fetchone()
        done = sum(r["n"] for r in rows if r["t"] != "trash") - again
        return {"tabs": {**{r["t"]: {"count": r["n"], "bytes": r["b"]} for r in rows},
                         **({"favorite": {"count": favorites[0], "bytes": favorites[1]}} if favorites[0] else {})},
                "cameras": cameras, "folders": folders,
                "refused": {"count": len(refused), "reason": refused[0][1]} if (refused := list(self._refused.values())) else None,
                "files": {"done": done, "total": done + waiting, "listed": json.loads(listed[0]) if listed else None}}

    # ---------- frise ----------
    def timeline(self, by="day", start=None, end=None):
        """Nombre de fichiers par mois, jour ou heure : analysés, en attente, illisibles ou à la corbeille."""
        return self._cached(("timeline", by, start, end), lambda: self._timeline(by, start, end))

    def _timeline(self, by, start, end):
        where, args = "taken>=? AND taken<?", (start if start is not None else -1e12, end if end is not None else 1e12)
        slot = "CAST(taken/900 AS INTEGER)"  # quart d'heure, comme pour le tableau de bord
        with self._read() as db:
            rows = db.execute(
                f"""SELECT {slot} s, CASE WHEN trashed THEN 'trash' WHEN kind='error' THEN 'error' ELSE 'done' END k, COUNT(*) n
                FROM {LIGHT} WHERE {where} GROUP BY 1,2""", args).fetchall()
            waiting = db.execute(f"SELECT {slot} s, known, COUNT(*) n FROM waiting WHERE {where} GROUP BY 1,2", args).fetchall()
        cut, out = {"month": 7, "day": 10, "hour": 13}[by], {}

        def add(at, kind, n):
            t = time.localtime(at * 900)
            key = f"{t.tm_year:04d}-{t.tm_mon:02d}-{t.tm_mday:02d}T{t.tm_hour:02d}"[:cut]
            line = out.get(key) or out.setdefault(key, {"key": key, "done": 0, "trash": 0, "error": 0, "wait": 0})
            line[kind] += n
        for r in rows:
            add(r["s"], r["k"], r["n"])
        for r in waiting:
            add(r["s"], "wait", r["n"])
            if r["known"]:
                add(r["s"], "error" if r["known"] == 2 else "done", -r["n"])
        return {"by": by, "rows": [out[k] for k in sorted(out)]}

    def period(self, start, end):
        """Détail d'une période de la frise. again : images qu'une réanalyse relirait."""
        with self._read() as db:
            kinds = dict(db.execute("SELECT CASE WHEN trashed THEN 'trash' WHEN kind='archive' THEN 'keep' ELSE kind END k, COUNT(*) FROM " + LIGHT +
                                         " WHERE taken>=? AND taken<? GROUP BY k", (start, end)).fetchall())
            waiting, known = db.execute("SELECT COUNT(*),COALESCE(SUM(known>0),0) FROM waiting WHERE taken>=? AND taken<?",
                                             (start, end)).fetchone()
            own = db.execute("SELECT COUNT(*) FROM " + LIGHT + " WHERE trashed=0 AND override IS NOT NULL AND taken>=? AND taken<?",
                                  (start, end)).fetchone()[0]
        live = sum(n for k, n in kinds.items() if k != "trash")
        return {"false": 0, "review": 0, "keep": 0, "error": 0, "trash": 0, **kinds, "wait": waiting, "own": own,
                "done": live - known, "total": live - known + waiting}

    # ---------- disposition du tableau de bord ----------
    # ---------- commande à distance ----------
    def _internal(self, name):
        with self._read() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

    def new_remote_key(self):
        """Clé de commande à distance. Seule son empreinte est gardée : elle ne peut plus être affichée ensuite."""
        key = secrets.token_urlsafe(24)
        self._set_remote(hashlib.sha256(key.encode()).hexdigest())
        return key

    def forget_remote_key(self):
        self._set_remote(None)

    def _set_remote(self, digest):
        with self.lock, self.db:
            self._write_settings({"remote": digest})

    def remote_active(self):
        return bool(self._internal("remote"))

    def is_remote_key(self, key):
        digest = self._internal("remote")
        return bool(digest) and secrets.compare_digest(digest, hashlib.sha256(key.encode()).hexdigest())

    def halted(self):
        """L'analyse automatique a-t-elle été arrêtée à distance ? Vrai aussi après un redémarrage."""
        return bool(self._internal("halted"))

    def set_halted(self, value):
        with self.lock, self.db:
            self._write_settings({"halted": value})

    # ---------- redémarrage ----------
    def before_restart(self):
        """Note où en est l'analyse : un arrêt voulu le reste, et une analyse demandée à la main reprend."""
        running = self.state["running"] and not self.state["quick"] and not self.stop_event.is_set()
        ended = None if running or self.state["paused"] else self.state["finished_at"]
        with self.lock, self.db:
            self._write_settings({"resume": {"finished_at": ended, "forced": running and self._forced}})

    def after_restart(self):
        """Reprend cet état. Renvoie True si une analyse demandée à la main est à relancer."""
        kept = self._internal("resume")
        if not kept:
            return False
        with self.lock, self.db:
            self.db.execute("DELETE FROM settings WHERE key='resume'")
        self.state["finished_at"] = kept["finished_at"]
        return kept["forced"]

    def wait_quiet(self, seconds=30):
        """Attend la fin de l'analyse et des déplacements de fichiers en cours. Renvoie False si c'est trop long."""
        end = time.monotonic() + seconds
        while self.state["running"] or self._claimed:
            if time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def layout(self):
        with self._read() as db:
            row = db.execute("SELECT value FROM settings WHERE key='layout'").fetchone()
        return json.loads(row[0]) if row else []

    def set_layout(self, blocks):
        with self.lock, self.db:
            self._write_settings({"layout": blocks})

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
        kept = f"{where} AND kind IN ('keep','archive')"  # une image archivée reste une détection juste
        with self._read() as db:
            # Regrouper par quart d'heure évite de convertir la date de chaque image (tous les fuseaux
            # horaires sont décalés d'un multiple de 15 minutes).
            slots = db.execute(
                f"""SELECT CAST(taken/900 AS INTEGER) slot, CASE kind WHEN 'archive' THEN 'keep' ELSE kind END kind, camera, COUNT(*) n, SUM(size) b FROM {LIGHT} c
                WHERE {where} AND kind IN ('false','review','keep','archive') GROUP BY slot,c.kind,camera""", args).fetchall()
            # Une image peut montrer plusieurs sujets : elle compte alors dans chacun.
            groups = [g for g in GROUP_COLUMNS if cfg[g]]
            limits = self.limits(cfg)
            counts = db.execute(f"SELECT {','.join(f'COALESCE(SUM({g}>=?),0)' for g in groups)} FROM {LIGHT} "
                                     f"WHERE {kept}", (*(limits[g][1] for g in groups), *args)).fetchone()
            subjects = dict(zip(groups, counts))
            latest = [dict(r) for r in db.execute(
                f"""SELECT id,path,taken,media FROM images WHERE {where} AND kind='keep' AND trashed=0
                ORDER BY taken DESC,id DESC LIMIT 6""", args)]
            freed_rows = db.execute(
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
        with self._read() as db:
            return db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()

    def _row(self, image_id):
        """Comme `get`, mais voit aussi l'écriture en cours ; à appeler avec le verrou."""
        return self.db.execute("SELECT * FROM images WHERE id=?", (image_id,)).fetchone()

    def file_of(self, row):
        return self._file(row["trash_path"] if row["trashed_at"] else row["path"])

    def poster(self, row):
        """Image d'une vidéo au moment de la meilleure détection."""
        out = io.BytesIO()
        video.frame_at(self.file_of(row), row["moment"] or 0).save(out, "JPEG", quality=85)
        return out.getvalue()

    def thumbnail(self, image_id):
        """Vignette d'une image, refaite d'après le fichier si elle manque (après l'import d'une sauvegarde). Lève OSError sinon."""
        row = self.get(image_id)
        if not row:
            raise FileNotFoundError(errno.ENOENT, "image inconnue")
        path = self.thumbs / f"{row['id']}.jpg"  # numéro lu dans la base, jamais celui de la demande
        if path.is_file():
            return path
        if row["error"]:
            raise FileNotFoundError(errno.ENOENT, "vignette introuvable")
        with self._thumbing:
            if not path.is_file():
                part = path.with_suffix(f".{secrets.token_hex(4)}.part")
                try:
                    # Fichier lu d'un coup puis refermé : resté ouvert, il ne pourrait pas partir à la corbeille.
                    data = self.poster(row) if row["media"] == "video" else self.file_of(row).read_bytes()
                    with Image.open(io.BytesIO(data)) as im:
                        im.draft("RGB", (800, 600))  # un JPEG se lit alors directement en petit
                        im = im.convert("RGB")
                        im.thumbnail((400, 300))
                        im.save(part, "JPEG", quality=72)
                    os.replace(part, path)
                except (ValueError, SyntaxError) as exc:
                    raise OSError(errno.EIO, str(exc)) from None
                finally:
                    part.unlink(missing_ok=True)
        return path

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
    def set_override(self, ids, value, later=False):
        """later : l'ajustement des seuils se fait en arrière-plan ; renvoie alors son numéro."""
        with self.lock, self.db:
            self.db.executemany("UPDATE images SET override=? WHERE id=?", [(value, i) for i in ids])
            for i in ids:
                row = self._row(i)
                if row:
                    self._remember(row, None if value is None else value == "keep")
        label = {"keep": "Classement en « à conserver »", "false": "Classement en « faux positif »"}
        if ids:
            self.log_event("classify", label.get(value, "Classement automatique rétabli"), len(ids))
        self._acted = time.monotonic()
        return self.adjust_later() if later else self._corrected()

    def archive(self, ids, value=True):
        """Range des images « à conserver » dans les archives, ou les en ressort. Les fichiers ne bougent pas."""
        with self.lock, self.db:
            todo = [i for i in ids if (r := self._row(i)) and not r["trashed_at"] and r["kind"] == ("keep" if value else "archive")]
            self.db.executemany("UPDATE images SET override=? WHERE id=?", [("archive" if value else "keep", i) for i in todo])
        if todo:
            self._acted = time.monotonic()
            self.log_event("classify", "Images archivées" if value else "Images sorties des archives", len(todo))
        return {"done": len(todo)}

    def set_favorite(self, ids, value=True):
        with self.lock, self.db:
            self.db.executemany("UPDATE images SET fav=? WHERE id=?", [(1 if value else None, i) for i in ids])
        self._acted = time.monotonic()
        return {"done": len(ids)}

    def favorites(self, ids=None):
        """Favoris hors corbeille, parmi `ids` s'il est donné."""
        with self._read() as db:
            found = {r[0] for r in db.execute("SELECT id FROM images WHERE fav=1 AND trashed=0")}
        return found if ids is None else found.intersection(ids)

    def _free_name(self, rel, image_id):
        base, rel = self._locate(rel)
        target = base / TRASH / rel
        if os.path.lexists(target):
            target = target.with_name(f"{target.stem}~{image_id}{target.suffix}")
        if os.path.lexists(target):
            raise FileExistsError(errno.EEXIST, "nom déjà pris dans la corbeille")
        return target

    def _move(self, rows, plan, record):
        """Déplace les fichiers d'un lot, plusieurs à la fois, sans bloquer la base. Renvoie (lignes déplacées, erreurs).

        plan(ligne) renvoie (source, cible, chemin dans la corbeille) ; record(ligne, chemin) note le résultat.
        Le projet est écrit avant les déplacements : après une coupure, `_recover` sait où en étaient les fichiers.
        """
        def attempt(work):
            def run(x):
                try:
                    return work(x)
                except OSError as exc:
                    return exc
            return run

        def prepare(r):
            source, target, path = plan(r)
            target.parent.mkdir(parents=True, exist_ok=True)
            return source, target, path
        key, errors = f"moving:{secrets.token_hex(6)}", []
        try:
            with self._folders_lock, ThreadPoolExecutor(MOVERS) as pool:
                plans = list(zip(rows, pool.map(attempt(prepare), rows)))
                errors += [failure(r["path"], p) for r, p in plans if isinstance(p, OSError)]
                plans = [(r, p) for r, p in plans if not isinstance(p, OSError)]
                if not plans:
                    return [], errors
                with self.lock, self.db:
                    self._write_settings({key: [[r["id"], p[2]] for r, p in plans]})
                results = list(pool.map(attempt(lambda x: os.rename(x[1][0], x[1][1])), plans))
            moved = [(r, p) for (r, p), result in zip(plans, results) if result is None]
            errors += [failure(r["path"], e) for (r, _), e in zip(plans, results) if e is not None]
            with self.lock, self.db:
                for r, p in moved:
                    record(r, p[2])
                self.db.execute("DELETE FROM settings WHERE key=?", (key,))
            return [r for r, _ in moved], errors
        finally:
            with self.lock:
                self._claimed.difference_update(r["id"] for r in rows)

    def _claim(self, ids, trashed):
        """Réserve les images d'un lot : deux actions ne déplacent jamais le même fichier."""
        with self.lock:
            rows = [r for i in dict.fromkeys(ids) if i not in self._claimed and (r := self._row(i)) and bool(r["trashed_at"]) == trashed]
            self._claimed.update(r["id"] for r in rows)
        return rows

    def _recover(self):
        """Au démarrage : reprend les lots interrompus par un arrêt brutal."""
        self._broken = {r["key"]: json.loads(r["value"]) for r in
                        self.db.execute("SELECT * FROM settings WHERE key LIKE 'moving:%'").fetchall()}
        if self._broken:
            self._claimed.update(i for plan in self._broken.values() for i, _ in plan)
            self._worker.submit(self._repair)

    def _repair(self):
        """Note la place réelle des fichiers d'un lot interrompu. Si leur partage est absent, ce sera à la prochaine analyse."""
        with self._folders_lock:
            for key, plan in list(self._broken.items()):
                with self.lock:
                    rows = [(r, path) for i, path in plan if (r := self._row(i))]
                if not all((root / TRASH).is_dir() for root in {self._locate(path)[0] for _, path in rows}):
                    continue
                places = [(r["id"], path, os.path.lexists(self._file(path)), os.path.lexists(self._file(r["path"])), r["trashed_at"])
                          for r, path in rows]
                with self.lock, self.db:
                    for i, path, there, here, trashed in places:
                        if there and not here and not trashed:
                            self.db.execute("UPDATE images SET trashed_at=?,trash_path=? WHERE id=?", (time.time(), path, i))
                        elif here and not there and trashed:
                            self.db.execute("UPDATE images SET trashed_at=NULL,trash_path=NULL,override=CASE WHEN error IS NULL THEN 'keep' ELSE override END WHERE id=?", (i,))
                    self.db.execute("DELETE FROM settings WHERE key=?", (key,))
                    self._claimed.difference_update(i for i, _ in plan)
                del self._broken[key]

    def trash(self, ids, auto=False, quiet=False, lesson=True):
        """Déplace des images dans la corbeille, sur le même partage. quiet : sans barre d'avancement.

        lesson=False : images justes mais sans intérêt (voir tidy_away) ; les seuils et les exemples n'en tiennent pas compte.
        """
        done, size, errors = 0, 0, []

        def plan(r):
            source = self._file(r["path"])
            st = source.stat()
            if st.st_size != r["size"] or abs(st.st_mtime - r["mtime"]) >= 2:
                raise OSError(errno.ESTALE, "fichier modifié depuis son analyse")
            target = self._free_name(r["path"], r["id"])
            prefix = r["path"].partition("/")[0] + "/" if r["path"].startswith(EXTRA) else ""
            return source, target, prefix + target.relative_to(self._locate(r["path"])[0]).as_posix()

        def record(r, path):
            if not lesson:
                self.db.execute("UPDATE images SET useful=2 WHERE id=?", (r["id"],))
                if not r["error"] and r["override"] in (None, "archive"):  # même choix que dans learn
                    self.db.execute("INSERT OR REPLACE INTO tidied SELECT path,source,camera,taken,person,vehicle,animal FROM images WHERE id=?", (r["id"],))
            elif not auto and r["kind"] in ("keep", "review"):
                self._remember(r, False)
            self.db.execute("UPDATE images SET trashed_at=?,trash_path=? WHERE id=?", (time.time(), path, r["id"]))
            self.db.execute("DELETE FROM waiting WHERE path=?", (r["path"],))
        for part in self._each("Mise à la corbeille", ids, quiet):
            moved, failed = self._move(self._claim(part, False), plan, record)
            done, size, errors = done + len(moved), size + sum(r["size"] for r in moved), errors + failed
        self._log_action("trash", "Mise à la corbeille" + (" automatique" if auto else "" if lesson else " par le ménage"), done, size, errors)
        return {"done": done, "errors": errors[:20], "failed": len(errors), "adjusted": [] if auto or not lesson else self._corrected()}

    def restore(self, ids):
        """Remet des images à leur place et les protège d'une nouvelle mise en corbeille automatique."""
        done, size, errors, left = 0, 0, [], set()

        def plan(r):
            target = self._file(r["path"])
            if os.path.lexists(target):
                raise FileExistsError(errno.EEXIST, "un fichier du même nom existe déjà")
            return self._file(r["trash_path"]), target, r["trash_path"]

        def record(r, _):
            self._returned.add(r["id"])
            if r["useful"] == 2:  # retirée par le ménage : elle reprend sa place exacte, et n'y est plus proposée
                self.db.execute("DELETE FROM tidied WHERE path=?", (r["path"],))
                self.db.execute("UPDATE images SET trashed_at=NULL,trash_path=NULL,useful=1 WHERE id=?", (r["id"],))
                return
            self._remember(r, None)  # la restauration annule la correction
            self.db.execute("UPDATE images SET trashed_at=NULL,trash_path=NULL,spared=error IS NOT NULL,"
                            "override=CASE WHEN error IS NULL THEN 'keep' ELSE override END WHERE id=?", (r["id"],))
        for part in self._each("Restauration", ids):
            moved, failed = self._move(self._claim(part, True), plan, record)
            left |= {self._file(r["trash_path"]).parent for r in moved}
            done, size, errors = done + len(moved), size + sum(r["size"] for r in moved), errors + failed
        self._log_action("restore", "Restauration", done, size, errors)
        self._prune_trash(left)
        return {"done": done, "errors": errors[:20], "failed": len(errors), "adjusted": self._corrected()}

    def purge(self, ids=None, older_than=None, auto=False):
        """Supprime définitivement des images qui sont déjà dans la corbeille."""
        with self._read() as db:
            rows = db.execute("SELECT id,trashed_at FROM images WHERE trashed_at IS NOT NULL").fetchall()
        wanted = None if ids is None else set(ids)
        done, errors, freed, left = 0, [], {}, set()
        chosen = [r["id"] for r in rows if (wanted is None or r["id"] in wanted)
                  and (not older_than or r["trashed_at"] <= older_than)]

        def erase(r):
            """Renvoie l'espace libéré, ou l'erreur."""
            try:
                self._file(r["trash_path"]).unlink()
                return r["size"]
            except FileNotFoundError:  # déjà effacé hors de TriCam : aucun espace libéré ici
                return 0
            except OSError as exc:
                return exc
        with ThreadPoolExecutor(MOVERS) as pool:
            for part in self._each("Suppression définitive", chosen):
                claimed = self._claim(part, True)
                try:
                    # Un partage démonté ne doit pas passer pour une suppression réussie.
                    bins = {b: b.is_dir() for b in {self._locate(r["trash_path"])[0] / TRASH for r in claimed}}
                    away = [r for r in claimed if not bins[self._locate(r["trash_path"])[0] / TRASH]]
                    errors += [failure(r["trash_path"], OSError(errno.ENOTDIR, "corbeille inaccessible")) for r in away]
                    ready = [r for r in claimed if r not in away] if away else claimed
                    sizes = list(pool.map(erase, ready))
                    self._forget([r["id"] for r, n in zip(ready, sizes) if not isinstance(n, OSError)], trashed=True)
                finally:
                    with self.lock:
                        self._claimed.difference_update(r["id"] for r in claimed)
                for r, n in zip(ready, sizes):
                    if isinstance(n, OSError):
                        errors.append(failure(r["trash_path"], n))
                        continue
                    done += 1
                    left.add(self._file(r["trash_path"]).parent)
                    if n:
                        who = (r["camera"], r["source"])
                        count, total = freed.get(who, (0, 0))
                        freed[who] = (count + 1, total + n)
        with self.lock, self.db:
            self.db.executemany("INSERT INTO freed(at,camera,source,count,bytes) VALUES(?,?,?,?,?)",
                                [(time.time(), *who, n, b) for who, (n, b) in freed.items()])
        self._log_action("purge", "Suppression définitive" + (" automatique" if auto else ""), done,
                         sum(b for _, b in freed.values()), errors)
        self._prune_trash(left)
        return {"done": done, "errors": errors[:20], "failed": len(errors)}

    def _prune_trash(self, folders):
        """Retire de la corbeille les dossiers que l'on vient de vider, et leurs parents s'ils le sont aussi."""
        with self._folders_lock:
            for folder in sorted(folders, key=lambda f: -len(f.parts)):
                while TRASH in folder.parts:
                    try:
                        os.rmdir(folder)  # échoue, sans dommage, si le dossier n'est pas vide
                    except FileNotFoundError:
                        pass
                    except OSError:
                        break
                    folder = folder.parent
