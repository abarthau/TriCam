"""Fausses caméras réseau pour les essais : RTSP (H.264), MJPEG et photo seule."""
import base64
import io
import socketserver
import struct
import threading
import time
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl

import av
from PIL import Image, ImageDraw

LOGIN = "Basic " + base64.b64encode(b"admin:p@ss/1").decode()


def picture(n, size=(640, 360)):
    im = Image.new("RGB", size, (40, 90, 70))
    d = ImageDraw.Draw(im)
    d.rectangle((n * 8 % size[0], size[1] // 3, n * 8 % size[0] + 60, size[1] - 40), fill=(230, 180, 60))
    d.text((12, 12), f"image {n}", fill="white")
    return im


class Http(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def whole(self, kind, data):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        """Orientation à la manière des D-Link."""
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        good = self.headers.get("Authorization") == LOGIN
        if good:
            self.server.orders.append(dict(parse_qsl(body)))
        self.send_response(200 if good else 401)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/404"):
            return self.send_error(404)
        if self.headers.get("Authorization") != LOGIN and "pwd=secret" not in self.path:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="cam"')
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if self.path.startswith("/texte"):
            return self.whole("text/plain", b"bonjour" * 500)
        if self.path.startswith("/photo"):
            out = io.BytesIO()
            picture(int(time.time())).save(out, "JPEG")
            return self.whole("image/jpeg", out.getvalue())
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=lim")
        self.end_headers()
        self.server.opened += 1
        try:
            for n in range(10 ** 6):
                out = io.BytesIO()
                picture(n).save(out, "JPEG")
                self.wfile.write(b"--lim\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(out.getvalue()))
                self.wfile.write(out.getvalue() + b"\r\n")
                time.sleep(.05)
        except OSError:
            pass
        finally:
            self.server.opened -= 1


def packets(nal, number, at):
    """Découpe une unité H.264 en paquets RTP."""
    parts = [nal] if len(nal) <= 1300 else []
    if not parts:
        body = nal[1:]
        for i in range(0, len(body), 1298):
            head = nal[0] & 31 | (128 if i == 0 else 0) | (64 if i + 1298 >= len(body) else 0)
            parts.append(bytes([nal[0] & 224 | 28, head]) + body[i:i + 1298])
    for i, p in enumerate(parts):
        yield p, i == len(parts) - 1


class Rtsp(socketserver.StreamRequestHandler):
    def handle(self):
        while line := self.rfile.readline().decode():
            verb, url = line.split()[:2]
            heads = {}
            while (h := self.rfile.readline().decode().strip()):
                k, _, v = h.partition(":")
                heads[k.lower()] = v.strip()
            extra, body = "", ""
            if verb != "OPTIONS" and heads.get("authorization") != LOGIN:
                self.answer(heads, "401 Unauthorized", 'WWW-Authenticate: Basic realm="cam"\r\n')
                continue
            if verb == "DESCRIBE":
                body = ("v=0\r\no=- 0 0 IN IP4 127.0.0.1\r\ns=cam\r\nc=IN IP4 0.0.0.0\r\nt=0 0\r\nm=video 0 RTP/AVP 96\r\n"
                        "a=rtpmap:96 H264/90000\r\na=fmtp:96 packetization-mode=1\r\na=control:track1\r\n")
                extra = f"Content-Type: application/sdp\r\nContent-Base: {url}/\r\n"
            elif verb == "SETUP":
                extra = "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\nSession: 1\r\n"
            else:
                extra = "Session: 1\r\nPublic: OPTIONS, DESCRIBE, SETUP, PLAY\r\n"
            self.answer(heads, "200 OK", extra, body)
            if verb == "PLAY":
                return self.play()

    def answer(self, heads, status, extra="", body=""):
        self.wfile.write(f"RTSP/1.0 {status}\r\nCSeq: {heads.get('cseq', 0)}\r\n{extra}Content-Length: {len(body)}\r\n\r\n{body}".encode())

    def play(self):
        size, rate, number = self.server.size, 20, 0
        coder = av.CodecContext.create("libx264", "w")
        coder.width, coder.height, coder.pix_fmt = *size, "yuv420p"
        coder.framerate, coder.time_base, coder.gop_size = rate, Fraction(1, rate), rate
        coder.options = {"preset": "ultrafast", "tune": "zerolatency", "x264-params": "annexb=1:repeat-headers=1"}
        self.server.opened += 1
        start = time.monotonic()
        try:
            for n in range(10 ** 6):
                frame = av.VideoFrame.from_image(picture(n, size))
                frame.pts = n
                for packet in coder.encode(frame):
                    data = bytes(packet).replace(b"\0\0\0\1", b"\0\0\1")
                    nals = [x for x in data.split(b"\0\0\1") if x]
                    for i, nal in enumerate(nals):
                        for part, last in packets(nal, number, n):
                            mark = 128 if last and i == len(nals) - 1 else 0
                            rtp = struct.pack(">BBHII", 128, 96 | mark, number & 65535, n * 90000 // rate, 7) + part
                            self.wfile.write(struct.pack(">cBH", b"$", 0, len(rtp)) + rtp)
                            number += 1
                time.sleep(max(0, start + (n + 1) / rate - time.monotonic()))
        except OSError:
            pass
        finally:
            self.server.opened -= 1


class RtspServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True


def start(kind, port=0, size=(640, 360)):
    server = RtspServer(("127.0.0.1", port), Rtsp) if kind == "rtsp" else ThreadingHTTPServer(("127.0.0.1", port), Http)
    server.opened, server.size, server.orders = 0, size, []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":  # python -m tests.fake_camera 8554 8580
    import sys
    start("rtsp", int(sys.argv[1]), (1920, 1080))
    start("http", int(sys.argv[2]))
    print("rtsp://admin:p%%40ss%%2F1@127.0.0.1:%s/live et http://127.0.0.1:%s/video" % tuple(sys.argv[1:3]), flush=True)
    time.sleep(10 ** 6)
