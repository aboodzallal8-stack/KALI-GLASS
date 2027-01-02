"""Settings and life cycle of the glass shell, a small separate program that draws glass on the desktop itself."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import psutil

from . import panel
from .desktop import compositor_running, session_type
from .util import config_dir, config_home, data_dir, log, write_atomic, write_json

T = lambda s: s
DEFAULTS = {"panel": True, "dock": True, "tuck": True, "media": True, "weather": True, "vitals": True, "earth": True, "quick": True, "island": True, "pad": True, "lyrics": True, "city": "", "lat": 0.0, "lon": 0.0, "tint": 14, "frost": 1}


def options_file():
    return config_dir() / "shell.json"


def state_file():
    """What the shell itself remembers: pinned apps and where cards were dragged."""
    return data_dir() / "shell-state.json"


def _read(path, defaults):
    try:
        d = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    return {k: d[k] if type(d.get(k)) is type(v) else v for k, v in defaults.items()}


def options():
    o = _read(options_file(), DEFAULTS)
    o["tint"], o["frost"] = max(0, min(80, o["tint"])), max(0, min(4, o["frost"]))
    return o


def hidden(o):
    """Panel buttons that would show twice what the shell itself shows."""
    return sorted([*(("tasklist",) if o["dock"] else ()), *(("clock", "datetime") if o["island"] else ()), *(("cpugraph", "systemload") if o["vitals"] else ())])


def save(**changes):
    write_json(options_file(), {**options(), **changes})       # the running shell watches this file


def state():
    return _read(state_file(), {"pins": [], "seeded": False, "pos": {}, "night": False})


def save_state(**changes):
    write_json(state_file(), {**state(), **changes})


def command(*args):
    """How to start this app again, whichever way it was installed."""
    exe = shutil.which("kali-glass")
    return [exe, *args] if exe else [sys.executable, "-m", "kaliglass", *args]


def _root():
    return str(Path(__file__).resolve().parents[2])


def processes():
    me, out = os.getuid(), []
    for p in psutil.process_iter(["cmdline", "uids", "status"]):
        c = p.info["cmdline"] or []
        if p.info["uids"] and p.info["uids"].real == me and p.info["status"] != psutil.STATUS_ZOMBIE and "kaliglass" in c and "--shell" in c:
            out.append(p)
    return out


def problem(backend):
    if backend.id != "xfce" or session_type() != "x11":
        return T("The glass shell works on XFCE with X11.")
    if not compositor_running():
        return T("Turn on Compositing under Effects first. Glass needs it.")
    return ""


def start(backend):
    why = problem(backend)
    if why:
        return False, why
    if options()["panel"]:
        ok, why = panel.split(hide=hidden(options()))
        if not ok:
            return False, why
    if not processes():
        subprocess.Popen([sys.executable, "-m", "kaliglass", "--shell"], cwd=_root(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(30):
            time.sleep(.2)
            if processes():
                break
    return (True, "") if processes() else (False, T("The glass shell did not start. The log has details."))


def _end():
    ps = processes()
    for p in ps:
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(ps, timeout=4)


def stop():
    _end()
    set_key(False)
    return panel.undo()


def renew(backend):
    """After an update the glass on the desktop still runs the old version; swap it, and leave the panel alone."""
    def old(p):
        try:
            return p.cwd() != _root() or p.create_time() < os.stat(Path(_root()) / "kaliglass/__init__.py").st_ctime
        except (psutil.Error, OSError):
            return False
    if any(old(p) for p in processes()):
        log.info("restarting the glass shell with this version")
        _end()
        return start(backend)[0]
    return False


KEY = "/commands/custom/<Super>space"


def set_key(on):
    """Super + Space opens the quick panel. A shortcut that is already in use is left alone. Returns whether the key is ours."""
    from .util import run
    mine = " ".join(command("--quick"))
    ok, now = run("xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p", KEY)
    if ok and now.strip() and not now.strip().endswith("--quick"):
        return False
    if on and now.strip() != mine:
        return run("xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p", KEY, "-n", "-t", "string", "-s", mine)[0]
    if not on and ok:
        run("xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p", KEY, "-r")
    return on


def quick():
    """Ask the running shell to open its quick panel."""
    for p in processes():
        p.send_signal(signal.SIGUSR1)
        return True
    return False


def set_part(k, on):
    """Switch a part on or off. The panel gets back the buttons that no other part shows now."""
    save(**{k: on})
    if k != "panel" and (not options()["panel"] or panel.hidden() == hidden(options())):
        return True, ""
    if not processes():
        return True, ""
    on = options()["panel"]
    r = panel.split(hide=hidden(options())) if on else panel.undo()
    poke()
    return r


def autostart_file():
    return config_home() / "autostart" / "kali-glass-shell.desktop"


def set_autostart(on):
    if on:
        exe = " ".join(f'"{a}"' for a in command("--shell"))
        write_atomic(autostart_file(), f"[Desktop Entry]\nType=Application\nName=KALI GLASS shell\nComment=Glass panel, dock and desktop cards\nExec={exe}\n"
                                       + ("" if shutil.which("kali-glass") else f"Path={_root()}\n") + "OnlyShowIn=XFCE;\n")
    else:
        autostart_file().unlink(missing_ok=True)


def poke():
    """Make a running shell look at the wallpaper and options again."""
    if options_file().exists():
        try:
            os.utime(options_file())
        except OSError as e:
            log.warning("poke: %s", e)
