"""Fausse caméra ONVIF : vérifie l'identification, annonce deux flux, reçoit les ordres d'orientation et signale les mouvements."""
import base64
import hashlib
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

USER, KEY = "admin", "p@ss/1"
LATE = 3600  # l'horloge de la caméra retarde d'une heure : cas courant


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def allowed(self, xml):
        found = [re.search(f"<{t}[^>]*>([^<]*)</{t}>", xml) for t in ("w:Username", "w:Password", "w:Nonce", "u:Created")]
        if not all(found):
            return False
        user, digest, nonce, at = (m.group(1) for m in found)
        gap = datetime.now(timezone.utc) - timedelta(seconds=LATE) - datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        good = base64.b64encode(hashlib.sha1(base64.b64decode(nonce) + at.encode() + KEY.encode()).digest()).decode()
        return user == USER and digest == good and abs(gap.total_seconds()) < 60

    def do_POST(self):
        s, xml = self.server, self.rfile.read(int(self.headers["Content-Length"])).decode()
        name = re.search(r"<s:Body><(\w+)", xml).group(1)
        s.calls.append((name, xml))
        if name == "GetSystemDateAndTime":
            d = datetime.now(timezone.utc) - timedelta(seconds=LATE)
            return self.answer(f"<UTCDateTime><Time><Hour>{d.hour}</Hour><Minute>{d.minute}</Minute><Second>{d.second}</Second></Time>"
                               f"<Date><Year>{d.year}</Year><Month>{d.month}</Month><Day>{d.day}</Day></Date></UTCDateTime>")
        if not self.allowed(xml):
            return self.answer("<s:Fault><s:Code><s:Subcode><s:Value>ter:NotAuthorized</s:Value></s:Subcode></s:Code></s:Fault>", 400)
        inside = "http://10.0.0.9"  # adresse interne, injoignable d'ici
        reply = {
            "GetCapabilities": f"<Media><XAddr>{inside}/onvif/media</XAddr></Media><PTZ><XAddr>{inside}/onvif/ptz</XAddr></PTZ>"
                               f"<Events><XAddr>{inside}/onvif/events</XAddr></Events>",
            "GetDeviceInformation": "<Manufacturer>Essai</Manufacturer><Model>Dôme 1</Model>",
            "GetProfiles": "".join(f'<Profiles token="{t}"><VideoEncoderConfiguration><Resolution><Width>{w}</Width><Height>{h}</Height></Resolution>'
                                   f"</VideoEncoderConfiguration><PTZConfiguration/></Profiles>" for t, w, h in (("mini", 320, 180), ("p1", 1920, 1080), ("p2", 640, 360))),
            "GetPresets": '<Preset token="1"><Name>Portail</Name></Preset><Preset token="2"><Name>Allée &amp; cour</Name></Preset>',
            "CreatePullPointSubscription": f"<SubscriptionReference><Address>{inside}/onvif/pull</Address><ReferenceParameters>"
                                           '<Id xmlns="urn:cam">42</Id></ReferenceParameters></SubscriptionReference>',
        }.get(name, "")
        if name == "GetStreamUri":
            token = re.search(r"<ProfileToken>(\w+)<", xml).group(1)
            reply = f"<MediaUri><Uri>rtsp://10.0.0.9:{s.rtsp}/{token}</Uri></MediaUri>"
        if name == "PullMessages":
            if ">42<" not in xml:
                return self.answer("<s:Fault/>", 500)
            end = time.monotonic() + 1
            while not s.news and time.monotonic() < end:
                time.sleep(.02)
            while s.news:
                on = s.news.pop(0)
                reply += (f"<NotificationMessage><Topic>tns1:RuleEngine/CellMotionDetector/Motion</Topic><Message><Message><Source><SimpleItem Name=\"Rule\" Value=\"r\"/></Source>"
                          f'<Data><SimpleItem Name="IsMotion" Value="{str(on).lower()}"/></Data></Message></Message></NotificationMessage>')
        self.answer(f"<{name}Response>{reply}</{name}Response>")

    def answer(self, body, code=200):
        data = f'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body>{body}</s:Body></s:Envelope>'.encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/soap+xml")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def start(rtsp=554, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.calls, server.news, server.rtsp, server.daemon_threads = [], [], rtsp, True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
