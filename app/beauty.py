"""Repère les belles images d'une personne ou d'un animal, pour proposer des favoris. Tout se calcule sur la vignette.

Il s'agit de cadrage, de netteté et de lumière : personne n'est reconnu.
"""
import numpy as np
from PIL import Image

from . import zones

SHOWN = 0.45  # note à partir de laquelle une image est proposée
SURE = 0.6  # détection minimale du sujet
CAR = 0.3  # un véhicule au moins aussi visible écarte l'image
SUBJECTS = ("person", "animal")


def _ramp(value, low, high):
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _framing(box):
    """Taille, marges et proportions du sujet, de 0 à 1. box : (x1, y1, x2, y2) en 0..1."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    size = max(w * h, 1e-6) ** 0.5
    fits = _ramp(size, 0.12, 0.34) * (1 - 0.5 * _ramp(size, 0.75, 0.95))
    cut = sum((x1 < 0.01, x2 > 0.99, y1 < 0.01))  # coupé à gauche, à droite, ou tête coupée
    cut = 0.45 ** cut * (0.8 if y2 > 0.99 else 1)
    middle = abs((x1 + x2) / 2 - 0.5)
    return fits * cut * (1 - 0.35 * _ramp(middle, 0.15, 0.45))


def judge(im: Image.Image, boxes, rules):
    """Note de 0 à 1 ; 0 sans personne ni animal bien visible, ou avec un véhicule."""
    rules = rules if isinstance(rules, zones.Rules) else zones.Rules(rules)
    seen = [b for b in boxes if not zones.hidden(b[2:6], rules)]
    if any(b[0] == "vehicle" and b[1] >= CAR for b in seen):
        return 0.0
    mains = [b for b in seen if b[0] in SUBJECTS and b[1] >= SURE]
    if not mains:
        return 0.0
    main = max(mains, key=lambda b: _framing(b[2:6]) * b[1])
    framing = _framing(main[2:6])
    if any(b[3] < 0.01 for b in mains if b is not main):  # quelqu'un d'autre a la tête coupée
        framing *= 0.6
    if not framing:
        return 0.0
    pixels = np.asarray(im.convert("RGB"), np.float32)
    h, w = pixels.shape[:2]
    x1, y1, x2, y2 = (int(round(v * s)) for v, s in zip(main[2:6], (w, h, w, h)))
    part = pixels[max(0, y1):max(y1 + 8, y2), max(0, x1):max(x1 + 8, x2)]
    grey = part.mean(2)
    if min(grey.shape) < 8:
        return 0.0
    # Netteté : force des contours les plus marqués, rapportée au contraste du sujet.
    edges = np.abs(4 * grey[1:-1, 1:-1] - grey[:-2, 1:-1] - grey[2:, 1:-1] - grey[1:-1, :-2] - grey[1:-1, 2:])
    spread = float(np.percentile(grey, 95) - np.percentile(grey, 5))
    sharp = _ramp(float(np.percentile(edges, 95)) / (spread + 20), 0.25, 0.75)
    contrast = _ramp(spread, 40, 130)
    light = float(np.median(grey))
    light = _ramp(light, 20, 75) * (1 - _ramp(light, 190, 245))
    # Couleur : une image de nuit en gris reste possible, mais passe après.
    colour = _ramp(float((pixels.max(2) - pixels.min(2)).mean()), 4, 22)
    sure = _ramp(main[1], SURE - 0.1, 0.9)
    quality = (sharp * contrast * max(light, 0.05) * sure) ** 0.25
    return round(float(framing ** 0.6 * quality * (0.7 + 0.3 * colour)), 3)
