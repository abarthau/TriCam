"""Dossiers par défaut des tests : charger app.main ne doit rien créer dans /data."""
import os
import tempfile

_folder = tempfile.TemporaryDirectory(prefix="tricam-tests-", ignore_cleanup_errors=True)
for _name in ("IMAGES", "DATA"):
    os.environ.setdefault(f"TRICAM_{_name}", _folder.name)
