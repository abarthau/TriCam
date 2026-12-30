"""Seuils ajustés d'après les corrections : images écartées ou gardées par l'utilisateur."""
import numpy as np
from PIL import Image

MINIMUM = 10  # corrections nécessaires, par sujet, avant de changer un seuil
STEP = 100  # les seuils se calculent en centièmes


def best(base, first, last, rejected, wanted, weight):
    """Seuil (en centièmes) qui se trompe le moins ; à égalité, le plus proche du réglage de départ."""
    def cost(t):
        return sum(s >= t / STEP for s in rejected) + weight * sum(s < t / STEP for s in wanted)
    return min(range(first, last + 1), key=lambda t: (cost(t), abs(t - base)))


def adjust(low, high, rejected, confirmed, kept):
    """Renvoie (seuil bas, seuil haut) pour un sujet.

    rejected : scores des images écartées ; confirmed : scores des images gardées explicitement ;
    kept : scores des images laissées dans « À conserver », supposées justes.
    """
    lo, hi = round(low * STEP), round(high * STEP)
    if len(rejected) + len(confirmed) < MINIMUM:
        return low, high
    # Une image sous le seuil haut reste à vérifier : une erreur dans un sens vaut l'autre.
    new_high = best(hi, lo, max(hi, 90), rejected, confirmed + kept, 1)
    # Sous le seuil bas, elle passe en faux positif. Il ne monte donc jamais au-dessus d'un sujet
    # confirmé, ni du seuil haut des réglages ; il ne descend qu'après plusieurs sujets manqués.
    above = [s for s in confirmed if s >= low]
    missed = [s for s in confirmed if s < low]
    ceiling = min([hi, new_high, *(int(s * STEP) for s in above)])
    floor = max(5, lo - 10) if len(missed) >= 3 else lo
    doubtful = [s for s in rejected if s < new_high / STEP]
    new_low = best(lo, floor, max(floor, ceiling), doubtful, missed, 20)
    return new_low / STEP, new_high / STEP


# ---------- ressemblance ----------
# Une détection qui ressemble, au même endroit de la même caméra, à d'autres que l'utilisateur a écartées
# est probablement la même erreur : un arbre, une toile d'araignée, un reflet.
SIZE = 16
PLACE = 0.5  # recouvrement minimal des deux boîtes
ALIKE = 0.7  # corrélation minimale des deux aspects
WEAK = 0.1  # détections retenues comme exemples et comparées
EXAMPLES = 1500  # par caméra, les plus récents


def marks(im, boxes):
    """Aspect de chaque détection : une vignette grise de 16×16, centrée et normée. Uni : que des zéros."""
    grey, out = im.convert("L"), []
    for b in boxes:
        x1, y1 = int(b[2] * grey.width), int(b[3] * grey.height)
        area = (x1, y1, max(x1 + 2, int(b[4] * grey.width)), max(y1 + 2, int(b[5] * grey.height)))
        g = np.asarray(grey.crop(area).resize((SIZE, SIZE), Image.BOX), np.float32)
        g = g - g.mean()
        norm = float(np.linalg.norm(g))
        out.append(np.clip(np.round(g / norm * 400), -127, 127).astype(np.int8) if norm > SIZE else np.zeros((SIZE, SIZE), np.int8))
    return b"".join(m.tobytes() for m in out)


def unpack(data):
    m = np.frombuffer(data, np.int8).reshape(-1, SIZE * SIZE).astype(np.float32)
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-6)


def overlap(a, b):
    """Recouvrement (intersection sur union) de chaque boîte de `a` avec chaque boîte de `b`."""
    a, b = a[:, None], b[None]
    size = lambda x: (x[..., 2] - x[..., 0]) * (x[..., 3] - x[..., 1])
    both = np.clip(np.minimum(a[..., 2:], b[..., 2:]) - np.maximum(a[..., :2], b[..., :2]), 0, None).prod(-1)
    return both / np.maximum(size(a) + size(b) - both, 1e-9)


def judge(boxes, looks, examples):
    """Compare des détections aux exemples d'une caméra : -1 déjà écartée, 1 déjà confirmée, 0 sans avis.

    examples : (boîtes, aspects, moments, gardées). Une rafale compte une fois.
    Il faut deux refus à des moments distincts, et quatre fois plus de refus que de confirmations.
    """
    known, looks_known, moments, wanted = examples
    out = np.zeros(len(boxes), int)
    for start in range(0, len(boxes), 500):
        part = slice(start, start + 500)
        match = (overlap(boxes[part], known) >= PLACE) & (looks[part] @ looks_known.T >= ALIKE)
        for i in np.where(match.any(1))[0]:
            no, yes = (len(set((moments[match[i] & (wanted == w)] // 600).tolist())) for w in (False, True))
            out[start + i] = -1 if no >= 2 and no >= 4 * yes else 1 if yes >= 2 and not no else 0
    return out


def levels(scores, boxes, hints, limits):
    """Certitude par sujet : 0 rien, 1 à vérifier, 2 à conserver.

    Une détection déjà écartée baisse d'un cran, jamais de deux. Une détection faible déjà confirmée est à vérifier.
    """
    level = lambda group, s: (s >= limits[group][0]) + (s >= limits[group][1])
    out = {}
    for group in limits:
        mine = [(b[1], h) for b, h in zip(boxes, hints) if b[0] == group]
        best = max((max(0, level(group, s) - 1) if h < 0 else max(1, level(group, s)) if h > 0 else level(group, s) for s, h in mine), default=0)
        # Un score plus haut que toutes les boîtes vient d'un autre moment de la vidéo : il garde sa valeur.
        if (scores.get(group) or 0) > max((s for s, _ in mine), default=0) + 0.001:
            best = max(best, level(group, scores[group]))
        out[group] = best
    return out
