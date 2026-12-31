"""Your own sky in Roblox, through Sober's asset_overlay folder. The six faces are drawn here and packed the way Roblox's own sky files are."""
import json
import math
import random
import struct
import zipfile

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient

from .looks import _apk, overlay
from .util import data_dir, log, write_atomic, write_json

T = lambda s: s
FACES = "ft", "rt", "bk", "lf", "up", "dn"
# name, top, middle, horizon, ground, what is in it
SKIES = {"stars": (T("Night of stars"), "#02040f", "#071231", "#1b2c5c", "#04070f", "stars moon"),
         "nebula": (T("Purple galaxy"), "#07021a", "#1f0c45", "#5a2a7d", "#0a0418", "stars nebula"),
         "aurora": (T("Northern lights"), "#020b14", "#06222e", "#12544f", "#03090c", "stars aurora"),
         "sunset": (T("Sunset"), "#2b2a63", "#b4567c", "#ffb46b", "#5a2b33", "clouds"),
         "pink": (T("Pink clouds"), "#7aa7ea", "#e7a9d6", "#ffe3ea", "#b58aa8", "clouds"),
         "day": (T("Clear day"), "#1e6fd0", "#5aa9f0", "#d6efff", "#7fa3b5", "clouds"),
         "space": (T("Deep space"), "#000000", "#010208", "#04060f", "#000000", "stars planet"),
         "own": (T("Your own picture"), "", "", "", "", "")}


def _blob(p, x, y, r, color, a, flat=1.0):
    g = QRadialGradient(0, 0, r)
    c = QColor(color)
    for at, k in ((0, a), (.5, a * .45), (1, 0)):
        c.setAlphaF(k)
        g.setColorAt(at, c)
    p.save()
    p.translate(x, y)
    p.scale(1, flat)
    p.setBrush(g)
    p.drawEllipse(QPointF(), r, r)
    p.restore()


def face(name, side, n=512, picture=None):
    """One side of the box. Everything drawn fades out before the edge and the edges share their colours, so no seam shows, whichever way Roblox turns the faces."""
    img = QImage(n, n, QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.setPen(Qt.NoPen)
    if name == "own":
        shot = picture.convertToFormat(QImage.Format_RGB32)
        s = min(shot.width(), shot.height())
        shot = shot.copy((shot.width() - s) // 2, (shot.height() - s) // 2, s, s).scaled(n, n, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        ends = [shot.copy(0, y, n, n // 8).scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0) for y in (0, n - n // 8)]
        if side in ("up", "dn"):
            p.fillRect(img.rect(), ends[side == "dn"])
        else:                                                  # every second side mirrored: its edges meet
            p.drawImage(0, 0, shot.flipped(Qt.Horizontal) if side in ("rt", "lf") and hasattr(shot, "flipped") else shot.mirrored(True, False) if side in ("rt", "lf") else shot)
            for c, a, b in ((ends[0], 0, n * .22), (ends[1], n, n * .78)):
                g = QLinearGradient(0, a, 0, b)
                clear = QColor(c)
                clear.setAlpha(0)
                g.setColorAt(0, c)
                g.setColorAt(1, clear)
                p.fillRect(img.rect(), g)
        p.end()
        return img
    _, top, mid, low, ground, what = SKIES[name]
    r = random.Random(f"{name}-{side}")
    if side == "up":
        p.fillRect(img.rect(), QColor(top))
    elif side == "dn":
        p.fillRect(img.rect(), QColor(ground))
    else:
        g = QLinearGradient(0, 0, 0, n)
        for at, c in ((0, top), (.28, mid), (.5, low), (.56, ground), (1, ground)):
            g.setColorAt(at, QColor(c))
        p.fillRect(img.rect(), g)
    roof = n if side == "up" else n * .47
    if side != "dn":
        if "nebula" in what:
            for _ in range(16):
                s = n * r.uniform(.10, .20)
                _blob(p, r.uniform(s, n - s), r.uniform(s, max(s + 1, roof - s * .6)), s, r.choice(("#b44cff", "#ff5fb0", "#4c7dff", "#7be0ff")), r.uniform(.10, .26), r.uniform(.5, 1))
        if "aurora" in what and side != "up":
            turn = r.uniform(0, 6)
            for k in range(120):
                x = n * (.10 + .78 * k / 119)
                h = n * (.20 + .06 * math.sin(k / 9 + turn) + .03 * math.sin(k / 3.1 + turn))
                foot = n * (.40 + .03 * math.sin(k / 17 + turn))
                g = QLinearGradient(0, foot - h, 0, foot)
                edge = min(1, k / 32, (119 - k) / 32) * (.7 + .3 * math.sin(k / 4.3 + turn))
                for at, c, a in ((0, "#7d5cff", 0), (.4, "#35e0a1", .09), (.85, "#8dffcf", .17), (1, "#35e0a1", 0)):
                    col = QColor(c)
                    col.setAlphaF(a * edge)
                    g.setColorAt(at, col)
                p.fillRect(QRectF(x, foot - h, n * .02, h), g)
        if "stars" in what:
            for _ in range(420 if side == "up" else 230):
                s, a = r.choice((.5, .6, .7, .9, 1.3)) * n / 512, r.uniform(.35, 1)
                c = QColor(r.choice(("#ffffff", "#ffffff", "#cfe0ff", "#ffe9c9")))
                x, y = r.uniform(3, n - 3), r.uniform(3, roof)
                c.setAlphaF(a * (1 if side == "up" else min(1, max(.08, 1.15 - y / roof))))
                p.setBrush(c)
                p.drawEllipse(QPointF(x, y), s, s)
        if "clouds" in what and side != "up":
            for _ in range(9):
                cx, cy, w = n * r.uniform(.24, .76), n * r.uniform(.16, .43), n * r.uniform(.05, .11)
                for _ in range(9):
                    s = w * r.uniform(.4, .8)
                    _blob(p, cx + r.uniform(-w, w) * 1.3, cy + r.uniform(-.2, .2) * w, s, "#ffffff", .30, .55)
        if "moon" in what and side == "ft":
            _blob(p, n * .62, n * .2, n * .14, "#cfe0ff", .35)
            p.setBrush(QColor("#f3f6ff"))
            p.drawEllipse(QPointF(n * .62, n * .2), n * .035, n * .035)
        if "planet" in what and side == "ft":
            x, y, s = n * .56, n * .25, n * .10
            _blob(p, x, y, s * 1.7, "#5c8dff", .30)
            g = QRadialGradient(x - s * .5, y - s * .5, s * 1.9)
            for at, c in ((0, "#ffd9a8"), (.4, "#c9744f"), (1, "#1a0d18")):
                g.setColorAt(at, QColor(c))
            p.setBrush(g)
            p.drawEllipse(QPointF(x, y), s, s)
    p.end()
    return img


# --------------------------------------------------------------- texture formats
ETC = (2, 8), (5, 17), (9, 29), (13, 42), (18, 60), (24, 80), (33, 106), (47, 183)


def _etc1(px):
    """16 (r, g, b), row by row -> 8 bytes: two halves with a base colour each, and per dot how much lighter or darker it is."""
    halves = [[px[y * 4 + x] for y in range(4) for x in (2 * h, 2 * h + 1)] for h in (0, 1)]
    five = [[min(31, round(sum(c[k] for c in half) / 8 * 31 / 255)) for k in range(3)] for half in halves]
    step = [b - a for a, b in zip(*five)]
    if all(-4 <= d <= 3 for d in step):
        base = [[(v << 3) | (v >> 2) for v in f] for f in five]
        head, diff = [(a << 3) | (d & 7) for a, d in zip(five[0], step)], 1
    else:
        four = [[round(sum(c[k] for c in half) / 8 / 17) for k in range(3)] for half in halves]
        base, head, diff = [[v * 17 for v in f] for f in four], [(a << 4) | b for a, b in zip(*four)], 0
    bits, table = 0, []
    for h in (0, 1):
        r, g, b = base[h]
        off = [((c[0] - r) * 77 + (c[1] - g) * 151 + (c[2] - b) * 28) / 256 for c in halves[h]]
        far = max(map(abs, off))
        n = next((i for i, (_, big) in enumerate(ETC) if big * 1.15 >= far), 7)
        small, big = ETC[n]
        table.append(n)
        for i, d in enumerate(off):
            y, x = i // 2, 2 * h + i % 2
            v = (1 if abs(d) > (small + big) / 2 else 0) | (2 if d < 0 else 0)       # bit 0: the big step, bit 1: darker
            at = x * 4 + y
            bits |= (v & 1) << at | (v >> 1) << (at + 16)
    return bytes((*head, table[0] << 5 | table[1] << 2 | diff << 1)) + struct.pack(">I", bits)


def _bc1(px):
    """16 (r, g, b) -> 8 bytes for DDS files: two end colours and two steps between."""
    light = [c[0] * 77 + c[1] * 151 + c[2] * 28 for c in px]
    a, b = px[light.index(max(light))], px[light.index(min(light))]
    pack = lambda c: round(c[0] * 31 / 255) << 11 | round(c[1] * 63 / 255) << 5 | round(c[2] * 31 / 255)
    one, two = pack(a), pack(b)
    if one == two:
        return struct.pack("<HHI", one, two, 0)
    if one < two:
        one, two, light = two, one, [-v for v in light]
    lo, span = min(light), (max(light) - min(light)) or 1
    bits = 0
    for i, v in enumerate(light):
        bits |= (1, 3, 2, 0)[round((v - lo) / span * 3)] << (2 * i)
    return struct.pack("<HHI", one, two, bits)


def blocks(img, pack):
    """A picture as 4 x 4 blocks."""
    w, h = img.width(), img.height()
    if w % 4 or h % 4:
        img = img.scaled(max(4, w + -w % 4), max(4, h + -h % 4))
        w, h = img.width(), img.height()
    img = img.convertToFormat(QImage.Format_RGB888)
    raw, line = bytes(img.constBits()), img.bytesPerLine()
    out, seen = bytearray(), {}
    for y in range(0, h, 4):
        rows = [raw[(y + k) * line:(y + k) * line + w * 3] for k in range(4)]
        for x in range(0, w * 3, 12):
            key = b"".join(r[x:x + 12] for r in rows)
            if key not in seen:
                seen[key] = pack([tuple(key[i:i + 3]) for i in range(0, 48, 3)])
            out += seen[key]
    return bytes(out)


def _levels(img, w, h, n):
    for k in range(max(1, n)):
        yield img.scaled(max(1, w >> k), max(1, h >> k), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def like(own, img):
    """`img` in exactly the format, size and number of steps of Roblox's own file `own`."""
    if own[:12] == b"\xabKTX 11\xbb\r\n\x1a\n" and own[12:16] == b"\x01\x02\x03\x04":
        head = struct.unpack("<12I", own[16:64])
        kind, w, h, faces, steps, extra = head[3], head[5], head[6], head[9], head[10], head[11]
        if kind in (0x8D64, 0x9274, 0x9275) and faces == 1:                # ETC1, and ETC2 which reads ETC1 as it is
            out = own[:64 + extra]
            for step in _levels(img, w, h, steps):
                data = blocks(step, _etc1)
                out += struct.pack("<I", len(data)) + data
            return out
    if own[:4] == b"DDS " and own[84:88] == b"DXT1":
        h, w, steps = struct.unpack("<II", own[12:20]) + struct.unpack("<I", own[28:32])
        return own[:128] + b"".join(blocks(step, _bc1) for step in _levels(img, w, h, steps))
    raise ValueError(T("Roblox keeps its sky in a new format this version does not know. Nothing was changed."))


# --------------------------------------------------------------- in and out
def _note():
    return data_dir() / "sky.json"


def now():
    try:
        d = json.loads(_note().read_text("utf-8"))
        return d if d["sky"] in SKIES else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def clear():
    for n in now().get("files", []):
        p = overlay() / str(n)
        if overlay().resolve() in p.resolve().parents:
            p.unlink(missing_ok=True)
    _note().unlink(missing_ok=True)


def put(name, picture=""):
    """Draw, pack and place the sky; an empty name brings Roblox's own back. Takes a few seconds."""
    if not name:
        return clear()
    shot = QImage(str(picture)) if name == "own" else None
    if name == "own" and shot.isNull():
        raise ValueError(T("This picture could not be opened."))
    apk = _apk()
    if not apk:
        raise ValueError(T("Roblox's own files were not found. Open Roblox in Sober once, then come back."))
    files = {}
    with zipfile.ZipFile(apk) as z:
        there = {n.lower(): n for n in z.namelist()}
        for kind in ("sky512", "indoor512"):
            for side in FACES:
                n = there.get(f"assets/android/textures/sky/{kind}_{side}.tex") or there.get(f"assets/content/textures/sky/{kind}_{side}.tex")
                if n:
                    files[n[7:]] = side, z.read(n)
    if {s for s, _ in files.values()} < set(FACES):
        raise ValueError(T("Roblox's own sky files were not found in this version. Nothing was changed."))
    mine = set(now().get("files", []))
    if any((overlay() / n).exists() and n not in mine for n in files):
        raise ValueError(T("Another tool already replaced these files. Remove its look first."))
    drawn, made = {}, {}
    for n, (side, own) in files.items():          # everything is made before the first file is touched
        if side not in drawn:
            drawn[side] = face(name, side, 512, shot)
        key = side, own[:128]
        if key not in made:
            made[key] = like(own, drawn[side])
    clear()
    write_json(_note(), {"sky": name, "picture": str(picture), "files": list(files)})        # noted first, so it can always be undone
    for n, (side, own) in files.items():
        write_atomic(overlay() / n, made[side, own[:128]])
    log.info("sky: %s, %d files", name, len(files))


def preview(name, w, h, picture=""):
    """What it looks like: two sides next to each other."""
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor("#101820"))
    shot = QImage(str(picture)) if name == "own" else None
    if name == "own" and shot.isNull():
        return img
    p = QPainter(img)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    for k, side in enumerate(("lf", "ft")):
        f = face(name, side, 384, shot)
        cut = min(384, round(200 * (w / 2) / h))
        p.drawImage(QRect(k * w // 2, 0, w // 2 + 1, h), f, QRect(384 - cut if k == 0 else 0, 10, cut, 200))
    p.end()
    return img
