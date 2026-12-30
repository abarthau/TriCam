"""Détection en direct : lit en permanence le flux léger des caméras surveillées et signale les sujets qui apparaissent.

Une seule détection à la fois pour toutes les caméras : si elles sont trop nombreuses, chacune est regardée moins
souvent, et il reste toujours du temps pour l'analyse des fichiers et pour l'interface.
"""
import logging
import threading
import time

import av

from . import live, onvif, similar
from .detector import CHECK
from .zones import Rules, hidden

log = logging.getLogger("tricam")
EVERY = 1.0  # secondes entre deux images regardées
KEYS = 2.2  # au-delà de cet écart entre images complètes du flux, il faut décoder aussi les autres
OBVIOUS = 0.7  # à partir de là une seule image suffit ; sinon il en faut deux en peu de temps
AGAIN = 10  # secondes entre ces deux images
SCENERY = 60  # une chose hésitante, présente au même endroit depuis plus longtemps, fait partie du décor
FORGET = 20  # images analysées sans revoir une chose avant de l'oublier
QUIET = 60  # secondes sans rien voir avant de signaler de nouveau le même sujet
MOVED = 5  # après un ordre d'orientation, l'image entière change : rien n'est signalé
AFTER = 10  # secondes de lecture après la fin d'un mouvement signalé par la caméra
LONGEST = 600  # une caméra qui n'annonce jamais la fin d'un mouvement


def same_place(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    both = max(0, w) * max(0, h)
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both + 1e-9) >= 0.6


class Memory:
    """Ce qui est déjà dans l'image : une voiture garée ne doit pas prévenir à chaque branche qui bouge."""

    def __init__(self):
        self.known, self.fresh, self.sure_at, self.seen_at = [], True, {}, {}

    def look(self, boxes, sure, at):
        """boxes : [[groupe, score, x1, y1, x2, y2]] ; sure(boîte) : détection retenue. Renvoie les sujets à signaler."""
        found, met = set(), []
        for b in sorted(boxes, key=lambda b: -b[1]):
            thing = next((k for k in self.known if k["group"] == b[0] and k not in met and same_place(k["box"], b[2:6])), None)
            if thing is None:
                if b[1] < 0.2:
                    continue
                # À la première image, un véhicule est supposé garé.
                thing = {"group": b[0], "since": at, "told": self.fresh and b[0] == "vehicle"}
                self.known.append(thing)
            met.append(thing)
            thing |= {"box": b[2:6], "missed": 0}
            if thing["told"] or not sure(b):
                continue
            if at - thing["since"] > SCENERY:
                thing["told"] = True
                continue
            if b[1] >= OBVIOUS or 0 < at - self.sure_at.get(b[0], -AGAIN) < AGAIN:
                thing["told"] = True
                found.add(b[0])
            self.sure_at[b[0]] = at
        for k in self.known:
            if k not in met:
                k["missed"] += 1
        self.known, self.fresh = [k for k in self.known if k["missed"] < FORGET], False
        news = [g for g in found if at - self.seen_at.get(g, -QUIET) >= QUIET]
        for g in found:  # une personne qui traverse l'image ne fait qu'un évènement
            self.seen_at[g] = at
        return news


class Watcher(threading.Thread):
    """Lecture d'une caméra surveillée."""

    def __init__(self, cam, guard):
        super().__init__(daemon=True, name="surveillance")
        self.cam, self.guard = cam, guard
        self.name_shown = cam["camera"] or cam["name"]
        self.source = {**cam, "url": cam["low_url"] or cam["url"]}
        self.halt = threading.Event()
        self.state, self.last, self.pending, self.memory = ("wait", ""), None, None, Memory()
        self.view, self.looked_at, self.still_until = (0, 0.0, []), 0.0, 0.0
        self.signal, self.moving_until, self.reads = None, 0.0, 0  # signal : None sans, True en service, False en panne

    def asleep(self):
        """La caméra prévient elle-même des mouvements, et rien ne bouge."""
        return self.signal is True and time.monotonic() > self.moving_until

    def follow_signal(self):
        pause = 5
        while not self.halt.is_set():
            began = None
            try:
                for on in onvif.motion(self.cam, self.halt.is_set):
                    now, pause = time.monotonic(), 5
                    began = (began or now) if on else None
                    if on and now - began < LONGEST:
                        self.moving_until = now + AFTER + onvif.PULL
                    self.signal = True
            except (ValueError, PermissionError):
                pass
            except Exception:
                log.exception("Signal de mouvement")
            self.signal = False  # la surveillance continue, en lisant le flux en permanence
            self.halt.wait(pause)
            pause = min(pause * 2, 300)

    def run(self):
        if self.cam["trigger"] == "camera":
            threading.Thread(target=self.follow_signal, daemon=True, name="mouvement").start()
        pause = 1
        while not self.halt.is_set():
            if self.asleep():
                self.state = ("asleep", "")
                self.halt.wait(.2)
                continue
            before = self.reads
            try:
                self.read()
                error = "La caméra a coupé le flux."
            except (av.error.FFmpegError, OSError, ValueError) as exc:
                error = live.reason(exc)
            except Exception:
                log.exception("Caméra surveillée")
                error = "Connexion impossible."
            if self.asleep():
                continue
            if self.reads > before:
                pause = 1
            else:
                self.state = ("error", error)
                pause = min(pause * 2, 60)
            self.halt.wait(pause)

    def read(self):
        with live.connect(self.source) as box:
            if not box.streams.video:
                raise ValueError
            stream, codec = box.streams.video[0], box.streams.video[0].codec_context
            codec.thread_type = "SLICE"
            direct = box.format.name == "rtsp"
            shown, key, gap, best, late = 0.0, None, None, None, False
            for packet in box.demux(stream):
                if self.halt.is_set() or self.asleep():
                    return
                now = time.monotonic()
                at = float(packet.pts * packet.time_base) if packet.pts is not None else None
                if direct and at is not None:
                    best = now - at if best is None else min(best, now - at)
                    late = late or now - at - best > 3
                if packet.is_keyframe:
                    if at is not None:
                        gap, key = (at - key if key is not None else None), at
                elif late or gap is not None and gap <= KEYS:  # les images complètes suffisent : bien moins de calcul
                    continue
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:
                    continue
                for frame in frames:
                    self.reads += 1
                    self.state = ("ok", "")
                    if now - shown >= EVERY - .05:
                        shown = now
                        scale = min(1, 1280 / frame.width)
                        size = {"width": int(frame.width * scale) // 2 * 2, "height": int(frame.height * scale) // 2 * 2} if scale < 1 else {}
                        self.offer(frame.reformat(**size, format="rgb24").to_image())

    def offer(self, im):
        """Ne garde l'image que si quelque chose a changé depuis la dernière regardée."""
        if time.monotonic() < self.still_until:
            self.last = None
            return
        small = similar.shrink(im)
        if self.last is not None and similar.changed(self.last, small) is None:
            self.view = (self.view[0], time.monotonic(), self.view[2])  # rien n'a bougé : les cadres affichés restent justes
            return
        self.pending = (time.time(), im, small)
        self.guard.wake.set()


class Guard:
    def __init__(self, library):
        self.library, self.watchers, self.lock = library, {}, threading.Lock()
        self.wake, self.closing, self.worker, self.trouble = threading.Event(), False, None, ""

    def refresh(self):
        """Démarre, arrête ou relance les lectures selon les réglages."""
        cams = {c["id"]: c for c in self.library.settings()["live"] if c["on"] and c["watch"]}
        with self.lock:
            if self.closing:
                return
            for i, w in list(self.watchers.items()):
                if cams.get(i) != w.cam:
                    w.halt.set()
                    del self.watchers[i]
            for i, c in cams.items():
                if i not in self.watchers:
                    self.watchers[i] = Watcher(c, self)
                    self.watchers[i].start()
            if self.watchers and self.worker is None:
                self.worker = threading.Thread(target=self.work, daemon=True, name="détection")
                self.worker.start()

    def close(self):
        with self.lock:
            self.closing = True
            for w in self.watchers.values():
                w.halt.set()
        self.wake.set()
        if self.worker:
            self.worker.join(5)

    def moved(self, cam_id):
        """La caméra tourne sur ordre : ce qu'elle montre ensuite n'est pas « nouveau »."""
        w = self.watchers.get(cam_id)
        if w:
            w.still_until, w.last, w.pending, w.memory = time.monotonic() + MOVED, None, None, Memory()

    def view(self, cam_id):
        """(numéro, boîtes) de la dernière analyse, vide si elle date."""
        w = self.watchers.get(cam_id)
        if w is None:
            return 0, []
        number, at, boxes = w.view
        return (number, boxes) if time.monotonic() - at < 3 * EVERY else (-number, [])

    def states(self):
        return {i: {"state": "error" if self.trouble else w.state[0], "text": self.trouble or w.state[1], "signal": w.signal}
                for i, w in list(self.watchers.items())}

    def work(self):
        while not self.closing:
            self.wake.wait(1)
            self.wake.clear()
            while not self.closing:
                waiting = [w for w in list(self.watchers.values()) if w.pending]
                if not waiting:
                    break
                w = min(waiting, key=lambda w: w.looked_at)
                w.looked_at = time.monotonic()
                (at, im, small), w.pending = w.pending, None
                memory, began = w.memory, time.monotonic()
                try:
                    self.examine(w, memory, at, im)
                    w.last, self.trouble = small, ""
                    self.rest(time.monotonic() - began)
                except Exception:
                    log.exception("Détection en direct")
                    self.trouble = "La détection a échoué. Le détail est dans les journaux du conteneur."
                    for _ in range(300):
                        if self.closing:
                            return
                        time.sleep(.1)

    def rest(self, spent):
        """Se repose autant que l'analyse a duré : la détection n'occupe jamais plus de la moitié du temps du modèle."""
        until = time.monotonic() + min(spent, 5)
        while not self.closing and time.monotonic() < until:
            time.sleep(min(.05, max(0, until - time.monotonic())))

    def examine(self, w, memory, at, im):
        lib, cfg = self.library, self.library.settings()
        name = w.name_shown
        areas, limits = Rules(lib.zones().get(name, []), cfg["min_size"]), lib.limits(cfg, name)
        _, boxes = lib.detector(cfg).analyse(im, CHECK, areas)
        if memory is not w.memory or w.halt.is_set():  # la caméra a tourné ou a été retirée entre-temps
            return
        boxes = [b for b in boxes if cfg[b[0]] and not hidden(b[2:6], areas)]
        sure = lambda b: b[1] >= limits[b[0]][1]
        w.view = (w.view[0] + 1, time.monotonic(), [b for b in boxes if sure(b)])
        news = memory.look(boxes, sure, at)
        if news:
            lib.sighting(w.cam["id"], name, at, [g for g in ("person", "animal", "vehicle") if g in news], w.view[2], im, cfg)
