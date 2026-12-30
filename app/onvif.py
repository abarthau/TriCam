"""Dialogue ONVIF avec une caméra : adresse de ses flux, orientation, positions enregistrées et signal de mouvement.

TriCam ne touche ni aux comptes, ni aux réglages, ni au logiciel de la caméra.
"""
import base64
import hashlib
import os
import re
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit
from xml.sax.saxutils import escape

from . import live

WAIT = 6
MAX_ANSWER = 2_000_000
PULL = 5  # secondes pendant lesquelles la caméra garde une demande ouverte, en attendant un mouvement
REFUSED = "Identifiant ou mot de passe refusé."
SILENT = "La caméra ne répond pas en ONVIF : vérifiez l'adresse, le port et que l'ONVIF est activé."
TDS, TRT, TEV, TT = (f"http://www.onvif.org/ver10/{x}" for x in ("device/wsdl", "media/wsdl", "events/wsdl", "schema"))
TPTZ = "http://www.onvif.org/ver20/ptz/wsdl"
SOAP, WSA = "http://www.w3.org/2003/05/soap-envelope", "http://www.w3.org/2005/08/addressing"
WSSE = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-"
WSNT = "http://docs.oasis-open.org/wsn/b-2"
MOTION = re.compile(r"motion|people|person|human|vehicle|dogcat|animal", re.I)


def clean(address):
    """« 192.168.1.20 » ou une adresse complète. Renvoie toujours http(s)://hôte[:port]/chemin."""
    address = address.strip()
    if not address:
        return ""
    try:
        p = urlsplit(address if "://" in address else f"http://{address}")
        port = p.port
    except ValueError:
        raise ValueError("Adresse ONVIF incorrecte.") from None
    if p.scheme.lower() not in ("http", "https") or not p.hostname or p.username or p.password or re.search(r"\s", address):
        raise ValueError("Adresse ONVIF incorrecte.")
    host = f"[{p.hostname}]" if ":" in p.hostname else p.hostname
    return urlunsplit((p.scheme.lower(), host + (f":{port}" if port else ""), p.path if len(p.path) > 1 else "/onvif/device_service", p.query, ""))


def same_host(address, url):
    """Adresse donnée par la caméra, ramenée à la machine que l'on connaît.

    Une caméra annonce parfois une adresse interne ; et un identifiant ne doit pas partir vers une autre machine.
    """
    known, given = urlsplit(url), urlsplit(address.strip())
    host = f"[{known.hostname}]" if ":" in known.hostname else known.hostname
    port = given.port if given.hostname == known.hostname or given.scheme.startswith("rtsp") else known.port
    return urlunsplit((given.scheme or known.scheme, host + (f":{port}" if port else ""), given.path, given.query, ""))


def name_of(node):
    return node.tag.rpartition("}")[2]


def every(node, name):
    return [n for n in node.iter() if name_of(n) == name] if node is not None else []


def first(node, *names):
    """Premier élément au bout de ce chemin de noms."""
    for name in names:
        node = next(iter(every(node, name)), None)
    return node


def text(node, *names):
    found = first(node, *names)
    return (found.text or "").strip() if found is not None else ""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


class Client:
    def __init__(self, cam):
        self.url, self.user, self.key = cam["onvif"], cam["user"], cam["key"]
        self.gap = self.services = None

    def _security(self):
        if not self.user:
            return ""
        nonce = os.urandom(16)
        at = (datetime.now(timezone.utc) + timedelta(seconds=self.gap or 0)).strftime("%Y-%m-%dT%H:%M:%SZ")
        digest = base64.b64encode(hashlib.sha1(nonce + at.encode() + self.key.encode()).digest()).decode()
        return (f'<s:Header><w:Security xmlns:w="{WSSE}wssecurity-secext-1.0.xsd" s:mustUnderstand="1"><w:UsernameToken>'
                f'<w:Username>{escape(self.user)}</w:Username>'
                f'<w:Password Type="{WSSE}username-token-profile-1.0#PasswordDigest">{digest}</w:Password>'
                f'<w:Nonce EncodingType="{WSSE}soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</w:Nonce>'
                f'<u:Created xmlns:u="{WSSE}wssecurity-utility-1.0.xsd">{at}</u:Created></w:UsernameToken></w:Security>')

    def call(self, address, action, body, open_=False, head="", wait=WAIT):
        """Envoie une demande. Lève ValueError avec un message affichable, sans donnée secrète."""
        security = "" if open_ else self._security()
        header = (security or "<s:Header>") + head + "</s:Header>"
        data = f'<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="{SOAP}">{header}<s:Body>{body}</s:Body></s:Envelope>'
        handlers = [urllib.request.ProxyHandler({}), _Stay()]
        if self.user and not open_:
            keys = urllib.request.HTTPPasswordMgrWithDefaultRealm()
            keys.add_password(None, address, self.user, self.key)
            handlers.append(urllib.request.HTTPDigestAuthHandler(keys))
        request = urllib.request.Request(address, data.encode(), {"Content-Type": f'application/soap+xml; charset=utf-8; action="{action}"'})
        try:
            with urllib.request.build_opener(*handlers).open(request, timeout=wait) as r:
                answer = r.read(MAX_ANSWER)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise PermissionError(REFUSED) from None
            answer = exc.read(MAX_ANSWER) if exc.code in (400, 500) else b""
        except (OSError, ValueError) as exc:  # délai dépassé, connexion refusée, réponse incomplète...
            raise ValueError(SILENT) from exc
        except Exception as exc:  # http.client : ce n'est pas un serveur web
            raise ValueError(SILENT) from exc
        if b"<!DOCTYPE" in answer or b"<!ENTITY" in answer:  # inutile en SOAP, et sert à saturer la mémoire
            raise ValueError(SILENT)
        try:
            root = ET.fromstring(answer)
        except ET.ParseError:
            raise ValueError(SILENT) from None
        fault = first(root, "Fault")
        if fault is not None:
            if re.search(r"NotAuthorized|FailedAuthentication|not authorized", ET.tostring(fault, "unicode"), re.I):
                raise PermissionError(REFUSED)
            raise ValueError("La caméra a refusé cette commande.")
        body = first(root, "Body")
        if body is None:
            raise ValueError(SILENT)
        return body

    def device(self, name, inside="", open_=False):
        return self.call(self.url, f"{TDS}/{name}", f'<{name} xmlns="{TDS}">{inside}</{name}>', open_)

    def connect(self):
        """Décalage de l'horloge de la caméra, puis adresses de ses services."""
        if self.services is not None:
            return self
        try:
            utc = first(self.device("GetSystemDateAndTime", open_=True), "UTCDateTime")
            at = datetime(*(int(text(utc, n)) for n in ("Year", "Month", "Day", "Hour", "Minute", "Second")), tzinfo=timezone.utc)
            self.gap = at.timestamp() - time.time()
        except PermissionError:
            self.gap = 0
        except (ValueError, OverflowError) as exc:
            if str(exc) == SILENT:
                raise
            self.gap = 0
        found = self.device("GetCapabilities", "<Category>All</Category>")
        self.services = {n: same_host(text(first(found, n), "XAddr"), self.url) for n in ("Media", "PTZ", "Events") if text(first(found, n), "XAddr")}
        return self

    def service(self, name, namespace, method, inside=""):
        self.connect()
        if name not in self.services:
            raise ValueError("La caméra ne propose pas cette fonction.")
        return self.call(self.services[name], f"{namespace}/{method}", f'<{method} xmlns="{namespace}">{inside}</{method}>')


def describe(cam):
    """Ce que la caméra annonce : modèle, flux principal, flux léger, orientation et signal de mouvement."""
    c = Client(cam).connect()
    info = c.device("GetDeviceInformation")
    profiles = []
    for p in every(c.service("Media", TRT, "GetProfiles"), "Profiles"):
        coder = first(p, "VideoEncoderConfiguration")
        if coder is None:
            continue
        size = first(coder, "Resolution")
        number = lambda n: int(text(size, n) or 0) if size is not None else 0
        profiles.append({"token": p.get("token", ""), "width": number("Width"), "height": number("Height"),
                         "ptz": first(p, "PTZConfiguration") is not None})
    if not profiles:
        raise ValueError("La caméra n'annonce aucun flux vidéo.")

    def stream(p):
        answer = c.service("Media", TRT, "GetStreamUri",
                           f'<StreamSetup><Stream xmlns="{TT}">RTP-Unicast</Stream><Transport xmlns="{TT}"><Protocol>RTSP</Protocol></Transport>'
                           f'</StreamSetup><ProfileToken>{escape(p["token"])}</ProfileToken>')
        return live.split_address(same_host(text(answer, "Uri"), c.url))[0]

    main = max(profiles, key=lambda p: p["width"] * p["height"])
    # Le modèle lit des images de 640 points : un flux plus petit cache les sujets lointains, un plus grand ne sert à rien.
    lighter = sorted((p for p in profiles if p["width"] * p["height"] < main["width"] * main["height"]), key=lambda p: p["width"])
    low = next((p for p in lighter if p["width"] >= 640), lighter[-1] if lighter else None)
    movable = next((p for p in [main, *profiles] if p["ptz"]), None) if "PTZ" in c.services else None
    url, low_url = stream(main), stream(low) if low else ""
    return {"maker": text(info, "Manufacturer")[:60], "model": text(info, "Model")[:60],
            "url": url, "width": main["width"], "height": main["height"],
            "low_url": low_url if low_url != url else "", "low_width": low["width"] if low else 0, "low_height": low["height"] if low else 0,
            "ptz": movable is not None, "profile": (movable or main)["token"], "events": "Events" in c.services}


# ---------- orientation ----------
_clients, _guard = {}, threading.Lock()


def client(cam):
    """Garde les adresses des services : une commande d'orientation doit partir tout de suite."""
    key = (cam["id"], cam["onvif"], cam["user"], cam["key"])
    with _guard:
        if len(_clients) > 40:
            _clients.clear()
        return _clients.setdefault(key, Client(cam))


def _ptz(cam, method, inside=""):
    return client(cam).service("PTZ", TPTZ, method, f"<ProfileToken>{escape(cam['profile'] or describe(cam)['profile'])}</ProfileToken>{inside}")


def move(cam, pan, tilt, zoom):
    """Mouvement continu, jusqu'à `stop`. La caméra s'arrête seule après dix secondes si la page disparaît."""
    parts = (f'<PanTilt xmlns="{TT}" x="{pan}" y="{tilt}"/>' if pan or tilt else "") + (f'<Zoom xmlns="{TT}" x="{zoom}"/>' if zoom else "")
    _ptz(cam, "ContinuousMove", f"<Velocity>{parts}</Velocity><Timeout>PT10S</Timeout>")


def stop(cam):
    _ptz(cam, "Stop", "<PanTilt>true</PanTilt><Zoom>true</Zoom>")


def presets(cam):
    found = [{"token": p.get("token", ""), "name": (text(p, "Name") or p.get("token", ""))[:60]} for p in every(_ptz(cam, "GetPresets"), "Preset")]
    return [p for p in found if p["token"]][:100]


def go_to(cam, token):
    _ptz(cam, "GotoPreset", f"<PresetToken>{escape(token)}</PresetToken>")


# ---------- signal de mouvement ----------
def changes(body):
    """[(source, en mouvement)] d'après les messages reçus."""
    out = []
    for m in every(body, "NotificationMessage"):
        topic = text(m, "Topic")
        if not MOTION.search(topic):
            continue
        source = topic + "".join(f"|{i.get('Value')}" for i in every(first(m, "Source"), "SimpleItem"))
        for i in every(first(m, "Data"), "SimpleItem"):
            if (i.get("Value") or "").lower() in ("true", "false", "1", "0"):
                out.append((source, i.get("Value").lower() in ("true", "1")))
    return out


def motion(cam, halted):
    """Suit le signal de mouvement : produit True ou False à chaque réponse de la caméra, tant que `halted()` est faux."""
    c = Client(cam).connect()
    if "Events" not in c.services:
        raise ValueError("La caméra ne propose pas cette fonction.")

    def ask(address, action, body, extra="", wait=WAIT):
        head = f'<a:Action xmlns:a="{WSA}">{action}</a:Action><a:To xmlns:a="{WSA}">{escape(address)}</a:To>{extra}'
        return c.call(address, action, body, head=head, wait=wait)

    made = ask(c.services["Events"], f"{TEV}/EventPortType/CreatePullPointSubscriptionRequest",
               f'<CreatePullPointSubscription xmlns="{TEV}"><InitialTerminationTime>PT60S</InitialTerminationTime></CreatePullPointSubscription>')
    where = same_host(text(first(made, "SubscriptionReference"), "Address"), c.url)
    given = first(made, "ReferenceParameters")
    extra = "".join(ET.tostring(n, "unicode") for n in given) if given is not None else ""
    active, renewed = {}, time.monotonic()
    try:
        while not halted():
            got = ask(where, f"{TEV}/PullPointSubscription/PullMessagesRequest",
                      f'<PullMessages xmlns="{TEV}"><Timeout>PT{PULL}S</Timeout><MessageLimit>50</MessageLimit></PullMessages>', extra, PULL + WAIT)
            for source, on in changes(got):
                active[source] = on
            yield any(active.values())
            if time.monotonic() - renewed > 20:
                renewed = time.monotonic()
                try:
                    ask(where, f"{WSNT}/SubscriptionManager/RenewRequest".replace("/b-2/", "/bw-2/"),
                        f'<Renew xmlns="{WSNT}"><TerminationTime>PT60S</TerminationTime></Renew>', extra)
                except (ValueError, PermissionError):
                    pass  # beaucoup de caméras prolongent d'elles-mêmes à chaque demande
    finally:
        try:
            ask(where, f"{WSNT}/SubscriptionManager/UnsubscribeRequest".replace("/b-2/", "/bw-2/"), f'<Unsubscribe xmlns="{WSNT}"/>', extra, 2)
        except (ValueError, PermissionError):
            pass
