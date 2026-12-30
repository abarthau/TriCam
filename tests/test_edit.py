"""Raison affichée pour chaque image vide restée en place, et envoi d'une image sur le téléphone."""
import importlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from app import library as L
from tests.test_library import add, lib  # noqa: F401


def reason(lib, path=None):  # noqa: F811
    held = {i["path"]: tuple(i["held"]) for i in lib.list("false")["items"]}
    return held[path] if path else held


def test_reason_matches_what_really_happens(lib):  # noqa: F811
    """Tant qu'une raison retient l'image, elle reste ; quand il n'y en a plus, elle part."""
    names = ["A26010508000010.jpg", "A26010509000010.jpg", "A26010510000010.jpg"]
    for n in names:
        add(lib, n, 0)
    lib.scan()
    assert set(reason(lib).values()) == {("off", None)}
    with lib.lock, lib.db:
        lib._write_settings({"trash_empty": True})
        taken = lib.db.execute("SELECT taken FROM images WHERE path=?", (names[0],)).fetchone()[0]
        lib.db.execute("INSERT INTO waiting VALUES('voisine.jpg',?,1,1,0)", (taken + 3,))
        lib.db.execute("UPDATE images SET model='' WHERE path=?", (names[1],))
        lib.db.execute("UPDATE images SET fav=1 WHERE path=?", (names[2],))
    assert reason(lib) == {names[0]: ("beside", "voisine.jpg"), names[1]: ("again", None), names[2]: ("favorite", None)}
    assert lib._trash_empty() == 0
    with lib.lock, lib.db:
        lib.db.execute("DELETE FROM waiting")
    assert reason(lib, names[0]) == ("soon", None) and lib._trash_empty() == 1


def test_recent_and_future_images(lib):  # noqa: F811
    add(lib, "a.jpg", 0)
    lib.scan()
    with lib.lock, lib.db:
        lib._write_settings({"trash_empty": True, "scan_minutes": 60})
    for shift, expected in ((3600, "future"), (-30, "recent"), (-600, "soon")):
        with lib.lock, lib.db:
            lib.db.execute("UPDATE images SET taken=?", (time.time() + shift,))
        assert reason(lib, "a.jpg")[0] == expected
        assert lib._trash_empty() == (expected == "soon")


def test_other_cameras_and_disabled_window_do_not_block(lib):  # noqa: F811
    for n in ("A26010508000010.jpg", "A26010508000110.jpg"):
        add(lib, n, 0)
    lib.scan()
    with lib.lock, lib.db:
        lib._write_settings({"trash_empty": True})
        lib.db.execute("INSERT INTO waiting SELECT path,taken,size,mtime,1 FROM images WHERE path='A26010508000110.jpg'")
    assert reason(lib, "A26010508000010.jpg")[0] == "beside"
    with lib.lock, lib.db:
        lib._write_settings({"neighbour_seconds": 0})
    assert reason(lib, "A26010508000010.jpg")[0] == "soon"
    with lib.lock, lib.db:
        lib._write_settings({"neighbour_seconds": 5})
        lib.db.execute("UPDATE images SET camera='Autre' WHERE path='A26010508000110.jpg'")
    assert reason(lib, "A26010508000010.jpg")[0] == "soon" and lib._trash_empty() == 1


@pytest.fixture
def phone():
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self):
            got.append((dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/sujet", got
    server.shutdown()


def test_photo_sent_to_the_phone(tmp_path, monkeypatch, phone):
    (tmp_path / "i").mkdir()
    for k, v in {"IMAGES": tmp_path / "i", "DATA": tmp_path / "d", "PASSWORD": ""}.items():
        monkeypatch.setenv(f"TRICAM_{k}", str(v))
    import app.main as M
    M = importlib.reload(M)
    url, got = phone
    alert = {"id": "tel", "name": "Moi", "enabled": False, "kind": "ntfy", "url": url, "key": "secret", "target": "", "subjects": ["person"],
             "cameras": [], "from": "00:00", "to": "00:00", "pause": 5}
    with M.library.lock, M.library.db:
        M.library._write_settings({"alerts": [alert, {**alert, "id": "autre", "kind": "webhook"}]})
        M.library.db.execute("INSERT INTO images(id,path,folder,camera,source,taken,size,mtime,model) VALUES(1,'a.jpg','','Allée','x',1767600000,1,1,'m')")
    c, jpeg = TestClient(M.app, headers={"X-TriCam": "1"}), b"\xff\xd8\xff" + b"x" * 2000
    assert c.post("/api/share/tel/1", content=jpeg).status_code == 200
    headers, body = got[0]
    assert body == jpeg and headers["Authorization"] == "Bearer secret" and headers["Filename"].endswith(".jpg")
    assert c.post("/api/share/tel/1", content=b"<html>").status_code == 400
    assert c.post("/api/share/autre/1", content=jpeg).status_code == c.post("/api/share/tel/9", content=jpeg).status_code == 404
    monkeypatch.setattr(M.notify, "MAX_PHOTO", 1000)
    assert c.post("/api/share/tel/1", content=jpeg).status_code == 413
    assert TestClient(M.app).post("/api/share/tel/1", content=jpeg).status_code == 403
    assert len(got) == 1 and "secret" not in json.dumps(M.library.events())
    M.library.close()
