"""Seuils ajustés d'après les corrections : images écartées ou gardées par l'utilisateur."""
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
