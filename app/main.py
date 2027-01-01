import asyncio
import logging
import os
import re
import signal
import threading
import time
from contextlib import aclosing, asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Body, FastAPI, HTTPException, Path as PathParam, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from . import backup as backups_module, dlink, health as health_module, live, notify, onvif, system, updates, watch
from .accounts import COOKIE, SESSION_DAYS, Accounts
from .library import Library, failure

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
system.limit_memory()  # avant la création des premières tâches
BASE = Path(__file__).parent
library = Library(os.getenv("TRICAM_IMAGES", "/images"), os.getenv("TRICAM_DATA", "/data"),
                  os.getenv("TRICAM_MODELS", "/models"), os.getenv("TRICAM_SOURCES", "/sources"))
STACK = os.getenv("TRICAM_USER", "admin"), os.getenv("TRICAM_PASSWORD", "")
accounts = Accounts(library, *STACK)
backups = backups_module.Backups(library)
monitor = health_module.Health(library)
lookout = watch.Guard(library)
direct = live.Live(library.settings, lookout.view)
library.watched = direct.watched  # l'analyse laisse le réseau aux caméras regardées

Tab = Literal["false", "review", "keep", "archive", "favorite", "suggest", "tidy-keep", "tidy-archive", "error", "trash"]
Subject = Literal["person", "people", "vehicle", "animal", "none"]


def check_updates():
    result = updates.check()
    label = f"Version {result['latest']} disponible"
    if result["update"] and not library.has_event(label):
        library.log_event("system", label)
    return result


def start_scan(quick=False, forced=False):
    if library.state["running"] and (quick or not library.state["quick"]):
        return False

    def work():
        # Une recherche rapide en cours se termine d'elle-même : on attend son tour.
        while not library.scan(quick, forced) and not quick and library.state["quick"]:
            time.sleep(1)

    threading.Thread(target=work, daemon=True).start()
    return True


def tidying():
    if not library.state["running"]:
        threading.Thread(target=library.tidy, daemon=True).start()


def start_urgent():
    """Analyse la période demandée : par l'analyse en cours s'il y en a une, sinon par une analyse à part."""
    def work():
        while library._urgent:
            if not library.scan(urgent=True):
                time.sleep(1)

    threading.Thread(target=work, daemon=True).start()


class Pause:
    """Import d'une sauvegarde : plus rien ne doit toucher à la base pendant son remplacement."""
    on, busy = False, 0


class Restart:
    """TriCam repart à neuf sans que le conteneur s'arrête : toute sa mémoire est rendue au système."""
    asked, high = False, 0


def busy():
    """Ce qu'un redémarrage couperait, ou None."""
    if Pause.on or backups.running.locked():
        return "Une sauvegarde est en cours. Réessayez quand elle sera terminée."
    if library.task or library._claimed or library._moving:
        return "Des fichiers sont en cours de déplacement. Réessayez dans un instant."
    return None


def restart(reason):
    Restart.asked = True
    try:
        library.log_event("system", "Redémarrage de TriCam", detail=reason)
        library.before_restart()
    except Exception:  # base occupée ou disque plein : on pourra réessayer
        Restart.asked = False
        raise
    signal.raise_signal(signal.SIGTERM)  # arrêt habituel du serveur ; `lifespan` le relance à la fin


def plan_restart(cfg):
    """Redémarrage automatique, quand personne ne se sert de TriCam."""
    used = system.memory()
    # Un pic de quelques secondes ne compte pas : il faut trois mesures de suite.
    Restart.high = Restart.high + 1 if used and cfg["restart_memory"] and sum(used) > cfg["restart_memory"] * 1_000_000 else 0
    reason = system.restart_due(cfg, time.time(), system.STARTED, sum(used) if used and Restart.high >= 3 else None)
    if not reason or Restart.asked or busy() or direct.watched() or time.monotonic() - library.touched < 120:
        return False
    restart(reason)
    return True


async def scheduler():
    while True:
        try:
            await planned()
        except Exception:  # base remplacée au même moment, partage coupé...
            logging.getLogger("tricam").exception("Tâche planifiée interrompue")
        await asyncio.sleep(20)


async def measures():
    """Mesures régulières. Leur propre retard dit si TriCam répond vite."""
    while True:
        begun = time.monotonic()
        await asyncio.sleep(health_module.EVERY)
        late = time.monotonic() - begun - health_module.EVERY
        if Pause.on:
            continue
        try:
            await asyncio.to_thread(monitor.sample, late)
        except Exception:  # base remplacée au même moment, disque plein...
            logging.getLogger("tricam").exception("Mesure impossible")


async def planned():
    watched = tidied = trimmed = 0
    worked = False
    while not Pause.on:
        if await asyncio.to_thread(backups.due):
            threading.Thread(target=backups.run, args=(True,), daemon=True).start()
        cfg = await asyncio.to_thread(library.settings)
        if cfg["update_check"] and updates.due():
            asyncio.create_task(asyncio.to_thread(check_updates))
            updates.state["checked_at"] = time.time()  # évite un second lancement en parallèle
        minutes = cfg["scan_minutes"]
        if await asyncio.to_thread(plan_restart, cfg):
            return
        await asyncio.to_thread(library.rest, bool(lookout.watchers))
        state, now = library.state, time.time()
        if (state["running"] or worked) and now - trimmed >= 60:  # pendant l'analyse, et une fois juste après
            trimmed, worked = now, state["running"]
            await asyncio.to_thread(system.release_memory)
        last = state["finished_at"]
        if state["running"] or direct.watched() or await asyncio.to_thread(library.halted):
            pass
        elif minutes > 0 and notify.in_hours(cfg["scan_hours"]) and (
                last is None or state["paused"] or now - last >= minutes * 60):
            start_scan()
        elif cfg["watch_minutes"] and now - watched >= cfg["watch_minutes"] * 60 and any(a["enabled"] and a["subjects"] for a in cfg["alerts"]):
            # Les alertes demandent de voir vite les nouveaux fichiers, même hors des plages d'analyse.
            watched = now
            start_scan(quick=True)
        elif now - tidied >= 300:  # images vides restées en place : partage coupé, case cochée hors analyse...
            tidied = now
            tidying()
        await asyncio.sleep(20)


def end_live_on_exit():
    """Le serveur attend la fin des connexions avant de s'arrêter : le direct doit donc se couper dès le signal."""
    if threading.current_thread() is not threading.main_thread():
        return
    for number in (signal.SIGTERM, signal.SIGINT):
        before = signal.getsignal(number)
        if callable(before):
            def closing(n, frame, before=before):
                direct.halt()
                before(n, frame)
            signal.signal(number, closing)


@asynccontextmanager
async def lifespan(_):
    end_live_on_exit()
    library.log_event("system", "TriCam démarré", detail=f"Version {updates.__version__}")
    if await asyncio.to_thread(library.after_restart):
        start_scan(forced=True)
    tasks = [asyncio.create_task(scheduler()), asyncio.create_task(measures())]
    await asyncio.to_thread(lookout.refresh)
    yield
    for task in tasks:
        task.cancel()
    direct.close()
    await asyncio.to_thread(lookout.close)
    library._closing = True  # une action groupée s'arrête au lot en cours : le reste ne bouge pas
    library.stop_event.set()
    if Restart.asked:
        await asyncio.to_thread(library.wait_quiet)
        system.start_again()


app = FastAPI(title="TriCam", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# Recommandations de l'ANSSI côté navigateur : tout est interdit, sauf les fichiers de TriCam lui-même.
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; media-src 'self'; "
                               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


@app.middleware("http")
async def protect(request: Request, call_next):
    response = await guard(request, call_next)
    response.headers.update(SECURITY_HEADERS)
    return response


# Le logo, déjà public sur GitHub : un gestionnaire de mots de passe le demande sans être connecté.
ICONS = ("/favicon.ico", "/favicon.png", "/logo.svg")
REMOTE = tuple(f"/api/remote/{a}" for a in ("start", "stop", "state", "backup", "backup-date", "backup-state"))


class HideKey(logging.Filter):
    """Le journal du serveur web note chaque adresse : la clé n'y figure pas."""
    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(a.split("?")[0] if isinstance(a, str) and a.startswith("/api/remote/") else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(HideKey())


# La page de connexion et ce qu'il lui faut pour s'afficher. Tout le reste demande un compte.
PUBLIC = ("/health", *ICONS, *REMOTE, "/api/login", "/login.js", "/theme.js", "/en.js", "/ui.js", "/style.css", "/themes.css")
# Ce qu'un compte « utilisateur » peut faire en plus de regarder : trier, lancer l'analyse, orienter une caméra, gérer son profil.
ALLOWED = re.compile(r"/api/(override|trash|archive|favorite|decline|spare|restore|scan|scan/stop|period/scan|share/[^/]+/\d+"
                     r"|live/[^/]+/(move|stop|presets)|me|me/password|me/photo|logout)")
ADMIN_ONLY = re.compile(r"/api/(accounts|folders|remote-key|backup|system|restart|health)\b")


def app_or_tool(request):
    """L'application Android et les scripts s'identifient par l'en-tête Basic ; un navigateur, par la page de connexion."""
    agent = request.headers.get("user-agent", "")
    return "Mozilla/" not in agent or "; wv)" in agent


def address(request):
    return request.client.host if request.client else "?"


async def identify(request):
    """Compte de cette demande, ou None. request.state.session dit si elle vient de la page de connexion."""
    token = request.cookies.get(COOKIE, "")
    if account := accounts.by_session(token):
        request.state.session = token
        if accounts.aging(token):
            await asyncio.to_thread(accounts.prolong, token)
        return account
    given = request.headers.get("authorization", "")
    if not given or not app_or_tool(request):
        return None
    account = accounts.basic_known(given) or await asyncio.to_thread(accounts.by_basic, given, address(request))
    if not account:  # mauvais mot de passe : on ralentit les essais
        logging.getLogger("tricam").warning("Connexion refusée depuis %s", address(request))
        await asyncio.sleep(1)
    return account


def still_known(request):
    """Le compte existe toujours et sa session n'a pas été fermée depuis le début de la demande."""
    if request.state.account is None:
        return accounts.open
    if request.state.session:
        return accounts.by_session(request.state.session) is not None
    return accounts.basic_known(request.headers.get("authorization", "")) is not None


def refuse(request):
    headers = {"Cache-Control": "no-store"}
    if app_or_tool(request):
        headers["WWW-Authenticate"] = 'Basic realm="TriCam", charset="UTF-8"'
    if request.method == "GET" and request.url.path in ("/", "/index.html"):
        return Response((BASE / "static" / "login.html").read_bytes(), 401, headers, "text/html; charset=utf-8")
    return JSONResponse({"detail": "Connectez-vous pour continuer."}, 401, headers)


async def guard(request: Request, call_next):
    path = request.url.path
    if Pause.on and path != "/health":
        wait = "TriCam importe une sauvegarde. Réessayez dans un instant."
        if path == "/":
            return Response(wait, 503, {"Refresh": "3"}, "text/plain; charset=utf-8")
        return JSONResponse({"detail": wait}, 503)
    request.state.account, request.state.session = None, ""
    length = request.headers.get("content-length", "")
    if path == "/api/login" and (not length.isdigit() or int(length) > 4096):  # personne n'est encore identifié
        return Response(status_code=413)
    # La commande à distance a sa propre clé : le mot de passe de TriCam n'a pas à être confié à Jeedom.
    if not accounts.open and path not in PUBLIC:
        account = request.state.account = await identify(request)
        if not account:
            return refuse(request)
        if account["role"] != "admin" and (
                ADMIN_ONLY.match(path) or request.method not in ("GET", "HEAD") and not ALLOWED.fullmatch(path)
                or request.method == "DELETE" and path != "/api/me/photo"):
            return JSONResponse({"detail": "Seul un administrateur peut faire cela."}, 403)
    # Empêche un autre site ouvert dans le navigateur de déclencher une action.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-tricam") != "1":
        return Response("En-tête X-TriCam manquant", status_code=403)
    # Une vraie action, et non un rafraîchissement automatique : l'analyse laisse la place un instant.
    if request.method != "GET" or request.url.path == "/api/images" and "auto" not in request.query_params:
        library.touched = time.monotonic()
    Pause.busy += 1
    try:
        response = await call_next(request)
    finally:
        Pause.busy -= 1
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


class Selection(BaseModel):
    """Des identifiants précis, ou tout un onglet filtré avec le nombre d'images attendu."""
    ids: list[int] | None = None
    tab: Tab | None = None
    camera: str | None = None
    folder: str | None = None
    media: Literal["image", "video"] | None = None
    subject: Subject | None = None
    why: int = 0  # motifs de ménage exigés (voir clutter.py)
    older: int = 180
    expected: int | None = None
    shown: str | None = None  # jeton de la liste affichée
    background: bool = False  # répondre tout de suite ; le résultat arrive dans /api/stats
    tidy: bool = False  # ménage : images justes mais sans intérêt, dont il ne faut rien apprendre
    favorites: bool = False  # mettre aussi les favoris choisis à la corbeille


class Archive(Selection):
    value: bool = True


class Favorite(BaseModel):
    ids: list[int]
    value: bool = True


class Override(BaseModel):
    ids: list[int]
    value: Literal["keep", "false"] | None
    background: bool = False


HOUR = r"^([01]\d|2[0-3]):[0-5]\d$"


class Slot(BaseModel):
    start: str = Field(alias="from", pattern=HOUR)
    to: str = Field(pattern=HOUR)


class Alert(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9]{1,20}$")
    name: str = Field(min_length=1, max_length=40)
    enabled: bool = True
    kind: Literal["jeedom_scenario", "jeedom_cmd", "ntfy", "webhook"]
    url: str = Field(pattern=r"^https?://[^\s]+$", max_length=500)
    key: str = Field("", max_length=300)
    keep_key: bool = False
    target: str = Field("", pattern=r"^\d*$", max_length=10)
    subjects: list[Literal["person", "animal", "vehicle"]]
    backup: bool = False  # prévenir aussi à la fin d'une sauvegarde
    cameras: list[str] = []
    start: str = Field("00:00", alias="from", pattern=HOUR)
    to: str = Field("00:00", pattern=HOUR)
    pause: int = Field(5, ge=0, le=1440)

    @model_validator(mode="after")
    def useful(self):
        if not self.subjects and not self.backup:
            raise ValueError("Une alerte doit avoir au moins un sujet.")
        return self


class LiveCamera(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9]{1,20}$")
    on: bool = True  # désactivée, elle garde ses réglages mais n'est plus jamais contactée
    name: str = Field(min_length=1, max_length=40)
    url: str = Field(pattern=r"(?i)^(rtsps?|https?|rtmp)://[^\s]+$", max_length=500)
    user: str = Field("", max_length=100)
    key: str = Field("", max_length=200)
    keep_key: bool = False
    onvif: str = Field("", max_length=300)  # vide : caméra lue seulement par son flux
    profile: str = Field("", max_length=100)
    steer: Literal["", "onvif", "dlink"] = ""
    low_url: str = Field("", pattern=r"(?i)^\s*((rtsps?|https?|rtmp)://[^\s]+)?\s*$", max_length=500)
    watch: bool = False
    trigger: Literal["image", "camera"] = "image"
    camera: str = Field("", max_length=60)  # caméra des fichiers dont elle reprend le nom, les zones et les seuils


class OnvifCamera(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9]{1,20}$")
    onvif: str = Field(min_length=1, max_length=300)
    user: str = Field("", max_length=100)
    key: str = Field("", max_length=200)
    keep_key: bool = False


class Move(BaseModel):
    pan: float = Field(0, ge=-1, le=1)
    tilt: float = Field(0, ge=-1, le=1)
    zoom: float = Field(0, ge=-1, le=1)


class Settings(BaseModel):
    model: str
    deep: bool
    threads: int = Field(0, ge=0, le=64)
    low: float = Field(ge=0.05, le=0.95)
    high: float = Field(ge=0.05, le=0.95)
    person: bool
    vehicle: bool
    animal: bool
    neighbour_seconds: int = Field(ge=0, le=600)
    min_size: float = Field(0.08, ge=0, le=0.3)
    scan_minutes: int = Field(ge=0, le=10080)
    auto_trash: bool
    trash_empty: bool = False
    trash_unreadable: bool = False
    read_ahead: int = Field(4, ge=1, le=32)
    restart_days: int = Field(0, ge=0, le=30)
    restart_at: str = Field("04:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    restart_memory: int = Field(0, ge=0, le=64000)
    retention_days: int = Field(ge=0, le=3650)
    update_check: bool = True
    theme: Literal["auto", "clair", "sombre", "sable", "lavande", "ocean", "braise", "contraste"] = "auto"
    thumb_size: Literal["small", "normal", "large"] = "normal"
    split_days: bool = True
    similar: bool = True
    similar_seconds: int = Field(10, ge=1, le=60)
    scan_hours: list[Slot] = Field([], max_length=6)
    engine: Literal["auto", "cpu", "intel"] = "auto"
    videos: bool = True
    folders: list[str] = Field([], max_length=20)
    watch_minutes: int = Field(2, ge=0, le=60)
    alerts: list[Alert] = Field([], max_length=20)
    live: list[LiveCamera] = Field([], max_length=16)
    live_mode: Literal["auto", "smooth", "light"] = "auto"
    learn: bool = True
    language: Literal["auto", "fr", "en"] = "auto"


def resolve(sel: Selection, tabs):
    if sel.ids is not None:
        return sel.ids
    if sel.tab not in tabs:
        raise HTTPException(400, "Sélection invalide")
    filters = (sel.tab, sel.camera, sel.folder, sel.media, sel.subject, *((sel.why, sel.older) if sel.tab.startswith("tidy") else ()))
    if sel.shown:  # les images arrivées depuis l'affichage de la liste ne sont pas concernées
        ids = library.listed(sel.shown, *filters)
        if ids is None:
            raise HTTPException(409, "Cette liste était trop ancienne : elle vient d'être rechargée. Recommencez.")
        return ids
    ids = library.select_ids(*filters)
    if sel.expected != len(ids):
        raise HTTPException(409, "La liste a changé entre-temps. Vérifiez-la puis recommencez.")
    return ids


@app.get("/health")
async def health():  # répond même si toutes les autres demandes attendent le partage réseau
    return {"ok": True}


@app.get("/api/system")
def system_state():
    used = system.memory()
    return {"started": system.STARTED, "memory": sum(used) if used else None, "swapped": used[1] if used else None}


@app.get("/api/health")
def health_state():
    return {**monitor.state(), "backup": backups.last(), "version": updates.__version__, "engine": library.state["engine"]}


@app.get("/api/health/history")
def health_history(hours: Literal["24", "168"] = "24"):
    return monitor.history(int(hours))


@app.post("/api/restart")
def ask_restart():
    if reason := busy():
        raise HTTPException(409, reason)
    if not Restart.asked:
        Restart.asked = True
        threading.Timer(0.5, restart, ("Demandé dans les réglages",)).start()  # laisse partir la réponse
    return {"started": system.STARTED}


@app.get("/api/stats")
def stats():
    return library.stats()


@app.get("/api/dashboard")
def dashboard(days: int = Query(30, ge=0, le=3660), camera: str | None = None):
    return {**library.dashboard(days, camera), "layout": library.layout()}


class Block(BaseModel):
    id: str = Field(pattern=r"^[a-z]{1,20}$")
    on: bool = True
    wide: bool = False


@app.put("/api/dashboard")
def put_layout(blocks: Annotated[list[Block], Body(max_length=40)]):
    library.set_layout([b.model_dump() for b in blocks])
    return library.layout()


def instants(start, end):
    """Début et fin d'une période, à l'heure de l'installation. La minute de fin est comprise."""
    try:
        a, b = start.timestamp(), end.timestamp() + 60
    except (OSError, OverflowError, ValueError):
        raise HTTPException(400, "Période incorrecte.") from None
    if a >= b:
        raise HTTPException(400, "Période incorrecte.")
    return a, b


@app.get("/api/timeline")
def timeline(by: Literal["month", "day", "hour"] = "day", start: datetime | None = None, end: datetime | None = None):
    return library.timeline(by, *(instants(start, end) if start and end else (None, None)))


@app.get("/api/period")
def period(start: datetime, end: datetime):
    return library.period(*instants(start, end))


class Period(BaseModel):
    start: datetime
    end: datetime
    everything: bool = False


@app.post("/api/period/scan")
def scan_period(body: Period):
    try:
        count = library.reanalyse(*instants(body.start, body.end), body.everything)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    start_urgent()
    return {"count": count}


@app.get("/api/events")
def events(kind: Literal["scan", "trash", "restore", "purge", "classify", "settings", "system", "alert"] | None = None,
           offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)):
    return library.events(kind, offset, limit)


@app.get("/api/version")
def version():
    return updates.info()


@app.post("/api/version/check")
def version_check():
    return check_updates()


@app.get("/api/images")
def images(tab: Tab, camera: str | None = None, folder: str | None = None, offset: int = 0, limit: int = 100,
           media: Literal["image", "video"] | None = None, subject: Subject | None = None,
           grouped: bool = False, batch: int | None = None, why: int = 0, older: int = 180):
    return library.list(tab, camera, folder, max(0, offset), min(max(1, limit), 500), media, subject, grouped, batch, why, older)


@app.get("/api/thumb/{image_id}")
def thumb(image_id: int):
    try:
        path = library.thumbnail(image_id)
    except OSError:
        raise HTTPException(404)
    # L'adresse contient la date de l'image : la vignette peut rester en cache.
    return FileResponse(path, headers={"Cache-Control": "private, max-age=604800"})


@app.get("/api/image/{image_id}")
def image(image_id: int):
    row = library.get(image_id)
    if not row or not library.file_of(row).is_file():
        raise HTTPException(404, "Fichier introuvable")
    if row["media"] == "video":
        try:
            return Response(library.poster(row), media_type="image/jpeg")
        except (OSError, ValueError):
            raise HTTPException(404, "Vidéo illisible")
    return FileResponse(library.file_of(row))


@app.get("/api/video/{image_id}")
def play(image_id: int):
    row = library.get(image_id)
    if not row or row["media"] != "video" or not library.file_of(row).is_file():
        raise HTTPException(404, "Fichier introuvable")
    try:
        path = library.playable(row)
    except (OSError, ValueError):
        raise HTTPException(422, "Vidéo illisible")
    return FileResponse(path, media_type="video/mp4", filename=f"{Path(row['path']).stem}.mp4", content_disposition_type="inline")


@app.get("/api/cameras")
def cameras():
    return library.cameras()


@app.put("/api/cameras")
def rename_cameras(names: dict[str, str]):
    return library.rename_cameras(names)


class Zones(BaseModel):
    camera: str = Field(max_length=200)
    zones: list[tuple[float, float, float, float]] = Field(max_length=20)


@app.get("/api/zones")
def get_zones(camera: str):
    return library.zone_info(camera)


@app.put("/api/street")
def put_street(body: Zones):
    try:
        return library.set_street(body.camera, body.zones)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.put("/api/zones")
def put_zones(body: Zones):
    try:
        return {"changed": library.set_zones(body.camera, body.zones)}
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/folders")
def folders(path: str = ""):
    try:
        return library.subfolders(path)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/alerts/test")
def test_alert(body: Alert):
    try:
        alert = library.with_key(body.model_dump(by_alias=True))
        language = library.settings()["language"]
        notify.send(alert, "TriCam test" if language == "en" else "Essai TriCam", time.time(), alert["subjects"], language=language)
    except ValueError as exc:
        raise HTTPException(400, f"Échec : {exc}")
    return {"ok": True}


@app.post("/api/share/{alert_id}/{image_id}")
async def share(alert_id: str, image_id: int, request: Request):
    """Envoie une image, retouchée ou non, sur le téléphone par une alerte ntfy déjà réglée."""
    alert = next((a for a in library.settings()["alerts"] if a["id"] == alert_id and a["kind"] == "ntfy"), None)
    row = library.get(image_id)
    if not alert or not row:
        raise HTTPException(404, "Image ou téléphone introuvable")
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > notify.MAX_PHOTO:
            raise HTTPException(413, "Image trop lourde (15 Mo au plus)")
    if not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(400, "Image JPEG attendue")
    try:
        await asyncio.to_thread(notify.send_photo, alert, row["camera"], row["taken"], bytes(data), library.settings()["language"])
    except ValueError as exc:
        raise HTTPException(502, f"Échec : {exc}")
    library.log_event("alert", "Image envoyée sur le téléphone", detail=f"{alert['name']} : {row['camera']}")
    return {"ok": True}


@app.get("/api/live")
def live_cameras():
    return [{"id": c["id"], "name": c["name"], "on": c["on"], "steer": c["steer"], "watch": c["watch"]} for c in library.settings()["live"]]


@app.post("/api/live/onvif")
def ask_onvif(body: OnvifCamera):
    try:
        return onvif.describe(library.with_onvif_login(body.model_dump()))
    except (ValueError, PermissionError) as exc:
        raise HTTPException(400, str(exc))


def steer(cam_id, order, *args):
    """Transmet un ordre à une caméra orientable."""
    cam = next((c for c in library.settings()["live"] if c["id"] == cam_id), None)
    if cam is None:
        raise HTTPException(404, "Caméra introuvable")
    if not cam["on"]:
        raise HTTPException(400, "Cette caméra est désactivée.")
    if not cam["steer"]:
        raise HTTPException(400, "La caméra ne propose pas cette fonction.")
    if order != "presets":
        lookout.moved(cam_id)
    try:
        return getattr(dlink if cam["steer"] == "dlink" else onvif, order)(cam, *args)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/live/{cam_id}/move")
def move_camera(cam_id: str, body: Move):
    steer(cam_id, "move", body.pan, body.tilt, body.zoom)
    return {"ok": True}


@app.post("/api/live/{cam_id}/stop")
def stop_camera(cam_id: str):
    steer(cam_id, "stop")
    return {"ok": True}


@app.get("/api/live/{cam_id}/presets")
def camera_presets(cam_id: str):
    return steer(cam_id, "presets")


@app.post("/api/live/{cam_id}/presets")
def go_to_preset(cam_id: str, token: Annotated[str, Body(embed=True, min_length=1, max_length=100)]):
    steer(cam_id, "go_to", token)
    return {"ok": True}


@app.get("/api/sightings")
def sightings():
    return {"cameras": lookout.states(), "items": library.sightings()}


@app.get("/api/sightings/{sighting_id}")
def sighting_image(sighting_id: int):
    data = library.sighting_image(sighting_id)
    if data is None:
        raise HTTPException(404, "Image introuvable")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.delete("/api/sightings")
def forget_sightings():
    library.forget_sightings()
    return {"ok": True}


@app.get("/api/live/stream")
async def live_stream(request: Request, ids: str = Query(max_length=400), large: bool = False):
    if request.headers.get("x-tricam") != "1":  # une autre page ne doit pas pouvoir faire tourner les caméras
        raise HTTPException(403, "En-tête X-TriCam manquant")
    images = direct.stream(list(dict.fromkeys(ids.split(",")))[:16], large)

    async def while_known():
        async with aclosing(images):
            async for part in images:
                if not still_known(request):  # compte supprimé, déconnecté ou mot de passe changé
                    return
                yield part
    return StreamingResponse(while_known(), media_type="application/octet-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/live/test")
def test_live(body: LiveCamera):
    try:
        return live.probe(library.with_login(body.model_dump()))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/remote/{action}")
async def remote(action: Literal["start", "stop", "state", "backup", "backup-date", "backup-state"], key: str = Query("", max_length=200)):
    """Commande depuis Jeedom ou un autre outil de domotique, qui ne sait souvent qu'appeler une adresse."""
    if not await asyncio.to_thread(library.is_remote_key, key):
        logging.getLogger("tricam").warning("Commande à distance refusée : clé incorrecte")
        await asyncio.sleep(1)
        return Response("Clé incorrecte", status_code=403)
    if action == "state":
        return Response("1" if library.state["running"] else "0", media_type="text/plain")
    if action.startswith("backup"):
        return await asyncio.to_thread(remote_backup, action)

    def act():
        library.set_halted(action == "stop")
        library.log_event("scan", "Analyse arrêtée à distance" if action == "stop" else "Analyse démarrée à distance")
        if action == "stop":
            library.stop_event.set()
        else:
            start_scan(forced=True)
    await asyncio.to_thread(act)
    return Response("OK", media_type="text/plain")


def remote_backup(action):
    last = backups.last() or {}
    if action == "backup-date":  # vide tant qu'aucune sauvegarde n'a réussi
        at = last.get("ok_at")
        return Response(f"{datetime.fromtimestamp(at):%Y-%m-%d %H:%M:%S}" if at else "", media_type="text/plain")
    if action == "backup-state":  # 1 : en cours, 2 : la dernière a échoué, 0 : rien à signaler
        failed = last and not (last["ok"] and (last.get("copy") or {"ok": True})["ok"])
        return Response("1" if backups.running.locked() else "2" if failed else "0", media_type="text/plain")
    if not backups.ready():
        return Response("Choisissez d'abord le mot de passe des sauvegardes dans TriCam.", 409, media_type="text/plain")
    start_backup()
    return Response("OK", media_type="text/plain")


@app.get("/api/remote-key")
def remote_key():
    return {"active": library.remote_active()}


@app.post("/api/remote-key")
def new_remote_key():
    key = library.new_remote_key()
    library.log_event("settings", "Commande à distance activée")
    return {"active": True, "key": key}


@app.delete("/api/remote-key")
def forget_remote_key():
    library.forget_remote_key()
    library.set_halted(False)  # sans commande à distance, plus rien ne pourrait relancer l'analyse automatique
    library.log_event("settings", "Commande à distance désactivée")
    return {"active": False}


@app.post("/api/scan")
def scan():
    library.set_halted(False)
    return {"started": start_scan(forced=True)}


@app.post("/api/scan/stop")
def stop():
    library.stop_event.set()
    return {"ok": True}


@app.post("/api/override")
def override(body: Override):
    result = library.set_override(body.ids, body.value, body.background)
    return {"done": len(body.ids), **({"job": result, "adjusted": []} if body.background else {"adjusted": result})}


@app.post("/api/trash")
def trash(sel: Selection):
    ids = resolve(sel, ("false", "review", "error", "tidy-keep", "tidy-archive"))
    move = library.tidy_away if sel.tidy or (sel.tab or "").startswith("tidy") else library.trash
    if favorites := library.favorites(ids):
        if sel.ids is None:  # « Tout mettre à la corbeille » laisse les favoris en place
            ids = [i for i in ids if i not in favorites]
        elif not sel.favorites:  # l'interface demande confirmation
            return {"done": 0, "failed": 0, "errors": [], "adjusted": [], "favorites": len(favorites)}
    return library.later(move, ids) if sel.background else move(ids)


@app.post("/api/archive")
def archive(body: Archive):
    return library.archive(resolve(body, ("keep",) if body.value else ("archive",)), body.value)


@app.post("/api/spare")
def spare(body: Favorite):
    return library.spare(body.ids, body.value)


@app.post("/api/decline")
def decline(body: Favorite):
    return library.decline(body.ids, body.value)


@app.post("/api/favorite")
def favorite(body: Favorite):
    return library.set_favorite(body.ids, body.value)


@app.post("/api/restore")
def restore(sel: Selection):
    ids = resolve(sel, ("trash",))
    return library.later(library.restore, ids) if sel.background else library.restore(ids)


@app.post("/api/purge")
def purge(sel: Selection):
    ids = resolve(sel, ("trash",))
    return library.later(library.purge, ids) if sel.background else library.purge(ids)


def public(cfg):
    """Réglages sans les clés secrètes ; « keep_key » signale qu'une clé est enregistrée."""
    return {**cfg, "alerts": [{**a, "key": "", "keep_key": bool(a["key"])} for a in cfg["alerts"]],
            "live": [{**c, "user": "", "key": "", "keep_key": bool(c["user"] or c["key"])} for c in cfg["live"]]}


@app.get("/api/corrections")
def corrections():
    return library.corrections()


@app.delete("/api/corrections")
def forget_corrections():
    library.forget_corrections()
    return library.corrections()


@app.get("/api/settings")
def get_settings(request: Request):
    cfg, me = public(library.settings()), request.state.account
    if not me or me["role"] == "admin":
        return cfg
    # Un utilisateur ne reçoit que l'apparence et les téléphones à qui il peut envoyer une image.
    return {**{k: cfg[k] for k in ("theme", "thumb_size", "split_days")}, "language": me["language"] or cfg["language"],
            "alerts": [{k: a[k] for k in ("id", "name", "kind")} for a in cfg["alerts"] if a["kind"] == "ntfy"]}


@app.put("/api/settings")
def put_settings(body: Settings):
    try:
        saved = public(library.save_settings(body.model_dump(by_alias=True)))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    direct.refresh()
    lookout.refresh()
    tidying()
    return saved


# ---------- sauvegardes ----------
Place = Literal["share", "data"]
UPLOAD = "import-recu.tricam"


class SmbCopy(BaseModel):
    on: bool = False
    address: str = Field("", max_length=300)
    user: str = Field("", max_length=200)
    key: str = Field("", max_length=200)
    keep_key: bool = False
    keep: int = Field(5, ge=1, le=60)


class BackupSettings(BaseModel):
    days: Literal[0, 1, 7, 30]
    hour: str = Field(pattern=HOUR)
    keep: int = Field(ge=1, le=60)
    place: Place
    password: str = Field("", max_length=200)
    smb: SmbCopy | None = None  # absent : inchangé


class Restore(BaseModel):
    place: Place | None = None  # absent : le fichier qui vient d'être envoyé
    name: str = Field("", max_length=60)
    password: str = Field("", max_length=200)


def start_backup():
    if not backups.running.locked():
        threading.Thread(target=backups.run, daemon=True).start()


@app.get("/api/backup")
def backup_state():
    remote = backups.remote()
    return {**backups.config(), "smb": {**remote, "key": "", "keep_key": bool(remote["key"])}, "ready": backups.ready(), "running": backups.running.locked(), "last": backups.last(),
            "next": backups.next_at(), "files": backups.files()}


@app.put("/api/backup")
def configure_backup(body: BackupSettings):
    remote = attempt(backups.with_key, body.smb.model_dump()) if body.smb else None
    attempt(backups.configure, body.model_dump(exclude={"password", "smb"}), body.password)
    if remote:
        backups.set_remote(remote)
    library.log_event("settings", "Sauvegardes réglées")
    return backup_state()


@app.post("/api/backup")
def run_backup():
    if not backups.ready():
        raise HTTPException(400, "Choisissez d'abord le mot de passe des sauvegardes.")
    start_backup()
    return {"ok": True}


@app.post("/api/backup/smb-test")
def test_smb(body: SmbCopy):
    def test():
        with backups.share(backups.with_key({**body.model_dump(), "on": True})) as share:
            share.test()
    attempt(test)
    return {"ok": True}


@app.get("/api/backup/smb")
def smb_files():
    return attempt(backups.remote_files)


@app.post("/api/backup/smb/{name}")
def fetch_smb(name: str = PathParam(pattern=backups_module.NAME.pattern + "$")):
    """Rapporte une sauvegarde du serveur Samba, à importer ensuite comme un fichier envoyé."""
    target = library.data / UPLOAD
    try:
        salt = attempt(backups.fetch, name, target)
        if salt is None:
            raise HTTPException(400, backups_module.UNREADABLE)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    return {"own": salt.hex() == backups._get("backup_key", {}).get("salt")}


@app.delete("/api/backup/smb/{name}")
def delete_smb(name: str = PathParam(pattern=backups_module.NAME.pattern + "$")):
    attempt(backups.delete_remote, name)
    library.log_event("settings", "Sauvegarde supprimée", detail=name)
    return {"ok": True}


def backup_file(place, name):
    try:
        return backups.path(place, name)
    except KeyError:
        raise HTTPException(404, "Sauvegarde introuvable")


@app.get("/api/backup/{place}/{name}")
def download_backup(place: Place, name: str):
    return FileResponse(backup_file(place, name), media_type="application/octet-stream", filename=name, headers={"Cache-Control": "no-store"})


@app.delete("/api/backup/{place}/{name}")
def delete_backup(place: Place, name: str):
    backup_file(place, name)
    try:
        backups.delete(place, name)
    except OSError as exc:
        raise HTTPException(400, failure(name, exc))
    library.log_event("settings", "Sauvegarde supprimée", detail=name)
    return {"ok": True}


@app.put("/api/backup/file")
async def receive_backup(request: Request):
    """Reçoit une sauvegarde sur le disque, sans la garder en mémoire."""
    target, size = library.data / UPLOAD, 0
    try:
        with open(target, "wb") as f:
            async for part in request.stream():
                size += len(part)
                if size > 4 << 30:
                    raise HTTPException(413, "Sauvegarde trop lourde (4 Go au plus)")
                await asyncio.to_thread(f.write, part)
        salt = backups_module.salt_of(target)
        if salt is None:
            raise HTTPException(400, backups_module.UNREADABLE)
        return {"own": salt.hex() == backups._get("backup_key", {}).get("salt")}
    except BaseException as exc:
        target.unlink(missing_ok=True)
        if isinstance(exc, OSError):
            raise HTTPException(400, failure("sauvegarde", exc)) from None
        raise


@app.post("/api/backup/restore")
def restore_backup(request: Request, body: Restore):
    path = backup_file(body.place, body.name) if body.place else library.data / UPLOAD
    if not path.is_file():
        raise HTTPException(404, "Sauvegarde introuvable")
    if not backups.running.acquire(blocking=False):
        raise HTTPException(409, "Une sauvegarde est en cours. Réessayez quand elle sera terminée.")
    try:
        try:
            ready, meta = backups.prepare(path, body.password)
        except OSError as exc:
            raise ValueError(failure(path.name, exc)) from None
        try:
            replace_base(ready)
        finally:
            ready.unlink(missing_ok=True)
        (library.data / UPLOAD).unlink(missing_ok=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    finally:
        backups.running.release()
    library.log_event("system", "Sauvegarde importée", detail=f"{datetime.fromtimestamp(meta['at']):%d/%m/%Y %H:%M}, version {meta['version']}")
    return {"images": meta["images"], "at": meta["at"]}


def replace_base(ready):
    """Arrête tout ce qui lit ou écrit la base, la remplace, puis relance."""
    global accounts
    Pause.on = True
    locks = []
    try:
        direct.close()
        lookout.close()
        library._urgent = []
        library.stop_event.set()
        for lock in (library.scan_lock, library._emptying):
            if not lock.acquire(timeout=60):
                raise ValueError("L'analyse en cours ne s'est pas arrêtée. Réessayez dans un instant.")
            locks.append(lock)
        end = time.monotonic() + 20
        while Pause.busy > 1 and time.monotonic() < end:  # les demandes en cours finissent, sauf celle-ci
            time.sleep(0.05)
        old, locks = locks, []
        try:
            backups_module.swap(library, ready)
        finally:
            for lock in old:  # remplacés par ceux de la nouvelle base
                lock.release()
        accounts = Accounts(library, *STACK)
        backups.tried = 0.0
    finally:
        for lock in locks:
            lock.release()
        library.stop_event.clear()
        direct.closing, lookout.closing, lookout.worker, lookout.watchers = False, False, None, {}
        Pause.on = False
        direct.refresh()
        lookout.refresh()


# ---------- comptes ----------
Role = Literal["admin", "user"]
Name = Annotated[str, Field(max_length=60)]
Secret = Annotated[str, Field(max_length=200)]


class Login(BaseModel):
    login: Name
    password: Secret


class NewAccount(Login):
    name: Name = ""
    role: Role = "user"


class Profile(BaseModel):
    login: Name | None = None
    name: Name | None = None
    language: Literal["fr", "en"] | None = None


class EditedAccount(BaseModel):
    login: Name | None = None
    name: Name | None = None
    role: Role | None = None
    password: Secret | None = None


class NewPassword(BaseModel):
    current: Secret
    password: Secret


def with_session(request, account, body):
    """Réponse qui ouvre une session. Le jeton est invisible pour les scripts de la page."""
    response = JSONResponse(body)
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").startswith("https")
    response.set_cookie(COOKIE, accounts.start_session(account["id"]), max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=secure)
    return response


def attempt(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except KeyError:
        raise HTTPException(404, "Compte introuvable")


@app.post("/api/login")
async def login(request: Request, body: Login):
    if accounts.blocked(body.login, address(request)):
        raise HTTPException(429, "Trop d'essais. Attendez quelques minutes.")
    account = await asyncio.to_thread(accounts.check, body.login.strip(), body.password, address(request))
    if not account:
        logging.getLogger("tricam").warning("Connexion refusée depuis %s", address(request))
        await asyncio.sleep(1)
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    return await asyncio.to_thread(with_session, request, account, {"ok": True})


@app.post("/api/logout")
def logout(request: Request):
    if request.state.session:
        accounts.end_session(request.state.session)
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE)
    return response


def mine(request):
    if not request.state.account:
        raise HTTPException(400, "Aucun compte n'est encore créé.")
    return request.state.account


@app.get("/api/me")
def me(request: Request):
    account = request.state.account
    return {"account": account and accounts.shown(account), "session": bool(request.state.session)}


@app.put("/api/me")
def edit_me(request: Request, body: Profile):
    return accounts.shown(attempt(accounts.update, mine(request)["id"], **body.model_dump()))


@app.put("/api/me/password")
async def my_password(request: Request, body: NewPassword):
    account = mine(request)
    if accounts.blocked(account["login"], address(request)):
        raise HTTPException(429, "Trop d'essais. Attendez quelques minutes.")
    if not await asyncio.to_thread(accounts.check, account["login"], body.current, address(request)):
        await asyncio.sleep(1)
        raise HTTPException(400, "Le mot de passe actuel est incorrect.")

    def change():
        attempt(accounts.set_password, account["id"], body.password)
        library.log_event("settings", "Mot de passe changé", detail=account["name"])
        # Les autres appareils sont déconnectés ; celui-ci reçoit une nouvelle session.
        return with_session(request, account, {"ok": True}) if request.state.session else JSONResponse({"ok": True})
    return await asyncio.to_thread(change)


@app.put("/api/me/photo")
async def my_photo(request: Request):
    account, data = mine(request), bytearray()
    async for part in request.stream():
        data += part
        if len(data) > 5_000_000:
            raise HTTPException(413, "Image trop lourde (5 Mo au plus)")
    return accounts.shown(await asyncio.to_thread(attempt, accounts.set_photo, account["id"], bytes(data)))


@app.delete("/api/me/photo")
def forget_my_photo(request: Request):
    return accounts.shown(attempt(accounts.set_photo, mine(request)["id"], None))


@app.get("/api/photo/{account_id}")
def account_photo(request: Request, account_id: int):
    viewer = request.state.account
    data = accounts.photo(account_id) if not viewer or viewer["role"] == "admin" or viewer["id"] == account_id else None
    if not data:
        raise HTTPException(404, "Image introuvable")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/accounts")
def list_accounts():
    return accounts.all()


@app.post("/api/accounts")
def new_account(request: Request, body: NewAccount):
    first = accounts.open
    account = attempt(accounts.create, body.login, body.name, body.role, body.password)
    library.log_event("settings", "Compte créé", detail=account["name"])
    # Le premier compte ferme TriCam aux autres : la personne qui le crée y reste connectée.
    return with_session(request, account, accounts.shown(account)) if first else accounts.shown(account)


@app.put("/api/accounts/{account_id}")
def edit_account(request: Request, account_id: int, body: EditedAccount):
    if body.password and account_id == mine(request)["id"]:
        raise HTTPException(400, "Changez votre propre mot de passe depuis votre profil.")
    if body.password:  # d'abord : un mot de passe refusé ne doit rien modifier
        attempt(accounts._password, body.password, body.login or "")
    account = attempt(accounts.update, account_id, body.login, body.name, body.role)
    if body.password:
        attempt(accounts.set_password, account_id, body.password)
    library.log_event("settings", "Compte modifié", detail=account["name"])
    return accounts.shown(account)


@app.delete("/api/accounts/{account_id}")
def delete_account(request: Request, account_id: int):
    if account_id == mine(request)["id"]:
        raise HTTPException(400, "Vous ne pouvez pas supprimer votre propre compte.")
    name = attempt(accounts.get, account_id)["name"]
    attempt(accounts.delete, account_id)
    library.log_event("settings", "Compte supprimé", detail=name)
    return {"ok": True}


app.mount("/", StaticFiles(directory=BASE / "static", html=True))
