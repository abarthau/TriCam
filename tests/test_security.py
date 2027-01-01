"""Recommandations de l'ANSSI vérifiables dans le code ; voir docs/GRILLE-ANSSI.md."""
import importlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

STATIC = Path(__file__).parent.parent / "app" / "static"
SCRIPTS = "\n".join(p.read_text("utf8") for p in STATIC.glob("*.js"))
HTML = "\n".join((STATIC / p).read_text("utf8") for p in ("index.html", "login.html"))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TRICAM_IMAGES", str(tmp_path))
    monkeypatch.setenv("TRICAM_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("TRICAM_PASSWORD", "essai")
    import app.main as main
    main = importlib.reload(main)

    async def no_wait(_):
        waits.append(1)
    waits = []
    monkeypatch.setattr(main.asyncio, "sleep", no_wait)
    c = TestClient(main.app)
    c.waits = waits
    yield c
    main.library.close()


def test_headers_on_every_answer(client):
    for path, auth, code in (("/", ("admin", "essai"), 200), ("/", None, 401), ("/api/thumb/9", ("admin", "essai"), 404)):
        r = client.get(path, auth=auth)
        assert r.status_code == code
        csp = r.headers["content-security-policy"]
        assert csp.startswith("default-src 'none'") and "unsafe" not in csp and "http" not in csp
        assert "frame-ancestors 'none'" in csp and r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert "set-cookie" not in r.headers and "access-control-allow-origin" not in r.headers


def test_wrong_password_is_slowed_down(client):
    assert client.get("/", auth=("admin", "faux")).status_code == 401 and len(client.waits) == 1


def test_forged_requests_are_refused(client):
    assert client.post("/api/scan", auth=("admin", "essai")).status_code == 403


def test_page_code():
    assert not re.search(r"<style|\sstyle=|\son\w+=|<script(?![^>]*\ssrc=)|https?://", HTML)
    assert not re.search(r"\beval\(|new Function|document\.write|document\.domain|openDatabase|document\.cookie|postMessage|<iframe", SCRIPTS)
    assert SCRIPTS.count("innerHTML") == 1  # svg(), appelée seulement avec des dessins fixes
    assert SCRIPTS.count("target: '_blank'") == SCRIPTS.count("rel: 'noopener noreferrer'") == 1
    assert set(re.findall(r"localStorage\.\w+\('([^']+)'", SCRIPTS)) == {"tricam-look", "tricam-grouped", "tricam-moments", "tricam-frames"}
    assert all(p.read_text("utf8").startswith("'use strict'") for p in STATIC.glob("*.js"))


def test_folder_browser_stays_in_place(tmp_path):
    from app.library import Library
    for name in ("sources/jardin/2026", "sources-privees/secret", "img"):
        (tmp_path / name).mkdir(parents=True)
    lib = Library(tmp_path / "img", tmp_path / "data", tmp_path, tmp_path / "sources")
    assert lib.subfolders()["folders"] == ["jardin"] and lib.subfolders("jardin")["folders"] == ["2026"]
    for path in ("..", "../sources-privees", "jardin/../../img", str(tmp_path), "absent"):
        with pytest.raises(ValueError):
            lib.subfolders(path)
    lib.close()


def test_errors_do_not_show_internal_paths(caplog):
    from app.library import failure
    text = failure("2026/a.jpg", PermissionError(13, "Permission denied", "/images/2026/a.jpg"))
    assert text == "2026/a.jpg : accès refusé" and "/images" in caplog.text


def test_changelogs_describe_the_current_version():
    import runpy
    from app import __version__
    notes = runpy.run_path(str(STATIC.parent.parent / ".github" / "notes.py"))["notes"]
    assert __version__ in notes(__version__) and "## " not in notes(__version__)


def test_remote_control_has_its_own_key(client, monkeypatch, caplog):
    import app.main as main
    started = []
    monkeypatch.setattr(main, "start_scan", lambda **k: started.append(k))
    me = {"auth": ("admin", "essai"), "headers": {"X-TriCam": "1"}}
    assert client.get("/api/remote/start?key=").status_code == 403  # désactivée tant qu'aucune clé n'existe
    assert client.post("/api/remote-key", headers={"X-TriCam": "1"}).status_code == 401
    key = client.post("/api/remote-key", **me).json()["key"]
    assert client.get("/api/remote-key", **me).json() == {"active": True} and key not in str(client.get("/api/events", **me).json())
    client.waits.clear()
    assert client.get(f"/api/remote/start?key={key}x").status_code == 403 and client.waits == [1] and not started
    assert client.get(f"/api/remote/autre?key={key}").status_code == 401  # le reste demande toujours le mot de passe
    assert client.get(f"/api/stats?key={key}").status_code == 401
    r = client.get(f"/api/remote/stop?key={key}")
    assert (r.status_code, r.text) == (200, "OK") and main.library.halted() and main.library.stop_event.is_set()
    assert client.get("/api/stats", **me).json()["scan"]["halted"] is True
    assert client.get(f"/api/remote/state?key={key}").text == "0"
    assert client.get(f"/api/remote/start?key={key}").text == "OK" and started == [{"forced": True}] and not main.library.halted()
    client.get(f"/api/remote/stop?key={key}")
    client.post("/api/scan", **me)  # « Analyser maintenant » relance aussi l'analyse automatique
    assert not main.library.halted()
    client.get(f"/api/remote/stop?key={key}")
    assert client.delete("/api/remote-key", **me).json() == {"active": False} and not main.library.halted()
    assert client.get(f"/api/remote/start?key={key}").status_code == 403
    record = main.logging.LogRecord("uvicorn.access", 20, "", 1, '%s - "%s %s HTTP/%s" %d', ("ip", "GET", f"/api/remote/start?key={key}", "1.1", 200), None)
    assert main.HideKey().filter(record) and key not in record.getMessage() and "/api/remote/start" in record.getMessage()


def test_only_the_logo_is_public(client):
    for path, start in (("/favicon.ico", b"\0\0\1\0"), ("/favicon.png", b"\x89PNG"), ("/logo.svg", b"<svg")):
        r = client.get(path)
        assert r.status_code == 200 and r.content.startswith(start), path
    for path in ("/", "/app.js", "/favicon.ico/", "/favicon.ico/../app.js", "/favicon.ico/..%2fapp.js", "//favicon.ico", "/api/stats", "/login.html", "/api/me", "/api/accounts"):
        assert client.get(path).status_code == 401, path
