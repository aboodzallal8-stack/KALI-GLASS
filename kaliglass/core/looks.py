"""Shapes you see on avatars, through Sober's own asset_overlay folder. Everything here is made by this file; nothing of Roblox's is copied."""
import json
import math
import zipfile

from .fastflags import SOBER
from .util import data_dir, home, log, write_atomic, write_json

T = lambda s: s
STYLES = {
    "headless": (T("Headless"), T("Hides the classic head."), lambda n: n.startswith("content/avatar/heads/") and n.endswith(".mesh")),
    "slimleg": (T("Slim right leg (Korblox style)"), T("Turns the classic right leg into a thin one."), lambda n: n == "content/avatar/meshes/rightleg.mesh"),
}


def _root():
    return home() / ".var/app" / SOBER / "data/sober"


def overlay():
    return _root() / "asset_overlay"


def _apk():
    found = [p for p in (_root() / "packages").rglob("base.apk")] if (_root() / "packages").is_dir() else []
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def files(style):
    """The names this Roblox version really uses, read from its package, so nothing is written where it would do nothing."""
    apk = _apk()
    if not apk:
        return []
    try:
        with zipfile.ZipFile(apk) as z:
            return [n[7:] for n in z.namelist() if n.startswith("assets/") and STYLES[style][2](n[7:].lower())]
    except (OSError, zipfile.BadZipFile) as e:
        log.warning("looks: %s", e)
        return []


def _mesh(faces):
    """Roblox's plain-text mesh, version 1.01: per corner a position, a normal and a texture place."""
    v = lambda p: "[" + ",".join(f"{x:.4f}" for x in p) + "]"
    return f"version 1.01\n{len(faces)}\n" + "".join(v(p) + v(n) + v(uv) for f in faces for p, n, uv in f)


def nothing():
    return _mesh([[((0, 0, 0), (0, 1, 0), (0, 0, 0))] * 3])


def slim_leg():
    """A leg that narrows from the hip to a thin shin, turned on a lathe with ten sides."""
    rings, n = [(1.0, .46), (.72, .40), (.35, .13), (-.55, .10), (-.80, .16), (-1.0, .20)], 10
    at = lambda i, k: (rings[i][1] * math.cos(k * math.tau / n), rings[i][0], rings[i][1] * math.sin(k * math.tau / n))
    normal = lambda k: (math.cos(k * math.tau / n), 0, math.sin(k * math.tau / n))
    faces = []
    for i in range(len(rings) - 1):
        for k in range(n):
            a, b, c, d = at(i, k), at(i, k + 1), at(i + 1, k), at(i + 1, k + 1)
            faces += [[(p, normal(k + s), (.5, .5, 0)) for p, s in tri] for tri in (((a, 0), (b, 1), (c, 0)), ((b, 1), (d, 1), (c, 0)))]
    for i, up in ((0, 1), (len(rings) - 1, -1)):
        for k in range(n):
            tri = [(0, rings[i][0], 0), at(i, k + 1), at(i, k)]
            faces.append([(p, (0, up, 0), (.5, .5, 0)) for p in (tri if up > 0 else tri[::-1])])
    return _mesh(faces)


def _note():
    return data_dir() / "looks.json"


def made():
    try:
        d = json.loads(_note().read_text("utf-8"))
        return {k: [str(n) for n in v] for k, v in d.items() if k in STYLES}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def put(style, on):
    d = made()
    if on:
        names = files(style)
        if not names:
            raise ValueError(T("This Roblox version keeps these shapes somewhere else, so this look cannot work with it."))
        taken = [n for n in names if (overlay() / n).exists() and n not in d.get(style, [])]
        if taken:
            raise ValueError(T("Another tool already replaced these files. Remove its look first."))
        write_json(_note(), {**d, style: names})          # noted first, so it can always be undone
        text = nothing() if style == "headless" else slim_leg()
        for n in names:
            write_atomic(overlay() / n, text)
    else:
        for n in d.pop(style, []):
            p = overlay() / n
            if overlay().resolve() in p.resolve().parents:
                p.unlink(missing_ok=True)
        write_json(_note(), d)
