"""Vue en direct : lecture des flux, identifiants jamais réaffichés, caméras fermées dès qu'on ne les regarde plus."""
import asyncio
import json
import struct
import threading
import time

import pytest

from app import live
from tests import fake_camera
from tests.test_library import add, lib  # noqa: F401


@pytest.fixture(scope="module")
def cams():
    servers = {k: fake_camera.start(k) for k in ("rtsp", "http")}
    yield {k: (f"{k}://127.0.0.1:{s.server_address[1]}", s) for k, s in servers.items()}
    for s in servers.values():
        s.shutdown()


def cam(url, i="a", user="admin", key="p@ss/1"):
    return {"id": i, "name": i, "url": url, "user": user, "key": key}


def test_address_never_keeps_the_password():
    split = live.split_address
    assert split("rtsp://admin:p%40ss@192.168.1.9:554/a?b=1") == ("rtsp://192.168.1.9:554/a?b=1", "admin", "p@ss")
    url, user, key = split("http://192.168.1.9/v.cgi?usr=bob&pwd=se%26cret&ch=1")
    assert (url, user, key) == ("http://192.168.1.9/v.cgi?usr={user}&pwd={password}&ch=1", "bob", "se&cret")
    assert "pwd=se%26cret" in live.full_address(cam(url, user=user, key=key))
    assert split(url) == (url, "", "")
    assert live.full_address(cam("rtsp://h/x", user="a", key="p@s/")) == "rtsp://a:p%40s%2F@h/x"
    for bad in ("file:///etc/passwd", "rtsp://", "concat:a|b", "rtsp://h:port/x"):
        with pytest.raises(ValueError):
            split(bad)


def test_probe_reads_a_picture_or_explains(cams):
    rtsp, http = cams["rtsp"][0], cams["http"][0]
    assert live.probe(cam(rtsp + "/live")) == {"width": 640, "height": 360, "codec": "H264"}
    assert live.probe(cam(http + "/video"))["width"] == 640
    assert live.probe(cam(http + "/video?pwd={password}", user="", key="secret"))["codec"] == "MJPEG"
    for c, text in ((cam(rtsp + "/live", key="non"), "refusé"), (cam(http + "/video", key="non"), "refusé"),
                    (cam(http + "/404"), "Adresse inconnue"), (cam(http + "/texte"), "pas une vidéo")):
        with pytest.raises(ValueError, match=text) as e:
            live.probe(c)
        assert "127.0.0.1" not in str(e.value) and "p@ss" not in str(e.value)


def watch(direct, ids, seconds, large=False):
    async def run():
        got, end = [], time.monotonic() + seconds
        stream = direct.stream(ids, large)
        async for m in stream:
            k, kind, size = struct.unpack(">BBI", m[:6])
            assert size == len(m) - 6
            got.append((k, json.loads(m[6:]) if kind else m[6:]))
            if time.monotonic() > end:
                break
        await stream.aclose()
        return got
    return asyncio.run(run())


def test_stream_shows_several_cameras_then_closes_them(cams, monkeypatch):
    monkeypatch.setattr(live, "GRACE", .5)
    (rtsp, a), (http, b) = cams["rtsp"], cams["http"]
    cfg = {"live_mode": "auto", "live": [cam(rtsp + "/live", "r"), cam(http + "/video", "h"), cam(http + "/photo", "p"), cam(http + "/video", "x", key="non")]}
    direct = live.Live(lambda: cfg)
    got = watch(direct, ["r", "h", "p", "x", "inconnue"], 4)
    pictures = {k: [m for i, m in got if i == k and isinstance(m, bytes)] for k in range(5)}
    assert all(m.startswith(b"\xff\xd8") for v in pictures.values() for m in v)
    assert 8 <= len(pictures[0]) <= 24 and 8 <= len(pictures[1]) <= 24  # 5 images par seconde au plus
    assert 2 <= len(pictures[2]) <= 6 and not pictures[3]
    assert [3, ["error", "Identifiant ou mot de passe refusé."]] in [list(x) for x in got]
    limit = time.monotonic() + 8
    while (direct.sources or a.opened or b.opened) and time.monotonic() < limit:
        time.sleep(.1)
    assert not direct.sources and not a.opened and not b.opened


def test_light_mode_only_decodes_full_pictures(cams):
    cfg = {"live_mode": "light", "live": [cam(cams["rtsp"][0] + "/live", "r")]}
    direct = live.Live(lambda: cfg)
    slow = [m for _, m in watch(direct, ["r"], 4) if isinstance(m, bytes)]
    quick = [m for _, m in watch(direct, ["r"], 3, large=True) if isinstance(m, bytes)]
    assert 2 <= len(slow) <= 6 and len(quick) >= 15  # une image complète par seconde dans ce flux
    direct.close()


def test_changed_camera_is_closed(cams):
    cfg = {"live_mode": "auto", "live": [cam(cams["http"][0] + "/video", "h")]}
    direct = live.Live(lambda: cfg)
    source = direct._hold(cfg["live"][0], False)
    direct.refresh()
    assert not source.halt.is_set()
    cfg["live"] = [cam(cams["http"][0] + "/photo", "h")]
    direct.refresh()
    assert source.halt.is_set() and not direct.sources


def test_analysis_waits_while_someone_watches(lib):  # noqa: F811
    for n in range(3):
        add(lib, f"A2601050800001{n}.jpg", 0)
    watching = [True]
    lib.watched = lambda: watching[0]
    work = threading.Thread(target=lib.scan)
    work.start()
    time.sleep(1)
    assert lib.state["running"] and lib.state["live"] and not lib.stats()["tabs"].get("false", {}).get("count")
    watching[0] = False
    work.join(20)
    assert not lib.state["running"] and not lib.state["live"] and lib.stats()["tabs"]["false"]["count"] == 3
    watching[0] = True  # « Arrêter l'analyse » fonctionne aussi pendant le direct
    work = threading.Thread(target=lib.scan)
    work.start()
    time.sleep(.5)
    lib.stop_event.set()
    work.join(5)
    assert not work.is_alive() and not lib.state["live"]


def test_watched_only_while_streaming(cams, monkeypatch):
    monkeypatch.setattr(live, "GRACE", .4)
    cfg = {"live_mode": "auto", "live": [cam(cams["http"][0] + "/video", "h")]}
    direct = live.Live(lambda: cfg)
    seen = []

    async def run():
        stream = direct.stream(["h"], False)
        await stream.__anext__()
        seen.append(direct.watched())
        await stream.aclose()
    assert not direct.watched()
    asyncio.run(run())
    assert seen == [True] and direct.watched()
    time.sleep(.6)
    assert not direct.watched()
    watch(direct, ["inconnue"], .1)
    assert not direct.watched()  # aucune caméra à montrer : l'analyse continue


def freeze(lib, work, steps, watching):
    """Lance l'analyse, ouvre le direct pendant le travail, et compte ce qui avance encore."""
    job = threading.Thread(target=lib.scan)
    job.start()
    while len(steps) < 3:
        time.sleep(.005)
    watching[0] = True
    time.sleep(.3)  # l'étape en cours se termine
    before = len(steps)
    time.sleep(.6)
    after, told = len(steps), lib.state["live"]
    watching[0] = False
    job.join(20)
    assert not job.is_alive() and len(steps) == work
    return after - before, told


def test_analysis_waits_inside_a_still_video(lib, monkeypatch):  # noqa: F811
    from PIL import Image

    from app import video
    (lib.root / "A260105080000.264").write_bytes(b"x" * 40000)
    steps, watching = [], [False]

    def frames(path, **_):
        for n in range(60):  # rien ne bouge : aucune image n'est analysée après la première
            time.sleep(.03)
            steps.append(n)
            yield n, Image.new("RGB", (640, 360), "gray"), (640, 360)
    monkeypatch.setattr(video, "frames", frames)
    monkeypatch.setattr(video, "duration", lambda path: 60)
    import os
    os.utime(lib.root / "A260105080000.264", (1.7e9, 1.7e9))
    lib.watched = lambda: watching[0]
    assert freeze(lib, 60, steps, watching) == (0, True)


def test_analysis_waits_inside_a_picture(lib, monkeypatch):  # noqa: F811
    import numpy as np

    from app import detector
    add(lib, "A26010508000010.jpg", 0)
    steps, watching = [], [False]

    class Slow(detector.Detector):
        def __init__(self):
            self.turn, self.info = threading.Lock(), "essai"
            self.cells, self.strides = np.zeros((1, 2)), np.ones((1, 1))

        def run(self, x):
            time.sleep(.05)
            steps.append(1)
            return np.zeros((1, 1, 85), np.float32)

        def analyse(self, im, deep=True, ignored_zones=()):
            for _ in range(20):
                out = self.detect(detector.preprocess(im), im.size)
            return out
    monkeypatch.setattr("app.library.Detector", lambda *a: Slow())
    lib.__dict__.pop("detector", None)
    lib.watched = lambda: watching[0]
    assert freeze(lib, 20, steps, watching) == (0, True)
    # La détection en direct, elle, continue pendant qu'on regarde.
    watching[0] = True
    begun = time.time()
    lib.detector(lib.settings()).detect(np.zeros((1, 3, 640, 640), np.float32), (640, 640))
    assert time.time() - begun < 1


def test_analysis_waits_inside_a_large_folder(lib, monkeypatch):  # noqa: F811
    import os
    for n in range(1200):
        (lib.root / f"B{n}.jpg").write_bytes(b"")
    steps, watching, scandir = [], [False], os.scandir

    class Slow:
        def __init__(self, path):
            self.it = scandir(path)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.it.close()

        def __iter__(self):
            for e in self.it:
                if e.name.startswith("B"):
                    time.sleep(.001)
                    steps.append(1)
                yield e
    monkeypatch.setattr("app.library.os.scandir", Slow)
    lib.watched = lambda: watching[0]
    late, told = freeze(lib, 1200, steps, watching)
    assert late == 0 and told


def test_switched_off_camera_is_never_contacted(cams, lib):  # noqa: F811
    from app import watch as guard
    url, server = cams["http"]
    off = {**live.ADDED, **cam(url + "/video", "h"), "on": False, "watch": True}
    direct = live.Live(lambda: {"live_mode": "auto", "live": [off]})
    assert not watch(direct, ["h"], .5) and not direct.sources and not direct.watched()
    direct = live.Live(lambda: {"live_mode": "auto", "live": [off]})
    source = direct._hold({**off, "on": True}, False)  # désactivée pendant la lecture : le flux se ferme
    direct.refresh()
    assert source.halt.is_set() and not direct.sources
    lib.save_settings({"live": [off]})
    lookout = guard.Guard(lib)
    try:
        lookout.refresh()
        assert not lookout.states()
        lib.save_settings({"live": [{**off, "on": True}]})
        lookout.refresh()
        assert lookout.states()
        assert lib.settings()["live"][0]["key"] == "p@ss/1"
    finally:
        lookout.close()
