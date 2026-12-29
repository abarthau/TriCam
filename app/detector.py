"""Détection d'objets avec YOLOX (ONNX Runtime, CPU)."""
import io
import os
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

MODELS = ("yolox_m", "yolox_s")
SIZE = 640
MIN_SCORE = 0.05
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


class Detector:
    def __init__(self, model_dir: Path, model: str, threads: int = 0):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads or int(os.getenv("TRICAM_THREADS", "0"))
        self.session = ort.InferenceSession(
            str(Path(model_dir) / f"{model}.onnx"), opts, providers=["CPUExecutionProvider"]
        )
        self.input = self.session.get_inputs()[0].name
        cells, strides = [], []
        for s in (8, 16, 32):
            n = SIZE // s
            y, x = np.mgrid[:n, :n]
            cells.append(np.stack([x, y], -1).reshape(-1, 2))
            strides.append(np.full((n * n, 1), s))
        self.cells, self.strides = np.concatenate(cells), np.concatenate(strides)

    def analyse(self, im: Image.Image, deep=True):
        """Analyse l'image entière puis, si rien n'est sûr, ses moitiés agrandies.

        Le zoom retrouve des sujets petits ou en partie cachés. Il ne compte que pour les
        personnes et les animaux : sur les véhicules, il ajoute surtout de fausses détections.
        """
        scores, boxes = self.detect(preprocess(im), im.size)
        if not deep or max(scores.values()) >= 0.5:
            return scores, boxes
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

    def detect(self, tensor: np.ndarray, size):
        """Renvoie ({groupe: score max}, [[groupe, score, x1, y1, x2, y2]…]), boîtes en 0..1."""
        p = self.session.run(None, {self.input: tensor})[0][0]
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
