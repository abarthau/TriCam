"""Détections à ignorer : celles situées dans une zone de la caméra, et celles qui sont trop petites."""
from typing import NamedTuple

import numpy as np

COVER = 0.5  # part d'une détection qui doit être dans les zones pour l'ignorer
MAX_ZONES = 20


class Rules(NamedTuple):
    zones: list = []
    small: float = 0.0  # plus grand côté minimal d'une détection, en part de l'image


def too_small(box, small):
    return max(box[2] - box[0], box[3] - box[1]) < small


def hidden(box, rules):
    """0 : la détection (x1, y1, x2, y2) compte ; 1 : dans une zone à ignorer ; 2 : trop petite."""
    return 1 if rules.zones and ignored(box, rules.zones) else 2 if too_small(box, rules.small) else 0


def _overlap(box, zone):
    return max(0, min(box[2], zone[2]) - max(box[0], zone[0])) * max(0, min(box[3], zone[3]) - max(box[1], zone[1]))


def ignored(box, zones):
    """Au moins la moitié de la boîte (x1, y1, x2, y2) est-elle couverte par l'ensemble des zones ?"""
    need = COVER * (box[2] - box[0]) * (box[3] - box[1])
    parts = [_overlap(box, z) for z in zones]
    if need <= 0 or sum(parts) < need:
        return False
    if max(parts) >= need:
        return True
    # Des zones peuvent se chevaucher : on compte des points pour ne pas compter deux fois la même surface.
    inside = 0
    for i in range(12):
        x = box[0] + (i + 0.5) / 12 * (box[2] - box[0])
        for j in range(12):
            y = box[1] + (j + 0.5) / 12 * (box[3] - box[1])
            inside += any(z[0] <= x <= z[2] and z[1] <= y <= z[3] for z in zones)
    return inside >= COVER * 144


CLEAR = 0.3  # une détection plus faible peut être une ombre, ou la même personne vue deux fois


def adjust(scores, boxes, rules):
    """Scores sans les détections ignorées. Rétablit aussi un score que d'anciennes règles avaient baissé.

    rules : Rules, ou seulement une liste de zones.
    """
    rules = rules if isinstance(rules, Rules) else Rules(rules)
    out = dict(scores)
    for group in out:
        mine = [(b[1], bool(hidden(b[2:6], rules))) for b in boxes if b[0] == group]
        if any(off for _, off in mine):
            out[group] = max((s for s, off in mine if not off), default=0.0)
        elif mine and max(s for s, _ in mine) > (out[group] or 0.0) + 0.001:  # au-delà de l'arrondi
            out[group] = max(s for s, _ in mine)
    return out


def crowd(boxes, rules):
    """Nombre de personnes nettement visibles sur une image, hors détections ignorées."""
    rules = rules if isinstance(rules, Rules) else Rules(rules)
    return sum(b[0] == "person" and b[1] >= CLEAR and not hidden(b[2:6], rules) for b in boxes)


def clean(zones):
    """Vérifie des zones reçues de l'interface et les arrondit."""
    if len(zones) > MAX_ZONES:
        raise ValueError(f"Pas plus de {MAX_ZONES} zones par caméra.")
    out = []
    for z in zones:
        x1, y1, x2, y2 = (round(min(1.0, max(0.0, float(v))), 4) for v in z)
        if not (x2 - x1 >= 0.01 and y2 - y1 >= 0.01):
            raise ValueError("Zone trop petite.")
        out.append([x1, y1, x2, y2])
    return out


def clusters(found, alike):
    """Regroupe des boîtes qui se ressemblent. found : [(moment, boîte)]. Renvoie [(moments, boîtes)], le plus grand d'abord."""
    centres, groups = np.empty((0, 4)), []
    for moment, box in found:
        b = np.asarray(box, float)
        best = -1
        if len(groups):
            w = np.clip(np.minimum(centres[:, 2], b[2]) - np.maximum(centres[:, 0], b[0]), 0, None)
            h = np.clip(np.minimum(centres[:, 3], b[3]) - np.maximum(centres[:, 1], b[1]), 0, None)
            area = (centres[:, 2] - centres[:, 0]) * (centres[:, 3] - centres[:, 1]) + (b[2] - b[0]) * (b[3] - b[1])
            iou = w * h / np.maximum(area - w * h, 1e-9)
            best = int(iou.argmax()) if iou.max() >= alike else -1
        if best < 0:
            centres = np.vstack([centres, b])
            groups.append(([moment], [box]))
        else:
            groups[best][0].append(moment)
            groups[best][1].append(box)
            centres[best] += (b - centres[best]) / len(groups[best][1])
    return sorted(groups, key=lambda g: -len(g[0]))


def surround(boxes):
    """Zone qui entoure des boîtes proches, sans les plus excentrées, avec une petite marge."""
    a = np.asarray(boxes, float)
    low, high = np.percentile(a[:, :2], 10, 0) - 0.01, np.percentile(a[:, 2:], 90, 0) + 0.01
    return [round(float(v), 4) for v in np.clip([*low, *high], 0, 1)]


def suggest(rejected, steady, wanted, zones, limit=6):
    """Propose des zones : là où l'utilisateur a écarté des détections, et là où un objet ne bouge jamais.

    rejected, steady : [(moment, boîte)] ; wanted : boîtes de sujets confirmés, à ne jamais couvrir.
    """
    out = []
    for reason, found, alike, least, days in (("corrections", rejected, 0.3, 3, 1), ("fixed", steady, 0.8, 8, 3)):
        for moments, boxes in clusters([f for f in found if not ignored(f[1], zones)], alike):
            count = len({int(m // 600) for m in moments})  # une rafale compte une fois
            zone = surround(boxes)
            if count < least or len({int(m // 86400) for m in moments}) < days:
                continue
            if (zone[2] - zone[0]) * (zone[3] - zone[1]) > 0.3 or any(ignored(w, [zone]) for w in wanted):
                continue
            if any(ignored(zone, [o["zone"]]) for o in out):
                continue
            out.append({"zone": zone, "count": count, "reason": reason})
    return sorted(out, key=lambda o: -o["count"])[:limit]
