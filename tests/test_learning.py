"""Filtre par sujet, et seuils ajustés d'après les corrections."""
import sqlite3
import time

import pytest

from app import learning
from app import library as L


@pytest.fixture
def lib(tmp_path):
    (tmp_path / "img").mkdir()
    lib = L.Library(tmp_path / "img", tmp_path / "data", tmp_path)
    yield lib
    lib.close()


def add(lib, name, person=0.0, animal=0.0, gap=60):
    p = lib.root / name
    p.write_bytes(b"x" * 10)
    st = p.stat()
    n = lib.db.execute("SELECT COUNT(*) FROM images").fetchone()[0]
    with lib.lock, lib.db:
        return lib.db.execute("INSERT INTO images(path,folder,camera,source,taken,size,mtime,model,person,vehicle,animal) VALUES(?,'','c','c',?,?,?,'m',?,0,?)",
                              (name, time.time() - 1e6 + n * gap, 10, st.st_mtime, person, animal)).lastrowid


def kind(lib, i):
    return lib.get(i)["kind"]


def test_subject_filter(lib):
    a, b, c = add(lib, "a.jpg", person=.1), add(lib, "b.jpg", person=.06, animal=.15), add(lib, "c.jpg", animal=.049)
    lib.classify()
    ids = lambda s: set(lib.select_ids("false", subject=s))
    assert ids("person") == {a, b} and ids("animal") == {b} and ids("vehicle") == set() and ids("none") == {c}
    assert lib.list("false", subject="none")["count"] == 1 and lib.list("false")["count"] == 3


def test_threshold_rises_after_rejections_only_for_that_subject(lib):
    hedge = [add(lib, f"h{i}.jpg", animal=.52 + i / 100) for i in range(12)]
    more = add(lib, "encore.jpg", animal=.55)
    cat, someone = add(lib, "chat.jpg", animal=.9), add(lib, "qui.jpg", person=.55)
    lib.classify()
    assert kind(lib, more) == "keep"
    assert lib.trash(hedge[:9])["adjusted"] == []  # pas encore assez de corrections
    assert lib.trash(hedge[9:])["adjusted"]
    limits = lib.limits(camera="c")
    assert limits["animal"][1] > .6 and limits["person"] == (.2, .5)
    # L'image douteuse passe à vérifier, jamais directement en faux positif.
    assert kind(lib, more) == "review" and kind(lib, cat) == "keep" and kind(lib, someone) == "keep"


def test_forget_and_switch_off(lib):
    ids = [add(lib, f"h{i}.jpg", animal=.6) for i in range(12)]
    lib.classify()
    lib.trash(ids)
    assert lib.limits(camera="c")["animal"] != (.2, .5)
    lib.save_settings({"learn": False})
    assert lib.limits(camera="c")["animal"] == (.2, .5)
    lib.save_settings({"learn": True})
    assert lib.limits(camera="c")["animal"] != (.2, .5)
    lib.forget_corrections()
    assert lib.limits(camera="c")["animal"] == (.2, .5) and lib.corrections()["rejected"] == 0


def test_restore_cancels_the_correction(lib):
    ids = [add(lib, f"h{i}.jpg", animal=.6) for i in range(12)]
    lib.classify()
    lib.trash(ids)
    lib.restore(ids)
    assert lib.corrections()["rejected"] == 0 and lib.limits(camera="c")["animal"] == (.2, .5)


def test_automatic_trash_teaches_nothing(lib):
    ids = [add(lib, f"h{i}.jpg", animal=.6) for i in range(12)]
    lib.classify()
    lib.trash(ids, auto=True)
    assert lib.corrections()["rejected"] == 0


def test_corrections_survive_final_deletion(lib):
    ids = [add(lib, f"h{i}.jpg", animal=.6) for i in range(12)]
    lib.classify()
    lib.trash(ids)
    limits = lib.limits(camera="c")
    lib.purge(ids)
    lib.learn()
    assert lib.limits(camera="c") == limits != {}


def test_low_threshold_never_hides_a_confirmed_subject():
    rejected = [.21 + i / 200 for i in range(40)]
    assert learning.adjust(.2, .5, rejected, [], [])[0] > .35
    assert learning.adjust(.2, .5, rejected, [.25], [])[0] <= .25
    assert learning.adjust(.2, .5, rejected, [.12], [])[0] >= .2  # un seul sujet manqué ne suffit pas
    assert learning.adjust(.2, .5, rejected, [.12] * 3, [])[0] == .12
    assert learning.adjust(.2, .5, [.9] * 500, [], [])[0] <= .5  # borné par le seuil haut des réglages


def test_good_images_hold_the_high_threshold():
    assert learning.adjust(.2, .5, [.55] * 10, [], [.52] * 50) == (.2, .5)


def test_older_catalogue_gets_the_new_column(tmp_path):
    (tmp_path / "data").mkdir()
    db = sqlite3.connect(tmp_path / "data/tricam.db")
    db.executescript(L.SCHEMA.replace("feedback", "inutile"))
    db.execute("INSERT INTO images(path,folder,camera,taken,size,mtime,model,person) VALUES('a','','c',0,1,0,'m',0.3)")
    db.commit(); db.close()
    lib = L.Library(tmp_path, tmp_path / "data", tmp_path)
    lib.classify()
    assert lib.list("review", subject="person")["count"] == 1
    lib.close()
