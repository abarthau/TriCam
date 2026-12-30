"""Orientation des caméras D-Link sans ONVIF, comme la DCS-5020L : elles avancent par petits pas, sans zoom."""
import base64
import http.client
import socket
from urllib.parse import urlencode, urlsplit

from .onvif import REFUSED

STEP = 5  # degrés
HOME = [{"token": "home", "name": "Position d'origine"}]
WAIT = 6


def _order(cam, number):
    p = urlsplit(cam["url"])
    web = p.scheme in ("http", "https")  # le flux RTSP a un autre port : les commandes passent par le port web habituel
    kind = http.client.HTTPSConnection if p.scheme == "https" else http.client.HTTPConnection
    link = kind(p.hostname, p.port if web else 80, timeout=WAIT)
    body = urlencode({"PanSingleMoveDegree": STEP, "TiltSingleMoveDegree": STEP, "PanTiltSingleMove": number})
    login = base64.b64encode(f"{cam['user']}:{cam['key']}".encode()).decode()
    try:
        link.request("POST", "/pantiltcontrol.cgi", body, {"Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Basic {login}"})
        code = link.getresponse().status
    except (OSError, http.client.HTTPException, socket.gaierror):
        raise ValueError("La caméra ne répond pas.") from None
    finally:
        link.close()
    if code in (401, 403):
        raise PermissionError(REFUSED)
    if code >= 300:
        raise ValueError("La caméra ne propose pas cette fonction.")


def move(cam, pan, tilt, zoom=0):
    """Un pas. Les directions sont numérotées comme un pavé de trois sur trois, de haut en bas ; 4 est l'origine."""
    sign = lambda v: (v > 0) - (v < 0)
    number = 4 + sign(pan) - 3 * sign(tilt)
    if number != 4:
        _order(cam, number)


def stop(cam):
    """Rien à arrêter : chaque pas se termine de lui-même."""


def presets(cam):
    return HOME


def go_to(cam, token):
    _order(cam, 4)
