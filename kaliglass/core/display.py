"""Real screen modes from the driver (xrandr on X11), applied for good through XFCE's own display settings."""
import json
import math
import re
import subprocess
import time
from pathlib import Path

import psutil

from .desktop import session_type
from .util import config_dir, config_home, log, run, write_atomic, write_json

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


def fake_size(s):
    """(w, h) of the desktop when the graphics card stretches it onto a bigger or smaller picture, else None."""
    return s["rect"][:2] if s["rect"] and s["current"] and s["rect"][:2] not in (s["current"][:2], s["current"][1::-1]) else None


def apply(name, mode, size=None, screens_=None):
    """Turn a mode on. With `size` the monitor keeps running `mode` while the desktop and every game see `size`: the card stretches it, as Windows does."""
    now = next((s for s in screens_ or screens()[0] if s["name"] == name), None)
    cmd = ["xrandr", "--output", name, "--mode", mode[3], "--rate", f"{mode[2]:.2f}"]
    if size and tuple(size) != mode[:2]:
        cmd += ["--scale-from", f"{size[0]}x{size[1]}"]
    elif now and fake_size(now):
        cmd += ["--scale", "1x1"]
    if now and now["rect"]:                  # screens to the right or below move along, so no gap opens between them
        (w, h, x, y), (nw, nh) = now["rect"], size or mode[:2]
        for o in screens_ or screens()[0]:
            if o["name"] != name and o["rect"]:
                ox, oy = o["rect"][2:]
                nx, ny = ox + nw - w if ox >= x + w else ox, oy + nh - h if oy >= y + h else oy
                if (nx, ny) != (ox, oy):
                    cmd += ["--output", o["name"], "--pos", f"{nx}x{ny}"]
    ok, why = run(*cmd, timeout=20)
    if not ok and size:                      # a driver that cannot stretch leaves the screen off
        run("xrandr", "--output", name, "--mode", mode[3], "--rate", f"{mode[2]:.2f}", timeout=20)
    return ok, why


SIZES = ((3840, 2160), (2560, 1440), (1920, 1080), (1760, 990), (1680, 1050), (1600, 900), (1440, 1080), (1366, 768), (1280, 1024), (1280, 960), (1280, 720), (1024, 768))


def _kept():
    return config_dir() / "screen.json"


def _login():
    return config_home() / "autostart/kali-glass-screen.desktop"


def keep_fake(name, mode, size):
    """Bring the stretched size back at every login; XFCE itself cannot store it."""
    write_json(_kept(), {"name": name, "mode": list(mode), "size": list(size)})
    at_login()


def at_login():
    """One small start-up entry brings back at login what XFCE forgets: the stretched size and, under another monitor name, the wallpaper."""
    from .settings import Settings
    from .shellctl import command
    if _kept().exists() or Settings()["wallpaper_on"]:
        exe = " ".join(f'"{a}"' for a in command("--screen"))
        write_atomic(_login(), f"[Desktop Entry]\nType=Application\nName=KALI GLASS screen and wallpaper\nExec={exe}\nOnlyShowIn=XFCE;\n")
    else:
        _login().unlink(missing_ok=True)


def forget_fake():
    _kept().unlink(missing_ok=True)
    at_login()


def bring_back_wallpaper(backend, rounds=(0, 6, 20)):
    """At login: the picture chosen in the app, on every monitor by the name it has now, and a desktop program that shows it.
    Looked at again a little later, because monitors and XFCE's own settings arrive in their own time."""
    from .settings import Settings
    done = False
    for wait in rounds:
        time.sleep(wait)
        keep = Settings()["wallpaper_on"]                    # read each time: it may be changed by hand meanwhile
        if not (isinstance(keep, list) and len(keep) == 2 and Path(str(keep[0])).is_file()):
            return done
        names = [s["name"] for s in screens()[0] if s["current"]]
        backend.refresh()
        have = [Path(backend.current_wallpaper(n, True)[0] or "/usr/share") for n in names]
        if any(p.is_file() and p != Path(keep[0]) and not p.is_relative_to("/usr/share") for p in have):
            return done                                      # a picture of the user's own, chosen elsewhere
        # shortcut: a stock picture picked in XFCE itself looks like a lost one; the switch on the Wallpaper page turns this off
        if any(p != Path(keep[0]) for p in have):
            done = backend.set_wallpaper(keep[0], keep[1], names)[0]
            log.info("wallpaper brought back on %s: %s", ", ".join(names), done)
        if not painter_running():
            subprocess.Popen(["xfdesktop"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return done


def bring_back():
    """At login, once XFCE has set the screens up: the size chosen earlier, if that monitor and mode are still there."""
    try:
        d = json.loads(_kept().read_text("utf-8"))
        time.sleep(4)
        found = screens()[0]
        mode = next(m for s in found if s["name"] == d["name"] for m in s["modes"] if m[:2] == tuple(d["mode"][:2]) and abs(m[2] - d["mode"][2]) < .1)
        return apply(d["name"], mode, tuple(d["size"]), found)
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as e:
        return False, f"no size to bring back: {e!r}"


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
