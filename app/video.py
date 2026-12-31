"""Lecture des vidéos, y compris le format .264/.265 de certaines caméras (blocs HXVF/HXAF)."""
import re
import struct
from fractions import Fraction
from pathlib import Path

try:
    import av
except ImportError:  # image Docker antérieure à la version 1.4 : les vidéos sont ignorées
    av = None

EXTENSIONS = (".264", ".265", ".h264", ".h265", ".avi", ".mp4", ".mkv", ".mov")
MS = Fraction(1, 1000)
MAX_BLOCK = 16 << 20
MAX_HEAD = 1 << 20  # les paramètres tiennent en quelques octets : au-delà, le format a été mal reconnu


def _hx_start(path):
    """(codec, position du premier bloc) d'un fichier HX, sinon None.

    Une caméra ou un transfert interrompu laisse parfois un début rempli de zéros, suivi d'images intactes :
    on cherche alors le premier bloc. Le fichier n'est jamais modifié.
    """
    with open(path, "rb") as f:
        head = f.read(16)
        if head[:4] in (b"HXVS", b"HXVT"):
            return "hevc" if head[:4] == b"HXVT" else "h264", 16
        if len(head) < 16 or any(head) or Path(path).suffix.lower() not in (".264", ".265"):
            return None
        at = _next_block(f, 16)
    return None if at is None else ("hevc" if Path(path).suffix.lower() == ".265" else "h264", at)


def _next_block(f, at):
    """Position du prochain bloc vidéo plausible à partir de `at`, ou None."""
    f.seek(at)
    rest = b""
    while data := f.read(1 << 20):
        data, base = rest + data, at - len(rest)
        k = data.find(b"HXVF")
        while 0 <= k:
            if k + 20 > len(data):
                break  # l'en-tête continue dans la lecture suivante
            if 0 < struct.unpack("<I", data[k + 4:k + 8])[0] <= MAX_BLOCK and data[k + 16:k + 18] == b"\0\0":
                return base + k
            k = data.find(b"HXVF", k + 4)
        at = base + len(data)
        rest = data[-19:]
    return None


def _hx_units(path, start):
    """Renvoie (données H.264/H.265, instant en ms) pour chaque image du fichier."""
    codec, begin = start
    hevc = codec == "hevc"
    with open(path, "rb") as f:
        f.seek(begin)
        head, first, unit, lost = b"", None, None, begin != 16
        while len(h := f.read(16)) == 16:
            tag, (size, at, _) = h[:4], struct.unpack("<III", h[4:])
            if tag == b"HXFI":  # index final
                break
            if tag not in (b"HXVF", b"HXAF") or size > MAX_BLOCK:  # passage abîmé : on reprend au bloc suivant
                again = _next_block(f, f.tell() - 15)
                if again is None:
                    break
                f.seek(again)
                lost, head = True, b""
                continue
            data = f.read(size)
            if len(data) < size:
                break  # fichier coupé
            if tag == b"HXAF" or size < 6:
                continue
            kind = (data[4] >> 1) & 63 if hevc else data[4] & 31
            # Les paramètres (SPS, PPS…) arrivent dans des blocs séparés : on les joint à l'image suivante.
            if kind >= 32 if hevc else kind not in (1, 5):
                head = head + data if len(head) + size <= MAX_HEAD else b""
                continue
            if lost and not head:  # image qui dépend d'une autre, perdue
                continue
            lost = False
            first = at if first is None else first
            at = (at - first) & 0xFFFFFFFF
            if unit and unit[1] == at and not head:  # suite de la même image
                unit = unit[0] + data, at
                continue
            if unit:
                yield unit
            unit, head = (head + data, at), b""
    if unit:
        yield unit


def _decoded(path):
    """Renvoie (instant en secondes, image décodée). Ignore les passages abîmés."""
    if start := _hx_start(path):
        codec = av.CodecContext.create(start[0], "r")
        codec.thread_type = "AUTO"
        packets = _hx_units(path, start)
        while True:
            unit = next(packets, None)
            packet = None
            if unit:
                packet = av.Packet(unit[0])
                packet.pts, packet.time_base = unit[1], MS
            try:
                frames = codec.decode(packet)
            except MemoryError:
                raise
            except av.FFmpegError:
                frames = []
            for f in frames:
                yield (f.pts or 0) / 1000, f
            if unit is None:
                return
    with av.open(str(path)) as box:
        if not box.streams.video:
            return
        stream = box.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        rate = float(stream.average_rate or 15)
        for n, packet in enumerate(box.demux(stream)):
            try:
                frames = packet.decode()
            except MemoryError:
                raise
            except av.FFmpegError:
                continue
            for f in frames:
                yield (float(f.pts * stream.time_base) if f.pts is not None else n / rate), f


def _image(frame, width):
    if width and frame.width > width:
        return frame.reformat(width=width, height=round(frame.height * width / frame.width / 2) * 2).to_image()
    return frame.to_image()


def frames(path, every=1.0, width=1280):
    """Renvoie (instant, image réduite, taille d'origine), environ une image par `every` seconde."""
    due = None
    for at, f in _decoded(path):
        if due is None or at >= due:
            due = at + every
            yield at, _image(f, width), (f.width, f.height)


def duration(path):
    """Durée en secondes, d'après le nom (« A260105_080109_080123 ») ou l'en-tête du fichier ; None si inconnue."""
    m = re.search(r"_(\d\d)([0-5]\d)([0-5]\d)_(\d\d)([0-5]\d)([0-5]\d)(?!\d)", Path(path).stem)
    if m:
        h1, m1, s1, h2, m2, s2 = map(int, m.groups())
        if h1 < 24 and h2 < 24:
            return ((h2 - h1) * 3600 + (m2 - m1) * 60 + s2 - s1) % 86400
    try:
        if not _hx_start(path):
            with av.open(str(path)) as box:
                return box.duration / 1e6 if box.duration else None
    except (av.FFmpegError, OSError):
        pass
    return None


def frame_at(path, moment):
    """L'image affichée à cet instant."""
    last = None
    for at, f in _decoded(path):
        last = f
        if at >= moment - 0.001:
            break
    if last is None:
        raise ValueError("vidéo vide ou illisible")
    return last.to_image()


def to_mp4(path, target: Path):
    """Met la vidéo dans un conteneur MP4 lisible par un navigateur, sans la réencoder."""
    part = target.with_suffix(".part")
    raw = target.with_suffix(".raw")
    try:
        if start := _hx_start(path):
            codec, times = start[0], []
            with open(raw, "wb") as f:
                for data, at in _hx_units(path, start):
                    f.write(data)
                    times.append(at)
            source = av.open(str(raw), format=codec)
        else:
            source, times = av.open(str(path)), None
        with source, av.open(str(part), "w", format="mp4", options={"movflags": "faststart"}) as out:
            stream = source.streams.video[0]
            copy = out.add_stream_from_template(stream)
            if stream.codec_context.name == "hevc":
                copy.codec_context.codec_tag = "hvc1"  # exigé par Safari
            n = 0
            for packet in source.demux(stream):
                if packet.size == 0:
                    continue
                if times is not None:
                    if n >= len(times):
                        break
                    packet.time_base = MS
                    packet.pts = packet.dts = max(times[n], n)
                    packet.duration = times[n + 1] - times[n] if n + 1 < len(times) and times[n + 1] > times[n] else 66
                elif packet.dts is None:
                    continue
                n += 1
                packet.stream = copy
                out.mux(packet)
            if not n:
                raise ValueError("vidéo vide ou illisible")
        part.replace(target)
    finally:
        raw.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
