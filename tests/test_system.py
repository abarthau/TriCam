"""Mémoire, recherche légère des nouveautés, arrêt rapide et redémarrage."""
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import library as L, system
from tests.test_library import FakeDetector, add, lib, verdicts  # noqa: F401

CFG = {"restart_days": 0, "restart_at": "04:00", "restart_memory": 0}


def at(day, hour, minute=0):
    return datetime(2026, 1, day, hour, minute).timestamp()


@pytest.mark.parametrize("cfg,now,started,used,expected", [
    ({}, at(9, 4), at(1, 0), None, False),
    ({"restart_days": 1}, at(9, 4, 1), at(8, 12), None, True),
    ({"restart_days": 1}, at(9, 3, 59), at(8, 12), None, False),
    ({"restart_days": 1}, at(9, 7), at(1, 0), None, False),  # option activée trop tard : ce sera demain
    ({"restart_days": 1}, at(9, 4, 5), at(9, 4, 1), None, False),  # il vient d'avoir lieu
    ({"restart_days": 7}, at(9, 4, 1), at(3, 4, 1), None, False),
    ({"restart_days": 7}, at(10, 4, 1), at(3, 4, 1), None, True),
    ({"restart_days": 1, "restart_at": "23:30"}, at(9, 0, 30), at(7, 23, 31), None, True),  # rattrapé après minuit
    ({"restart_memory": 900}, at(9, 12), at(9, 5), 950_000_000, True),
    ({"restart_memory": 900}, at(9, 12), at(9, 5), 850_000_000, False),
    ({"restart_memory": 900}, at(9, 12), at(9, 11), 950_000_000, False),
    ({"restart_memory": 900}, at(9, 12), at(9, 5), None, False),
])
def test_when_to_restart(cfg, now, started, used, expected):
    assert bool(system.restart_due({**CFG, **cfg}, now, started, used)) is expected


@pytest.fixture
def web(lib, monkeypatch):
    from app import main
    monkeypatch.setattr(main, "library", lib)
    monkeypatch.setattr(main.Restart, "asked", False)
    monkeypatch.setattr(main.Restart, "high", 0)
    done = []
    monkeypatch.setattr(main.signal, "raise_signal", done.append)
    client = TestClient(main.app, headers={"X-TriCam": "1"})
    client.main, client.done = main, done
    return client


def test_restart_from_the_settings(web, lib):
    assert web.get("/api/system").json()["started"] == system.STARTED
    lib._claimed.add(1)
    assert web.post("/api/restart").status_code == 409 and not web.main.Restart.asked
    lib._claimed.clear()
    assert web.post("/api/restart").status_code == 200
    assert web.post("/api/restart").status_code == 200  # un second clic ne fait rien de plus
    time.sleep(0.9)
    assert len(web.done) == 1 and lib.has_event("Redémarrage de TriCam")


def test_memory_must_stay_high_and_nobody_be_there(web, lib, monkeypatch):
    cfg = {**lib.settings(), "restart_memory": 900}
    monkeypatch.setattr(system, "memory", lambda: (200_000_000, 800_000_000))
    monkeypatch.setattr(system, "STARTED", time.time() - 7 * 3600)
    assert [web.main.plan_restart(cfg) for _ in range(2)] == [False, False]
    lib.touched = time.monotonic()
    assert not web.main.plan_restart(cfg)
    lib.touched = -1e9
    assert web.main.plan_restart(cfg) and len(web.done) == 1


def test_low_memory_limit_is_refused(lib):
    with pytest.raises(ValueError):
        lib.save_settings({"restart_memory": 100})


def test_scan_state_survives_the_restart(lib):
    lib.state["finished_at"] = 123.0
    lib.before_restart()
    lib.state["finished_at"] = None
    assert lib.after_restart() is False and lib.state["finished_at"] == 123.0
    lib.state.update(running=True, quick=False)
    lib._forced = True
    lib.stop_event.clear()
    lib.before_restart()
    lib.state["running"] = False
    assert lib.after_restart() is True and lib.state["finished_at"] is None
    assert lib.after_restart() is False  # une seule fois


def test_program_starts_again(tmp_path):
    """Le vrai remplacement du programme : le second passage voit ce que le premier a laissé."""
    mark = tmp_path / "vu"
    script = tmp_path / "essai.py"
    script.write_text(f"import sys; sys.path.insert(0, {str(Path(L.__file__).parent.parent)!r})\n"
                      f"from pathlib import Path; from app import system; p = Path({str(mark)!r})\n"
                      "if p.exists(): p.write_text('deux ' + ' '.join(sys.argv[1:]))\n"
                      "else: p.write_text('un'); system.start_again()\n", "utf8")
    subprocess.run([sys.executable, str(script), "a", "b"], check=True, timeout=60)
    end = time.time() + 20
    while mark.read_text() != "deux a b" and time.time() < end:
        time.sleep(0.1)
    assert mark.read_text() == "deux a b"


@pytest.mark.skipif(not system.LINUX, reason="réservé à Linux")
def test_memory_reserves_are_limited():
    code = ("import ctypes, threading; from app import system; assert system.limit_memory()\n"
            "gate = threading.Barrier(13)\n"
            "def work():\n    kept = [bytearray(5000) for _ in range(200)]; gate.wait(); gate.wait()\n"
            "[threading.Thread(target=work).start() for _ in range(12)]; gate.wait()\n"
            "libc = ctypes.CDLL(None); libc.fdopen.restype = ctypes.c_void_p; f = ctypes.c_void_p(libc.fdopen(1, b'w'))\n"
            "libc.malloc_info(0, f); libc.fflush(f); gate.wait(); system.yield_disk(); system.release_memory()\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60).stdout
    assert 1 <= len(re.findall(r"<heap nr=", out)) <= 2
    assert system.memory()[0] > 1_000_000


def test_health_check_command():
    """La commande du Dockerfile, telle que Docker la lance."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    line = re.search(r"^HEALTHCHECK .*? CMD (\[.*\])$", (Path(L.__file__).parent.parent / "Dockerfile").read_text("utf8"), re.M)[1]
    code = json.loads(line)[-1]
    answer = [200]

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(answer[0])
            self.end_headers()

        def log_message(self, *_):
            pass
    server = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    run = lambda: subprocess.run([sys.executable, "-I", "-S", "-c", code.replace("8080", str(server.server_port))], capture_output=True, timeout=60).returncode
    assert run() == 0
    answer[0] = 503
    assert run() == 1
    server.shutdown()
    server.server_close()
    assert run() != 0


# ---------- recherche des nouveautés ----------
def name(seconds_ago=0, n=0):
    return f"CAM_{n}-{datetime.fromtimestamp(time.time() - seconds_ago):%Y%m%d%H%M%S}.jpg"


def quiet(folder, ago=600):
    os.utime(folder, (time.time() - ago,) * 2)


def test_quick_search_spares_the_disk(lib, monkeypatch):
    for n in range(5):
        add(lib, name(5 * 86400, n), 230)
    fresh = add(lib, name(300), 230)
    quiet(lib.root)
    assert [f[0] for f in lib._walk(recent=True)[0]] == [fresh.name]  # les anciens sont écartés d'après leur nom
    opened, real = [], os.scandir
    monkeypatch.setattr(L.os, "scandir", lambda p: opened.append(p) or real(p))
    assert lib._walk(recent=True) == ([], set()) and not opened  # rien n'a changé
    add(lib, name(200, 9), 230)  # la date du dossier change
    assert len(lib._walk(recent=True)[0]) == 2 and opened
    assert len(lib._walk(recent=True)[0]) == 2  # le dossier vient de changer : on y revient
    assert len(lib._walk()[0]) == 7  # une recherche complète voit toujours tout


def test_unchanged_folder_is_read_again_later(lib, monkeypatch):
    add(lib, name(300), 230)
    quiet(lib.root)
    lib._walk(recent=True)
    clock = time.time
    monkeypatch.setattr(L.time, "time", lambda: clock() + L.RELIST + 1)
    assert len(lib._walk(recent=True)[0]) == 1


def test_file_replaced_in_place_or_still_arriving_is_seen(lib):
    add(lib, "instantane.jpg", 230)  # sans date : la caméra peut réécrire le même fichier
    quiet(lib.root)
    lib._walk(recent=True)
    assert len(lib._walk(recent=True)[0]) == 1
    (lib.root / "instantane.jpg").unlink()
    os.utime(add(lib, name(70), 230), None)  # dossier calme, mais fichier encore écrit à l'instant
    quiet(lib.root)
    lib._walk(recent=True)
    assert len(lib._walk(recent=True)[0]) == 1


def test_new_subfolder_is_found(lib):
    (lib.root / "cam").mkdir()
    add(lib, "cam/" + name(300), 230)
    for f in (lib.root / "cam", lib.root):
        quiet(f)
    assert len(lib._walk(recent=True)[0]) == 1 and lib._walk(recent=True)[0] == []
    add(lib, "cam/" + name(200, 3), 230)
    assert len(lib._walk(recent=True)[0]) == 2  # le dossier parent, lui, n'a pas changé


@pytest.mark.parametrize("text", ["A20260105080000.jpg", "A260105080000.jpg", "x_20260105_080000.jpg", "x_260105_080000.jpg", "cam1-20260105080000123.jpg"])
def test_dated_names(text):
    assert L.DATED.search(text) and L.parse_name(text, None)[1]


@pytest.mark.parametrize("text", ["112233445566_photo.jpg", "IMG_0001.jpg", "260105.jpg"])
def test_undated_names(text):
    assert not L.DATED.search(text) and L.parse_name(text, None)[1] is None


def test_known_files_among_a_few(lib):
    a, b = add(lib, "a.jpg", 230), add(lib, "b.jpg", 0)
    lib.scan()
    lib.trash(lib.select_ids("false"))
    known, trashed = lib._known([a.name, b.name, "absent.jpg"])
    assert set(known) == {a.name} and trashed == {b.name}
    assert (set(known), trashed) == (set(lib._known()[0]), lib._known()[1])


# ---------- arrêt ----------
def test_stop_does_not_finish_the_image(lib, monkeypatch):
    for n in range(4):
        add(lib, f"{n}.jpg", 230)
    lib.save_settings({"similar": False})
    analyse, passes = FakeDetector.analyse, []

    def long(self, *a, **k):
        for _ in range(50):
            passes.append(1)
            if len(passes) == 3:
                lib.stop_event.set()
                assert lib.stats()["scan"]["stopping"]
            lib._pause_scan()  # appelé avant chaque passage du modèle
        return analyse(self, *a, **k)
    monkeypatch.setattr(FakeDetector, "analyse", long)
    lib.scan()
    assert len(passes) == 3 and verdicts(lib) == {} and not lib.stats()["scan"]["stopping"]
    monkeypatch.setattr(FakeDetector, "analyse", analyse)
    lib.scan()  # rien n'est perdu ni marqué illisible
    assert set(verdicts(lib).values()) == {"keep"} and len(verdicts(lib)) == 4
