"""Repère les images de peu d'intérêt parmi celles à conserver, pour proposer du ménage.

Tout vient des détections déjà enregistrées : aucune image n'est relue, personne n'est reconnu.
"""
from . import zones

FAR, STREET, TWIN, OLD = 1, 2, 4, 8  # motifs, à additionner
SEEN = 0.3  # une détection plus faible ne compte pas
SMALL = {"person": 0.22, "animal": 0.10, "vehicle": 0.15}  # plus grand côté d'un sujet lointain, en part de l'image
EDGE = 0.01  # un sujet coupé par le bord est proche, même si on en voit peu


def _far(b):
    cut = b[2] < EDGE or b[3] < EDGE or b[4] > 1 - EDGE or b[5] > 1 - EDGE
    return not cut and max(b[4] - b[2], b[5] - b[3]) < SMALL[b[0]]


def _outside(b, street):
    """Les pieds (ou les roues) sont-ils dans la rue ? Une personne chez vous peut la cacher en partie : sa tête n'indique rien."""
    x, y = (b[2] + b[4]) / 2, b[5]
    return any(z[0] <= x <= z[2] and z[1] <= y <= z[3] for z in street)


def judge(boxes, rules, street=(), people=None):
    """Motifs FAR et STREET d'une image ; ils valent pour tous ses sujets, sinon 0.

    people : plus grand nombre de personnes vues dans une vidéo. S'il dépasse ce que montrent les détections,
    quelqu'un est passé à un autre moment : on ne sait pas où, donc rien n'est proposé.
    """
    seen = [b for b in boxes if b[1] >= SEEN and not zones.hidden(b[2:6], rules)]
    # Une voiture garée ne dit rien d'une image où quelqu'un passe.
    main = [b for b in seen if b[0] != "vehicle"] or seen
    if not main or (people or 0) > sum(b[0] == "person" for b in main):
        return 0
    return FAR * all(map(_far, main)) + STREET * all(_outside(b, street) for b in main)
