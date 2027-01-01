"""Suggestions de favoris."""
import json
import time

import numpy as np
from PIL import Image

from app import beauty
from tests.test_library import add, lib  # noqa: F401


def picture(soft=False, dark=False):
    rng = np.random.default_rng(1)
    im = Image.fromarray(rng.integers(20, 235, (75, 100, 3), np.uint8)).resize((400, 300), Image.NEAREST)
    if soft:
        im = im.resize((20, 15)).resize((400, 300), Image.BICUBIC)
    return im.point(lambda v: v // 12) if dark else im


def who(kind="person", score=.9, box=(.35, .2, .6, .9)):
    return [[kind, score, *box]]


def test_what_makes_a_good_image():
    good = beauty.judge(picture(), who(), [])
    assert good >= beauty.SHOWN and beauty.judge(picture(), who("animal"), []) == good
    assert beauty.judge(picture(), who() + who("vehicle", .4, (0, 0, .2, .2)), []) == 0  # jamais de véhicule
    assert beauty.judge(picture(), who("vehicle"), []) == beauty.judge(picture(), who(score=.4), []) == beauty.judge(picture(), [], []) == 0
    for worse in (beauty.judge(picture(soft=True), who(), []), beauty.judge(picture(dark=True), who(), []),
                  beauty.judge(picture(), who(box=(.35, 0, .6, .7)), []),  # tête coupée
                  beauty.judge(picture(), who(box=(0, .2, .25, .9)), []),
                  beauty.judge(picture(), who(box=(.5, .5, .53, .6)), [])):  # trop loin
        assert worse < good * .8
    assert beauty.judge(picture(), who(), [[.3, .1, .7, 1]]) == 0  # zone à ignorer


def test_suggestions(lib):
    names = [f"CAM20260105{h:02d}0000.jpg" for h in range(8, 16)]
    for n in names:
        add(lib, n, 230)
    lib.scan()
    ids = [r[0] for r in lib.db.execute("SELECT id FROM images ORDER BY taken")]
    with lib.db:
        lib.db.execute("UPDATE images SET override='keep',batch=NULL,person=.9,vehicle=0,animal=0,beauty=NULL,boxes=?", (json.dumps(who()),))
        lib.db.execute("UPDATE images SET boxes=? WHERE id=?", (json.dumps(who(box=(.45, .4, .55, .7))), ids[0]))  # moins bien cadrée
        lib.db.execute("UPDATE images SET override='archive' WHERE id=?", (ids[1],))
        lib.db.execute("UPDATE images SET override='false' WHERE id=?", (ids[2],))
        lib.db.execute("UPDATE images SET boxes=? WHERE id=?", (json.dumps(who() + who("vehicle")), ids[3]))
        lib.db.execute("UPDATE images SET taken=taken-3590 WHERE id=?", (ids[5],))  # dix secondes après ids[4] : même scène
    for i in ids:
        picture().save(lib.thumbs / f"{i}.jpg", quality=90)
    picture(soft=True).save(lib.thumbs / f"{ids[6]}.jpg")
    assert lib.list("suggest")["unjudged"] == 8
    end = time.time() + 10
    while (got := lib.list("suggest"))["unjudged"] and time.time() < end:
        time.sleep(.05)
    shown = [i["id"] for i in got["items"]]
    assert ids[1] in shown and ids[7] in shown and len({ids[4], ids[5]} & set(shown)) == 1
    assert not {ids[2], ids[3], ids[6]} & set(shown) and got["count"] == len(shown)
    notes = dict(lib.db.execute("SELECT id,beauty FROM images").fetchall())
    assert [notes[i] for i in shown] == sorted((notes[i] for i in shown), reverse=True) and notes[ids[0]] < notes[ids[7]]
    lib.decline([ids[7]])
    lib.set_favorite([ids[4]])
    shown = [i["id"] for i in lib.list("suggest")["items"]]
    assert not {ids[4], ids[5], ids[7]} & set(shown)  # refusée, et scène qui a déjà son favori
    assert lib.list("suggest", media="video")["items"] == [] and lib.list("suggest", grouped=True)["groups"] is None


def test_new_images_are_judged_at_once(lib):
    add(lib, "CAM20260105080000.jpg", 230)
    lib.scan()
    assert lib.db.execute("SELECT beauty FROM images").fetchone()[0] is not None
