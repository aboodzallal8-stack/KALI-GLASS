"""Real screen modes from the driver (xrandr on X11), applied for good through XFCE's own display settings."""
import math
import re
import subprocess
import time

import psutil

from .desktop import session_type
from .util import log, run

T = lambda s: s


def parse(text):
    """xrandr's report -> [{name, primary, modes: [(w, h, hz, id-name)], current, rect}] for connected screens."""
    out, cur = [], None
    for line in text.splitlines():
        m = re.match(r"(\S+) connected( primary)?(?: (\d+)x(\d+)\+(-?\d+)\+(-?\d+))?", line)
        if m:
            cur = {"name": m[1], "primary": bool(m[2]), "modes": [], "current": None,
                   "rect": tuple(int(v) for v in m.groups()[2:]) if m[3] else None}
            out.append(cur)
        elif re.match(r"\S", line):
            cur = None
        elif cur is not None:
            m = re.match(r"\s+(\S+)\s+(.*)$", line)
            size = re.match(r"(\d+)x(\d+)", m[1]) if m else None
            for hz, mark in re.findall(r"(\d+\.\d+)(\*?)", m[2]) if size else ():
                mode = (int(size[1]), int(size[2]), float(hz), m[1])
                cur["modes"].append(mode)
                if mark:
                    cur["current"] = mode
    return out


def edids(text):
    """xrandr --prop -> {screen: (monitor name, highest rate it says it can do)}, straight from the monitor's own data block."""
    out = {}
    for name, body in re.findall(r"^(\S+) connected.*\n((?:[ \t].*\n?)*)", text, re.M):
        m = re.search(r"EDID:\s*\n((?:\s+[0-9a-f]{32}\n?)+)", body)
        raw = bytes.fromhex("".join(m[1].split())) if m else b""
        title, top = "", 0
        for at in (54, 72, 90, 108):
            d = raw[at:at + 18]
            if d[:4] == b"\0\0\0\xfc":
                title = d[5:].split(b"\n")[0].decode("ascii", "replace").strip()
            elif d[:4] == b"\0\0\0\xfd":
                top = d[6] + (255 if d[4] & 2 else 0)
        out[name] = title, top
    return out


def screens():
    """(list, reason it is empty)."""
    if session_type() != "x11":
        return [], T("Screen modes can be changed only in an X11 session.")
    ok, out = run("xrandr", "--prop")
    if not ok:
        return [], out
    found, told = [s for s in parse(out) if s["modes"]], edids(out)
    for s in found:
        s["monitor"], s["claims"] = told.get(s["name"], ("", 0))
    return found, "" if found else T("No connected screen was reported.")


def apply(name, mode):
    return run("xrandr", "--output", name, "--mode", mode[3], "--rate", f"{mode[2]:.2f}", timeout=20)


def painter_running():
    return any(p.info["name"] == "xfdesktop" for p in psutil.process_iter(["name"]))


def mend_desktop():
    """Some versions of xfdesktop crash when the mode changes, which leaves no wallpaper or icons. Start it again if so."""
    time.sleep(2.5)
    if not painter_running():
        log.warning("xfdesktop stopped after a mode change, starting it again")
        subprocess.Popen(["xfdesktop"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def remember(name, mode, rect, primary):
    """Store the mode where XFCE reads it at every login."""
    base = f"/Default/{name}"
    if not run("xfconf-query", "-c", "displays", "-p", base)[0]:
        # XFCE skips every screen whose own entry is not a text
        ok, why = run("xfconf-query", "-c", "displays", "-p", base, "-n", "-t", "string", "-s", name)
        if not ok:
            return ok, why
    x, y = (rect[2], rect[3]) if rect else (0, 0)
    for prop, kind, v in (("Active", "bool", "true"), ("Resolution", "string", f"{mode[0]}x{mode[1]}"), ("RefreshRate", "double", f"{mode[2]:.6f}"),
                          ("Primary", "bool", str(primary).lower()), ("Position/X", "int", x), ("Position/Y", "int", y)):
        ok, why = run("xfconf-query", "-c", "displays", "-p", f"{base}/{prop}", "-n", "-t", kind, "-s", str(v))
        if not ok:
            return ok, why
    return run("xfconf-query", "-c", "displays", "-p", "/ActiveProfile", "-n", "-t", "string", "-s", "Default")


def cvt_rb(w, h, hz):
    """VESA CVT reduced-blanking timing, the kind monitors use for high refresh rates."""
    vsync = {(4, 3): 4, (16, 9): 5, (16, 10): 6, (5, 4): 7, (15, 9): 7}.get(next((a for a in ((4, 3), (16, 9), (16, 10), (5, 4), (15, 9)) if h * a[0] // a[1] == w), None), 10)
    line = (1e6 / hz - 460) / h
    blank = max(math.floor(460 / line) + 1, 3 + vsync + 6)
    clock = math.floor(hz * (h + blank) * (w + 160) / 1e6 / .25) * .25
    return [f"{clock:.2f}", w, w + 48, w + 80, w + 160, h, h + 3, h + 3 + vsync, h + blank, "+hsync", "-vsync"]


def try_custom(name, w, h, hz):
    """Add a mode the monitor did not announce. Returns (mode or None, reason)."""
    title = f"{w}x{h}_{hz}"
    timing = [str(v) for v in cvt_rb(w, h, hz)]
    run("xrandr", "--newmode", title, *timing)            # fails harmlessly when it already exists
    ok, why = run("xrandr", "--addmode", name, title)
    if ok:
        mode = next((m for s in screens()[0] if s["name"] == name for m in s["modes"] if m[3] == title), None)
        if mode:
            return mode, ""
    log.warning("custom mode: %s", why)
    return None, T("The graphics driver refused this mode.")


def drop_custom(name, mode):
    run("xrandr", "--delmode", name, mode[3])
    run("xrandr", "--rmmode", mode[3])
