"""Vue en direct : lit le flux d'une caméra, seulement tant que quelqu'un la regarde.

Un navigateur ne sait pas lire le RTSP. TriCam décode donc le flux et envoie des images JPEG,
toutes les caméras affichées passant par une seule connexion.
"""
import asyncio
import errno
import io
import json
import logging
import socket
import struct
import threading
import time
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

import av

log = logging.getLogger("tricam")
# Champs ajoutés après la première version de la vue en direct.
ADDED = {"on": True, "onvif": "", "profile": "", "steer": "", "low_url": "", "watch": False, "trigger": "image", "camera": ""}
PORTS = {"rtsp": 554, "rtsps": 322, "http": 80, "https": 443, "rtmp": 1935}
# Un flux ne peut pas renvoyer FFmpeg vers un fichier local ou un autre protocole.
PROTOCOLS = {"rtsp": "rtsp,rtp,rtcp,tcp,udp", "rtsps": "rtsps,rtsp,rtp,rtcp,tcp,udp,tls", "http": "http,https,tcp,tls,crypto",
             "https": "http,https,tcp,tls,crypto", "rtmp": "rtmp,tcp"}
FORMATS = "rtsp,mpjpeg,mjpeg,jpeg_pipe,hls,mpegts,mov,flv,h264,hevc,rtp,sdp"
USER_KEYS = {"user", "usr", "username", "loginuse", "login"}
PASSWORD_KEYS = {"password", "pwd", "pass", "passwd", "loginpas"}
WAIT = 8  # secondes pour se connecter, puis pour recevoir chaque image
GRACE = 5  # le flux reste ouvert un instant : passer de la mosaïque à une caméra ne le rouvre pas
SMALL, LARGE = (640, 5), (1280, 12)  # largeur maximale et images par seconde : mosaïque, caméra seule
SMOOTH = 4  # au-delà, la mosaïque automatique ne décode que les images complètes du flux


def split_address(url):
    """Sépare l'adresse de l'identifiant et du mot de passe qu'elle contient, pour ne jamais les réafficher."""
    try:
        p = urlsplit(url.strip())
        port = p.port
    except ValueError:
        raise ValueError("Adresse de caméra incorrecte.") from None
    if p.scheme.lower() not in PORTS or not p.hostname:
        raise ValueError("Adresse de caméra incorrecte.")
    user, password = unquote(p.username or ""), unquote(p.password or "")
    query = p.query
    pairs = parse_qsl(p.query, keep_blank_values=True)
    if any(k.lower() in USER_KEYS | PASSWORD_KEYS for k, _ in pairs):
        kept = []
        for k, v in pairs:
            if k.lower() in USER_KEYS:
                user, v = (user if v == "{user}" else v or user), "{user}"
            elif k.lower() in PASSWORD_KEYS:
                password, v = (password if v == "{password}" else v or password), "{password}"
            kept.append((k, v))
        query = urlencode(kept, safe="{}/:,")
    host = f"[{p.hostname}]" if ":" in p.hostname else p.hostname
    return urlunsplit((p.scheme.lower(), host + (f":{port}" if port else ""), p.path, query, "")), user, password


def host_of(url):
    p = urlsplit(url)
    return p.scheme, p.hostname, p.port or PORTS.get(p.scheme)


def full_address(cam):
    p = urlsplit(cam["url"])
    login = f"{quote(cam['user'], safe='')}:{quote(cam['key'], safe='')}@" if cam["user"] or cam["key"] else ""
    query = p.query.replace("{user}", quote(cam["user"], safe="")).replace("{password}", quote(cam["key"], safe=""))
    return urlunsplit((p.scheme, login + p.netloc, p.path, query, ""))


def reason(exc):
    """Message affichable : le texte de FFmpeg contient l'adresse complète, donc le mot de passe."""
    code = getattr(exc, "errno", None)
    if isinstance(exc, (av.error.HTTPUnauthorizedError, av.error.HTTPForbiddenError)):
        return "Identifiant ou mot de passe refusé."
    if isinstance(exc, av.error.HTTPClientError):
        return "Adresse inconnue de la caméra."
    if isinstance(exc, socket.gaierror):
        return "Nom de la caméra introuvable sur le réseau."
    if isinstance(exc, ConnectionRefusedError):
        return "Connexion refusée : vérifiez le port."
    if isinstance(exc, (TimeoutError, av.error.ExitError)):
        return "La caméra ne répond pas."
    if isinstance(exc, (av.error.InvalidDataError, ValueError)) or code == errno.EIO:
        return "Ce flux n'est pas une vidéo lisible : vérifiez l'adresse."
    if isinstance(exc, av.error.EOFError):
        return "La caméra a coupé le flux."
    log.info("Caméra en direct : %s (%s)", type(exc).__name__, code)
    return "Connexion impossible."


def connect(cam):
    url = full_address(cam)
    scheme, host, port = host_of(url)
    socket.create_connection((host, port), WAIT).close()  # distingue une caméra éteinte d'une mauvaise adresse
    options = {"protocol_whitelist": PROTOCOLS[scheme], "format_whitelist": FORMATS, "flags": "low_delay"}
    if scheme.startswith("rtsp"):
        options |= {"rtsp_transport": "tcp", "allowed_media_types": "video"}
    return av.open(url, options=options, timeout=(WAIT, WAIT))


def to_jpeg(frame, width):
    scale = min(1, width / frame.width)
    small = frame.reformat(width=max(2, int(frame.width * scale) // 2 * 2), height=max(2, int(frame.height * scale) // 2 * 2), format="rgb24")
    out = io.BytesIO()
    small.to_image().save(out, "JPEG", quality=80)
    return out.getvalue()


def probe(cam):
    """Essai d'une caméra : ouvre le flux et attend une première image."""
    try:
        with connect(cam) as box:
            if not box.streams.video:
                raise ValueError
            stream = box.streams.video[0]
            for frame in box.decode(stream):
                return {"width": frame.width, "height": frame.height, "codec": stream.codec_context.name.upper()}
        raise ValueError
    except (av.error.FFmpegError, OSError, ValueError) as exc:
        raise ValueError(reason(exc)) from None


class Source(threading.Thread):
    """Le flux d'une caméra, partagé par tous ceux qui la regardent."""

    def __init__(self, cam, live):
        super().__init__(daemon=True, name="direct")
        self.cam, self.live = cam, live
        self.large = self.small = 0
        self.left_at = time.monotonic()
        self.halt = threading.Event()
        self.number, self.jpeg, self.state = 0, b"", ("wait", "")

    def unused(self):
        return self.halt.is_set() or not self.large and not self.small and time.monotonic() - self.left_at > GRACE

    def run(self):
        pause = 1
        while not self.unused():
            before = self.number
            try:
                self.read()
                error = "La caméra a coupé le flux."
            except (av.error.FFmpegError, OSError, ValueError) as exc:
                error = reason(exc)
            except Exception:  # un flux abîmé ne doit pas arrêter la vue
                log.exception("Caméra en direct")
                error = "Connexion impossible."
            # Une caméra qui n'envoie qu'une photo par demande est simplement relue chaque seconde.
            if self.number > before:
                pause = 1
            else:
                self.state = ("error", error)
                pause = min(pause * 2, 20)
            limit = time.monotonic() + pause
            while time.monotonic() < limit and not self.unused():
                self.halt.wait(.2)
        self.live.closed(self)

    def read(self):
        with connect(self.cam) as box:
            if not box.streams.video:
                raise ValueError
            stream, codec = box.streams.video[0], box.streams.video[0].codec_context
            codec.thread_type = "SLICE"  # le découpage par image ajouterait du retard
            live, paced = box.format.name == "rtsp", box.format.name == "hls"
            shown, start, best, behind, resume = 0, None, None, False, False
            for packet in box.demux(stream):
                if self.unused():
                    return
                now = time.monotonic()
                at = float(packet.pts * packet.time_base) if packet.pts is not None else None
                if at is not None and live:  # le retard sur la caméra grandit : le processeur ne suit pas
                    late = now - at
                    best = late if best is None else min(best, late)
                    behind = late - best > (.3 if behind else 1.5)
                elif at is not None and paced:  # un flux HLS arrive par morceaux de plusieurs secondes
                    start = start or now - at
                    if -30 < start + at - now < 30:
                        self.halt.wait(max(0, start + at - now))
                    else:
                        start = now - at
                light = behind or not self.large and self.live.light()
                if light:
                    resume = True
                    if not packet.is_keyframe:
                        continue
                elif resume:  # une image partielle a besoin de celles qui la précèdent
                    if not packet.is_keyframe:
                        continue
                    resume = False
                width, rate = LARGE if self.large else SMALL
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:  # début de flux ou paquet perdu
                    continue
                for frame in frames:
                    now = time.monotonic()
                    if now - shown < 1 / rate - .01 and self.number:
                        continue
                    self.jpeg, shown = to_jpeg(frame, width), now
                    self.number += 1
                    self.state = ("ok", "")


class Live:
    def __init__(self, settings, view=lambda cam_id: (0, [])):
        self.view = view  # dernières détections d'une caméra surveillée, voir watch.py
        self.settings, self.sources, self.lock, self.closing = settings, {}, threading.Lock(), False
        self.mode, self.viewers, self.left_at = "auto", 0, -1e9

    def watched(self):
        """Vrai aussi juste après, le temps de passer d'une caméra à l'autre."""
        return not self.closing and (self.viewers > 0 or time.monotonic() - self.left_at < GRACE)

    def light(self):
        """La mosaïque se limite-t-elle aux images complètes du flux ?"""
        return self.mode == "light" or self.mode == "auto" and sum(s.small > 0 for s in list(self.sources.values())) > SMOOTH

    def closed(self, source):
        with self.lock:
            if self.sources.get(source.cam["id"]) is source:
                del self.sources[source.cam["id"]]

    def halt(self):
        """Sans verrou : appelé depuis un signal."""
        self.closing = True

    def close(self):
        self.halt()
        for s in list(self.sources.values()):
            s.halt.set()

    def refresh(self):
        """Après un changement de réglages : ferme les flux retirés ou modifiés."""
        cfg = self.settings()
        self.mode, cams = cfg["live_mode"], {c["id"]: c for c in cfg["live"] if c.get("on", True)}
        with self.lock:
            for i, s in list(self.sources.items()):
                if cams.get(i) != s.cam:
                    s.halt.set()
                    del self.sources[i]

    def _hold(self, cam, large):
        with self.lock:
            source = self.sources.get(cam["id"])
            if source is None or not source.is_alive() or source.halt.is_set() or source.cam != cam:
                source = self.sources[cam["id"]] = Source(cam, self)
                fresh = True
            else:
                fresh = False
            source.large += large
            source.small += not large
            if fresh:
                source.start()
            return source

    def _leave(self, source, large):
        with self.lock:
            source.large -= large
            source.small -= not large
            source.left_at = time.monotonic()

    async def stream(self, ids, large):
        """Suite de messages : rang de la caméra, genre (0 image, 1 état, 2 détections), taille, contenu."""
        self.refresh()
        cams = {c["id"]: c for c in self.settings()["live"] if c.get("on", True)}
        held = [(k, self._hold(cams[i], large)) for k, i in enumerate(ids) if i in cams]
        seen, told, framed = {}, {}, {}
        self.viewers += bool(held)
        try:
            while held and not self.closing and not any(s.halt.is_set() for _, s in held):
                for k, s in held:
                    if told.get(k) != s.state:
                        told[k] = s.state
                        text = json.dumps(s.state).encode()
                        yield struct.pack(">BBI", k, 1, len(text)) + text
                    number, boxes = self.view(s.cam["id"])
                    if framed.get(k, 0) != number:
                        framed[k], text = number, json.dumps([[b[0], *b[2:6]] for b in boxes]).encode()
                        yield struct.pack(">BBI", k, 2, len(text)) + text
                    if s.number and seen.get(k) != s.number:
                        seen[k], data = s.number, s.jpeg
                        yield struct.pack(">BBI", k, 0, len(data)) + data
                await asyncio.sleep(.04)
        finally:
            self.viewers -= bool(held)
            if held:
                self.left_at = time.monotonic()
            for _, s in held:
                self._leave(s, large)
