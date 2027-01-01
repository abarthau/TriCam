"""Ménage : images justes mais sans intérêt."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import clutter, main
from app.clutter import FAR, OLD, STREET, TWIN
from app.zones import Rules
from tests.test_library import add, lib  # noqa: F401

NEAR, AWAY, OUT = (.4, .2, .6, .9), (.4, .3, .45, .45), (.1, .05, .25, .38)
ROAD = [[0, 0, 1, .4]]


def box(place, kind="person", score=.9):
    return [kind, score, *place]


def test_reasons():
    judge = lambda *b, **k: clutter.judge(list(b), Rules(), ROAD, **k)
    assert judge(box(AWAY)) == FAR and judge(box(OUT)) == STREET and judge(box(NEAR)) == 0 and judge() == 0
    assert judge(box((.4, .2, .45, .35))) == FAR | STREET
    assert judge(box(AWAY), box(NEAR)) == 0 and judge(box(OUT), box(NEAR, score=.35)) == 0  # quelqu'un chez vous
    assert judge(box((0, .5, .05, .6))) == 0  # coupé par le bord : il est proche
    assert judge(box(OUT), box(NEAR, "vehicle")) == STREET and judge(box(NEAR, "vehicle")) == 0  # voiture garée
    assert judge(box(AWAY), people=2) == 0 and judge(box(AWAY), people=1) == FAR
    assert clutter.judge([box(OUT)], Rules()) == 0  # rue pas dessinée
    assert clutter.judge([box(AWAY), box((.6, .2, .8, .9))], Rules([[.6, .2, .8, .9]])) == FAR  # zone à ignorer


@pytest.fixture
def full(lib):  # noqa: F811
    """Neuf images à conserver d'une caméra, d'il y a un jour sauf les deux dernières."""
    for h in range(9):
        add(lib, f"CAM20260105{h + 8:02d}0000.jpg", 230)
    lib.scan()
    ids = [r[0] for r in lib.db.execute("SELECT id FROM images ORDER BY taken")]
    with lib.db:
        lib.db.execute("UPDATE images SET verdict='keep',override=NULL,batch=NULL,leader=NULL,person=.9,vehicle=0,animal=0,hints=NULL,"
                       "beauty=.1,dull=NULL,taken=?,boxes=?", (time.time() - 86400, json.dumps([box(NEAR)])))
        for i, place in ((0, AWAY), (1, OUT)):
            lib.db.execute("UPDATE images SET boxes=? WHERE id=?", (json.dumps([box(place)]), ids[i]))
        lib.db.execute("UPDATE images SET batch=7 WHERE id IN (?,?,?)", ids[2:5])
        lib.db.execute("UPDATE images SET beauty=.5 WHERE id=?", (ids[3],))
        lib.db.execute("UPDATE images SET override='archive' WHERE id=?", (ids[4],))
        lib.db.execute("UPDATE images SET taken=taken-400*86400 WHERE id IN (?,?)", ids[7:])
        lib.db.execute("UPDATE images SET beauty=.6 WHERE id=?", (ids[8],))
    return lib, ids


def shown(lib, tab="tidy-keep", **k):  # noqa: F811
    end = time.time() + 10
    while (got := lib.list(tab, **k))["unjudged"] and time.time() < end:
        time.sleep(.05)
    return {i["id"]: i["dull"] for i in got["items"]}


def test_list(full):
    lib, ids = full
    assert shown(lib) == {ids[0]: FAR, ids[2]: TWIN, ids[7]: OLD}  # ids[8] est belle
    assert shown(lib, "tidy-archive") == {ids[4]: TWIN}  # la meilleure est restée dans « À conserver »
    lib.set_street(lib.db.execute("SELECT camera FROM images").fetchone()[0], ROAD)
    assert shown(lib)[ids[1]] == STREET and lib.zones() == {}
    assert shown(lib, why=TWIN) == {ids[2]: TWIN} and shown(lib, why=TWIN | FAR) == {}
    assert shown(lib, older=500).get(ids[7]) is None and shown(lib, media="video") == {}
    lib.set_favorite([ids[0]])
    lib.spare([ids[1]])
    assert shown(lib) == {ids[2]: TWIN, ids[7]: OLD}
    first, second = (lib.list("tidy-keep", limit=1, offset=n) for n in (0, 1))
    assert first["count"] == 2 and [first["items"][0]["id"], second["items"][0]["id"]] == [ids[7], ids[2]]  # la plus ancienne d'abord
    with lib.db:  # jugée belle peut-être : on attend sa note avant de la dire ancienne
        lib.db.execute("UPDATE images SET beauty=NULL WHERE id=?", (ids[7],))
    lib._judging = True
    assert lib.select_ids("tidy-keep") == [ids[2]]
    lib._judging = False


def test_one_of_a_group_always_stays(full):
    lib, ids = full
    for tab in ("tidy-keep", "tidy-archive"):
        lib.tidy_away(list(shown(lib, tab, why=TWIN)))
    assert lib.db.execute("SELECT id FROM images WHERE batch=7 AND trashed=0").fetchall()[0][0] == ids[3]
    assert shown(lib, why=TWIN) == shown(lib, "tidy-archive") == {}


def learned(lib):  # noqa: F811
    lib.learn(log=False)
    return lib.limits(), [tuple(r) for r in lib.db.execute("SELECT * FROM feedback ORDER BY path")]


def test_nothing_is_learnt(full):
    lib, ids = full
    with lib.db:  # assez de corrections pour que les images conservées comptent dans les seuils
        model = lib.db.execute("SELECT model FROM images LIMIT 1").fetchone()[0]
        for n in range(12):
            lib.db.execute("INSERT INTO feedback(path,at,wanted,model,person,vehicle,animal) VALUES(?,?,0,?,.62,0,0)", (f"x{n}", time.time(), model))
        lib.db.execute("UPDATE images SET person=.61")
        for n in range(6):  # des personnes lointaines, à peine sûres : ce sont elles que le ménage retire
            lib.db.execute("UPDATE images SET boxes=? WHERE id=?", (json.dumps([box(AWAY, score=.61)]), ids[n]))
        lib.db.execute("UPDATE images SET override=NULL,batch=NULL")
    before, far = learned(lib), list(shown(lib, why=FAR))
    assert len(far) == 6
    result = lib.tidy_away(far)
    assert result["done"] == 6 and result["adjusted"] == [] and learned(lib) == before
    assert lib.db.execute("SELECT COUNT(*) FROM tidied").fetchone()[0] == 6
    lib.purge(far[:3])
    assert learned(lib) == before  # même une fois supprimées
    lib.restore(far[3:])
    assert lib.db.execute("SELECT COUNT(*) FROM tidied").fetchone()[0] == 3 and learned(lib) == before
    rows = lib.db.execute("SELECT override,trashed,useful FROM images WHERE id IN (?,?,?)", far[3:]).fetchall()
    assert {tuple(r) for r in rows} == {(None, 0, 1)} and shown(lib, why=FAR) == {}  # à sa place, et plus proposée


def test_ordinary_trash_still_teaches(full):
    lib, ids = full
    lib.trash([ids[0]])
    assert lib.db.execute("SELECT wanted FROM feedback").fetchone()[0] == 0 and not lib.db.execute("SELECT 1 FROM tidied").fetchone()


def test_routes(full, monkeypatch):
    lib, ids = full
    monkeypatch.setattr(main, "library", lib)
    monkeypatch.setattr(main, "accounts", main.Accounts(lib, "admin", ""))
    c = TestClient(main.app, headers={"X-TriCam": "1"})
    shown(lib)
    got = c.get(f"/api/images?tab=tidy-keep&why={TWIN}").json()
    r = c.post("/api/trash", json={"tab": "tidy-keep", "why": TWIN, "older": 180, "shown": got["list"]}).json()
    assert r["done"] == 1 and not lib.db.execute("SELECT 1 FROM feedback").fetchone()
    assert c.post("/api/trash", json={"ids": [ids[0]], "tidy": True}).json()["done"] == 1 and not lib.db.execute("SELECT 1 FROM feedback").fetchone()
    assert c.post("/api/spare", json={"ids": [ids[7]]}).json()["done"] == 1
    assert c.put("/api/street", json={"camera": "inconnue", "zones": ROAD}).status_code == 400
