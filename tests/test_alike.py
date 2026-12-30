"""Apprentissage par caméra : seuils propres et détections qui ressemblent à celles déjà écartées."""
import os
import time

import numpy as np
import pytest
from PIL import Image

from app import learning
from app import library as L

DAY = 86400
SPOT = [.1, .2, .3, .7]


def look(kind, seed=0):
    """Un motif net et stable, avec un peu de bruit, comme un objet fixe filmé plusieurs fois."""
    y, x = np.mgrid[0:120, 0:80]
    base = {"branche": 128 + 90 * np.sin(x / 7 + y / 11), "personne": 60 + 150 * (((x - 40) / 18) ** 2 + ((y - 60) / 50) ** 2 < 1)}[kind]
    return np.clip(base + np.random.default_rng(seed).normal(0, 12, base.shape), 0, 255).astype(np.uint8)


class Finder:
    """Trouve ce que le test a caché dans l'image : l'intensité du premier pixel donne le numéro du scénario."""
    info, scenes = "essai", {}

    def __init__(self, *_, **__):
        pass

    def analyse_change(self, im, area, before):
        return None

    def analyse(self, im, deep, ignored_zones=()):
        boxes = [["person", s, *spot] for _, s, spot in self.scenes[round(im.getpixel((2, 2))[0] / 5)]]
        return {"person": max([b[1] for b in boxes], default=0.0), "vehicle": 0.0, "animal": 0.0}, sorted(boxes, key=lambda b: -b[1])


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "Detector", Finder)
    monkeypatch.setattr(Finder, "scenes", {})
    (tmp_path / "img").mkdir()
    lib = L.Library(tmp_path / "img", tmp_path / "data", tmp_path)
    lib.save_settings({"similar": False, "neighbour_seconds": 0})
    yield lib
    settle(lib)
    lib.close()


def settle(lib):
    lib._teacher.submit(lambda: None).result(20)


def shoot(lib, day, *things, camera="A"):
    """Ajoute une photo ; things : (motif, score, boîte)."""
    n = len(Finder.scenes) + 1
    Finder.scenes[n] = things
    a = np.full((480, 640, 3), 100, np.uint8)
    for kind, _, (x1, y1, x2, y2) in things:
        part = Image.fromarray(look(kind, n)).resize((round((x2 - x1) * 640), round((y2 - y1) * 480)))
        a[round(y1 * 480):round(y1 * 480) + part.height, round(x1 * 640):round(x1 * 640) + part.width] = np.asarray(part)[..., None]
    a[:16, :16] = n * 5
    p = lib.root / f"{camera}2601{day:02d}08{n:02d}0010.jpg"
    Image.fromarray(a).save(p, quality=95)
    os.utime(p, (time.time() - 3600,) * 2)
    return p.name


def kinds(lib):
    return {r["path"]: r["kind"] for r in lib.db.execute("SELECT path,kind FROM images WHERE trashed=0")}


def reject(lib, names):
    lib.trash([r["id"] for r in lib.db.execute("SELECT id,path FROM images").fetchall() if r["path"] in names])
    settle(lib)


def test_repeated_mistake_is_recognised(lib):
    wrong = [shoot(lib, d, ("branche", .8, SPOT)) for d in (1, 2, 3)]
    same = shoot(lib, 4, ("branche", .8, SPOT))
    weaker = shoot(lib, 5, ("branche", .3, SPOT))
    someone = shoot(lib, 6, ("personne", .8, SPOT))  # une vraie personne au même endroit
    both = shoot(lib, 7, ("branche", .8, SPOT), ("personne", .9, [.6, .2, .8, .7]))
    elsewhere = shoot(lib, 8, ("branche", .8, [.6, .2, .8, .7]))
    other = shoot(lib, 9, ("branche", .8, SPOT), camera="B")
    lib.scan()
    reject(lib, wrong[:1])
    assert kinds(lib)[same] == "keep"  # un refus ne suffit pas
    reject(lib, wrong[1:])
    # Un cran de moins, jamais deux ; ni les autres sujets, ni les autres endroits, ni les autres caméras.
    assert kinds(lib) == {same: "review", weaker: "false", someone: "keep", both: "keep", elsewhere: "keep", other: "keep"}
    assert any(e["label"] == "Images reclassées selon vos corrections" and e["detail"] == "A · 640×480" for e in lib.events()["items"])
    # Une nouvelle image profite aussitôt de ce qui est appris.
    later, person = shoot(lib, 10, ("branche", .85, SPOT)), shoot(lib, 11, ("personne", .85, SPOT))
    lib.scan()
    assert kinds(lib)[later] == "review" and kinds(lib)[person] == "keep"
    # Interrupteur, puis oubli.
    lib.save_settings({"learn": False})
    assert kinds(lib)[later] == "keep"
    lib.save_settings({"learn": True})
    assert kinds(lib)[later] == "review"
    lib.forget_corrections()
    assert kinds(lib)[later] == "keep"


def test_one_burst_counts_once_and_restoring_undoes(lib):
    burst = []
    for s in range(4):
        n = shoot(lib, 1, ("branche", .8, SPOT))
        new = f"A26010108000{s}10.jpg"
        os.rename(lib.root / n, lib.root / new)
        burst.append(new)
    same, others = shoot(lib, 4, ("branche", .8, SPOT)), [shoot(lib, 2, ("branche", .8, SPOT))]
    lib.scan()
    reject(lib, burst)
    assert kinds(lib)[same] == "keep"
    reject(lib, others)
    assert kinds(lib)[same] == "review"
    lib.restore(lib.select_ids("trash"))
    settle(lib)
    assert kinds(lib)[same] == "keep"


def test_confirmed_subject_weighs_more(lib):
    wrong = [shoot(lib, d, ("branche", .8, SPOT)) for d in (1, 2, 3)]
    kept, same = shoot(lib, 4, ("branche", .8, SPOT)), shoot(lib, 5, ("branche", .8, SPOT))
    lib.scan()
    ids = {r["path"]: r["id"] for r in lib.db.execute("SELECT id,path FROM images")}
    lib.set_override([ids[kept]], "keep")
    reject(lib, wrong)
    assert kinds(lib)[same] == "keep"


def test_alerts_and_zones_follow(lib, monkeypatch):
    wrong = [shoot(lib, d, ("branche", .8, SPOT)) for d in (1, 2, 3)]
    lib.scan()
    reject(lib, wrong)
    sent = []
    monkeypatch.setattr(lib, "_send", lambda *a: sent.append(a[3]))
    cfg = {**lib.settings(), "alerts": [{"id": "a", "enabled": True, "cameras": [], "subjects": ["person"], "from": "00:00",
                                         "to": "00:00", "pause": 0}]}
    boxes = [["person", .8, *SPOT]]
    got = {"scores": {"person": .8, "vehicle": 0, "animal": 0}, "boxes": boxes}
    lib._alert("A · 640×480", time.time(), {**got, "hints": [-1]}, False, cfg)
    lib._sender.submit(lambda: None).result(5)
    assert not sent
    lib._alert("A · 640×480", time.time(), {**got, "hints": None}, False, cfg)
    lib._sender.submit(lambda: None).result(5)
    assert sent == [["person"]]
    limits = {"person": (.2, .5)}
    assert lib._levels("A", {"person": 0}, boxes, [-1], limits, {"A": [[0, 0, 1, 1]]}) == {"person": 0}


def test_each_camera_has_its_thresholds(lib):
    for camera, score in (("A", .55), ("B", .9)):
        for i in range(12):
            shoot(lib, 1 + i, ("personne", score, [.05 * i, .1, .05 * i + .2, .6]), camera=camera)
    last = shoot(lib, 20, ("personne", .55, [.7, .3, .9, .8]))
    lib.scan()
    names = [n for n in kinds(lib) if n.startswith("A") and n != last]
    reject(lib, names)
    a, b = (lib.limits(camera=f"{c} · 640×480")["person"] for c in "AB")
    assert a[1] > .55 and b == (.2, .5) and lib.limits()["person"] == (.2, .5)
    assert kinds(lib)[last] == "review"
    assert lib.corrections()["cameras"][0]["limits"]["person"] == a
    lib.rename_cameras({"A · 640×480": "Jardin"})
    settle(lib)
    assert lib.limits(camera="Jardin")["person"] == a and kinds(lib)[last] == "review"


def test_corrections_from_an_older_version(lib):
    wrong = [shoot(lib, d, ("branche", .8, SPOT)) for d in (1, 2, 3)]
    same = shoot(lib, 4, ("branche", .8, SPOT))
    lib.scan()
    reject(lib, wrong)
    with lib.db:  # comme si tout avait été fait avant la 1.7.0
        lib.db.execute("UPDATE feedback SET source=NULL,taken=NULL,boxes=NULL,marks=NULL")
        lib.db.execute("UPDATE images SET marks=NULL,hints=NULL")
        lib.db.execute("DELETE FROM settings WHERE key='taught'")
    lib._examples = {}
    lib.classify()
    assert kinds(lib)[same] == "keep"
    lib.scan()
    settle(lib)
    assert kinds(lib)[same] == "review"


def test_marks_are_stable():
    im = Image.fromarray(look("branche"))
    a, b = (learning.unpack(learning.marks(i, [["person", .9, 0, 0, 1, 1]]))[0] for i in (im, im.point(lambda v: v * .7 + 30)))
    assert a @ b > .98  # la luminosité ne compte pas
    assert not learning.unpack(learning.marks(Image.new("L", (90, 90), 120), [["person", .9, 0, 0, 1, 1]])).any()
