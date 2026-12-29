"""Notes d'une version, tirées des journaux des versions. Usage : python notes.py 1.5.1"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def section(name, version):
    text = (ROOT / name).read_text("utf8")
    found = re.search(rf"^## {re.escape(version)}\b[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not found or not found[1].strip():
        sys.exit(f"{name} ne décrit pas la version {version}")
    return found[1].strip()


def notes(version):
    return (f"{section('CHANGELOG.fr.md', version)}\n\n**Image :** `ghcr.io/abarthau/tricam:{version}` · "
            f"[Mettre à jour](https://github.com/abarthau/TriCam/blob/main/docs/INSTALL.fr.md#mettre-à-jour)\n\n"
            f"---\n\n*English*\n\n{section('CHANGELOG.md', version)}\n\n"
            f"[How to update](https://github.com/abarthau/TriCam/blob/main/docs/INSTALL.md#update)\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    print(notes(sys.argv[1]))
