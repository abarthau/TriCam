"""Copie des sauvegardes sur un serveur Samba. Les derniers essais parlent à un vrai serveur, installé par GitHub."""
import os
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import backup as B, smb
from tests.test_accounts import browser, start  # noqa: F401
from tests.test_backup import ONE, SECRET, boss, wait  # noqa: F401

PASSWORD = "motdepasse-du-nas"
SMB = {"on": True, "address": r"\\nas\coffre\tricam", "user": "copie", "key": PASSWORD, "keep": 2}


class Fake:
    """Le même rôle que smbclient, sur un dossier local. Le partage « coffre » existe déjà."""
    def __init__(self, root):
        self.root, self.down, self.seen = root, None, []
        (root / "coffre").mkdir(parents=True)

    def _(self, path, options):
        self.seen.append((path, options["username"], options["password"]))
        if self.down:
            raise self.down
        server, _, rest = path.lstrip("\\").partition("\\")
        return self.root / rest.replace("\\", "/")

    def makedirs(self, path, exist_ok=False, **o):
        self._(path, o).mkdir(parents=True, exist_ok=exist_ok)

    def scandir(self, path, **o):
        return os.scandir(self._(path, o))

    def open_file(self, path, mode="r", **o):
        return open(self._(path, o), mode)

    def replace(self, a, b, **o):
        os.replace(self._(a, o), self._(b, o))

    def remove(self, path, **o):
        self._(path, o).unlink()

    def reset_connection_cache(self, **_):
        pass


@pytest.fixture
def nas(tmp_path, monkeypatch):
    fake = Fake(tmp_path / "nas")
    monkeypatch.setattr(smb, "_client", lambda: fake)
    fake.folder = fake.root / "coffre" / "tricam"
    return fake


def setup(c, **changes):
    r = c.put("/api/backup", json={**ONE, "days": 0, "password": SECRET, "smb": {**SMB, **changes}})
    assert r.status_code == 200, r.text
    return c.main.backups


def test_address():
    for given in (r"\\nas\coffre\tricam", "smb://nas/coffre/tricam/", " //nas/coffre//tricam "):
        assert smb.clean(given) == "//nas/coffre/tricam"
    assert smb.clean("//192.168.1.10:4455/a b$") == "//192.168.1.10:4455/a b$"
    for wrong in ("", "nas", "//nas", "//nas/", "//nas/a/../b", "//nas/./a", "http://nas/a", "//nas/a|b", "//u:p@nas/a", "//nas:99999/a", "/srv/a"):
        with pytest.raises(ValueError):
            smb.clean(wrong)


def test_reasons():
    def error(status):
        return SimpleNamespace(ntstatus=status, __cause__=None)
    assert smb.reason(error(0xC000006D)) == "identifiant ou mot de passe refusé"
    assert smb.reason(error(0xC00000CC)) == "partage introuvable sur le serveur"
    assert smb.reason(ValueError("//secret")) == "erreur du serveur Samba"
    try:
        try:
            raise ConnectionRefusedError
        except OSError as exc:
            raise ValueError("détail du réseau") from exc
    except ValueError as exc:
        assert smb.reason(exc) == "serveur Samba injoignable"


def test_copy_rotation_and_import(boss, nas):
    b = setup(boss)
    assert boss.post("/api/backup/smb-test", json={**SMB, "key": "", "keep_key": True}).status_code == 200
    assert nas.folder.is_dir() and not list(nas.folder.iterdir())
    other = nas.folder / "tricam-20200101-000000.tricam"
    other.write_bytes(b"d'une autre installation")
    clock = time.time()
    for n in range(4):
        B.time = SimpleNamespace(time=lambda: clock + n * 90)
        try:
            assert b.run()
        finally:
            B.time = time
    mine = sorted(p.name for p in nas.folder.iterdir() if p != other)
    assert len(mine) == 2 and other.exists() and not any(n.endswith(".part") for n in mine), "deux copies gardées, et celle qui n'est pas d'ici"
    state = boss.get("/api/backup").json()
    assert state["last"]["copy"]["ok"] and state["smb"] == {**SMB, "address": "//nas/coffre/tricam", "key": "", "keep_key": True}
    assert PASSWORD not in boss.get("/api/backup").text and PASSWORD not in boss.get("/api/log").text
    files = boss.get("/api/backup/smb").json()
    assert [f["name"] for f in files] == [*reversed(mine), other.name]
    # Le fichier du serveur est identique à l'original et s'importe.
    assert (nas.folder / mine[-1]).read_bytes() == (b.folder() / mine[-1]).read_bytes()
    assert boss.post(f"/api/backup/smb/{other.name}").status_code == 400
    assert boss.post(f"/api/backup/smb/{mine[-1]}").json() == {"own": True}
    assert boss.post("/api/backup/restore", json={}).status_code == 200


def test_delete_a_copy(boss, nas):
    b = setup(boss)
    b.run()
    name = boss.get("/api/backup/smb").json()[0]["name"]
    assert boss.delete("/api/backup/smb/autre.txt").status_code == 422
    assert boss.delete(f"/api/backup/smb/{name}").status_code == 200
    assert not (nas.folder / name).exists() and (b.folder() / name).exists() and boss.get("/api/backup/smb").json() == []


def test_server_down_keeps_the_local_backup_and_tries_again(boss, nas, monkeypatch):
    b = setup(boss)
    nas.down = ConnectionRefusedError()
    b.run()
    last = b.last()
    assert last["ok"] and last["copy"]["error"] == "serveur Samba injoignable" and (b.folder() / last["name"]).exists()
    assert boss.main.remote_backup("backup-state").body == b"2" and not b.due()
    r = boss.get("/api/backup/smb")
    assert r.status_code == 400 and r.json()["detail"] == "serveur Samba injoignable"
    nas.down = None
    now = time.time() + B.RETRY + 1
    monkeypatch.setattr(B.time, "time", lambda: now)
    assert b.due() and b.run(auto=True) and not b.due()
    assert [p.name for p in nas.folder.iterdir()] == [last["name"]], "la copie seule est refaite"
    assert b.last()["at"] == last["at"] and boss.main.remote_backup("backup-state").body == b"0"


def test_damaged_copy_is_refused(boss, nas, monkeypatch):
    b = setup(boss)
    real = nas.open_file

    def lossy(path, mode="r", **o):
        if mode == "rb":
            with real(path, "r+b", **o) as f:
                f.write(b"X")
        return real(path, mode, **o)
    monkeypatch.setattr(nas, "open_file", lossy)
    b.run()
    assert b.last()["copy"]["error"] == "le fichier relu est abîmé" and not list(nas.folder.iterdir())


def test_password_never_goes_to_another_server(boss, nas):
    setup(boss)
    body = {**ONE, "days": 0, "smb": {**SMB, "key": "", "keep_key": True}}
    assert boss.put("/api/backup", json={**body, "smb": {**body["smb"], "address": "//nas/coffre/ailleurs"}}).status_code == 200
    nas.seen.clear()
    for change in ({"address": "//pirate/coffre"}, {"address": "//nas:4455/coffre"}, {"user": "autre"}):
        changed = {**body["smb"], **change}
        assert boss.put("/api/backup", json={**body, "smb": changed}).status_code == 400
        assert boss.post("/api/backup/smb-test", json=changed).status_code == 400
    assert not nas.seen and boss.main.backups.remote()["key"] == PASSWORD
    assert boss.put("/api/backup", json={**ONE, "days": 0}).status_code == 200 and boss.main.backups.remote()["on"], "absent : inchangé"


def test_users_cannot_reach_the_server(boss, nas):
    setup(boss)
    boss.post("/api/accounts", json={"login": "marie", "password": "secret-de-marie"})
    c = browser(boss.main, "marie", "secret-de-marie")
    assert c.get("/api/backup/smb").status_code == 403 and c.post("/api/backup/smb-test", json=SMB).status_code == 403


# ---------- vrai serveur ----------
REAL = os.environ.get("TRICAM_TEST_SMB")
real = pytest.mark.skipif(not REAL, reason="pas de serveur Samba")


def share(address="//127.0.0.1/coffre/neuf/tricam", password="essai-samba"):
    return smb.Share(address, REAL, password).open()


@real
def test_real_server(boss):
    folder = Path.home() / "partage" / "neuf"
    shutil.rmtree(folder, ignore_errors=True)
    b = setup(boss, address="//127.0.0.1/coffre/neuf/tricam", user=REAL, key="essai-samba", keep=1)
    assert boss.post("/api/backup/smb-test", json={**SMB, "address": "//127.0.0.1/coffre/neuf/tricam", "user": REAL, "key": "essai-samba"}).json() == {"ok": True}
    b.run()
    first = b.last()
    assert first["copy"] == {"ok": True, "at": first["copy"]["at"], "error": ""}, first
    time.sleep(1.1)
    b.run()
    name = b.last()["name"]
    files = boss.get("/api/backup/smb").json()
    assert [(f["name"], f["size"]) for f in files] == [(name, b.last()["size"])] and name != first["name"]
    assert (folder / "tricam" / name).read_bytes() == (b.folder() / name).read_bytes()
    assert boss.post(f"/api/backup/smb/{name}").json() == {"own": True}
    assert boss.delete(f"/api/backup/smb/{name}").status_code == 200 and not list((folder / "tricam").iterdir())


@real
def test_real_server_with_a_large_file(tmp_path):
    big, back = tmp_path / "gros", tmp_path / "retour"
    big.write_bytes(os.urandom(30 << 20))
    with share() as s:
        s.send(big, "gros")
        s.fetch("gros", back)
        s.remove("gros")
        s.remove("gros")  # déjà parti
    assert back.read_bytes() == big.read_bytes()


@real
@pytest.mark.parametrize("options, why", [
    ({"password": "faux"}, "identifiant ou mot de passe refusé"),
    ({"address": "//127.0.0.1/absent/a"}, "partage introuvable sur le serveur"),
    ({"address": "//127.0.0.1/lecture/a"}, ("accès refusé", "partage en lecture seule")),
    ({"address": "//127.0.0.1:4459/coffre"}, "serveur Samba injoignable")])
def test_real_refusals(options, why):
    with pytest.raises(ValueError) as e, share(**options) as s:
        s.test()
    assert str(e.value) in why
