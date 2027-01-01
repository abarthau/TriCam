"""Chaque texte de l'interface et du serveur a son équivalent anglais."""
import json
import re
import shutil
import subprocess
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest

from app import library, notify

APP = Path(__file__).parent.parent / "app"
STATIC = APP / "static"
SOURCE = (STATIC / "en.js").read_text("utf8")
EN, SERVER = (json.loads(m) for m in re.findall(r"^const \w+ = (\{.*?^\})", SOURCE, re.S | re.M))
TEXT = r"""(?:'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)")"""


def page_texts():
    found = set()
    for script in STATIC.glob("*.js"):
        code = script.read_text("utf8")
        for m in re.finditer(r"\bT\(" + TEXT, code):
            found.add((m[1] or m[2] or "").replace("\\'", "'"))
        for m in re.finditer(r"\bP\([^'\"]*" + TEXT + r",\s*" + TEXT, code):
            found |= {m[1] or m[2], m[3] or m[4]}

    class Page(HTMLParser):
        def handle_starttag(self, tag, attrs):
            found.update(v for k, v in attrs if k in ("aria-label", "data-tip", "data-name"))

        def handle_data(self, data):
            found.add(data.strip())
    for page in ("index.html", "login.html"):
        Page().feed((STATIC / page).read_text("utf8"))
    return found - {""}


def test_page_is_translated():
    texts = page_texts()
    assert len(texts) > 300
    assert not texts - set(EN)
    for source, english in EN.items():
        assert set(re.findall(r"\{\w+\}", source)) == set(re.findall(r"\{\w+\}", english)), source


def test_symbols_exist():
    code = "\n".join(p.read_text("utf8") for p in STATIC.glob("*.js"))
    known = set(re.findall(r"^  (\w+): '<", code, re.M))
    assert set(re.findall(r'data-(?:icon|symbol)="(\w+)"', (STATIC / "index.html").read_text("utf8"))) <= known


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_scripts_share_no_name(tmp_path):
    """Les scripts partagent la même page : un nom déclaré deux fois empêche le second de démarrer."""
    names = re.findall(r'<script src="(\S+)"', (STATIC / "index.html").read_text("utf8"))
    assert {*names, "login.js"} == {p.name for p in STATIC.glob("*.js")}  # login.js a sa propre page
    whole = tmp_path / "tout.js"
    whole.write_text("\n".join((STATIC / n).read_text("utf8") for n in names), "utf8")
    subprocess.run(["node", "--check", str(whole)], check=True)


CASES = {
    "Allée : 2 zone(s)": "Allée: 2 zone(s)",
    "Pas plus de 20 zones par caméra.": "No more than 20 zones per camera.",
    "Réglages modifiés": "Settings changed",
    "corbeille automatique : non → oui ; skin : auto → ocean": "automatic trash: no → yes; skin: auto → ocean",
    "personnes : 20 et 50 % → 30 et 60 %": "people: 20% and 50% → 30% and 60%",
    "5 faux positif(s), 2 à vérifier, 1 à conserver": "5 false positive(s), 2 to review, 1 to keep",
    "3 faux positif(s). 2 fichier(s) illisible(s), nouvel essai à la prochaine analyse.":
        "3 false positive(s). 2 unreadable file(s), trying again at the next analysis.",
    "2 en échec. a/personnes.jpg : accès refusé ; b.jpg : disque plein": "2 failed. a/personnes.jpg: access denied; b.jpg: disk full",
    "Animaux : personne, animal": "Animaux: person, animal",
    "Alerte « Nuit » non envoyée": 'Alert "Nuit" not sent',
    "Portail : personne. service injoignable (timed out)": "Portail: person. service unreachable (timed out)",
    "Processeur (120 ms, contre 300 ms pour Intel UHD)": "Processor (120 ms, against 300 ms for Intel UHD)",
    "5 faux positif(s), 1 à conserver. Durée de 22 h 05 min, mémoire maximale de 940 Mo, lectures de 172 Go sur les disques":
        "5 false positive(s), 1 to keep. Took 22 h 05 min, peak memory 940 MB, 172 GB read from the disks",
    "Durée de moins d'une minute, mémoire maximale de 400 Mo": "Took less than a minute, peak memory 400 MB",
    "Texte inconnu": "Texte inconnu",
}


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_server_messages():
    ui = (STATIC / "ui.js").read_text("utf8").split("// ---------- symboles")[0]
    fixed = [*library.SETTING_NAMES.values(), *library.REASONS.values(), library.NEW]
    script = "const LANG = 'en';" + SOURCE + ui + f"\nconsole.log(JSON.stringify({json.dumps(list(CASES) + fixed)}.map(S)))"
    out = json.loads(subprocess.run(["node", "-"], input=script.encode(), capture_output=True, check=True).stdout)
    assert dict(zip(CASES, out)) == CASES
    assert not set(fixed) - set(SERVER)


def test_fixed_messages_are_translated():
    """Messages sans partie variable, relevés dans le code du serveur."""
    code = "\n".join((APP / f"{n}.py").read_text("utf8") for n in ("library", "main", "video", "updates", "live", "accounts", "backup"))
    found = set(re.findall(r'(?:ValueError\(|HTTPException\(\d+, |log_event\("\w+", |_each\()"([^"{]+)"', code))
    found |= set(re.findall(r'return "([^"{]+\.)"', (APP / "live.py").read_text("utf8")))
    assert len(found) > 15 and not found - set(SERVER)


def test_alert_language():
    alert = {"kind": "webhook", "url": "http://x", "key": "", "target": ""}
    at = datetime(2026, 12, 30, 23, 5).timestamp()
    read = lambda **k: json.loads(notify.request_for(alert, "Portail", at, ["person", "animal"], **k).data)["text"]
    assert read() == "Personne et animal : Portail, photo du 30/12/2026 à 23:05:00"
    assert read(language="en") == "Person and animal: Portail, photo taken on 30/12/2026 at 23:05:00"
