"""Alertes : prévient Jeedom, ntfy ou un autre service quand un sujet est détecté."""
import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

NAMES = {"person": "personne", "animal": "animal", "vehicle": "véhicule"}
ENGLISH = {"person": "person", "animal": "animal", "vehicle": "vehicle"}
MEDIA = {"image": "photo du", "video": "vidéo du", "live": "en direct le"}
MEDIA_ENGLISH = {"image": "photo taken on", "video": "video taken on", "live": "live on"}
KINDS = ("jeedom_scenario", "jeedom_cmd", "ntfy", "webhook")
MAX_PHOTO = 15 * 1024 * 1024  # limite de ntfy pour une pièce jointe
MAX_AGE = 3600  # une photo plus ancienne ne déclenche pas d'alerte


def in_hours(slots, now=None):
    """Vrai si l'heure est dans une des plages [{"from": "22:00", "to": "06:00"}] ; toujours vrai sans plage."""
    now = (now or datetime.now()).strftime("%H:%M")
    return not slots or any(
        s["from"] <= now < s["to"] if s["from"] < s["to"] else now >= s["from"] or now < s["to"] for s in slots)


def next_start(slots, now=None):
    now = (now or datetime.now()).strftime("%H:%M")
    starts = sorted(s["from"] for s in slots)
    return next((s for s in starts if s > now), starts[0]) if starts else None


def matches(alert, camera, taken, subjects):
    """Sujets de l'image qui concernent cette alerte."""
    if not alert["enabled"] or (alert["cameras"] and camera not in alert["cameras"]):
        return []
    if not in_hours([alert] if alert["from"] != alert["to"] else [], datetime.fromtimestamp(taken)):
        return []
    return [s for s in subjects if s in alert["subjects"]]


def request_for(alert, camera, taken, subjects, media="image", language="fr"):
    """media : "image", "video" ou "live" (sujet vu en direct)."""
    what = " et ".join(NAMES[s] for s in subjects)
    at = datetime.fromtimestamp(taken)
    title = f"{what[:1].upper()}{what[1:]} : {camera}"
    text = f"{title}, {MEDIA[media]} {at:%d/%m/%Y à %H:%M:%S}"
    if language == "en":  # « sujet » reste en français plus bas : des scénarios Jeedom le comparent
        title = f"{' and '.join(ENGLISH[s] for s in subjects).capitalize()}: {camera}"
        text = f"{title}, {MEDIA_ENGLISH[media]} {at:%d/%m/%Y at %H:%M:%S}"
    url = alert["url"].strip().rstrip("/")
    if alert["kind"].startswith("jeedom"):
        if not url.endswith("jeeApi.php"):
            url += "/core/api/jeeApi.php"
        query = {"apikey": alert["key"], "id": alert["target"]}
        if alert["kind"] == "jeedom_scenario":
            clean = camera.replace('"', "'")
            query |= {"type": "scenario", "action": "start",
                      "tags": f'camera="{clean}" sujet="{what}" date="{at:%d/%m/%Y}" heure="{at:%H:%M:%S}"'}
        else:  # « value » sert aux commandes info, « title » et « message » aux commandes action
            query |= {"type": "cmd", "title": "TriCam", "message": text, "value": text}
        # Dans le corps de la requête, la clé n'apparaît pas dans les journaux du serveur web.
        return urllib.request.Request(url, urllib.parse.urlencode(query).encode())
    headers = {"Authorization": f"Bearer {alert['key']}"} if alert["key"] else {}
    if alert["kind"] == "ntfy":
        return urllib.request.Request(url, text.encode(), {**headers, "Title": "TriCam", "Tags": "camera"})
    body = {"camera": camera, "subjects": subjects, "text": text, "taken": at.astimezone().isoformat(),
            "media": media}
    return urllib.request.Request(url, json.dumps(body).encode(), {**headers, "Content-Type": "application/json"})


def photo_request(alert, camera, taken, data, language="fr"):
    at = datetime.fromtimestamp(taken)
    text = f"{camera}, {at:%d/%m/%Y at %H:%M:%S}" if language == "en" else f"{camera}, {at:%d/%m/%Y à %H:%M:%S}"
    encoded = f"=?UTF-8?B?{base64.b64encode(text.encode()).decode()}?="  # un en-tête n'accepte pas les accents
    headers = {"Title": "TriCam", "Tags": "camera", "Message": encoded, "Filename": f"tricam-{at:%Y%m%d-%H%M%S}.jpg"}
    if alert["key"]:
        headers["Authorization"] = f"Bearer {alert['key']}"
    return urllib.request.Request(alert["url"].strip().rstrip("/"), data, headers, method="PUT")


def send_photo(alert, camera, taken, data, language="fr"):
    deliver(photo_request(alert, camera, taken, data, language), timeout=60)


def deliver(request, timeout=10):
    """Renvoie le début de la réponse. Lève ValueError avec un message sans donnée secrète."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            return r.read(500).decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as exc:
        raise ValueError(f"réponse {exc.code} du service") from None
    except Exception as exc:
        reason = getattr(exc, "reason", None) or type(exc).__name__
        raise ValueError(f"service injoignable ({reason})") from None


def send(alert, camera, taken, subjects, media="image", language="fr"):
    """Envoie l'alerte. Lève ValueError avec un message sans donnée secrète."""
    answer = deliver(request_for(alert, camera, taken, subjects, media, language))
    # Jeedom répond parfois 200 avec un texte d'erreur.
    if alert["kind"].startswith("jeedom") and any(w in answer.lower() for w in ("autoris", "authorized", "aucun", "erreur", "error")):
        raise ValueError(f"réponse de Jeedom : {answer[:120].replace(alert['key'] or chr(0), '***')}")
