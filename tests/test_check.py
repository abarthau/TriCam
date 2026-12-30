"""Vérification de près des détections incertaines."""
import pytest
from PIL import Image

from app import detector
from app.zones import Rules
from tests.test_library import FakeDetector, add, lib  # noqa: F401

BOX = [.4, .4, .6, .7]


def finder(whole, close):
    """Détecteur dont l'analyse renvoie `whole` pour l'image entière, et `close` pour un cadrage serré."""
    d = object.__new__(detector.Detector)
    d.views = []

    def detect(_, size):
        d.views.append(size)
        found = whole if size == (1000, 1000) else close
        return {g: max([b[1] for b in found if b[0] == g], default=.01) for g in detector.GROUPS}, [list(b) for b in found]
    d.detect = detect
    return d


def middle(score):  # la même boîte, vue dans le carré de 660 pixels qui l'entoure
    return ["person", score, .5 - .1 / .66, .5 - .15 / .66, .5 + .1 / .66, .5 + .15 / .66]


@pytest.mark.parametrize("before,again,after", [
    (.9, 0, .9),  # sûre : pas de vérification
    (.6, .9, .735), (.3, .8, .49),  # retrouvée : confirmée
    (.3, 0, .122),  # introuvable de près : écartée
    (.6, 0, .3),  # plutôt sûre au départ : reste à vérifier
    (.1, .9, .1),  # trop faible pour être regardée
])
def test_close_look(before, again, after):
    d = finder([["person", before, *BOX]], [middle(again)] if again else [])
    scores, boxes = d.analyse(Image.new("RGB", (1000, 1000)), detector.CHECK)
    assert scores["person"] == boxes[0][1] == pytest.approx(after, abs=.002) and boxes[0][2:] == BOX
    assert len(d.views) == (2 if .2 <= before < .85 else 1)


def test_ignored_detections_are_not_checked():
    d = finder([["person", .5, *BOX]], [])
    im = Image.new("RGB", (1000, 1000))
    assert d.analyse(im, detector.CHECK, Rules([BOX]))[0]["person"] == .5 and len(d.views) == 1
    assert d.analyse(im, False)[0]["person"] == .5 and len(d.views) == 2


def test_older_doubtful_images_are_read_once_more(lib):  # noqa: F811
    for hour, grey in ((5, 0), (6, 90), (7, 90), (8, 250)):
        add(lib, f"A260105{hour:02d}000010.jpg", grey)
    lib.scan()
    lib.set_override([i["id"] for i in lib.list("review")["items"] if "07000010" in i["path"]], "keep")
    with lib.lock, lib.db:
        lib.db.execute("DELETE FROM settings WHERE key='checked'")
    FakeDetector.calls = 0
    lib.scan()
    lib.scan()
    assert FakeDetector.calls == 1 and lib.stats()["files"]["done"] == lib.stats()["files"]["total"] == 4
