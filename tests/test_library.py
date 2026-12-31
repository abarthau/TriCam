import os
import time

import numpy as np
import pytest
from PIL import Image

from app import library as L


class FakeDetector:
    """Le niveau de gris de l'image sert de score « personne »."""
    info = "test"
    calls = 0

    def __init__(self, *_, **__):
        pass

    def analyse_change(self, im, area, before):
        return None

    def analyse(self, im, deep, ignored_zones=()):
        FakeDetector.calls += 1
        s = im.getpixel((10, 10))[0] / 255
        return {"person": s, "vehicle": 0.0, "animal": 0.0}, [["person", s, 0, 0, 1, 1]]


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "Detector", FakeDetector)
    (tmp_path / "img").mkdir()
    lib = L.Library(tmp_path / "img", tmp_path / "data", tmp_path)
    yield lib
    lib.close()


def add(lib, rel, grey, age=3600):
    p = lib.root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.full((480, 640, 3), grey, np.uint8)).save(p)
    os.utime(p, (time.time() - age,) * 2)
    return p


def verdicts(lib):
    return {r["path"]: r["verdict"] for r in lib.db.execute("SELECT path,verdict FROM images")}


def test_names():
    assert L.parse_name("DCS-5020L2026122003175301.jpg", 0)[0] == "DCS-5020L"
    for n in ("DCS-5020L2026122003175301.jpg", "A26122003175310.jpg"):
        assert time.strftime("%Y%m%d%H%M%S", time.localtime(L.parse_name(n, 0)[1])) == "20261220031753"
    assert L.parse_name("snap.jpg", 42) == ("snap", 42)


def test_classify_and_neighbours(lib):
    add(lib, "d/A26010508000010.jpg", 230)
    add(lib, "d/A26010508000310.jpg", 0)
    add(lib, "d/A26010508100010.jpg", 0)
    add(lib, "d/A26010509000010.jpg", 90)
    lib.scan()
    assert list(verdicts(lib).values()).count("false") == 1
    v = verdicts(lib)
    assert v["d/A26010508000010.jpg"] == "keep"
    assert v["d/A26010508000310.jpg"] == "review"  # voisine
    assert v["d/A26010508100010.jpg"] == "false"
    assert v["d/A26010509000010.jpg"] == "review"  # score intermédiaire
    lib.save_settings({"neighbour_seconds": 0, "low": 0.4})
    assert list(verdicts(lib).values()).count("false") == 3


def test_ignores_fresh_and_other_files(lib):
    add(lib, "d/A26010508000010.jpg", 0, age=0)
    (lib.root / "video.264").write_bytes(b"x")
    lib.scan()
    assert verdicts(lib) == {}
    assert (lib.root / "video.264").exists()


def test_corrupt_is_never_trashed(lib):
    p = lib.root / "A26010508000010.jpg"
    p.write_bytes(b"\xff\xd8bad")
    os.utime(p, (1e9, 1e9))
    lib.save_settings({"auto_trash": True})
    lib.scan()
    assert verdicts(lib) == {p.name: "error"} and p.exists()


def test_trash_restore_purge(lib):
    p = add(lib, "d/images/A26010508000010.jpg", 0)
    content = p.read_bytes()
    lib.scan()
    ids = lib.select_ids("false")
    assert lib.trash(ids)["done"] == 1
    assert not p.exists() and (lib.root / L.TRASH / "d/images" / p.name).read_bytes() == content
    lib.scan()
    assert lib.stats()["tabs"]["trash"]["count"] == 1
    assert lib.restore(ids)["done"] == 1
    assert p.read_bytes() == content and lib.select_ids("keep") == ids
    assert lib.purge(ids)["done"] == 0 and p.exists()  # hors corbeille : intouchable
    lib.trash(ids)
    assert lib.purge(ids)["done"] == 1
    assert lib.stats()["tabs"] == {} and not (lib.root / L.TRASH).exists()


def test_trash_refuses_changed_file(lib):
    p = add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    add(lib, p.name, 255, age=100)
    assert lib.trash(lib.select_ids("false"))["failed"] == 1 and p.exists()


def test_restore_never_overwrites(lib):
    p = add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    ids = lib.select_ids("false")
    lib.trash(ids)
    p.write_bytes(b"nouveau")
    assert lib.restore(ids)["failed"] == 1 and p.read_bytes() == b"nouveau"


def test_auto_trash_and_retention(lib):
    add(lib, "A26010508000010.jpg", 0)
    keep = add(lib, "A26010509000010.jpg", 250)
    lib.save_settings({"auto_trash": True, "retention_days": 7})
    lib.scan()
    assert lib.stats()["tabs"]["trash"]["count"] == 1 and keep.exists()
    with lib.lock, lib.db:
        lib.db.execute("UPDATE images SET trashed_at=trashed_at-8*86400 WHERE trashed_at IS NOT NULL")
    lib.scan()
    assert "trash" not in lib.stats()["tabs"] and keep.exists()


def test_empty_share_keeps_catalogue(lib):
    p = add(lib, "A26010508000010.jpg", 0)
    add(lib, "A26010509000010.jpg", 0)
    lib.scan()
    moved = lib.root.with_name("ailleurs")
    lib.root.rename(moved)
    lib.root.mkdir()
    lib.scan()
    assert len(verdicts(lib)) == 2
    lib.root.rmdir()
    moved.rename(lib.root)
    p.unlink()
    lib.scan()
    assert len(verdicts(lib)) == 1


def test_api(tmp_path, monkeypatch):
    import importlib
    from fastapi.testclient import TestClient
    monkeypatch.setattr(L, "Detector", FakeDetector)
    (tmp_path / "i").mkdir()
    for k, v in {"IMAGES": tmp_path / "i", "DATA": tmp_path / "d", "PASSWORD": "test"}.items():
        monkeypatch.setenv(f"TRICAM_{k}", str(v))
    import app.main as M
    M = importlib.reload(M)
    add(M.library, "A26010508000010.jpg", 0)
    M.library.scan()
    c = TestClient(M.app)
    assert c.get("/health").status_code == 200
    assert c.get("/api/stats").status_code == 401 and c.get("/").status_code == 401
    c.auth = ("admin", "test")
    assert c.get("/").status_code == 200
    assert c.get("/api/events", params={"kind": "scan"}).json()["count"] == 1
    for days in (7, 365, 0):
        assert c.get("/api/dashboard", params={"days": days}).status_code == 200
    assert c.get("/api/version").json()["current"] and c.get("/logo.svg").status_code == 200
    body = {"tab": "false", "expected": 1}
    assert c.post("/api/trash", json=body).status_code == 403
    c.headers["X-TriCam"] = "1"
    cfg = c.get("/api/settings").json()
    assert c.put("/api/settings", json={**cfg, "theme": "ocean"}).json()["theme"] == "ocean"
    assert c.put("/api/settings", json={**cfg, "theme": "inconnu"}).status_code == 422
    assert c.post("/api/trash", json={**body, "expected": 5}).status_code == 409
    assert c.post("/api/trash", json={"tab": "keep", "expected": 0}).status_code == 400
    # Une image arrivée après l'affichage de la liste n'est ni bloquante ni emportée.
    shown = c.get("/api/images", params={"tab": "false"}).json()["list"]
    add(M.library, "A26010509000010.jpg", 0)
    M.library.scan()
    assert c.post("/api/trash", json={"tab": "false", "shown": "inconnu"}).status_code == 409
    assert c.post("/api/trash", json={"tab": "false", "shown": shown}).json()["done"] == 1
    assert c.get("/api/images", params={"tab": "trash"}).json()["count"] == 1
    assert c.get("/api/images", params={"tab": "false"}).json()["count"] == 1
    M.library.close()


def test_dashboard(lib):
    today = time.strftime("%y%m%d", time.localtime())
    add(lib, f"A{today}00000110.jpg", 0)
    add(lib, f"A{today}00000120.jpg", 255)
    add(lib, "B26010508000010.jpg", 0)
    lib.save_settings({"neighbour_seconds": 0})
    lib.scan()
    d = lib.dashboard(7)
    assert len(d["periods"]) == 7 and not d["monthly"] and len(d["hours"]) == 24
    assert (d["periods"][-1]["false"], d["periods"][-1]["keep"], d["hours"][0]["false"]) == (1, 1, 1)
    full = lib.dashboard(0)
    assert full["monthly"] and sum(p["false"] for p in full["periods"]) == 2
    assert full["periods"][0]["key"] == "2026-01"
    camera = [c["key"] for c in full["cameras"] if c["key"].startswith("B")][0]
    assert sum(p["false"] for p in lib.dashboard(0, camera)["periods"]) == 1
    lib.trash(lib.select_ids("false"))
    assert sum(p["false"] for p in lib.dashboard(0)["periods"]) == 2  # corbeille comprise


def test_updates(monkeypatch):
    from app import updates as U
    monkeypatch.setattr(U, "__version__", "1.9.0")
    monkeypatch.setattr(U, "_download", lambda: '__version__ = "1.10.0"\n')
    assert U.check()["update"] and U.info()["latest"] == "1.10.0" and not U.due()
    monkeypatch.setattr(U, "_download", lambda: '__version__ = "1.9.0"\n')
    assert not U.check()["update"]
    monkeypatch.setattr(U, "_download", lambda: "")
    assert U.check()["error"] and not U.info()["update"]


def test_events_and_freed_space(lib):
    a, b = add(lib, "A26010508000010.jpg", 0), add(lib, "A26010509000010.jpg", 0)
    total = a.stat().st_size + b.stat().st_size
    lib.scan()
    n = lib.events()["count"]
    lib.scan()
    assert lib.events()["count"] == n  # analyse sans nouveauté : rien au journal
    scan = lib.events("scan")["items"][0]
    assert scan["count"] == 2 and "2 faux positif(s)" in scan["detail"]
    ids = lib.select_ids("false")
    lib.trash(ids[:1])
    lib.trash(ids[1:])
    trash = lib.events("trash")
    assert trash["count"] == 1  # actions rapprochées regroupées
    assert (trash["items"][0]["count"], trash["items"][0]["bytes"]) == (2, total)
    assert sum(f["freed"] for f in lib.dashboard(7)["freed"]) == 0  # la corbeille ne libère rien
    lib.purge(ids)
    d = lib.dashboard(7)
    assert (d["freed"][-1]["freed"], d["freed"][-1]["count"], len(d["freed"])) == (total, 2, 7)
    assert sum(f["freed"] for f in lib.dashboard(0, "autre")["freed"]) == 0
    assert sum(f["freed"] for f in lib.dashboard(0)["freed"]) == total
    with lib.lock, lib.db:
        lib.db.execute("UPDATE freed SET at=at-10*86400")
    assert sum(f["freed"] for f in lib.dashboard(7)["freed"]) == 0
    assert sum(f["freed"] for f in lib.dashboard(30)["freed"]) == total


def test_purge_of_missing_file_frees_nothing(lib):
    add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    ids = lib.select_ids("false")
    lib.trash(ids)
    (lib.root / L.TRASH / "A26010508000010.jpg").unlink()
    assert lib.purge(ids)["done"] == 1
    assert sum(f["freed"] for f in lib.dashboard(7)["freed"]) == 0


def test_event_details(lib, monkeypatch):
    lib.save_settings({"low": 0.3})
    assert "0.2 → 0.3" in lib.events("settings")["items"][0]["detail"]
    lib.save_settings({"low": 0.3})
    assert lib.events("settings")["count"] == 1
    add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    lib.trash(lib.select_ids("false"))
    add(lib, "A26010508000010.jpg", 0)
    lib.restore(lib.select_ids("trash"))
    event = lib.events("restore")["items"][0]
    assert event["level"] == "warning" and event["count"] == 0
    monkeypatch.setattr(L, "MAX_EVENTS", 3)
    for i in range(6):
        lib.log_event("system", f"e{i}")
    assert lib.events()["count"] == 3


def test_dashboard_subjects_heat_latest(lib):
    add(lib, "A26010508300010.jpg", 255)  # lundi 5 janvier 2026, 8 h 30
    add(lib, "A26010509000010.jpg", 0)
    lib.scan()
    d = lib.dashboard(0)
    assert d["subjects"] == {"person": 1, "vehicle": 0, "animal": 0}
    assert d["heat"][0][8] == 1 and sum(map(sum, d["heat"])) == 1
    assert [i["path"] for i in d["latest"]] == ["A26010508300010.jpg"]
    lib.save_settings({"animal": False})
    assert "animal" not in lib.dashboard(0)["subjects"]


def test_partial_classify_matches_full(lib):
    greys = [255, 0, 0, 90, 0, 255, 0, 0]
    for i, g in enumerate(greys):
        add(lib, f"A2601050800{i * 3:02d}10.jpg", g)
    lib.scan()
    full = verdicts(lib)
    t = [r[0] for r in lib.db.execute("SELECT taken FROM images ORDER BY taken")]
    for i in range(len(t)):
        with lib.lock, lib.db:
            lib.db.execute("UPDATE images SET verdict='pending', near=0 WHERE taken=?", (t[i],))
        lib.classify((t[i], t[i]))
        assert verdicts(lib) == full


def test_recent_first_and_cache(lib, monkeypatch):
    for n in ("A26010508000010.jpg", "A26030508000010.jpg", "A26020508000010.jpg"):
        add(lib, n, 0)
    lib.scan()
    assert [r[0][3:5] for r in lib.db.execute("SELECT path FROM images ORDER BY id")] == ["03", "02", "01"]
    assert lib.stats()["tabs"]["false"]["count"] == 3
    ids = lib.select_ids("false")
    lib.trash(ids[:1])
    assert lib.stats()["tabs"]["false"]["count"] == 2 and lib.stats()["task"] is None
    assert sum(p["false"] for p in lib.dashboard(0)["periods"]) == 3
    lib.purge(ids[:1])
    assert sum(p["false"] for p in lib.dashboard(0)["periods"]) == 2


def test_upgrade_from_previous_database(tmp_path):
    import sqlite3
    (tmp_path / "data").mkdir()
    old = sqlite3.connect(tmp_path / "data" / "tricam.db")
    old.executescript(L.SCHEMA + "CREATE INDEX by_verdict ON images(trashed_at, verdict, taken);")
    old.execute("INSERT INTO images(path,folder,camera,taken,size,mtime,model,verdict,override) "
                "VALUES('a.jpg','','A',1767600000,10,1,'m','false','keep')")
    old.commit()
    old.close()
    for _ in range(2):
        lib = L.Library(tmp_path, tmp_path / "data", tmp_path)
        assert lib.stats()["tabs"] == {"keep": {"count": 1, "bytes": 10}}
        lib.close()


def test_empty_images_go_to_trash(lib):
    old = add(lib, "A26010407000010.jpg", 0)
    lib.scan()
    assert old.exists()
    lib.save_settings({"trash_empty": True})
    alone, weak = add(lib, "A26010508000010.jpg", 0), add(lib, "A26010509000010.jpg", 30)
    beside, someone = add(lib, "A26010510000010.jpg", 0), add(lib, "A26010510000310.jpg", 250)
    lib.scan()
    assert not alone.exists() and not old.exists()  # même analysée avant le réglage
    # Restent : une détection faible, la voisine d'un sujet et le sujet.
    assert weak.exists() and beside.exists() and someone.exists()
    assert lib.corrections()["rejected"] == 0
    back = lib.select_ids("trash")
    lib.restore(back)
    lib.scan()
    assert alone.exists() and old.exists()  # une image restaurée n'y retourne pas


def test_trash_setting_works_during_a_scan(lib, monkeypatch):
    """Cocher la case pendant une longue analyse agit tout de suite."""
    paths = [add(lib, f"A260105080{m:02d}010.jpg", 0) for m in range(30)]
    analyse, seen = L.Detector.analyse, []

    def slow(self, im, deep, ignored_zones=()):
        seen.append(1)
        if len(seen) == 5:
            lib.save_settings({"trash_empty": True})
        if len(seen) == 25:
            left.append(sum(p.exists() for p in paths))
        return analyse(self, im, deep, ignored_zones)
    left, clock = [], iter(range(10 ** 6))
    monkeypatch.setattr(L.Detector, "analyse", slow)
    lib.save_settings({"similar": False})
    real = time.time
    monkeypatch.setattr(L.time, "time", lambda: real() + next(clock))  # le tri a lieu toutes les 5 s
    lib.scan()
    assert left[0] < 30 and not any(p.exists() for p in paths)


def test_empty_image_waits_for_its_unread_neighbours(lib):
    p = add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    lib.save_settings({"trash_empty": True})
    with lib.lock, lib.db:
        lib.db.execute("INSERT INTO waiting VALUES('voisine.jpg',?,1,1,0)", (L.parse_name(p.name, 0)[1] + 3,))
    lib._trash_empty()
    assert p.exists()
    with lib.lock, lib.db:
        lib.db.execute("DELETE FROM waiting")
    lib._trash_empty(quick=True)  # ne sait rien des vieux fichiers : ne décide pas
    assert p.exists()
    lib._trash_empty()
    assert not p.exists()


def test_videos_and_unreadable_files_hold_nothing_back(lib):
    p = add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    lib.save_settings({"trash_empty": True})
    taken = L.parse_name(p.name, 0)[1]
    with lib.lock, lib.db:
        lib.db.execute("INSERT INTO waiting VALUES('A260105_080001_080010.264',?,1,1,0),('illisible.jpg',?,1,1,2)", (taken + 1, taken + 2))
    lib._listed_at = 0  # comme après un redémarrage
    lib.tidy()
    assert not p.exists()


def test_failed_move_is_tried_again(lib, monkeypatch):
    p = add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    lib.save_settings({"trash_empty": True})
    real, clock = os.rename, time.time

    def broken(*_):
        raise OSError(5, "partage coupé")
    monkeypatch.setattr(L.os, "rename", broken)
    lib.tidy()
    assert p.exists() and lib.stats()["refused"] == {"count": 1, "reason": "erreur du partage"}
    monkeypatch.setattr(L.os, "rename", real)
    lib.tidy()
    assert p.exists()  # pas d'essais en boucle
    monkeypatch.setattr(L.time, "time", lambda: clock() + L.RETRY + 1)
    lib.tidy()
    assert not p.exists() and lib.stats()["refused"] is None


def test_minimum_size_reclassifies(lib, monkeypatch):
    boxes = {}
    monkeypatch.setattr(L.Detector, "analyse", lambda self, im, deep, rules=(): (
        {"person": 0.9, "vehicle": 0.0, "animal": 0.0}, [["person", 0.9, *boxes[round(im.getpixel((5, 5))[0] / 50)]]]))
    boxes.update({1: [0.5, 0.5, 0.52, 0.55], 4: [0.4, 0.2, 0.5, 0.7]})
    far, close = add(lib, "A26010508000010.jpg", 50), add(lib, "A26010509000010.jpg", 200)
    lib.save_settings({"similar": False, "min_size": 0})
    lib.scan()
    kinds = lambda: {r["path"]: r["kind"] for r in lib.db.execute("SELECT path,kind FROM images")}
    assert set(kinds().values()) == {"keep"}
    lib.save_settings({"min_size": 0.08})
    assert kinds() == {far.name: "false", close.name: "keep"}
    assert [i["boxes"][0][6] for i in lib.list("false")["items"]] == [2]
    lib.save_settings({"min_size": 0})
    assert kinds()[far.name] == "keep"
    # Après une mise à jour, le réglage par défaut s'applique à la première analyse.
    with lib.lock, lib.db:
        lib.db.execute("DELETE FROM settings WHERE key IN ('min_size','sized')")
    lib.scan()
    assert kinds() == {far.name: "false", close.name: "keep"}


def broken(lib, rel, age=2 * L.SETTLED):
    p = lib.root / rel
    p.write_bytes(b"\0" * 500)
    os.utime(p, (time.time() - age,) * 2)
    return p


def test_unreadable_files_go_to_the_trash_if_asked(lib):
    old, new, liked = broken(lib, "a.jpg"), broken(lib, "b.jpg", age=600), broken(lib, "c.jpg")
    clip, empty = broken(lib, "A260105_080001_080010.mp4"), add(lib, "vide.jpg", 0, 2 * L.SETTLED)
    lib.scan()
    with lib.lock, lib.db:
        lib.db.execute("UPDATE images SET fav=1 WHERE path='c.jpg'")
    lib.tidy()
    assert old.exists() and clip.exists()  # rien sans le réglage
    lib.save_settings({"trash_unreadable": True})
    lib.tidy()
    assert not old.exists() and not clip.exists()
    assert new.exists() and liked.exists() and empty.exists()  # récent, favori, image vide mais lisible
    # Un fichier restauré ne repart pas, même relu entre-temps.
    lib.restore([r["id"] for r in lib.db.execute("SELECT id FROM images WHERE path='a.jpg'")])
    lib.tidy()
    os.utime(old, (time.time() - 3 * L.SETTLED,) * 2)
    lib.scan()
    lib.tidy()
    assert old.exists() and lib.db.execute("SELECT error FROM images WHERE path='a.jpg'").fetchone()[0]


def test_lack_of_memory_condemns_no_file(lib, monkeypatch):
    p = add(lib, "a.jpg", 230, 2 * L.SETTLED)
    lib.save_settings({"trash_unreadable": True})
    real = L.load_image

    def full(_):
        raise MemoryError
    monkeypatch.setattr(L, "load_image", full)
    lib.scan()
    lib.tidy()
    assert p.exists() and verdicts(lib) == {}
    monkeypatch.setattr(L, "load_image", real)
    lib.scan()
    assert verdicts(lib) == {"a.jpg": "keep"}


def test_model_leaves_the_memory_when_idle(lib, monkeypatch):
    add(lib, "a.jpg", 230)
    lib.scan()
    assert lib._detector and not lib.rest()  # vient de servir
    clock = time.monotonic
    monkeypatch.setattr(L.time, "monotonic", lambda: clock() + L.IDLE + 1)
    assert not lib.rest(busy=True) and lib._detector  # une caméra est surveillée
    monkeypatch.setattr(L.time, "monotonic", lambda: clock() + 2 * L.IDLE + 2)
    lib.state["running"] = True
    assert not lib.rest() and lib._detector
    lib.state["running"] = False
    monkeypatch.setattr(L.time, "monotonic", lambda: clock() + 3 * L.IDLE + 3)
    assert lib.rest() and lib._detector is None
    add(lib, "b.jpg", 230)
    lib.scan()  # rechargé à la demande
    assert lib._detector and verdicts(lib)["b.jpg"] == "keep"


def test_photos_prepared_ahead_follow_the_setting(lib, monkeypatch):
    for n in range(12):
        add(lib, f"{n}.jpg", 230)
    lib.save_settings({"read_ahead": 2, "similar": False})
    read, most, prepare, analyse = [], [], lib._prepare, FakeDetector.analyse
    monkeypatch.setattr(lib, "_prepare", lambda item: read.append(1) or prepare(item))

    def slow(self, *a, **k):
        time.sleep(0.03)
        most.append(len(read) - len(most))
        return analyse(self, *a, **k)
    monkeypatch.setattr(FakeDetector, "analyse", slow)
    lib.scan()
    assert len(most) == 12 and max(most) <= 3
