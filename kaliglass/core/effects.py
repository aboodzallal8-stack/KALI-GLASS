"""Real background blur for X11 desktops without their own, by running picom with a config the app owns."""
import os
import re
import shutil
import subprocess
import time

import psutil

from .desktop import compositor_running, session_type
from .util import config_dir, config_home, log, write_atomic

T = lambda s: s
LIMITS = {"blur": (0, 12), "radius": (0, 28), "active": (60, 100), "inactive": (50, 100), "shadow": (0, 80)}
DEFAULTS = {"blur": 5, "radius": 14, "active": 100, "inactive": 92, "shadow": 40}
GLASS = {"blur": 7, "radius": 16, "active": 80, "inactive": 72, "shadow": 45}          # every program as a pane of glass
SOLID = ("sober", "roblox", "mocktail", "mpv", "vlc", "steam_app", "gamescope", "obs", "gimp", "kali-glass")      # games, films and pictures keep their true colours


def config_file():
    return config_dir() / "picom.conf"


def autostart_file():
    return config_home() / "autostart" / "kali-glass-picom.desktop"


def _procs():
    me = os.getuid()
    out = []
    for p in psutil.process_iter(["name", "uids", "cmdline", "status"]):
        i = p.info
        if i["name"] == "picom" and i["uids"] and i["uids"].real == me and i["status"] != psutil.STATUS_ZOMBIE:
            out.append(p)
    return out


def ours():
    return [p for p in _procs() if str(config_file()) in (p.info["cmdline"] or [])]


def problem(backend):
    """Why picom cannot be used here, or an empty string."""
    if session_type() != "x11":
        return T("picom works only on X11 sessions.")
    if backend.id in ("gnome", "kde", "cinnamon"):
        return T("This desktop has its own compositor, so picom cannot run here.")
    if not shutil.which("picom"):
        return T("picom is not installed.")
    if len(_procs()) > len(ours()):
        return T("Another picom is already running with your own settings. KALI GLASS leaves it alone.")
    return ""


def clean(values):
    out = {}
    for k, (lo, hi) in LIMITS.items():
        v = values.get(k, DEFAULTS[k])
        out[k] = max(lo, min(hi, v)) if type(v) is int else DEFAULTS[k]
    return out


def make_config(values):
    v = clean(values)
    # shortcut: option names from picom 10, still read by 13; move to rules{} once a release drops them
    return f"""# Written by KALI GLASS. Change these values in the app, under Effects.
backend = "glx";
vsync = true;
use-damage = false;   # partial redraws leave stale pieces on some drivers
unredir-if-possible = true;   # full-screen games go straight to the screen, without the compositor's delay
# games ask for this even while another window is in front, which would turn every see-through window black
unredir-if-possible-exclude = [ "!focused", "!fullscreen", "window_type = 'desktop'", "window_type = 'dock'" ];

blur: {{
  method = "{'dual_kawase' if v['blur'] else 'none'}";
  strength = {max(1, v['blur'])};
}};
blur-background-exclude = [ "window_type = 'desktop'", "window_type = 'dock'", "_GTK_FRAME_EXTENTS@:c", "class_g = 'slop'" ];

corner-radius = {v['radius']};
rounded-corners-exclude = [ "window_type = 'desktop'", "window_type = 'dock'" ];

shadow = {'true' if v['shadow'] else 'false'};
shadow-radius = 22;
shadow-offset-x = -18;
shadow-offset-y = -12;
shadow-opacity = {v['shadow'] / 100:.2f};
shadow-exclude = [ "window_type = 'desktop'", "window_type = 'dock'", "_GTK_FRAME_EXTENTS@:c" ];

active-opacity = {v['active'] / 100:.2f};
inactive-opacity = {v['inactive'] / 100:.2f};
opacity-rule = [ "100:fullscreen", {', '.join(f'"100:class_g *?= \'{c}\'"' for c in SOLID)}, "100:window_type = 'desktop'", "100:window_type = 'dock'" ];
fading = true;
fade-delta = 6;
detect-client-opacity = true;
"""


def stop(backend):
    for p in ours():
        try:
            p.terminate()
            p.wait(4)
        except (psutil.NoSuchProcess, psutil.TimeoutExpired):
            pass
    return blend(backend)


def blend(backend):
    """Make sure XFCE itself blends see-through windows. Without that they are black."""
    if backend.id == "xfce":
        key = "xfwm4:/general/use_compositing"
        if not compositor_running():
            backend.set(key, False)
        for _ in range(3):      # xfwm4 reacts only to a change, and can miss it while picom is still leaving
            ok, why = backend.set(key, True)
            if not ok:
                return ok, why
            time.sleep(.4)
            if compositor_running():
                return True, ""
            backend.set(key, False)
        backend.set(key, True)
        return False, T("XFCE did not turn its own compositing back on. Log out and in again.")
    return True, ""


def start(backend, values):
    """Write the config, hand compositing over from xfwm4 and start picom. Undoes itself if picom fails."""
    why = problem(backend)
    if why:
        return False, why
    write_atomic(config_file(), make_config(values))
    for p in ours():
        p.terminate()
    psutil.wait_procs(ours(), timeout=4)
    if backend.id == "xfce":
        ok, why = backend.set("xfwm4:/general/use_compositing", False)
        if not ok:
            return False, why
        time.sleep(.4)
    err = config_dir() / "picom.log"
    with open(err, "wb") as f:
        proc = subprocess.Popen(["picom", "--config", str(config_file())], stdin=subprocess.DEVNULL, stdout=f, stderr=f, start_new_session=True)
    time.sleep(1.2)
    if proc.poll() is not None:
        stop(backend)
        text = err.read_text("utf-8", "replace").strip()
        log.error("picom failed: %s", text)
        return False, (re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines() or [T("picom stopped right away")])[-1]
    return True, ""


def refresh(backend, values):
    """Bring a config written by an older version up to date. Version 1.0 blurred the panel, which hid the glass under it."""
    f = config_file()
    if not f.exists() or f.read_text("utf-8", "replace") == make_config(values):
        return False
    log.info("picom settings brought up to date")
    if ours():
        start(backend, values)
    else:
        write_atomic(f, make_config(values))
    return True


def set_autostart(on):
    if on:
        write_atomic(autostart_file(), f"""[Desktop Entry]
Type=Application
Name=KALI GLASS blur
Comment=Starts picom with the KALI GLASS settings
Exec=picom --config "{config_file()}"
OnlyShowIn=XFCE;
TryExec=picom
""")
    else:
        autostart_file().unlink(missing_ok=True)
