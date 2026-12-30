"""Compare des images d'une même caméra : quasi identiques, ou seulement différentes par endroits."""
import numpy as np
from PIL import Image

GRID_W, GRID_H, BLOCK = 160, 120, 4
SAME = 12  # écart moyen d'un bloc (sur 255) au-delà duquel quelque chose a changé
TITLE_SIZE = (128, 16)
TITLE_MATCH = 0.75


def shrink(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("L").resize((GRID_W, GRID_H), Image.BOX), np.float32)


def changed(a: np.ndarray, b: np.ndarray):
    """Zone qui diffère entre deux images réduites : None si aucune, sinon (x1, y1, x2, y2) en 0..1.

    Les légères variations générales de luminosité sont ignorées, ainsi que la bande du haut (date incrustée).
    """
    d = b - a
    shift = float(np.median(d))
    if abs(shift) > 25:  # éclairage très différent : ce n'est plus la même scène
        return 0.0, 0.0, 1.0, 1.0
    d = d - shift
    blocks = np.abs(d.reshape(GRID_H // BLOCK, BLOCK, GRID_W // BLOCK, BLOCK).mean((1, 3)))
    blocks[:2] = 0
    y, x = np.where(blocks > SAME)
    if not len(y):
        return None
    h, w = blocks.shape
    return x.min() / w, y.min() / h, (x.max() + 1) / w, (y.max() + 1) / h


def title(im: Image.Image) -> np.ndarray:
    """Empreinte du nom incrusté en haut à gauche par la caméra ; indépendante du fond."""
    g = im.crop((0, 0, max(1, int(im.width * 0.18)), max(1, int(im.height * 0.032))))
    g = np.asarray(g.convert("L").resize(TITLE_SIZE, Image.BILINEAR), np.float32)
    c = np.cumsum(np.pad(np.pad(g, ((0, 0), (4, 4)), "edge"), ((0, 0), (1, 0))), 1)
    d = np.clip(g - (c[:, 9:] - c[:, :-9]) / 9, -25, 25)
    d -= d.mean()
    norm = np.linalg.norm(d)
    return (d / norm if norm > 60 else d * 0).astype(np.float32)  # coin uni : pas de nom


# ---------- groupes d'images semblables, pour l'affichage ----------
LOOK = (16, 12)
MEAN, PEAK = 8, 50  # écarts de gris acceptés (sur 255), en moyenne et au pire endroit
SPAN = 7 * 86400  # un groupe s'étend sur une semaine au plus de part et d'autre de sa première image
BURST = 60  # secondes pendant lesquelles un sujet peut se déplacer dans un même groupe
SEEN = 0.2  # une détection plus faible ne distingue pas deux images


def look(im: Image.Image) -> bytes:
    """Aspect général d'une image, en très petit."""
    return np.asarray(im.convert("L").resize(LOOK, Image.BOX), np.uint8).tobytes()


def subject(boxes):
    """Principale détection, ou None."""
    best = max(boxes, key=lambda b: b[1], default=None)
    return best if best and best[1] >= SEEN else None


def _same_subject(a, b, gap):
    if a is None or b is None:
        return a is b
    if a[0] != b[0]:
        return False
    w, h = min(a[4], b[4]) - max(a[2], b[2]), min(a[5], b[5]) - max(a[3], b[3])
    both = w * h if w > 0 and h > 0 else 0
    union = (a[4] - a[2]) * (a[5] - a[3]) + (b[4] - b[2]) * (b[5] - b[3]) - both
    return gap <= BURST or both >= 0.3 * union


class Groups:
    """Groupes d'une caméra, chacun représenté par sa première image."""

    def __init__(self, leaders=()):
        self.keys, self.taken, self.subjects, self.looks = [], [], [], []
        for key, taken, boxes, data in leaders:
            self._add(key, taken, subject(boxes), np.frombuffer(data, np.uint8).astype(np.float32))

    def _add(self, key, taken, seen, data):
        self.keys.append(key)
        self.taken.append(taken)
        self.subjects.append(seen)
        self.looks.append(data)

    def place(self, taken, boxes, data, new_key):
        """Renvoie (groupe, True si l'image en crée un)."""
        seen, data = subject(boxes), np.frombuffer(data, np.uint8).astype(np.float32)
        near = [i for i, t in enumerate(self.taken) if abs(t - taken) <= SPAN and _same_subject(self.subjects[i], seen, abs(t - taken))]
        if near:
            d = np.stack([self.looks[i] for i in near]) - data
            d = np.abs(d - np.median(d, 1, keepdims=True))
            mean = np.where(d.max(1) <= PEAK, d.mean(1), np.inf)
            best = int(mean.argmin())
            if mean[best] <= MEAN:
                return self.keys[near[best]], False
        self._add(new_key, taken, seen, data)
        return new_key, True
