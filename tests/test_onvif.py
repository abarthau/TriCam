"""ONVIF : identification, flux annoncés, orientation et signal de mouvement."""
import pytest

from app import dlink, onvif
from tests import fake_camera, fake_onvif


@pytest.fixture
def cam():
    server = fake_onvif.start()
    server.cam = {"id": "a", "onvif": onvif.clean(f"127.0.0.1:{server.server_address[1]}"), "user": "admin", "key": "p@ss/1", "steer": "onvif", "profile": "p1"}
    yield server
    server.shutdown()


def test_address():
    assert onvif.clean(" 192.168.1.20 ") == "http://192.168.1.20/onvif/device_service"
    assert onvif.clean("https://cam:8443/autre") == "https://cam:8443/autre"
    assert onvif.clean("") == ""
    for bad in ("ftp://h", "http://", "http://a:b@h", "h:port", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            onvif.clean(bad)


def test_describe_picks_streams_on_the_known_host(cam):
    got = onvif.describe(cam.cam)
    assert (got["url"], got["low_url"]) == ("rtsp://127.0.0.1:554/p1", "rtsp://127.0.0.1:554/p2")
    assert (got["maker"], got["model"], got["ptz"], got["profile"], got["events"], got["width"]) == ("Essai", "Dôme 1", True, "p1", True, 1920)
    assert all("p@ss" not in xml for _, xml in cam.calls), "le mot de passe ne part jamais en clair"


def test_errors_are_explained(cam):
    with pytest.raises(PermissionError, match="refusé"):
        onvif.describe({**cam.cam, "key": "non"})
    with pytest.raises(ValueError, match="ne répond pas"):
        onvif.describe({**cam.cam, "onvif": "http://127.0.0.1:9/onvif/device_service"})


def test_move_stop_and_presets(cam):
    onvif.move(cam.cam, .5, -.5, 0)
    onvif.stop(cam.cam)
    names = [n for n, _ in cam.calls]
    assert names[-2:] == ["ContinuousMove", "Stop"] and names.count("GetCapabilities") == 1
    assert 'x="0.5" y="-0.5"' in cam.calls[-2][1] and "PT10S" in cam.calls[-2][1]
    assert onvif.presets(cam.cam) == [{"token": "1", "name": "Portail"}, {"token": "2", "name": "Allée & cour"}]
    onvif.go_to(cam.cam, '2"<x>')
    assert "2\"&lt;x&gt;" in cam.calls[-1][1]


def test_motion_signal(cam):
    cam.news += [True]
    seen = []
    for on in onvif.motion(cam.cam, lambda: len(seen) >= 3):
        seen.append(on)
        cam.news += [False] if len(seen) == 2 else []
    assert seen == [True, True, False]
    assert cam.calls[-1][0] == "Unsubscribe"


def test_dlink_moves_step_by_step():
    server = fake_camera.start("http")
    cam = {"url": f"http://127.0.0.1:{server.server_address[1]}/mjpeg.cgi", "user": "admin", "key": "p@ss/1"}
    for pan, tilt in ((0, .5), (-.5, 0), (.5, 0), (0, -.5), (0, 0)):
        dlink.move(cam, pan, tilt)
    dlink.go_to(cam, "home")
    assert [o["PanTiltSingleMove"] for o in server.orders] == ["1", "3", "5", "7", "4"]
    with pytest.raises(PermissionError):
        dlink.move({**cam, "key": "non"}, 1, 0)
    server.shutdown()
