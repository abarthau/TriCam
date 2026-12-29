import os
import time

import numpy as np
import pytest
from PIL import Image

from app import library as L


class FakeDetector:
    """Le niveau de gris de l'image sert de score « personne »."""
    def __init__(self, *_):
        pass

    def analyse(self, im, deep):
        s = im.getpixel((10, 10))[0] / 255
        return {"person": s, "vehicle": 0.0, "animal": 0.0}, [["person", s, 0, 0, 1, 1]]


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "Detector", FakeDetector)
    (tmp_path / "img").mkdir()
    lib = L.Library(tmp_path / "img", tmp_path / "data", tmp_path)
    yield lib
    lib.db.close()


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
    for days in (7, 365, 0):
        assert c.get("/api/dashboard", params={"days": days}).status_code == 200
    assert c.get("/api/version").json()["current"] and c.get("/logo.svg").status_code == 200
    body = {"tab": "false", "expected": 1}
    assert c.post("/api/trash", json=body).status_code == 403
    c.headers["X-TriCam"] = "1"
    assert c.post("/api/trash", json={**body, "expected": 5}).status_code == 409
    assert c.post("/api/trash", json={"tab": "keep", "expected": 0}).status_code == 400
    assert c.post("/api/trash", json=body).json()["done"] == 1
    assert c.get("/api/images", params={"tab": "trash"}).json()["count"] == 1
    M.library.db.close()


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
