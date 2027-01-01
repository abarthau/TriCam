"""Essaie une image Docker avant sa publication. Usage : python try_image.py tricam:essai

Démarrage, vérification d'état de Docker, analyse, mémoire, puis redémarrage sans arrêt du conteneur.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

NAME, PORT, PHOTOS, LIMIT = "tricam-essai", 18080, 40, 900  # LIMIT en Mo
USER, PASSWORD = "admin", "essai-local-1"
# Images fabriquées, datées d'hier, avec assez de détail pour occuper de la mémoire.
DRAW = f"""
import os, time
from PIL import Image
for n in range({PHOTOS}):
    at = time.time() - 86400 - 60 * n
    path = time.strftime('/images/essai_%Y%m%d%H%M%S.jpg', time.localtime(at))
    Image.effect_noise((1920, 1080), 30 + n).convert('RGB').save(path)
    os.utime(path, (at, at))
"""


def docker(*args, check=True):
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    if check and done.returncode:
        raise SystemExit(f"docker {args[0]} : {done.stderr.strip()}")
    return done.stdout.strip()


def api(path, method="GET"):
    key = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
    asked = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/{path}", method=method, headers={"Authorization": f"Basic {key}", "X-TriCam": "1"})
    with urllib.request.urlopen(asked, timeout=10) as r:
        return json.load(r)


def wait(what, test, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if found := test():
                print(f"{what} : oui, {seconds - (end - time.time()):.0f} s")
                return found
        except OSError:  # pas encore prêt
            pass
        time.sleep(1)
    raise SystemExit(f"{what} : non, après {seconds} s")


def inspect(field):
    return docker("inspect", "--format", "{{json " + field + "}}", NAME)


def used():
    return round(api("system")["memory"] / 1e6)


def main(image):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as photos:
        os.chmod(photos, 0o777)
        docker("run", "--rm", "--user", "0", "-v", f"{photos}:/images", image, "python", "-c", DRAW)
        docker("run", "-d", "--name", NAME, "-p", f"127.0.0.1:{PORT}:8080", "-v", f"{photos}:/images:ro", "-e", "TRICAM_THREADS=2",
               "-e", f"TRICAM_USER={USER}", "-e", f"TRICAM_PASSWORD={PASSWORD}", image)
        try:
            wait("Réponse", lambda: api("system"), 60)
            wait("État « healthy » pour Docker", lambda: json.loads(inspect(".State.Health.Status")) == "healthy", 150)
            peak = [0]

            def analysed():
                peak[0] = max(peak[0], used())
                s = api("stats")
                return s["scan"]["finished_at"] and not s["scan"]["running"] and s
            stats = wait("Analyse", analysed, 600)
            assert stats["files"]["done"] == PHOTOS and "error" not in stats["tabs"], stats["files"]
            print(f"Mémoire : {peak[0]} Mo au plus haut")
            assert 50 < peak[0] < LIMIT, "mémoire inattendue"
            detail = next(e["detail"] for e in api("events")["items"] if e["label"] == "Analyse terminée")
            print("Journal :", detail)
            assert "mémoire maximale" in detail and "sur les disques" in detail
            health = api("health")
            assert health["host"]["total"] > 0 and health["folders"]["silent"] == 0

            begun, before = api("system")["started"], inspect(".State.StartedAt")
            api("restart", "POST")
            wait("Redémarrage", lambda: api("system")["started"] != begun, 60)
            assert inspect(".State.StartedAt") == before and inspect(".RestartCount") == "0", "le conteneur s'est arrêté"
            assert api("stats")["files"]["done"] == PHOTOS
            print(f"Mémoire après redémarrage : {used()} Mo")
            # La commande exacte de la vérification d'état, dans le programme relancé.
            docker("exec", NAME, *json.loads(inspect(".Config.Healthcheck.Test"))[1:])
            begun = time.time()
            docker("stop", "-t", "30", NAME)
            print(f"Arrêt : {time.time() - begun:.0f} s")
            assert time.time() - begun < 25, "l'arrêt normal ne se fait plus"
        except BaseException:
            print(docker("logs", "--tail", "60", NAME, check=False))
            print(subprocess.run(["docker", "logs", "--tail", "60", NAME], capture_output=True, text=True).stderr)
            raise
        finally:
            docker("rm", "-f", NAME, check=False)
    print("Image prête à publier")


if __name__ == "__main__":
    main(sys.argv[1])
