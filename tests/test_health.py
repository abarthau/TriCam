"""Diagnostic : mesures, historique et bilan d'analyse."""
import time

import pytest
from fastapi.testclient import TestClient

from app import health, library as L, system
from tests.test_library import add, lib  # noqa: F401

FILES = {
    "/proc/meminfo": "MemTotal:  8000 kB\nMemFree: 100 kB\nMemAvailable:  400 kB\nSwapTotal: 6000 kB\nSwapFree: 2000 kB\n",
    "/proc/stat": "cpu  100 0 50 700 150 0 0 0 30 0\ncpu0 1 2 3\n",
    "/proc/diskstats": "   8 0 sata1 10 0 1000 0 5 0 50 0 0 0 0\n   8 1 sata1p1 10 0 900 0\n   9 2 md2 10 0 4000 0\n   8 16 sdb 10 0 500 0\n 259 0 nvme0n1 1 0 100 0\n 259 1 nvme0n1p1 1 0 100 0\n",
    "/proc/self/io": "rchar: 5\nread_bytes: 4096\nwrite_bytes: 1\n",
}


def test_figures_of_the_machine(monkeypatch):
    monkeypatch.setattr(system, "_lines", lambda p: FILES[p].splitlines())
    assert system.host() == {"total": 8192000, "available": 409600, "swap": 6144000, "swapped": 4096000}
    assert system.processor() == (1000, 150, 150)
    assert system.disks_read() == 1600 * 512  # ni partitions ni RAID
    assert system.own_read() == 4096
    monkeypatch.setattr(system, "_lines", lambda p: [])
    assert (system.host(), system.processor(), system.disks_read(), system.own_read()) == (None,) * 4


@pytest.fixture
def monitor(lib, monkeypatch):
    """Une machine simulée : attente des disques de 40 %, 10 Mo/s lus dont 2 par TriCam."""
    clock = [time.time()]
    passed = lambda: clock[0] - 1_000_000_000
    monkeypatch.setattr(health.time, "time", lambda: clock[0])
    monkeypatch.setattr(health.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(system, "memory", lambda: (300_000_000, 50_000_000))
    monkeypatch.setattr(system, "host", lambda: {"total": 8e9, "available": 1e9, "swap": 0, "swapped": 0})
    monkeypatch.setattr(system, "processor", lambda: (passed() * 400, passed() * 160, passed() * 100))
    monkeypatch.setattr(system, "disks_read", lambda: passed() * 10e6)
    monkeypatch.setattr(system, "own_read", lambda: passed() * 2e6)
    m = health.Health(lib)
    m.clock = clock
    return m


def test_measures_are_kept_sparingly(monitor, lib):
    stored = lambda: lib.db.execute("SELECT * FROM health").fetchall()
    for n in range(10):
        monitor.clock[0] += 30
        monitor.sample(1.5 if n == 4 else 0)
        assert len(stored()) == (n == 9)  # une seule écriture toutes les cinq minutes
    row = dict(stored()[0])
    assert row["wait"] == pytest.approx(.4) and row["load"] == pytest.approx(.25)
    assert row["own"] == pytest.approx(2e6) and row["all"] == pytest.approx(10e6)
    assert (row["ram"], row["swap"], row["free"], row["late"], row["scan"]) == (3e8, 5e7, 1e9, 1.5, 0)
    day, week = monitor.history(24), monitor.history(168)
    assert (len(day), len(week)) == (24, 28)
    assert day[-1]["known"] and day[-1]["ram"] == 3e8 and not day[0]["known"] and week[-1]["known"]
    assert time.localtime(week[-1]["at"]).tm_hour % 6 == 0
    monitor.clock[0] += health.DAYS * 86400 + 600
    monitor.sample()
    assert len(stored()) == 1  # les anciennes lignes partent


def test_silent_folder_does_not_block(monitor, lib, monkeypatch):
    assert monitor.state()["folders"]["silent"] == 0
    monkeypatch.setattr(health, "ANSWER", 0.1)

    class Stuck:
        def is_dir(self):
            time.sleep(0.6)
            return True
    lib.root, root = Stuck(), lib.root
    assert monitor._folders() == {"count": 1, "silent": 1, "ms": None}
    assert monitor._folders()["silent"] == 1 and monitor._asker._work_queue.qsize() == 0  # pas de file d'attente
    lib.root = root
    time.sleep(0.7)
    assert monitor._folders()["silent"] == 0


def test_page_and_rights(lib, monkeypatch, monitor):
    from app import main
    monkeypatch.setattr(main, "library", lib)
    monkeypatch.setattr(main, "monitor", monitor)
    monkeypatch.setattr(main, "accounts", main.Accounts(lib, "admin", ""))
    client = TestClient(main.app, headers={"X-TriCam": "1"})
    monitor.sample()
    got = client.get("/api/health").json()
    assert got["version"] and got["base"]["size"] > 0 and got["now"]["ram"] == 3e8
    assert str(lib.root) not in str(got)  # le rapport ne révèle aucun chemin
    assert len(client.get("/api/health/history").json()) == 24
    assert client.get("/api/health/history?hours=5").status_code == 422
    for path in ("/api/health", "/api/health/history", "/api/system", "/api/restart"):
        assert main.ADMIN_ONLY.match(path)


def test_scan_cost_in_the_journal(lib, monkeypatch):
    add(lib, "a.jpg", 230)
    read = iter([10 << 20, 52 << 20])
    monkeypatch.setattr(system, "memory", lambda: (400 << 20, 100 << 20))
    monkeypatch.setattr(system, "own_read", lambda: next(read))
    lib.scan()
    detail = next(e["detail"] for e in lib.events()["items"] if e["label"] == "Analyse terminée")
    assert detail == "1 à conserver. Durée de moins d'une minute, mémoire maximale de 500 Mo, lectures de 42 Mo sur les disques"
    monkeypatch.setattr(system, "own_read", lambda: None)
    assert lib._bill(22 * 3600 + 300, None).startswith("Durée de 22 h 05 min,")


def test_several_people(tmp_path, lib):
    """Filtre « plusieurs personnes » : photos et vidéos, zones, et images analysées par une ancienne version."""
    two = [["person", .8, .1, .1, .3, .9], ["person", .4, .5, .1, .7, .9], ["person", .1, .8, .1, .9, .9]]
    for n in range(4):
        add(lib, f"CAM2026010518053{n}.jpg", 230)
    lib.scan()
    rows = [r[0] for r in lib.db.execute("SELECT id FROM images ORDER BY taken")]
    with lib.db:
        lib.db.execute("UPDATE images SET people=NULL,person=.8,override='keep',boxes=?", ('[["person",0.8,0.1,0.1,0.3,0.9]]',))
        lib.db.execute("UPDATE images SET boxes=? WHERE id IN (?,?,?)", (L.json.dumps(two), *rows[:3]))
        lib.db.execute("UPDATE images SET media='video',duration=9 WHERE id=?", (rows[1],))
        lib.db.execute("UPDATE images SET override='archive' WHERE id=?", (rows[2],))
    lib._count_people()
    got = lib.list("keep", subject="people")
    assert [i["id"] for i in got["items"]] == [rows[1], rows[0]] and got["count"] == 2  # photo et vidéo, par heure de prise de vue
    assert got["items"][0]["people"] == 2 and got["items"][0]["media"] == "video"
    assert [i["id"] for i in lib.list("archive", subject="people")["items"]] == [rows[2]]
    assert lib.list("keep", subject="people", grouped=True)["groups"] >= 1
    assert sorted(lib.select_ids("keep", subject="people")) == sorted(rows[:2])
    camera = got["items"][0]["camera"]
    lib.set_zones(camera, [[.45, 0, .75, 1]])  # la deuxième personne n'est plus comptée
    assert rows[0] not in lib.select_ids("keep", subject="people")


def test_people_are_counted_during_analysis():
    from app import zones
    boxes = [["person", .9, .1, .1, .3, .9], ["person", .35, .5, .1, .7, .9], ["animal", .9, 0, 0, 1, 1], ["person", .2, 0, 0, 1, 1]]
    assert zones.crowd(boxes, []) == 2
    assert zones.crowd(boxes, zones.Rules([[.45, 0, .75, 1]], 0)) == 1
