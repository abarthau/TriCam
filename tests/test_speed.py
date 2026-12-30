"""Lectures sans attente, actions en arrière-plan et déplacements par lots."""
import json
import os
import threading
import time

from app import library as L
from tests.test_library import FakeDetector, add, lib  # noqa: F401


def fill(lib, n, grey=0):  # noqa: F811
    files = [add(lib, f"d/A260105{8 + i // 60:02d}{i % 60:02d}0010.jpg", grey) for i in range(n)]
    lib.scan()
    return files


def finished(lib, job):  # noqa: F811
    for _ in range(200):
        if found := [j for j in lib.stats()["jobs"] if j["job"] == job["job"]]:
            return found[0]
        time.sleep(.02)
    raise AssertionError("action jamais terminée")


def test_reading_does_not_wait_for_a_writer(lib):  # noqa: F811
    fill(lib, 3)
    done = threading.Event()

    def read():
        assert lib.list("false")["count"] == 3 and lib.stats()["tabs"]["false"]["count"] == 3
        done.set()
    with lib.lock, lib.db:
        lib.db.execute("UPDATE images SET override='keep'")
        threading.Thread(target=read, daemon=True).start()
        assert done.wait(5)
    assert lib.list("keep")["count"] == 3 and lib.stats()["tabs"] == {"keep": {"count": 3, "bytes": lib.list("keep")["bytes"]}}


def test_background_action_hides_images_at_once(lib, monkeypatch):  # noqa: F811
    files, gate, real = fill(lib, 40), threading.Event(), os.rename
    monkeypatch.setattr(L.os, "rename", lambda a, b: (gate.wait(10), real(a, b))[1])
    shown = lib.list("false")
    ids = lib.listed(shown["list"], "false")
    job = lib.later(lib.trash, ids[:35])
    assert lib.list("false")["count"] == lib.stats()["tabs"]["false"]["count"] == 5 and len(lib.select_ids("false")) == 5
    assert len(lib.listed(shown["list"], "false")) == 5
    assert lib.later(lib.trash, ids[:35])["done"] == 0  # un second clic ne fait rien de plus
    gate.set()
    r = finished(lib, job)
    assert (r["done"], r["failed"]) == (35, 0) and sum(f.exists() for f in files) == 5
    assert lib.stats()["tabs"]["trash"]["count"] == 35 and not lib._moving and not lib._claimed
    assert not lib.db.execute("SELECT 1 FROM settings WHERE key LIKE 'moving:%'").fetchone()
    assert finished(lib, lib.later(lib.purge, lib.select_ids("trash")))["done"] == 35 and not (lib.root / L.TRASH).exists()


def test_failed_images_come_back(lib, monkeypatch):  # noqa: F811
    files, real = fill(lib, 6), os.rename

    def sometimes(a, b):
        if str(a).endswith("08030010.jpg"):
            raise PermissionError(13, "refusé")
        real(a, b)
    monkeypatch.setattr(L.os, "rename", sometimes)
    files[4].write_bytes(b"autre contenu")  # modifié depuis son analyse
    r = finished(lib, lib.later(lib.trash, lib.select_ids("false")))
    assert (r["done"], r["failed"]) == (4, 2) and lib.list("false")["count"] == 2 and files[3].exists() and files[4].exists()


def test_interrupted_move_is_completed_at_start(lib):  # noqa: F811
    moved, still = fill(lib, 2)
    ids = {r["path"]: r["id"] for r in lib.db.execute("SELECT id,path FROM images")}
    plan = [[ids[f"d/{f.name}"], f"{L.TRASH}/d/{f.name}"] for f in (moved, still)]
    with lib.lock, lib.db:
        lib._write_settings({"moving:essai": plan})
    (lib.root / L.TRASH / "d").mkdir(parents=True)
    os.rename(moved, lib.root / plan[0][1])  # coupure ici : le catalogue n'a rien noté
    again = L.Library(lib.root, lib.data, lib.models)
    again._worker.submit(lambda: None).result(10)
    assert again.select_ids("trash") == [plan[0][0]] and again.select_ids("false") == [plan[1][0]] and not again._claimed
    assert again.restore([plan[0][0]])["done"] == 1 and moved.exists()
    again.close()


def test_interrupted_move_waits_for_its_share(lib):  # noqa: F811
    moved, = fill(lib, 1)
    image, target = lib.select_ids("false")[0], lib.root / L.TRASH / "d" / moved.name
    with lib.lock, lib.db:
        lib._write_settings({"moving:essai": [[image, f"{L.TRASH}/d/{moved.name}"]]})
    target.parent.mkdir(parents=True)
    os.rename(moved, target)
    away = lib.root.with_name("absent")
    os.rename(lib.root, away)  # partage pas encore monté au démarrage
    again = L.Library(lib.root, lib.data, lib.models)
    again._worker.submit(lambda: None).result(10)
    assert again._broken and again._claimed == {image}
    if lib.root.exists():
        lib.root.rmdir()
    os.rename(away, lib.root)
    again.scan()
    assert again.select_ids("trash") == [image] and not again._broken and not again._claimed
    again.close()


def test_scan_keeps_an_image_restored_meanwhile(lib, monkeypatch):  # noqa: F811
    fill(lib, 1)
    image, walk = lib.select_ids("false"), lib._walk
    lib.trash(image)

    def slow(recent=False):
        seen = walk(recent)
        lib.restore(image)  # les dossiers ont été lus juste avant
        return seen
    monkeypatch.setattr(lib, "_walk", slow)
    lib.scan()
    assert lib.select_ids("keep") == image


def test_scan_does_not_forget_a_file_on_its_way(lib):  # noqa: F811
    fill(lib, 2)
    a, b = lib.select_ids("false")
    lib._claim([a], False)
    lib._forget([a, b])
    assert lib.select_ids("false") == [a]
    lib._claimed.clear()
    lib.trash([a])
    lib._forget([a])  # déjà dans la corbeille
    assert lib.select_ids("trash") == [a]


def test_analysis_gives_way(lib, monkeypatch):  # noqa: F811
    monkeypatch.setattr(L, "PAUSE", .3)
    start = time.monotonic()
    lib._give_way()
    assert time.monotonic() - start < .1
    lib.touched = time.monotonic()
    lib._give_way()
    assert .2 < time.monotonic() - start < 1.5


def test_api_answers_before_the_end(tmp_path, monkeypatch):
    import importlib
    from fastapi.testclient import TestClient
    monkeypatch.setattr(L, "Detector", FakeDetector)
    (tmp_path / "i").mkdir()
    for k, v in {"IMAGES": tmp_path / "i", "DATA": tmp_path / "d", "PASSWORD": ""}.items():
        monkeypatch.setenv(f"TRICAM_{k}", str(v))
    import app.main as M
    M = importlib.reload(M)
    fill(M.library, 4)
    c = TestClient(M.app, headers={"X-TriCam": "1"})
    page = c.get("/api/images", params={"tab": "false", "auto": 1}).json()
    assert M.library.touched < 0  # un rafraîchissement automatique ne ralentit pas l'analyse
    job = c.post("/api/trash", json={"tab": "false", "shown": page["list"], "background": True}).json()
    assert job["done"] == 4 and M.library.touched > 0 and finished(M.library, job)["done"] == 4
    kept = c.post("/api/restore", json={"ids": M.library.select_ids("trash"), "background": True}).json()
    assert finished(M.library, kept)["done"] == 4 and json.dumps(c.get("/api/stats").json())
    r = c.post("/api/override", json={"ids": M.library.select_ids("keep"), "value": "false", "background": True}).json()
    assert finished(M.library, r)["failed"] == 0 and len(M.library.select_ids("false")) == 4
    M.library.close()
