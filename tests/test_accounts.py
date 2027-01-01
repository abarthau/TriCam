"""Comptes, sessions et droits."""
import importlib
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import accounts as A

X = {"X-TriCam": "1"}
BROWSER = {**X, "User-Agent": "Mozilla/5.0 (Windows NT 10.0) Firefox/130.0"}
PHONE = {**X, "User-Agent": "Mozilla/5.0 (Linux; Android 15; wv) Chrome/130.0"}


@pytest.fixture
def start(tmp_path, monkeypatch):
    """Démarre TriCam sur les mêmes données, avec le mot de passe donné dans la stack."""
    running = []

    def run(password="premier-secret", login="admin"):
        while running:
            running.pop().library.close()
        for name, value in (("IMAGES", tmp_path), ("DATA", tmp_path / "data"), ("USER", login), ("PASSWORD", password)):
            monkeypatch.setenv(f"TRICAM_{name}", str(value))
        import app.main as main
        main = importlib.reload(main)

        async def no_wait(_):
            pass
        monkeypatch.setattr(main.asyncio, "sleep", no_wait)
        running.append(main)
        return main
    yield run
    for m in running:
        m.library.close()


def browser(main, login=None, password="premier-secret", headers=BROWSER):
    c = TestClient(main.app, headers=headers)
    if login:
        r = c.post("/api/login", json={"login": login, "password": password})
        assert r.status_code == 200, r.text
    return c


def test_sign_in_and_out(start):
    main = start()
    c = browser(main)
    r = c.get("/")
    assert r.status_code == 401 and 'id="login"' in r.text and "www-authenticate" not in r.headers
    assert r.headers["content-security-policy"].startswith("default-src 'none'")
    assert c.get("/api/stats").status_code == 401 and c.get("/app.js").status_code == 401 and c.get("/login.js").status_code == 200
    assert c.get("/", auth=("admin", "premier-secret")).status_code == 401, "un navigateur passe par la page de connexion"
    assert c.post("/api/login", json={"login": "admin", "password": "faux"}).status_code == 401
    assert c.post("/api/login", json={"login": "admin", "password": "x" * 5000}).status_code == 413
    assert c.post("/api/login", json={"login": "admin", "password": "premier-secret"}, headers={"X-TriCam": ""}).status_code == 403
    r = c.post("/api/login", json={"login": "Admin", "password": "premier-secret"})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 200 and "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    assert 'id="tabs"' in c.get("/").text and c.get("/api/me").json()["account"]["role"] == "admin"
    token = c.cookies[A.COOKIE]
    assert token not in str([tuple(r) for r in main.library.db.execute("SELECT * FROM sessions")])
    main = start()  # la session survit à un redémarrage
    c = browser(main)
    c.cookies.set(A.COOKIE, token)
    assert c.get("/api/me").status_code == 200
    assert c.post("/api/logout").status_code == 200
    c.cookies.set(A.COOKIE, token)
    assert c.get("/api/me").status_code == 401
    r = c.post("/api/login", json={"login": "admin", "password": "premier-secret"}, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


def test_phone_and_tools_keep_basic(start):
    main = start()
    phone = browser(main, headers=PHONE)
    assert phone.get("/").headers["www-authenticate"].startswith("Basic")
    assert phone.get("/api/me", auth=("admin", "premier-secret")).json()["session"] is False
    main.accounts.set_password(1, "un-autre-secret")
    assert phone.get("/api/me", auth=("admin", "premier-secret")).status_code == 401, "l'ancien mot de passe n'est plus en mémoire"
    assert phone.get("/api/me", auth=("admin", "un-autre-secret")).status_code == 200


def test_too_many_tries(start):
    main = start()
    c = browser(main)
    for _ in range(A.TRIES):
        assert c.post("/api/login", json={"login": "admin", "password": "faux"}).status_code == 401
    assert c.post("/api/login", json={"login": "admin", "password": "premier-secret"}).status_code == 429
    assert main.accounts.check("admin", "premier-secret", "ailleurs"), "une autre adresse n'est pas bloquée"


def test_profile(start):
    main = start()
    c, other = browser(main, "admin"), browser(main, "admin")
    assert c.put("/api/me", json={"name": "Chloé M", "login": "chloe"}).json()["name"] == "Chloé M"
    photo = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "Marque-secrete"
    Image.new("RGB", (900, 300), "red").save(photo, "JPEG", exif=exif)
    assert c.put("/api/me/photo", content=photo.getvalue()).json()["photo"]
    r = c.get("/api/photo/1")
    assert Image.open(io.BytesIO(r.content)).size == (256, 256) and b"Marque" not in r.content
    assert c.put("/api/me/photo", content=b"<svg onload=alert(1)>").status_code == 400
    assert c.delete("/api/me/photo").json()["photo"] is None and c.get("/api/photo/1").status_code == 404
    change = lambda old, new: c.put("/api/me/password", json={"current": old, "password": new})
    assert change("faux", "nouveau-secret").status_code == 400 and change("premier-secret", "court").status_code == 400
    assert change("premier-secret", "nouveau-secret").status_code == 200
    assert c.get("/api/me").status_code == 200 and other.get("/api/me").status_code == 401
    browser(main, "chloe", "nouveau-secret")
    main = start()  # même stack : les changements de l'interface restent
    assert [a["login"] for a in main.accounts.all()] == ["chloe"]


def test_forgotten_password(start):
    main = start()
    main.accounts.set_password(1, "oublié-depuis-longtemps")
    main.accounts.create("marie", "Marie", "user", "secret-de-marie")
    main = start("remis-par-la-stack")
    browser(main, "admin", "remis-par-la-stack")
    browser(main, "marie", "secret-de-marie")
    assert len(main.accounts.all()) == 2


def test_user_rights(start):
    main = start()
    boss = browser(main, "admin")
    new = {"login": "marie", "name": "Marie", "password": "secret-de-marie"}
    assert boss.post("/api/accounts", json={**new, "password": "aaaaaaaaaaaa"}).status_code == 400
    marie = boss.post("/api/accounts", json=new).json()
    assert marie["role"] == "user" and boss.post("/api/accounts", json={**new, "login": "MARIE"}).status_code == 400
    assert "password" not in str(boss.get("/api/accounts").json())
    c = browser(main, "marie", "secret-de-marie")
    allowed = {("POST", p) for p in ("/api/override", "/api/trash", "/api/archive", "/api/favorite", "/api/decline", "/api/spare", "/api/restore", "/api/scan", "/api/scan/stop",
                                     "/api/period/scan", "/api/share/{alert_id}/{image_id}", "/api/live/{cam_id}/move", "/api/live/{cam_id}/stop",
                                     "/api/live/{cam_id}/presets", "/api/logout", "/api/login")}
    allowed |= {("PUT", "/api/me"), ("PUT", "/api/me/password"), ("PUT", "/api/me/photo"), ("DELETE", "/api/me/photo")}
    checked = 0
    for route in main.app.routes:  # toute nouvelle route qui modifie quelque chose est refusée par défaut
        for method in (getattr(route, "methods", None) or set()) - {"GET", "HEAD"}:
            if (method, route.path) not in allowed:
                path = route.path.replace("{alert_id}", "a").replace("{cam_id}", "a").replace("{account_id}", "1")
                assert c.request(method, path, json={}).status_code == 403, (method, path)
                checked += 1
    assert checked > 10
    for path in ("/api/accounts", "/api/folders", "/api/remote-key", "/api/accounts/1"):
        assert c.get(path).status_code == 403, path
    assert c.get("/api/photo/1").status_code == 404
    assert set(c.get("/api/settings").json()) == {"theme", "thumb_size", "split_days", "language", "alerts"}
    assert c.put("/api/me", json={"role": "admin", "language": "en"}).json()["role"] == "user"
    assert c.get("/api/settings").json()["language"] == "en" and boss.get("/api/settings").json()["language"] == "auto"
    assert c.post("/api/favorite", json={"ids": []}).status_code == 200
    me = f"/api/accounts/{marie['id']}"
    assert boss.put(me, json={"password": "nouveau-pour-marie"}).status_code == 200 and c.get("/api/me").status_code == 401
    c = browser(main, "marie", "nouveau-pour-marie")
    assert boss.delete(me).status_code == 200 and c.get("/api/me").status_code == 401


def test_an_administrator_always_remains(start):
    main = start()
    boss = browser(main, "admin")
    assert boss.delete("/api/accounts/1").status_code == 400
    assert boss.put("/api/accounts/1", json={"role": "user"}).status_code == 400
    with pytest.raises(ValueError):
        main.accounts.delete(1)


def test_without_password(start):
    main = start("")
    c = browser(main)
    assert c.get("/").status_code == 200 and c.get("/api/me").json() == {"account": None, "session": False}
    r = c.post("/api/accounts", json={"login": "moi", "password": "mon-long-secret", "role": "user"})
    assert r.json()["role"] == "admin" and c.get("/api/me").json()["session"], "la personne reste connectée"
    assert browser(main).get("/api/stats").status_code == 401
    main = start("")
    assert browser(main).get("/api/stats").status_code == 401


def test_live_stops_with_the_session(start):
    main = start()

    async def images(ids, large):
        while True:
            yield b"x"
    main.direct.stream = images
    c = browser(main, "admin")
    token = c.cookies[A.COOKIE]
    calls = []
    real = main.accounts.by_session

    def seen(t):
        calls.append(1)
        if len(calls) == 5:
            main.accounts.end_session(token)
        return real(t)
    main.accounts.by_session = seen
    assert 1 <= len(c.get("/api/live/stream?ids=a").content) < 10
