"""Sauvegardes : contenu, chiffrement, import, automatisme et Jeedom."""
import sqlite3
import time
import urllib.parse
from datetime import datetime

import pytest

from app import backup as B
from app import notify
from tests.test_accounts import X, browser, start  # noqa: F401

SECRET = "mot-de-passe-du-coffre"
ONE = {"days": 1, "hour": "03:00", "keep": 2, "place": "share"}
KEY = "cle-tres-secrete-de-jeedom"


@pytest.fixture
def boss(start):
    main = start()
    c = browser(main, "admin")
    with main.library.db:
        main.library.db.execute("INSERT INTO images(path,folder,camera,taken,size,mtime,model) VALUES('a.jpg','','A',1,1,1,'m')")
        main.library._write_settings({"names_test": KEY})
    c.main, c.start = main, start
    return c


def ready(c, **changes):
    assert c.put("/api/backup", json={**ONE, "days": 0, "password": SECRET, **changes}).status_code == 200
    return c.main.backups


def wait(c):
    end = time.time() + 20
    while time.time() < end:
        state = c.get("/api/backup").json()
        if state["last"] and not state["running"]:
            return state
        time.sleep(0.05)
    raise AssertionError("sauvegarde trop longue")


def test_export_and_import_on_a_new_installation(boss, start, tmp_path):
    assert boss.post("/api/backup").status_code == 400, "pas de sauvegarde sans mot de passe"
    ready(boss)
    boss.post("/api/accounts", json={"login": "marie", "password": "secret-de-marie"})
    assert boss.post("/api/backup").status_code == 200
    f = wait(boss)["files"][0]
    data = boss.get(f"/api/backup/{f['place']}/{f['name']}").content
    assert (tmp_path / ".tricam-sauvegardes" / f["name"]).read_bytes() == data and len(data) == f["size"] and f["own"]
    assert KEY.encode() not in data and b"SQLite" not in data and not list((tmp_path / "data").glob("*en-cours*"))
    # Nouvelle installation : autre stack, autre compte, aucune image.
    boss.main.library.close()
    (tmp_path / "data").rename(tmp_path / "ancien")
    main = start("autre-secret-de-stack", "chef")
    c = browser(main, "chef", "autre-secret-de-stack")
    (tmp_path / "data" / "thumbs" / "1.jpg").write_bytes(b"autre image")
    assert not c.get("/api/backup").json()["files"][0]["own"], "la sauvegarde du partage est proposée"
    assert c.put("/api/backup/file", content=b"n'importe quoi").status_code == 400
    assert c.put("/api/backup/file", content=data).json() == {"own": False}
    assert c.post("/api/backup/restore", json={}).status_code == 400
    assert c.post("/api/backup/restore", json={"password": "mauvais-mot-de-passe"}).status_code == 400
    assert c.get("/api/me").status_code == 200, "un refus ne change rien"
    r = c.post("/api/backup/restore", json={"password": SECRET})
    assert r.status_code == 200 and r.json()["images"] == 1, r.text
    assert c.get("/api/me").status_code == 401, "chacun se reconnecte"
    c = browser(main, "marie", "secret-de-marie")
    c = browser(main, "chef", "autre-secret-de-stack")  # le compte de la stack actuelle ouvre toujours
    assert main.library._internal("names_test") == KEY and not (tmp_path / "data" / "thumbs" / "1.jpg").exists()
    assert c.post("/api/scan").status_code == 200 and c.get("/api/stats").status_code == 200
    assert not (tmp_path / "data" / "import-recu.tricam").exists() and (tmp_path / "data" / "tricam-avant-import.db").exists()


def test_any_change_is_refused(boss, tmp_path):
    b = ready(boss)
    with b.library.db:  # plusieurs blocs, sans rien de compressible
        b.library.db.execute("INSERT INTO titles(base,sig) VALUES('x',randomblob(3000000))")
    b.run()
    f = b.files()[0]
    path = b.path(f["place"], f["name"])
    whole = path.read_bytes()
    one = B.BLOCK + 16
    body = whole[B.HEAD:]
    broken = [whole[:-1], whole[:B.HEAD + one], whole[:B.HEAD] + body[one:2 * one] + body[:one] + body[2 * one:], whole[:25] + b"?" + whole[26:],
              whole[:-20] + bytes([whole[-20] ^ 1]) + whole[-19:], whole + b"x"]
    for bad in broken:
        path.write_bytes(bad)
        with pytest.raises(ValueError):
            b.prepare(path, SECRET)
    path.write_bytes(whole)
    base, meta = b.prepare(path)  # faite ici : le mot de passe n'est pas redemandé
    assert meta["images"] == 1 and sqlite3.connect(base).execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_a_newer_backup_waits_for_the_update(boss, monkeypatch):
    b = ready(boss)
    monkeypatch.setattr(B, "__version__", "99.0.0")
    b.run()
    monkeypatch.setattr(B, "__version__", "1.13.0")
    f = b.files()[0]
    r = boss.post("/api/backup/restore", json={"place": f["place"], "name": f["name"]})
    assert r.status_code == 400 and "99.0.0" in r.json()["detail"]


def test_a_failed_import_changes_nothing(boss, monkeypatch):
    b = ready(boss)
    b.run()
    f = b.files()[0]
    with boss.main.library.db:
        boss.main.library._write_settings({"depuis": 1})
    real, calls = B.shutil.rmtree, []

    def fails(*a, **k):
        calls.append(1)
        raise RuntimeError("disque")
    monkeypatch.setattr(B.shutil, "rmtree", fails)
    r = boss.post("/api/backup/restore", json={"place": f["place"], "name": f["name"]})
    monkeypatch.setattr(B.shutil, "rmtree", real)
    assert r.status_code == 400 and calls
    assert boss.get("/api/me").status_code == 200 and boss.main.library._internal("depuis") == 1


def test_schedule_and_rotation(boss, tmp_path, monkeypatch):
    b = boss.main.backups
    assert not b.due() and boss.put("/api/backup", json=ONE).status_code == 400
    ready(boss, days=1)
    assert b.due(), "la première part tout de suite"
    other = tmp_path / ".tricam-sauvegardes" / "tricam-20200101-000000.tricam"
    other.parent.mkdir()
    other.write_bytes(b"d'une autre installation")
    clock = datetime(2026, 12, 1, 19, 30).timestamp()
    monkeypatch.setattr(B.time, "time", lambda: clock)
    for _ in range(4):
        assert b.due() and b.run(auto=True) and not b.due()
        due = datetime.fromtimestamp(b.next_at())
        assert (due.hour, due.minute) == (3, 0) and due.timestamp() - clock < 86400
        clock = b.next_at() + 1
    assert len(list(other.parent.glob("*.tricam"))) == 3 and other.exists(), "deux gardées, et celle qui n'est pas d'ici"
    # Un échec se voit, garde la date de la dernière réussite et réessaie plus tard.
    good = b.last()["ok_at"]
    monkeypatch.setattr(B, "seal", lambda *a: (_ for _ in ()).throw(OSError(28, "plein")))
    b.run(auto=True)
    assert not b.last()["ok"] and b.last()["ok_at"] == good and "disque plein" in b.last()["error"] and not b.due()
    assert b.next_at() == clock + B.RETRY and not list(other.parent.glob("*.part"))


def test_jeedom(boss, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "deliver", lambda r, timeout=10: sent.append(r) or "ok")
    cfg = boss.get("/api/settings").json()
    alert = {"id": "a", "name": "Fin", "kind": "jeedom_scenario", "url": "http://jeedom", "key": KEY, "target": "7", "subjects": [], "backup": True}
    assert boss.put("/api/settings", json={**cfg, "alerts": [{**alert, "backup": False}]}).status_code == 422
    assert boss.put("/api/settings", json={**cfg, "alerts": [alert]}).status_code == 200
    assert not boss.main.library.alerts_active(), "cette alerte ne lance pas de recherche d'images"
    key = boss.post("/api/remote-key").json()["key"]
    tool = browser(boss.main, headers={"User-Agent": "curl"})
    ask = lambda what, k=key: tool.get(f"/api/remote/{what}?key={k}")
    assert ask("backup", "x").status_code == 403 and ask("backup").status_code == 409 and ask("backup-date").text == ""
    ready(boss)
    assert ask("backup").text == "OK"
    done = wait(boss)["last"]
    assert ask("backup-date").text == f"{datetime.fromtimestamp(done['at']):%Y-%m-%d %H:%M:%S}" and ask("backup-state").text == "0"
    for _ in range(100):
        if sent:
            break
        time.sleep(0.05)
    query = dict(urllib.parse.parse_qsl(sent[0].data.decode()))
    assert query["id"] == "7" and 'sujet="sauvegarde"' in query["tags"] and 'etat="ok"' in query["tags"]
    text = lambda **k: dict(urllib.parse.parse_qsl(notify.backup_request({**alert, "kind": "jeedom_cmd"}, done["at"], 2 ** 20, **k).data.decode()))["message"]
    assert text().endswith("terminée, 1,0 Mo") and text(error="x").endswith("en échec") and text(language="en").endswith("completed, 1.0 MB")


def test_users_cannot_reach_backups(boss):
    boss.post("/api/accounts", json={"login": "marie", "password": "secret-de-marie"})
    c = browser(boss.main, "marie", "secret-de-marie")
    for method, path in (("GET", "/api/backup"), ("POST", "/api/backup"), ("GET", "/api/backup/share/tricam-20260101-000000.tricam"),
                         ("PUT", "/api/backup/file"), ("POST", "/api/backup/restore")):
        assert c.request(method, path, json={}).status_code == 403, path
    assert boss.get("/api/backup/share/..%2ftricam.db").status_code == 404


def test_thumbnails_are_rebuilt(boss, tmp_path):
    from PIL import Image
    Image.new("RGB", (1600, 900), "green").save(tmp_path / "a.jpg")
    thumb = tmp_path / "data" / "thumbs" / "1.jpg"
    assert not thumb.exists() and boss.get("/api/thumb/1").status_code == 200
    assert Image.open(thumb).size == (400, 225) and len(list(thumb.parent.iterdir())) == 1
    thumb.unlink()
    (tmp_path / "a.jpg").write_bytes(b"abime")
    assert boss.get("/api/thumb/1").status_code == 404 and not list(thumb.parent.iterdir())
    assert boss.get("/api/thumb/2").status_code == 404
