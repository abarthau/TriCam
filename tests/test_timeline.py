"""Frise des enregistrements, avancement et réanalyse d'une période."""
import os
import threading
import time
from datetime import datetime

import pytest

from app import library as L
from tests.test_library import FakeDetector, add, lib, verdicts  # noqa: F401


def at(*parts):
    return datetime(2026, 1, *parts).timestamp()


def days(lib):  # noqa: F811
    return {r.pop("key"): r for r in lib.timeline()["rows"]}


def test_waiting_files_are_known_before_their_analysis(lib, monkeypatch):  # noqa: F811
    for name in ("A26010508000010.jpg", "A26010509000010.jpg", "A26010608000010.jpg"):
        add(lib, name, 0)
    seen = []
    analyse = L.Detector.analyse

    def watch(self, im, deep, ignored_zones=()):
        lib.cache.clear()
        seen.append((lib.stats()["files"], days(lib)))
        if len(seen) == 2:
            lib.stop_event.set()
        return analyse(self, im, deep, ignored_zones)
    monkeypatch.setattr(L.Detector, "analyse", watch)
    lib.scan()
    assert (seen[0][0]["done"], seen[0][0]["total"]) == (0, 3) and seen[0][0]["listed"]
    # Les plus récentes d'abord ; ce qui reste après l'arrêt est toujours en attente.
    assert seen[1][1] == {"2026-01-05": {"done": 0, "trash": 0, "error": 0, "wait": 2},
                          "2026-01-06": {"done": 1, "trash": 0, "error": 0, "wait": 0}}
    assert (lib.stats()["files"]["done"], lib.stats()["files"]["total"]) == (2, 3)
    monkeypatch.setattr(L.Detector, "analyse", analyse)
    lib.scan()
    assert lib.stats()["files"]["done"] == 3 and days(lib)["2026-01-05"]["wait"] == 0


def test_timeline_counts_trash_errors_and_hours(lib):  # noqa: F811
    add(lib, "A26010508000010.jpg", 0)
    add(lib, "A26010508300010.jpg", 0)
    broken = add(lib, "A26010509000010.jpg", 0)
    broken.write_bytes(b"non")
    os.utime(broken, (time.time() - 3600,) * 2)
    lib.scan()
    lib.trash([lib.select_ids("false")[0]])
    assert days(lib) == {"2026-01-05": {"done": 1, "trash": 1, "error": 1, "wait": 0}}
    hours = lib.timeline("hour", at(5), at(6))["rows"]
    assert [(r["key"], r["done"] + r["trash"], r["error"]) for r in hours] == [("2026-01-05T08", 2, 0), ("2026-01-05T09", 0, 1)]
    assert [r["key"] for r in lib.timeline("month")["rows"]] == ["2026-01"]


def test_reanalyse_a_period(lib):  # noqa: F811
    inside, own, outside = (add(lib, n, 250) for n in ("A26010508000010.jpg", "A26010509000010.jpg", "A26010608000010.jpg"))
    lib.scan()
    ids = {r["path"]: r["id"] for r in lib.list("keep")["items"]}
    lib.set_override([ids[own.name]], "keep")
    finished = lib.state["finished_at"]
    with pytest.raises(ValueError):  # rien n'attend
        lib.reanalyse(at(5), at(6))
    assert lib.reanalyse(at(5), at(6), everything=True) == 1  # ni la photo classée à la main, ni l'autre jour
    assert lib.period(at(5), at(6)) == {"false": 0, "review": 0, "keep": 2, "error": 0, "trash": 0, "wait": 1, "own": 1,
                                        "done": 1, "total": 2}
    FakeDetector.calls = 0
    lib.scan(urgent=True)
    assert FakeDetector.calls == 1 and lib.period(at(5), at(6))["wait"] == 0 and not lib._urgent
    assert lib.state["finished_at"] == finished  # la prochaine analyse complète garde son heure
    assert verdicts(lib)[inside.name] == verdicts(lib)[outside.name] == "keep"
    lib.scan()
    assert FakeDetector.calls == 1


def test_period_goes_first_during_a_scan(lib, monkeypatch):  # noqa: F811
    for day in range(5, 29):
        add(lib, f"A2601{day:02d}08000010.jpg", day)
    order, analyse = [], L.Detector.analyse

    def watch(self, im, deep, ignored_zones=()):
        order.append(im.getpixel((10, 10))[0])
        if len(order) == 1:
            assert lib.reanalyse(at(5), at(7)) == 2
        return analyse(self, im, deep, ignored_zones)
    monkeypatch.setattr(L.Detector, "analyse", watch)
    lib.scan()
    assert len(order) == 24 and lib.state["done"] == lib.state["total"] == 24
    # 16 photos sont déjà lues d'avance ; la période demandée suit, avant le reste.
    assert max(order.index(v) for v in order if v <= 6) < min(order.index(v) for v in order if 7 <= v <= 10)


def test_period_ignores_scan_hours_and_errors_do_not_loop(lib, monkeypatch):  # noqa: F811
    add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    monkeypatch.setattr(L.notify, "in_hours", lambda hours: False)
    lib.reanalyse(at(5), at(6), everything=True)
    assert lib.scan(urgent=True) and lib.period(at(5), at(6))["wait"] == 0
    lib.reanalyse(at(5), at(6), everything=True)
    monkeypatch.setattr(lib, "detector", lambda cfg: 1 / 0)
    lib.scan(urgent=True)
    assert not lib._urgent and lib.period(at(5), at(6))["wait"] == 1  # reste à analyser plus tard


def test_api(lib, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from app import main
    monkeypatch.setattr(main, "library", lib)
    monkeypatch.setattr(main, "accounts", main.Accounts(lib))  # aucun compte : ouvert à tous
    add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    web, head = TestClient(main.app), {"X-TriCam": "1"}
    span = {"start": "2026-01-05T08:00", "end": "2026-01-05T08:00"}
    assert web.get("/api/period", params=span).json()["total"] == 1
    assert web.get("/api/timeline", params={"by": "hour", **span}).json()["rows"][0]["key"] == "2026-01-05T08"
    assert web.post("/api/period/scan", json=span, headers=head).status_code == 400
    assert web.post("/api/period/scan", json={**span, "everything": True}, headers=head).json() == {"count": 1}
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.name.endswith("(work)"):
            t.join(10)
    assert lib.period(at(5), at(6))["wait"] == 0
    assert web.get("/api/period", params={"start": "2026-01-06T00:00", "end": "2026-01-05T00:00"}).status_code == 400
    blocks = [{"id": "latest", "on": True, "wide": True}, {"id": "hero", "on": False, "wide": False}]
    assert web.put("/api/dashboard", json=blocks, headers=head).json() == blocks
    assert web.get("/api/dashboard").json()["layout"] == blocks
    lib.save_settings({"low": 0.25})
    assert lib.layout() == blocks
