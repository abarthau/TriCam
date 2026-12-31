"""Rafales, vidéos, plages horaires, caméras, répertoires et alertes."""
import functools
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import av
import numpy as np
import pytest
from PIL import Image, ImageDraw

from app import accel, library as L, notify, similar, video
from tests.test_library import FakeDetector, add, lib, verdicts  # noqa: F401

NIGHT = [{"from": "22:00", "to": "06:00"}]


def at(h, m=0):
    return datetime(2026, 1, 5, h, m)


def alert(**kw):
    return {"id": "a1", "name": "Portail", "enabled": True, "kind": "webhook", "url": "http://127.0.0.1:1", "key": "",
            "target": "", "subjects": ["person"], "cameras": [], "from": "00:00", "to": "00:00", "pause": 5, **kw}


def name(seconds_ago=0):
    return time.strftime("A%y%m%d%H%M%S10", time.localtime(time.time() - seconds_ago))


# ---------- rafales ----------
def test_changed_areas():
    a = np.full((120, 160), 90, np.float32)
    assert similar.changed(a, a + 10) is None  # luminosité générale
    assert similar.changed(a, a + 60) == (0, 0, 1, 1)
    b = a.copy()
    b[60:76, 80:88] += 60  # petite silhouette
    x1, y1, x2, y2 = similar.changed(a, b)
    assert x1 == 0.5 and y1 == 0.5 and x2 <= 0.6 and y2 <= 0.65


def test_burst_is_analysed_once_and_shares_its_verdict(lib):
    for s in (0, 1, 2):
        add(lib, f"A2601050800{s:02d}10.jpg", 90)
    add(lib, "A26010508010010.jpg", 90)  # identique, mais une minute plus tard
    FakeDetector.calls = 0
    lib.scan()
    assert FakeDetector.calls == 2 and set(verdicts(lib).values()) == {"review"}
    assert lib.db.execute("SELECT COUNT(*) FROM images WHERE same_as IS NOT NULL").fetchone()[0] == 2


def test_burst_keeps_one_verdict_at_the_window_edge(lib):
    add(lib, "A26010508000010.jpg", 230)
    for s in (4, 5, 6, 7):  # la fenêtre de voisinage (5 s) coupe cette rafale en deux
        add(lib, f"A26010508000{s}10.jpg", 0)
    lib.scan()
    assert sorted(verdicts(lib).values()) == ["keep"] + ["review"] * 4


def test_burst_can_be_disabled(lib):
    lib.save_settings({"similar": False})
    for s in (0, 1, 2):
        add(lib, f"A2601050800{s:02d}10.jpg", 90)
    FakeDetector.calls = 0
    lib.scan()
    assert FakeDetector.calls == 3


# ---------- plages horaires ----------
def test_hours():
    assert notify.in_hours([], at(12))
    assert notify.in_hours(NIGHT, at(23)) and notify.in_hours(NIGHT, at(5, 59))
    assert not notify.in_hours(NIGHT, at(6)) and not notify.in_hours(NIGHT, at(21, 59))
    assert notify.next_start([{"from": "12:00", "to": "14:00"}, *NIGHT], at(15)) == "22:00"


def test_scan_pauses_outside_hours(lib, monkeypatch):
    add(lib, "A26010508000010.jpg", 0)
    monkeypatch.setattr(L.notify, "in_hours", lambda slots, now=None: False)
    lib.scan()
    assert verdicts(lib) == {} and lib.state["paused"]
    lib.scan(forced=True)
    assert len(verdicts(lib)) == 1 and not lib.state["paused"]


def test_pause_never_trashes(lib, monkeypatch):
    add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    lib.save_settings({"auto_trash": True})
    add(lib, "A26010508100010.jpg", 0)
    monkeypatch.setattr(L.notify, "in_hours", lambda slots, now=None: False)
    lib.scan()
    assert (lib.root / "A26010508000010.jpg").exists()


def test_quick_scan_only_reads_new_files(lib):
    add(lib, "A26010508000010.jpg", 0)
    recent = f"{name(120)}.jpg"
    add(lib, recent, 0, age=120)
    lib.scan(quick=True)
    assert list(verdicts(lib)) == [recent] and lib.state["finished_at"] is None


# ---------- vidéos ----------
def apart(work):
    """Exécute la fabrication d'une vidéo dans son propre fil.

    L'encodeur libx265 laisse l'unité de calcul x87 de son fil dans un état inutilisable. Sous Linux, SQLite s'en sert
    pour comparer des nombres et croit alors la base abîmée. TriCam n'encode jamais : seuls les tests sont concernés.
    """
    @functools.wraps(work)
    def run(*args, **options):
        with ThreadPoolExecutor(1) as pool:
            return pool.submit(work, *args, **options).result()
    return run


@apart
def make_video(path, greys, codec="libx264"):
    with av.open(str(path), "w", format="mp4") as out:
        s = out.add_stream(codec, rate=5)
        s.width, s.height, s.pix_fmt = 320, 240, "yuv420p"
        for g in greys:
            for p in s.encode(av.VideoFrame.from_ndarray(np.full((240, 320, 3), g, np.uint8), format="rgb24")):
                out.mux(p)
        for p in s.encode():
            out.mux(p)
    os.utime(path, (time.time() - 3600,) * 2)


@apart
def make_hx(path, greys, hevc=False):
    """Fabrique un fichier au format des caméras, son compris."""
    import struct
    enc = av.CodecContext.create("libx265" if hevc else "libx264", "w")
    enc.width, enc.height, enc.pix_fmt, enc.time_base = 320, 240, "yuv420p", video.Fraction(1, 5)
    enc.options = {"tune": "zerolatency", **({"x265-params": "log-level=none"} if hevc else {})}
    packets = [p for g in greys for p in enc.encode(av.VideoFrame.from_ndarray(np.full((240, 320, 3), g, np.uint8), format="rgb24"))]
    packets += enc.encode()
    block = lambda tag, t, d: tag + struct.pack("<III", len(d), t, 1) + d
    with open(path, "wb") as f:
        f.write((b"HXVT" if hevc else b"HXVS") + struct.pack("<III", 320, 240, 0))
        for i, p in enumerate(packets):
            # La caméra range chaque unité dans son propre bloc.
            for unit in [u for u in bytes(p).replace(b"\0\0\0\1", b"\0\0\1").split(b"\0\0\1") if u]:
                f.write(block(b"HXVF", 5000 + i * 200, b"\0\0\0\1" + unit))
            f.write(block(b"HXAF", 5000 + i * 200, b"\0" * 40))
        f.write(b"HXFI" + b"\0" * 200)
    os.utime(path, (time.time() - 3600,) * 2)


@pytest.mark.parametrize("ext,hevc", [("264", False), ("265", True)])
def test_camera_format(lib, ext, hevc):
    path = lib.root / f"A260105_080000_080003.{ext}"
    make_hx(path, [0] * 7 + [230] * 8, hevc)
    lib.scan()
    row = lib.db.execute("SELECT * FROM images").fetchone()
    assert (row["error"], row["verdict"], row["media"], row["source"]) == (None, "keep", "video", "A · 320×240")
    assert datetime.fromtimestamp(row["taken"]) == at(8)
    assert row["duration"] == 3 and row["moment"] >= 1.4 and len(lib.poster(row)) > 500
    with av.open(str(lib.playable(row))) as box:
        s = box.streams.video[0]
        assert sum(1 for _ in box.decode(video=0)) == 15 and 2.5 < float(s.duration * s.time_base) < 3.5


def test_long_video_does_not_fill_the_memory(lib, monkeypatch):
    import weakref

    from PIL import Image

    from app import video
    alive, most = [], []

    def frames(path, **_):
        for n in range(60):  # tout bouge sans cesse
            im = Image.new("RGB", (640, 360), "black")
            im.paste("white", (n * 37 % 400, 60, n * 37 % 400 + 200, 300))
            alive[:] = [r for r in alive if r()] + [weakref.ref(im)]
            most.append(len(alive))
            yield n, im, (640, 360)
    monkeypatch.setattr(video, "frames", frames)
    seen = []

    class Blind:
        def analyse(self, im, deep, areas):
            seen.append(deep)
            return dict.fromkeys(("person", "vehicle", "animal"), 0.1), []
    path = make_video(lib.root / "A260105_080000_080100.mp4", [0] * 5) or lib.root / "A260105_080000_080100.mp4"
    st = path.stat()
    got = lib._analyse_video((path.name, st.st_size, st.st_mtime), Blind(), lib.settings())
    assert not got["error"] and len(seen) > 50 and seen.count(True) == 3
    assert max(most) <= 8


def test_regular_work_never_reads_the_whole_base(lib):
    """Les disques durs d'un NAS ne suivent pas : tout ce qui revient souvent se lit dans un index."""
    add(lib, "A26010508000010.jpg", 0)
    lib.scan()
    seen = []
    with lib._read() as db:  # remise ensuite en tête de file : les lectures suivantes la reprennent
        db.set_trace_callback(seen.append)
    lib._known(), lib._classify(None), lib._stats(), lib._timeline("day", None, None), lib._dashboard(0, None), lib.select_ids("false")
    lib.save_settings({**lib.settings(), "trash_empty": True})
    lib._move_empty(False, 100)
    db.set_trace_callback(None)
    queries = [q for q in seen if "images" in q and q.lstrip().upper().startswith(("SELECT", "WITH"))]
    assert len(queries) >= 10
    for q in queries:
        for row in db.execute("EXPLAIN QUERY PLAN " + q):
            step = row["detail"]
            if step.startswith(("SCAN images", "SCAN c", "SCAN l")):
                assert "COVERING" in step or "with_hints" in step or "by_fav" in step, (step, q)


def test_sorting_reads_only_the_moments_concerned(lib, monkeypatch):
    spans, day = [], 86400
    monkeypatch.setattr(lib, "classify", lambda span=None: spans.append(tuple(span)))
    lib._classify_around([90 * day, 5, 90 * day + 60, 0])  # une vidéo ancienne entre des photos récentes
    assert spans == [(0, 5), (90 * day, 90 * day + 60)]


def test_misread_video_does_not_pile_up(tmp_path):
    import struct

    from app import video
    path = tmp_path / "A.264"
    block = b"HXVF" + struct.pack("<III", 20000, 0, 0) + b"\0\0\0\1\x46" + b"\1" * 19995
    path.write_bytes(b"HXVS" + b"\0" * 12 + block * 1500)
    began = time.time()
    assert list(video._hx_units(path, ("h264", 16))) == []
    assert time.time() - began < 2


def test_closing_waits_for_the_analysis(lib, monkeypatch):
    import threading
    inside, seen = threading.Event(), []

    def slow(quick, urgent=False):
        inside.set()
        lib.stop_event.wait(5)
        time.sleep(.3)
        with lib.lock:
            seen.append(lib.db.execute("SELECT 1").fetchone()[0])  # la base est encore ouverte
    monkeypatch.setattr(lib, "_scan", slow)
    job = threading.Thread(target=lib.scan)
    job.start()
    assert inside.wait(5)
    lib.close()
    job.join(5)
    assert seen == [1] and lib.scan() is False
    lib.__init__(lib.root, lib.data, lib.models)  # la fin du test la referme
    lib._closing = False


def test_video_without_subject_and_broken_video(lib):
    make_video(lib.root / "A260105_080000_080002.mp4", [0] * 10)
    empty = lib.root / "A260105_090000_999999.264"
    empty.write_bytes(b"\0" * 32768)
    os.utime(empty, (time.time() - 3600,) * 2)
    lib.scan()
    assert sorted(verdicts(lib).values()) == ["error", "false"]
    assert lib.list("error")["items"][0]["error"] == "Vidéo vide ou illisible"
    assert round(lib.list("false")["items"][0]["duration"]) == 2
    assert lib.trash(lib.select_ids("false", media="video"))["done"] == 1
    assert empty.exists() and lib.select_ids("false", media="image") == []


def test_disabling_videos_keeps_the_catalogue(lib):
    make_video(lib.root / "A260105_080000_080003.mp4", [0] * 10)
    add(lib, "A26010509000010.jpg", 0)
    lib.scan()
    lib.save_settings({"videos": False})
    lib.scan()
    assert len(verdicts(lib)) == 2


def test_old_docker_image_ignores_videos(lib, monkeypatch):
    make_video(lib.root / "A260105_080000_080002.mp4", [0] * 10)
    add(lib, "A26010509000010.jpg", 0)
    monkeypatch.setattr(video, "av", None)
    lib.scan()
    assert list(verdicts(lib)) == ["A26010509000010.jpg"]


# ---------- caméras ----------
def titled(lib, rel, text, grey):
    im = Image.fromarray(np.random.default_rng(len(rel) + grey).integers(grey, grey + 30, (1920, 2560, 3), np.uint8).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for i, c in enumerate(text):  # lettres très différentes d'un titre à l'autre
        d.rectangle((20 + i * 40, 10, 20 + i * 40 + 8 * (ord(c) % 4 + 1), 45), fill=(220, 220, 220))
    p = lib.root / rel
    im.save(p)
    os.utime(p, (time.time() - 3600,) * 2)


def test_same_prefix_cameras_are_split_and_renamed(lib):
    for i in range(12):
        titled(lib, f"A26010508{i:02d}0010.jpg", "abcdabca", 10 + i)
        titled(lib, f"A26010509{i:02d}0010.jpg", "dcabbdcc", 60 + i)
    lib.scan()
    found = lib.cameras()
    assert [c["count"] for c in found] == [12, 12]
    lib.rename_cameras({found[0]["source"]: "Portail", found[1]["source"]: "Garage"})
    assert lib.stats()["cameras"] == ["Garage", "Portail"]
    titled(lib, "A26010510000010.jpg", "abcdabca", 100)
    lib.scan()
    assert sorted(c["count"] for c in lib.cameras()) == [12, 13]
    lib.rename_cameras({found[1]["source"]: "Portail"})  # même nom : réunies
    assert lib.stats()["cameras"] == ["Portail"]
    lib.rename_cameras({found[0]["source"]: "", found[1]["source"]: ""})
    assert lib.stats()["cameras"] == sorted(c["source"] for c in found)


def test_changing_corner_is_not_split(lib):
    for i in range(25):
        rng = np.random.default_rng(i)
        im = Image.fromarray(rng.integers(0, 255, (12, 16, 3), np.uint8)).resize((640, 480))
        p = lib.root / f"A26010508{i:02d}0010.jpg"
        im.save(p)
        os.utime(p, (time.time() - 3600,) * 2)
    lib.scan()
    assert len(lib.cameras()) == 1


# ---------- répertoires ----------
@pytest.fixture
def lib2(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "Detector", FakeDetector)
    for d in ("img", "sources/jardin/2026", "sources/autre"):
        (tmp_path / d).mkdir(parents=True)
    lib = L.Library(tmp_path / "img", tmp_path / "data", tmp_path, tmp_path / "sources")
    yield lib
    lib.close()


def test_extra_folder_whole_life(lib2):
    add(lib2, "A26010508000010.jpg", 230)
    photo = add(lib2, "../sources/jardin/2026/B26010508000010.jpg", 0)
    assert lib2.subfolders()["folders"] == ["autre", "jardin"]
    lib2.save_settings({"folders": ["jardin"]})
    lib2.scan()
    assert lib2.stats()["folders"] == ["jardin / 2026", ""]
    ids = lib2.select_ids("false", folder="jardin / 2026")
    assert len(ids) == 1 and lib2.file_of(lib2.get(ids[0])) == photo.resolve()
    assert lib2.trash(ids)["done"] == 1
    assert (lib2.sources / "jardin" / L.TRASH / "2026" / photo.name).exists() and not (lib2.root / L.TRASH).exists()
    assert lib2.restore(ids)["done"] == 1 and photo.exists()
    lib2.set_override(ids, "false")
    lib2.trash(ids)
    assert lib2.purge(ids)["done"] == 1 and not photo.exists()
    assert not (lib2.sources / "jardin" / L.TRASH).exists()


def test_unmounted_or_removed_extra_folder(lib2):
    photo = add(lib2, "../sources/jardin/B26010508000010.jpg", 0)
    add(lib2, "A26010508000010.jpg", 230)
    lib2.save_settings({"folders": ["jardin"]})
    lib2.scan()
    photo.rename(lib2.root.parent / "ailleurs.jpg")  # répertoire démonté : il paraît vide
    lib2.scan()
    assert len(verdicts(lib2)) == 2
    (lib2.root.parent / "ailleurs.jpg").rename(photo)
    lib2.save_settings({"folders": []})
    assert len(verdicts(lib2)) == 1 and photo.exists()


@pytest.mark.parametrize("bad", [["../img"], ["absent"], ["jardin", "jardin/2026"], [""], ["a|b"]])
def test_bad_folders_are_refused(lib2, bad):
    with pytest.raises(ValueError):
        lib2.save_settings({"folders": bad})


def test_browsing_stays_inside(lib2):
    with pytest.raises(ValueError):
        lib2.subfolders("../data")


# ---------- alertes ----------
@pytest.fixture
def service():
    seen = []

    class H(BaseHTTPRequestHandler):
        answer = b"ok"

        def do_POST(self):
            seen.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"])).decode()))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(H.answer)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen, H
    server.shutdown()


def test_jeedom_requests(service):
    url, seen, handler = service
    a = alert(kind="jeedom_scenario", url=url, key="SECRET", target="12", subjects=["person", "animal"])
    notify.send(a, "Portail", at(23, 5).timestamp(), ["person", "animal"])
    path, _, body = seen[0]
    q = parse_qs(body)
    assert path == "/core/api/jeeApi.php" and "SECRET" not in path
    assert (q["type"], q["id"], q["action"], q["apikey"]) == (["scenario"], ["12"], ["start"], ["SECRET"])
    assert q["tags"] == ['camera="Portail" sujet="personne et animal" date="05/01/2026" heure="23:05:00"']
    notify.send({**a, "kind": "jeedom_cmd"}, "Portail", at(23, 5).timestamp(), ["person"])
    assert parse_qs(seen[1][2])["message"] == ["Personne : Portail, photo du 05/01/2026 à 23:05:00"]
    handler.answer = "Vous n'êtes pas autorisé, clé SECRET".encode()
    with pytest.raises(ValueError) as e:
        notify.send(a, "Portail", time.time(), ["person"])
    assert "SECRET" not in str(e.value)


def test_alert_only_for_recent_matching_photos(lib, service):
    url, seen, _ = service
    lib.save_settings({"alerts": [alert(url=url)]})
    add(lib, "A26010508000010.jpg", 230)  # ancienne
    add(lib, f"{name(300)}.jpg", 230, age=300)
    add(lib, f"{name(240)}.jpg", 230, age=240)  # moins de 5 min après : regroupée
    add(lib, f"{name(100)}.jpg", 0, age=100)
    lib.scan()
    lib._sender.shutdown(wait=True)
    assert len(seen) == 1 and json.loads(seen[0][2])["subjects"] == ["person"]
    assert lib.events("alert")["count"] == 1


def test_alert_rules():
    now = at(23).timestamp()
    assert notify.matches(alert(), "X", now, ["person", "animal"]) == ["person"]
    assert notify.matches(alert(**NIGHT[0]), "X", now, ["person"]) == ["person"]
    assert not notify.matches(alert(**NIGHT[0]), "X", at(12).timestamp(), ["person"])
    assert not notify.matches(alert(cameras=["Y"]), "X", now, ["person"])
    assert not notify.matches(alert(enabled=False), "X", now, ["person"])


def test_unreachable_service_is_logged(lib):
    lib._send(alert(), "X", time.time(), ["person"], "image")
    assert lib.events("alert")["items"][0]["level"] == "error"


def test_secret_key_never_leaves(lib):
    lib.save_settings({"alerts": [alert(key="SECRET")]})
    same = {**alert(name="Autre"), "keep_key": True}
    lib.save_settings({"alerts": [same]})
    assert lib.settings()["alerts"][0]["key"] == "SECRET"
    assert "SECRET" not in json.dumps(lib.events())
    with pytest.raises(ValueError):
        lib.with_key({**same, "url": "http://ailleurs"})


def test_new_api(tmp_path, monkeypatch):
    monkeypatch.setenv("TRICAM_IMAGES", str(tmp_path))
    monkeypatch.setenv("TRICAM_DATA", str(tmp_path / "data"))
    import importlib
    from fastapi.testclient import TestClient
    import app.main as main
    main = importlib.reload(main)
    c = TestClient(main.app, headers={"X-TriCam": "1"})
    s = c.get("/api/settings").json()
    r = c.put("/api/settings", json={**s, "scan_hours": NIGHT, "alerts": [alert(key="SECRET", **NIGHT[0])]})
    assert r.status_code == 200 and "SECRET" not in r.text
    assert r.json()["scan_hours"] == NIGHT and r.json()["alerts"][0]["from"] == "22:00"
    assert c.put("/api/settings", json=r.json()).status_code == 200
    assert main.library.settings()["alerts"][0]["key"] == "SECRET"
    assert c.put("/api/settings", json={**s, "scan_hours": [{"from": "25:00", "to": "06:00"}]}).status_code == 422
    assert c.get("/api/cameras").json() == [] and c.put("/api/cameras", json={}).status_code == 200
    assert c.get("/api/folders").status_code == 200 and c.get("/api/video/1").status_code == 404
    assert "scan" in c.get("/api/stats").json()


# ---------- accélération ----------
def test_crashing_driver_falls_back(monkeypatch):
    class Dead:
        returncode, stdout = -11, ""
    monkeypatch.setattr(accel.subprocess, "run", lambda *a, **k: Dead())
    assert not accel.try_intel("m.onnx")["ok"]


def test_four_digit_year_wins_over_end_time():
    # Sans priorité à l'année complète, « 180531_180536 » serait lu comme le 31 mai 2018.
    from datetime import datetime
    from app.library import parse_name
    assert parse_name("CAM2-20261228_180531_180536.mp4", 0) == ("CAM2", datetime(2026, 12, 28, 18, 5, 31).timestamp())
    assert parse_name("A260105_080109_080122.264", 0) == ("A", datetime(2026, 1, 5, 8, 1, 9).timestamp())


def test_videos_do_not_wait_for_every_photo():
    files = [(f"cam-2026010112{n // 60:02}{n % 60:02}.jpg", 1, 0) for n in range(25)]
    files += [(f"20260101/record/A260101_1200{n:02}_120059.{x}", 1, 0) for n, x in enumerate(("264", "265", "264", "264", "265"))]
    order = L.Library._in_turn(files, 10)
    assert sorted(order) == sorted(files)
    assert [n for n, f in enumerate(order) if L.Library._is_video(f)] == [10, 21, 27, 28, 29]
    assert order[0] == files[24] and order[10] == files[29], "les plus récents d'abord"
    assert [L.Library._is_video(f) for f in L.Library._in_turn(files, 0)] == [False] * 25 + [True] * 5
    assert L.Library._in_turn([], 10) == [] and L.Library._in_turn(files[25:], 10) == files[:24:-1]


@pytest.mark.parametrize("ext,hevc", [("264", False), ("265", True)])
def test_damaged_parts_are_skipped(lib, ext, hevc):
    path = lib.root / f"A260105_080000_080003.{ext}"
    make_hx(path, [0] * 7 + [230] * 8, hevc)
    whole = path.read_bytes()
    seen = lambda: sum(1 for _ in video._decoded(path))
    assert seen() == 15
    keys = [m.start() for m in re.finditer(b"HXVF", whole)]
    # Début rempli de zéros : tout ce qui précède la deuxième image complète est perdu.
    path.write_bytes(bytes(len(whole)))
    assert video._hx_start(path) is None
    path.write_bytes(bytes(40) + whole[40:])
    assert seen() == 0 or seen() < 15  # les paramètres du premier bloc manquent : au mieux, la suite
    path.write_bytes(bytes(16) + whole[16:])
    assert video._hx_start(path) == ("hevc" if hevc else "h264", keys[0]) and seen() == 15
    # Un trou au milieu n'empêche pas de lire le début.
    hole = keys[len(keys) // 2]
    path.write_bytes(whole[:hole] + bytes(30) + whole[hole + 30:])
    assert 0 < seen() < 15


def test_unreadable_files_go_to_the_trash_and_back(lib):
    make_video(lib.root / "A260105_080000_080002.mp4", [230] * 5)
    bad = lib.root / "A260105_090000_999999.264"
    bad.write_bytes(bytes(40000))
    os.utime(bad, (time.time() - 3600,) * 2)
    lib.scan()
    ids = lib.select_ids("error")
    assert len(ids) == 1
    assert lib.listed(lib.list("error")["list"], "error") == ids, "« Tout mettre à la corbeille » s'appuie sur la liste affichée"
    assert lib.trash(ids)["done"] == 1 and not bad.exists()
    assert lib.restore(ids)["done"] == 1 and bad.exists()
    assert lib.select_ids("error") == ids, "restauré, il reste illisible"
    lib.scan()
    assert lib.select_ids("error") == ids
    # Déclaré illisible par une version antérieure : relu une seule fois.
    with lib.db:
        lib.db.execute("DELETE FROM settings WHERE key='retried'")
    lib._retry_damaged()
    assert lib.db.execute("SELECT COUNT(*) FROM images WHERE model=''").fetchone()[0] == 1
    lib.scan()
    lib._retry_damaged()
    assert lib.select_ids("error") == ids and lib.db.execute("SELECT COUNT(*) FROM images WHERE model=''").fetchone()[0] == 0
    assert lib.trash(ids)["done"] == 1 and lib.purge(ids)["done"] == 1 and not bad.exists()
