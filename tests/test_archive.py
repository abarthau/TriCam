"""Archives et favoris."""
from tests.test_library import FakeDetector, add, lib  # noqa: F401
from app import library as L


def test_archive_and_back(lib):
    path = add(lib, "A26010508000010.jpg", 250)
    add(lib, "A26010608000010.jpg", 0)
    lib.scan()
    kept, false = lib.select_ids("keep"), lib.select_ids("false")
    assert lib.archive(kept + false) == {"done": 1}  # seulement « à conserver »
    assert lib.select_ids("archive") == kept and not lib.select_ids("keep") and lib.select_ids("false") == false
    assert path.exists() and lib.corrections()["rejected"] == 0
    # Le tableau de bord donne la place occupée par les archives.
    tabs = lib.stats()["tabs"]
    assert "keep" not in tabs and tabs["archive"] == {"count": 1, "bytes": path.stat().st_size}
    # Une archive reste une détection juste dans les statistiques, et survit à une analyse complète.
    assert sum(p["keep"] for p in lib.dashboard(0)["periods"]) == 1 and lib.dashboard(0)["latest"] == []
    lib.save_settings({"high": 0.99, "low": 0.98})
    lib.scan()
    assert lib.select_ids("archive") == kept
    assert lib.list("archive", None, None, 0, 10)["items"][0]["override"] == "archive"
    assert lib.archive(kept, False) == {"done": 1} and lib.select_ids("keep") == kept


def test_archived_image_can_be_trashed_and_restored(lib):
    add(lib, "A26010508000010.jpg", 250)
    lib.scan()
    ids = lib.select_ids("keep")
    lib.archive(ids)
    assert lib.trash(ids)["done"] == 1 and not lib.select_ids("archive")
    assert lib.archive(ids, False) == {"done": 0}  # rien ne change dans la corbeille
    assert lib.restore(ids)["done"] == 1 and lib.select_ids("keep") == ids


def test_favorites_are_never_trashed_automatically(lib):
    star, other = add(lib, "A26010508000010.jpg", 0), add(lib, "A26010608000010.jpg", 0)
    lib.scan()
    ids = [r["id"] for r in lib.list("false", None, None, 0, 10)["items"] if r["path"] == star.name]
    lib.set_favorite(ids)
    assert lib.select_ids("favorite") == ids and lib.stats()["tabs"]["favorite"]["count"] == 1
    assert lib.list("false", None, None, 0, 10)["favorites"] == 1
    lib.save_settings({"trash_empty": True, "auto_trash": True})
    lib.scan()
    assert star.exists() and not other.exists()
    lib.set_favorite(ids, False)
    lib.scan()
    assert not star.exists() and "favorite" not in lib.stats()["tabs"]


def test_api_asks_before_trashing_favorites(tmp_path, monkeypatch):
    import importlib
    from fastapi.testclient import TestClient
    monkeypatch.setattr(L, "Detector", FakeDetector)
    (tmp_path / "i").mkdir()
    for k, v in {"IMAGES": tmp_path / "i", "DATA": tmp_path / "d", "PASSWORD": ""}.items():
        monkeypatch.setenv(f"TRICAM_{k}", str(v))
    import app.main as M
    M = importlib.reload(M)
    for d in (5, 6, 7):
        add(M.library, f"A260105{d:02d}000010.jpg", 0)
    add(M.library, "A26010908000010.jpg", 250)
    M.library.scan()
    c = TestClient(M.app, headers={"X-TriCam": "1"})
    listed = c.get("/api/images", params={"tab": "false"}).json()
    ids = [i["id"] for i in listed["items"]]
    assert c.post("/api/favorite", json={"ids": ids[:1]}).json()["done"] == 1
    assert c.post("/api/trash", json={"ids": ids[:2]}).json()["favorites"] == 1
    assert c.get("/api/images", params={"tab": "trash"}).json()["count"] == 0
    # « Tout mettre à la corbeille » laisse le favori en place.
    assert c.post("/api/trash", json={"tab": "false", "shown": listed["list"]}).json()["done"] == 2
    assert [i["id"] for i in c.get("/api/images", params={"tab": "favorite"}).json()["items"]] == ids[:1]
    assert c.post("/api/trash", json={"ids": ids[:1], "favorites": True}).json()["done"] == 1
    kept = c.get("/api/images", params={"tab": "keep"}).json()
    assert c.post("/api/archive", json={"tab": "false", "expected": 0}).status_code == 400
    assert c.post("/api/archive", json={"tab": "keep", "shown": kept["list"]}).json()["done"] == 1
    back = c.get("/api/images", params={"tab": "archive"}).json()
    assert c.post("/api/archive", json={"ids": [i["id"] for i in back["items"]], "value": False}).json()["done"] == 1
    M.library.close()
