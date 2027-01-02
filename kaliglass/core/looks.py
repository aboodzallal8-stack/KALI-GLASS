"""Mouse pointers and crosshairs for Roblox, through Sober's own asset_overlay folder. Every picture is drawn here; nothing of Roblox's is copied."""
import json
import os
import re
import struct
import zipfile

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

from .fastflags import SOBER
from .util import data_dir, home, log, write_atomic, write_json

T = lambda s: s
STYLES = {"arrow": T("Glass arrow"), "ring": T("Glass ring"), "dot": T("Dot"), "cross": T("Crosshair"), "tee": T("Open crosshair")}
PLACES = ("content/textures/cursors/keyboardmouse/arrowcursor.png", "content/textures/cursors/keyboardmouse/arrowfarcursor.png", "content/textures/mouselockedcursor.png")


def _root():
    return home() / ".var/app" / SOBER / "data/sober"


def overlay():
    return _root() / "asset_overlay"


def _apk():
    found = [p for p in (_root() / "packages").rglob("base.apk")] if (_root() / "packages").is_dir() else []
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def places():
    """{name: (width, height)} read from Roblox's own package, so nothing is written where it would do nothing."""
    apk, out = _apk(), {}
    if not apk:
        return out
    try:
        with zipfile.ZipFile(apk) as z:
            for n in z.namelist():
                if n.startswith("assets/") and n[7:].lower() in PLACES:
                    img = QImage.fromData(z.read(n))
                    out[n[7:]] = (img.width(), img.height()) if not img.isNull() else (64, 64)
    except (OSError, zipfile.BadZipFile) as e:
        log.warning("looks: %s", e)
    return out


def draw(style, color, w=64, h=64):
    """Roblox puts the middle of the picture on the exact spot the mouse points at."""
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(w / 2, h / 2)
    k = min(w, h) / 64
    p.scale(k, k)
    c, dark = QColor(color), QColor(0, 0, 0, 150)
    if style == "arrow":
        path = QPainterPath(QPointF(0, 0))
        for x, y in ((0, 25), (6, 19), (10, 28), (14.5, 26), (10.5, 17.5), (18.5, 17.5)):
            path.lineTo(x, y)
        path.closeSubpath()
        fill = QColor(c)
        fill.setAlphaF(.55)
        p.setPen(QPen(dark, 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        p.setBrush(fill)
        p.setPen(QPen(QColor("white"), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
    elif style == "ring":
        for col, width in ((dark, 5), (c, 3), (QColor(255, 255, 255, 210), 1)):
            p.setPen(QPen(col, width))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QRectF(-11, -11, 22, 22))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(-1.6, -1.6, 3.2, 3.2))
    elif style == "dot":
        p.setPen(QPen(dark, 1.6))
        p.setBrush(c)
        p.drawEllipse(QRectF(-3.6, -3.6, 7.2, 7.2))
    else:
        for col, width in ((dark, 5), (c, 2.4)):
            p.setPen(QPen(col, width, Qt.SolidLine, Qt.RoundCap))
            for x, y in ((1, 0), (-1, 0), (0, 1)) + (((0, -1),) if style == "cross" else ()):
                p.drawLine(QPointF(5 * x, 5 * y), QPointF(13 * x, 13 * y))
    p.end()
    return img


def _note():
    return data_dir() / "looks.json"


def made():
    """{style: [files]} that this app wrote."""
    try:
        d = json.loads(_note().read_text("utf-8"))
        return {str(k): [str(n) for n in v] for k, v in d.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def now():
    return next((k for k in made() if k in STYLES), "")


def clear():
    for names in made().values():
        for n in names:
            p = overlay() / n
            if overlay().resolve() in p.resolve().parents:
                p.unlink(missing_ok=True)
    _note().unlink(missing_ok=True)


def retire():
    """1.2 offered a headless and a slim-leg shape. Roblox moved those shapes to its servers in 2026, so the files did nothing; take them out."""
    if set(made()) - set(STYLES):
        clear()


def put(style, color):
    if style and style not in STYLES:
        raise ValueError(style)
    names = places() if style else {}
    if style and not names:
        raise ValueError(T("Roblox's own files were not found. Open Roblox in Sober once, then come back."))
    mine = {n for v in made().values() for n in v}
    if any((overlay() / n).exists() and n not in mine for n in names):
        raise ValueError(T("Another tool already replaced these files. Remove its look first."))
    clear()
    if style:
        write_json(_note(), {style: list(names)})          # noted first, so it can always be undone
        for n, (w, h) in names.items():
            buf = QBuffer()
            buf.open(QIODevice.WriteOnly)
            draw(style, color, w, h).save(buf, "PNG")
            write_atomic(overlay() / n, bytes(buf.data()))


# ------------------------------------------------ headless and korblox from the user's own file
# An experiment: Roblox now loads the classic head, and perhaps the leg, from its servers, so this may change nothing.
LEG, HEADS = "content/avatar/meshes/rightleg.mesh", "content/avatar/heads/"


def _is_mesh(d):
    if not re.match(rb"version \d\.\d\d\r?\n", d):
        return False
    if d.startswith(b"version 2.00\n"):          # the usual kind; its header says how long the file must be
        if len(d) < 25:
            return False
        size, vertex, face, nv, nf = struct.unpack_from("<HBBII", d, 13)
        return nv > 0 and len(d) == 13 + size + nv * vertex + nf * face
    return True


def _nothing():
    """A triangle too small to see. An empty file could be refused, and the head would stay."""
    points = b"".join(struct.pack("<8f4b4B", x, y, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 255, 255, 255, 0) for x, y in ((0, 0), (1e-4, 0), (0, 1e-4)))
    return b"version 2.00\n" + struct.pack("<HBBII", 12, 40, 12, 3, 1) + points + struct.pack("<3I", 0, 1, 2)


def _shape_note():
    return data_dir() / "shape.json"


def shape():
    """The files this app replaced for the headless and korblox try."""
    try:
        return [str(n) for n in json.loads(_shape_note().read_text("utf-8"))]
    except (OSError, ValueError, TypeError):
        return []


def put_shape(path):
    """Put the user's leg and an empty head in front of Roblox's files. Returns (leg replaced, heads replaced)."""
    with open(path, "rb") as f:
        leg = f.read(5_000_001)
    if len(leg) > 5_000_000 or not _is_mesh(leg):
        raise ValueError(T("This is not a whole Roblox .mesh file."))
    apk = _apk()
    if not apk:
        raise ValueError(T("Roblox's own files were not found. Open Roblox in Sober once, then come back."))
    try:
        with zipfile.ZipFile(apk) as z:
            names = [n[7:] for n in z.namelist() if n.startswith("assets/")]
    except zipfile.BadZipFile as e:
        raise ValueError(str(e)) from None
    legs = [n for n in names if n.lower() == LEG]
    heads = [n for n in names if n.lower().startswith(HEADS) and n.lower().endswith(".mesh")]
    if not legs and not heads:
        raise ValueError(T("This version of Roblox no longer holds these files, so there is nothing to replace."))
    mine = set(shape())
    if any((overlay() / n).exists() and n not in mine for n in legs + heads):
        raise ValueError(T("Another tool already replaced these files. Remove its look first."))
    clear_shape()
    write_json(_shape_note(), legs + heads)          # noted first, so it can always be undone
    for n in legs + heads:
        write_atomic(overlay() / n, leg if n in legs else _nothing())
    return len(legs), len(heads)


def shape_seen():
    """What Roblox did with the files since they were put there: "" not started yet, "blind" when this disk does not note it,
    "none" when it opened none of them, or "leg", "head", "both"."""
    files = shape()
    if not files:
        return ""
    since = _shape_note().stat().st_mtime
    logs = _root() / "sober_logs"
    if not any(f.stat().st_mtime > since + 5 for f in logs.glob("*.log")):
        return ""
    if os.statvfs(overlay()).f_flag & os.ST_NOATIME:
        return "blind"
    got = set()
    for n in files:
        try:
            s = (overlay() / n).stat()
        except OSError:
            continue
        if s.st_atime_ns > s.st_mtime_ns + 1_000_000_000:          # read at least a second after it was written
            got.add("leg" if n.lower() == LEG else "head")
    return "both" if len(got) == 2 else got.pop() if got else "none"


def clear_shape():
    for n in shape():
        p = overlay() / n
        if overlay().resolve() in p.resolve().parents:
            p.unlink(missing_ok=True)
    _shape_note().unlink(missing_ok=True)
