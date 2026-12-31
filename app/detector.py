"""Détection d'objets avec YOLOX, sur le processeur (ONNX Runtime) ou un circuit graphique Intel."""
import io
import os
import threading
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

from . import accel
from .zones import Rules, adjust, hidden

MODELS = ("yolox_m", "yolox_s")
SIZE = 640
MIN_SCORE = 0.05
DOUBT, SURE = 0.2, 0.85  # entre les deux, une détection est vérifiée de près
KEPT = 0.3  # une détection plutôt sûre au départ ne descend jamais plus bas : elle reste à vérifier
CHECK = "check"  # analyse simple, mais avec cette vérification
# Classes COCO regroupées ; toutes les autres sont ignorées.
GROUPS = {
    "person": [0],
    "vehicle": [1, 2, 3, 5, 6, 7],
    "animal": list(range(14, 24)),
}


def load_image(raw: bytes):
    """Décode une image. Renvoie (image RGB réduite, taille d'origine)."""
    im = Image.open(io.BytesIO(raw))
    size = im.size
    im.draft("RGB", (2 * SIZE, 2 * SIZE))  # décodage JPEG réduit : bien plus rapide
    return im.convert("RGB"), size  # lève une erreur si le fichier est tronqué


def preprocess(im: Image.Image) -> np.ndarray:
    r = min(SIZE / im.width, SIZE / im.height)
    im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.BILINEAR)
    a = np.full((SIZE, SIZE, 3), 114, np.float32)
    a[: im.height, : im.width] = np.asarray(im)[:, :, ::-1]  # RGB -> BGR
    return a.transpose(2, 0, 1)[None]


def _nms(boxes, scores, limit=0.5):
    order, kept = scores.argsort()[::-1], []
    while order.size and len(kept) < 10:
        i, rest = order[0], order[1:]
        kept.append(int(i))
        lt = np.maximum(boxes[i, :2], boxes[rest, :2])
        rb = np.minimum(boxes[i, 2:], boxes[rest, 2:])
        inter = np.clip(rb - lt, 0, None).prod(1)
        area = lambda b: (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])
        iou = inter / (area(boxes[i]) + area(boxes[rest]) - inter + 1e-9)
        order = rest[iou < limit]
    return kept


def _iou(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    both = w * h if w > 0 and h > 0 else 0
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both + 1e-9)


def _inside(box, area):
    """La détection occupe-t-elle, en entier, une part suffisante de ce cadrage ?"""
    return (box[2] >= area[0] - .001 and box[3] >= area[1] - .001 and box[4] <= area[2] + .001 and box[5] <= area[3] + .001
            and max((box[4] - box[2]) / (area[2] - area[0]), (box[5] - box[3]) / (area[3] - area[1])) >= 0.3)


class Detector:
    pause = staticmethod(lambda: None)  # appelée avant chaque passage du modèle, voir Library.detector

    def __init__(self, model_dir: Path, model: str, threads: int = 0, engine: str = "cpu"):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads or int(os.getenv("TRICAM_THREADS", "0"))
        self.session = ort.InferenceSession(
            str(Path(model_dir) / f"{model}.onnx"), opts, providers=["CPUExecutionProvider"]
        )
        self.input = self.session.get_inputs()[0].name
        self.turn = threading.Lock()  # l'analyse des fichiers et la détection en direct passent chacune à leur tour
        self.run = lambda x: self.session.run(None, {self.input: x})[0]
        self.info = "Processeur"
        if engine != "cpu":
            self._accelerate(Path(model_dir) / f"{model}.onnx", engine)
        cells, strides = [], []
        for s in (8, 16, 32):
            n = SIZE // s
            y, x = np.mgrid[:n, :n]
            cells.append(np.stack([x, y], -1).reshape(-1, 2))
            strides.append(np.full((n * n, 1), s))
        self.cells, self.strides = np.concatenate(cells), np.concatenate(strides)

    _slower, _faster = {}, {}  # modèle -> message, selon le gagnant : inutile de comparer à chaque chargement

    def _accelerate(self, path, engine):
        """Passe au circuit graphique s'il fonctionne et, en mode automatique, s'il est plus rapide."""
        trial = accel.try_intel(path)
        if not trial["ok"]:
            self.info = f"Processeur ({trial['reason']})"
            return
        if engine == "auto" and str(path) in self._slower:
            self.info = self._slower[str(path)]
            return
        if engine == "auto" and str(path) in self._faster:
            self.run, self.info = accel.Intel(path).run, self._faster[str(path)]
            return
        x = np.full((1, 3, SIZE, SIZE), 114, np.float32)
        self.run(x)
        start = time.time()
        for _ in range(3):
            self.run(x)
        cpu = round((time.time() - start) / 3 * 1000)
        if engine == "auto" and cpu <= trial["ms"]:
            self.info = f"Processeur ({cpu} ms, contre {trial['ms']} ms pour {trial['name']})"
            self._slower[str(path)] = self.info
            return
        self.run = accel.Intel(path).run
        self.info = f"{trial['name']} ({trial['ms']} ms, contre {cpu} ms pour le processeur)"
        self._faster[str(path)] = self.info

    def analyse(self, im: Image.Image, deep=True, ignored_zones=()):
        """Analyse l'image entière puis, si rien n'est sûr, ses moitiés agrandies.

        Le zoom retrouve des sujets petits ou en partie cachés. Il ne compte que pour les
        personnes et les animaux : sur les véhicules, il ajoute surtout de fausses détections.
        Les détections incertaines sont ensuite regardées de près, voir `check`.
        deep : True, False, ou CHECK pour vérifier sans chercher dans les moitiés.
        """
        scores, boxes = self.detect(preprocess(im), im.size)
        # Un sujet sûr dans une zone à ignorer ne dispense pas de chercher ailleurs.
        best = max(adjust(scores, boxes, ignored_zones).values())
        if not deep or best >= SURE:
            return scores, boxes
        if deep is True and best < 0.5:
            scores, boxes = self._halves(im, scores, boxes)
        return self.check(im, scores, boxes, ignored_zones)

    def _halves(self, im, scores, boxes):
        w, h = im.size
        horizontal = w >= h
        part = int((w if horizontal else h) * 0.6)
        for origin in (0, (w if horizontal else h) - part):
            area = (origin, 0, origin + part, h) if horizontal else (0, origin, w, origin + part)
            crop = im.crop(area)
            found_scores, found = self.detect(preprocess(crop), crop.size)
            for group in ("person", "animal"):
                scores[group] = max(scores[group], found_scores[group])
            for group, s, x1, y1, x2, y2 in found:
                if group != "vehicle":
                    boxes.append([group, s, *(round(v, 4) for v in (
                        (area[0] + x1 * crop.width) / w, (area[1] + y1 * crop.height) / h,
                        (area[0] + x2 * crop.width) / w, (area[1] + y2 * crop.height) / h))])
        return scores, sorted(boxes, key=lambda b: -b[1])[:12]

    def check(self, im, scores, boxes, ignored_zones=()):
        """Regarde de près les détections incertaines, chacune dans un cadrage serré.

        Un vrai sujet s'y retrouve, souvent avec plus de certitude ; un meuble ou une ombre, rarement.
        Le score devient la moyenne géométrique des deux avis.
        """
        rules = ignored_zones if isinstance(ignored_zones, Rules) else Rules(ignored_zones)
        out, seen = [], []
        for box in sorted(boxes, key=lambda b: -b[1]):
            if not DOUBT <= box[1] < SURE or hidden(box[2:6], rules):
                out.append(box)
                continue
            view = next((found for area, found in seen if _inside(box, area)), None)
            if view is None:
                if len(seen) == 3:
                    out.append(box)
                    continue
                area, view = self._close_up(im, box)
                seen.append((area, view))
            again = max((b[1] for b in view if b[0] == box[0] and _iou(b[2:6], box[2:6]) >= 0.4), default=0.0)
            score = (box[1] * max(again, MIN_SCORE)) ** 0.5
            out.append([box[0], round(max(score, KEPT) if box[1] >= 0.5 else score, 3), *box[2:]])
        out.sort(key=lambda b: -b[1])
        return {g: max((b[1] for b in out if b[0] == g), default=s) for g, s in scores.items()}, out

    def _close_up(self, im, box):
        """Analyse un carré autour d'une détection. Renvoie (carré, détections), en 0..1 de l'image entière."""
        w, h = im.size
        side = min(max(((box[4] - box[2]) * w, (box[5] - box[3]) * h)) * 2.2, max(w, h))
        side = max(side, min(160, w, h))
        x = max(0, min((box[2] + box[4]) / 2 * w - side / 2, w - side))
        y = max(0, min((box[3] + box[5]) / 2 * h - side / 2, h - side))
        crop = im.crop((int(x), int(y), int(min(w, x + side)), int(min(h, y + side))))
        _, found = self.detect(preprocess(crop), crop.size)
        x, y, kx, ky = int(x) / w, int(y) / h, crop.width / w, crop.height / h
        return ((x, y, x + kx, y + ky),
                [[g, s, x + x1 * kx, y + y1 * ky, x + x2 * kx, y + y2 * ky] for g, s, x1, y1, x2, y2 in found])

    def analyse_change(self, im, area, before):
        """Analyse seulement la zone `area` (0..1) qui a changé depuis une image déjà analysée.

        `before` contient (scores, boîtes) de cette image. Renvoie None s'il faut une analyse complète :
        zone trop grande, ou quelque chose y est visible.
        """
        x1, y1, x2, y2 = area
        # Marge autour du changement, et zone d'au moins 40 % pour garder le contexte.
        w, h = min(1, max(0.4, x2 - x1 + 0.1)), min(1, max(0.4, y2 - y1 + 0.1))
        if w * h > 0.55:
            return None
        x, y = (min(max(0, (a + b - s) / 2), 1 - s) for a, b, s in ((x1, x2, w), (y1, y2, h)))
        if any(b[1] >= 0.1 and b[2] < x2 and b[4] > x1 and b[3] < y2 and b[5] > y1 for b in before[1]):
            return None  # le changement touche un sujet déjà vu
        crop = im.crop((int(x * im.width), int(y * im.height), int((x + w) * im.width), int((y + h) * im.height)))
        scores, _ = self.detect(preprocess(crop), crop.size)
        return None if max(scores.values()) >= 0.1 else before

    def detect(self, tensor: np.ndarray, size):
        """Renvoie ({groupe: score max}, [[groupe, score, x1, y1, x2, y2]…]), boîtes en 0..1."""
        self.pause()
        with self.turn:
            p = self.run(tensor)[0]
        centre = (p[:, :2] + self.cells) * self.strides
        half = np.exp(p[:, 2:4]) * self.strides / 2
        r = min(SIZE / size[0], SIZE / size[1])
        scale = np.array([size[0] * r, size[1] * r] * 2)
        boxes = np.clip(np.concatenate([centre - half, centre + half], 1) / scale, 0, 1)
        scores, found = {}, []
        for group, ids in GROUPS.items():
            s = (p[:, 4:5] * p[:, 5:][:, ids]).max(1)
            scores[group] = round(float(s.max()), 4)
            idx = np.where(s >= MIN_SCORE)[0]
            for k in _nms(boxes[idx], s[idx]) if idx.size else []:
                found.append([group, round(float(s[idx][k]), 3), *(round(float(v), 4) for v in boxes[idx][k])])
        return scores, sorted(found, key=lambda b: -b[1])[:12]
