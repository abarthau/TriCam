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
