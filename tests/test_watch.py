"""Détection en direct : ce qui prévient, ce qui ne prévient pas, et la lecture des caméras surveillées."""
import time

import pytest
from PIL import Image

from app import live, notify, onvif, watch
from tests import fake_camera, fake_onvif
from tests.test_library import add, lib  # noqa: F401

SPOT, ELSEWHERE = [.1, .1, .3, .6], [.6, .2, .8, .9]


def sure(b):
    return b[1] >= .5


def see(memory, at, *boxes):
    return memory.look([[g, s, *place] for g, s, place in boxes], sure, at)


def test_memory_reports_a_subject_once():
    m = watch.Memory()
    assert see(m, 0) == []
    assert see(m, 1, ("person", .9, SPOT)) == ["person"]
    assert see(m, 2, ("person", .9, ELSEWHERE)) == [], "la même personne qui avance"
    assert see(m, 40, ("animal", .9, ELSEWHERE)) == ["animal"]
    assert see(m, 200, ("person", .9, [.4, .4, .5, .8])) == ["person"], "une autre, plus tard"


def test_memory_ignores_parked_cars_and_scenery():
    m = watch.Memory()
    assert see(m, 0, ("vehicle", .9, SPOT)) == [], "déjà là au démarrage"
    for at in range(1, 200, 5):
        assert see(m, at, ("vehicle", .9 if at % 2 else .1, SPOT), ("animal", .3, ELSEWHERE)) == []
    assert see(m, 201, ("animal", .9, ELSEWHERE)) == [], "un buisson hésitant finit par dépasser le seuil"
    assert see(m, 202, ("vehicle", .9, ELSEWHERE)) == ["vehicle"], "une voiture qui arrive"
    for at in range(300, 300 + watch.FORGET):
        see(m, at)
    assert see(m, 400, ("vehicle", .9, SPOT)) == ["vehicle"], "repartie, puis revenue"


def test_memory_wants_a_second_look_when_unsure():
    m = watch.Memory()
    see(m, 0)
    assert see(m, 1, ("person", .55, SPOT)) == []
    assert see(m, 30, ("person", .55, ELSEWHERE)) == [], "trop tard pour confirmer la première"
    assert see(m, 32, ("person", .55, SPOT)) == ["person"]


class Eyes:
    """Remplace le modèle : voit une personne dès qu'on le lui dit."""
    person, seen = False, 0

    def analyse(self, im, deep, areas):
        self.seen += 1
        return {}, [["person", .9, *SPOT]] if self.person else []


def until(ok, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if ok():
            return True
        time.sleep(.05)
    return False


@pytest.fixture
def scene(lib, monkeypatch):  # noqa: F811
    rtsp, eyes, sent = fake_camera.start("rtsp"), Eyes(), []
    monkeypatch.setattr(lib, "detector", lambda cfg: eyes)
    monkeypatch.setattr(notify, "deliver", lambda request, timeout=10: sent.append(request.data.decode()) or "ok")
    guard = watch.Guard(lib)
    cam = {"id": "a", "name": "Portail", "url": "rtsp://192.0.2.1/lourd", "low_url": f"rtsp://127.0.0.1:{rtsp.server_address[1]}/leger",
           "user": "admin", "key": "p@ss/1", "watch": True}
    alert = {"id": "x", "name": "Nuit", "enabled": True, "kind": "webhook", "url": "http://192.0.2.2/x", "key": "", "keep_key": False, "target": "",
             "subjects": ["person"], "cameras": [], "from": "00:00", "to": "00:00", "pause": 5}
    lib.save_settings({"alerts": [alert]})
    yield lib, guard, cam, eyes, sent, rtsp
    guard.close()
    rtsp.shutdown()


def test_live_subject_is_kept_and_reported(scene):
    lib, guard, cam, eyes, sent, rtsp = scene
    lib.save_settings({"live": [cam]})
    guard.refresh()
    assert until(lambda: eyes.seen >= 2), "seul le flux léger est lu"
    assert guard.states() == {"a": {"state": "ok", "text": "", "signal": None}} and lib.sightings() == []
    eyes.person = True
    assert until(lambda: sent)
    assert "en direct le" in sent[0] and '"live"' in sent[0]
    (item,) = lib.sightings()
    assert (item["camera"], item["subjects"], item["live"]) == ("Portail", ["person"], "a")
    assert lib.sighting_image(item["id"])[:2] == b"\xff\xd8"
    assert guard.view("a")[1] == [["person", .9, *SPOT]]
    time.sleep(2)
    assert len(sent) == 1 == len(lib.sightings())
    # Le fichier de la même scène arrive ensuite : pas de seconde alerte.
    lib._notify("Portail", time.time(), ["person"], lib.settings(), "image")
    lib._sender.submit(lambda: None).result(5)
    assert len(sent) == 1
    guard.moved("a")
    assert guard.watchers["a"].memory.fresh
    lib.save_settings({"live": [{**cam, "watch": False}]})
    guard.refresh()
    assert until(lambda: rtsp.opened == 0) and guard.states() == {}
    lib.forget_sightings()
    assert lib.sightings() == []


def test_camera_signal_wakes_the_reading(scene, monkeypatch):
    lib, guard, cam, eyes, sent, rtsp = scene
    monkeypatch.setattr(watch, "AFTER", 0)
    monkeypatch.setattr(onvif, "PULL", 1)
    server = fake_onvif.start()
    lib.save_settings({"live": [{**cam, "onvif": f"127.0.0.1:{server.server_address[1]}", "trigger": "camera"}]})
    guard.refresh()
    try:
        assert until(lambda: guard.states()["a"]["state"] == "asleep" and rtsp.opened == 0), "rien ne bouge : le flux n'est pas lu"
        seen = eyes.seen
        server.news.append(True)
        assert until(lambda: eyes.seen > seen)
        server.news.append(False)
        assert until(lambda: guard.states()["a"]["state"] == "asleep" and rtsp.opened == 0)
    finally:
        server.shutdown()
        server.server_close()
    assert until(lambda: guard.states()["a"]["signal"] is False and rtsp.opened == 1, 20), "signal perdu : lecture permanente"


def test_failing_model_is_shown(scene, monkeypatch):
    lib, guard, cam, *_ = scene
    monkeypatch.setattr(lib, "detector", lambda cfg: 1 / 0)
    lib.save_settings({"live": [cam]})
    guard.refresh()
    assert until(lambda: guard.states()["a"]["text"].startswith("La détection a échoué"))


def test_only_the_last_sightings_are_kept(lib, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.library.SIGHTINGS", 3)
    now, im = time.time(), Image.new("RGB", (1280, 720))
    for k in range(5):
        lib.sighting("a", "Portail", now + k, ["person"], [], im, lib.settings())
    assert [round(i["at"] - now) for i in lib.sightings()] == [4, 3, 2]
    lib.sighting("a", "Portail", now + 9 * 86400, ["person"], [], im, lib.settings())
    assert lib.db.execute("SELECT COUNT(*) FROM sightings").fetchone()[0] == 1


def test_cameras_of_the_previous_version_and_logins(lib):  # noqa: F811
    old = {"id": "a", "name": "A", "url": "rtsp://192.0.2.1/x", "user": "u", "key": "k"}
    with lib.db:
        lib._write_settings({"live": [old]})
    assert lib.settings()["live"] == [{**live.ADDED, **old}]
    kept = {**old, "user": "", "key": "", "keep_key": True}
    cam = lib.with_login({**kept, "onvif": "192.0.2.1", "low_url": "rtsp://z:y@192.0.2.1/2"})
    assert (cam["key"], cam["onvif"], cam["low_url"]) == ("k", "http://192.0.2.1/onvif/device_service", "rtsp://192.0.2.1/2")
    for other in ({"onvif": "192.0.2.9"}, {"low_url": "rtsp://192.0.2.9/2"}):
        with pytest.raises(ValueError, match="de nouveau"):
            lib.with_login({**kept, **other})
    ask = {"id": "a", "user": "", "key": "", "keep_key": True}
    assert lib.with_onvif_login({**ask, "onvif": "192.0.2.1:8000"})["key"] == "k"
    with pytest.raises(ValueError, match="de nouveau"):
        lib.with_onvif_login({**ask, "onvif": "192.0.2.9"})


def test_steering_api(tmp_path, monkeypatch):
    monkeypatch.setenv("TRICAM_IMAGES", str(tmp_path))
    monkeypatch.setenv("TRICAM_DATA", str(tmp_path / "data"))
    import importlib

    from fastapi.testclient import TestClient

    import app.main as main
    main = importlib.reload(main)
    c, camera, dlink = TestClient(main.app, headers={"X-TriCam": "1"}), fake_onvif.start(), fake_camera.start("http")
    at = {k: s.server_address[1] for k, s in (("onvif", camera), ("dlink", dlink))}
    login = {"user": "admin", "key": "p@ss/1"}
    found = c.post("/api/live/onvif", json={"id": "a", "onvif": f"127.0.0.1:{at['onvif']}", **login}).json()
    lives = [{"id": "a", "name": "Dôme", "url": found["url"], "low_url": found["low_url"], "onvif": f"127.0.0.1:{at['onvif']}", "profile": found["profile"], "steer": "onvif", **login},
             {"id": "b", "name": "D-Link", "url": f"http://127.0.0.1:{at['dlink']}/mjpeg.cgi", "steer": "dlink", **login},
             {"id": "c", "name": "Fixe", "url": "rtsp://127.0.0.1/x", "steer": "onvif"}]
    r = c.put("/api/settings", json={**c.get("/api/settings").json(), "live": lives})
    assert r.status_code == 200 and "p@ss" not in r.text
    assert [x["steer"] for x in c.get("/api/live").json()] == ["onvif", "dlink", ""]
    assert c.post("/api/live/a/move", json={"pan": .5}).status_code == 200 and c.post("/api/live/a/stop").status_code == 200
    assert [n for n, _ in camera.calls[-2:]] == ["ContinuousMove", "Stop"]
    assert [p["name"] for p in c.get("/api/live/a/presets").json()] == ["Portail", "Allée & cour"]
    assert c.post("/api/live/b/move", json={"tilt": -1}).status_code == 200 and c.post("/api/live/b/presets", json={"token": "home"}).status_code == 200
    assert [o["PanTiltSingleMove"] for o in dlink.orders] == ["7", "4"]
    assert c.post("/api/live/c/move", json={"pan": 1}).status_code == 400
    assert c.post("/api/live/z/move", json={"pan": 1}).status_code == 404 and c.post("/api/live/a/move", json={"pan": 9}).status_code == 422
    assert c.post("/api/live/b/stop", headers={"X-TriCam": ""}).status_code == 403
    assert c.get("/api/sightings").json() == {"cameras": {}, "items": []} and c.get("/api/sightings/9").status_code == 404
