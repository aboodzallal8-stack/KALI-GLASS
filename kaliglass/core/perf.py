"""Live system readings, processes, startup apps and power profiles. Anything unreadable is None, never a guess."""
import glob
import os
import platform
import re
import shutil
import time
from pathlib import Path

import psutil

from .util import config_home, home, run, write_atomic

T = lambda s: s


def _read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


class Sampler:
    """Call sample() again and again; rates come from the difference to the previous call."""

    def __init__(self):
        psutil.cpu_percent(None)
        self._net, self._t = psutil.net_io_counters(), time.monotonic()
        self._nvidia = shutil.which("nvidia-smi")

    def gpu(self):
        if self._nvidia:
            ok, out = run("nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits", timeout=4)
            if ok:
                v = [x.strip() for x in out.splitlines()[0].split(",")]
                num = [float(x) if re.fullmatch(r"[\d.]+", x) else None for x in v[1:5]]
                return {"name": v[0], "load": num[0], "used": num[1], "total": num[2], "temp": num[3]}
            self._nvidia = None
        for card in sorted(glob.glob("/sys/class/drm/card[0-9]*/device/gpu_busy_percent")):
            busy, d = _read(card), Path(card).parent
            if busy and busy.isdigit():
                used, total = _read(d / "mem_info_vram_used"), _read(d / "mem_info_vram_total")
                return {"name": "AMD", "load": float(busy), "used": int(used) / 2**20 if used else None, "total": int(total) / 2**20 if total else None, "temp": None}
        return None

    def sample(self):
        now, net = time.monotonic(), psutil.net_io_counters()
        dt = max(.05, now - self._t)
        s = {"cpu": psutil.cpu_percent(None), "cores": psutil.cpu_count(), "mem": psutil.virtual_memory(), "swap": psutil.swap_memory(),
             "disk": psutil.disk_usage(str(home())), "gpu": self.gpu(), "temp": None, "battery": None,
             "down": (net.bytes_recv - self._net.bytes_recv) / dt if net and self._net else None,
             "up": (net.bytes_sent - self._net.bytes_sent) / dt if net and self._net else None,
             "uptime": time.time() - psutil.boot_time()}
        self._net, self._t = net, now
        try:
            temps = psutil.sensors_temperatures()
            for chip in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
                if temps.get(chip):
                    s["temp"] = temps[chip][0].current
                    break
            b = psutil.sensors_battery()
            s["battery"] = b.percent if b else None
        except (AttributeError, OSError):
            pass
        return s


def machine():
    osr = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', _read("/etc/os-release") or "", re.M))
    cpu = re.search(r"^model name\s*:\s*(.+)$", _read("/proc/cpuinfo") or "", re.M)
    return {"host": platform.node(), "os": osr.get("PRETTY_NAME", platform.system()), "id": osr.get("ID", ""), "kernel": platform.release(),
            "cpu": re.sub(r"\((R|TM)\)", "", cpu[1]) if cpu else platform.machine()}


def human(n, per=""):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}{per}" if unit in ("B", "KB") else f"{n:.1f} {unit}{per}"
        n /= 1024


_seen = {}   # psutil needs the same Process object twice to measure CPU use


def processes(limit=40):
    me, rows, alive = os.getuid(), [], {}
    for p in psutil.process_iter(["pid", "name", "uids", "memory_info"]):
        q = _seen.get(p.pid)
        q = q if q == p else p
        alive[p.pid] = q
        try:
            i = p.info
            rows.append({"pid": i["pid"], "name": i["name"], "cpu": q.cpu_percent(None) / psutil.cpu_count(), "mem": i["memory_info"].rss if i["memory_info"] else 0,
                         "mine": bool(i["uids"]) and i["uids"].real == me, "started": p.create_time()})
        except psutil.Error:
            pass
    _seen.clear()
    _seen.update(alive)
    return sorted(rows, key=lambda r: (-r["cpu"], -r["mem"]))[:limit]


def end_process(pid, started):
    """Ask a process to close (SIGTERM). The start time guards against a reused process number."""
    try:
        p = psutil.Process(pid)
        if abs(p.create_time() - started) > .01:
            return False, T("That program has already closed")
        if p.uids().real != os.getuid() or pid in (os.getpid(), 1):
            return False, T("This program belongs to the system")
        p.terminate()
        return True, ""
    except psutil.NoSuchProcess:
        return False, T("That program has already closed")
    except psutil.Error as e:
        return False, str(e)


# --------------------------------------------------------------- startup apps
def _entry(path):
    text = _read(path) or ""
    m = re.search(r"^\[Desktop Entry\]$(.*?)(?=^\[|\Z)", text, re.M | re.S)
    return dict(re.findall(r"^([\w-]+(?:\[\w+\])?)\s*=\s*(.*)$", m[1], re.M)) if m else {}


def startup_apps(desktop):
    user, out = config_home() / "autostart", {}
    for folder in (Path("/etc/xdg/autostart"), user):
        for f in sorted(folder.glob("*.desktop")) if folder.is_dir() else ():
            e = _entry(f)
            only, nots = e.get("OnlyShowIn", ""), e.get("NotShowIn", "")
            names = {"xfce": "XFCE", "gnome": "GNOME", "kde": "KDE", "cinnamon": "X-Cinnamon"}.get(desktop, "")
            if not e.get("Exec") and f.name not in out or only and names not in only.split(";") or names and names in nots.split(";"):
                continue
            off = e.get("Hidden", "").lower() == "true" or e.get("X-GNOME-Autostart-enabled", "").lower() == "false"
            out[f.name] = {"file": f.name, "name": e.get("Name", f.stem), "about": e.get("Comment", ""), "on": not off, "path": f}
    return sorted(out.values(), key=lambda a: a["name"].lower())


def set_startup(app, on):
    """Turn an entry on or off in the user's own autostart folder. System files are never edited."""
    src = app["path"].read_text("utf-8", "replace")
    head, sep, tail = src.partition("[Desktop Entry]")
    if not sep:
        raise ValueError(f"{app['file']} is not a desktop entry")
    m = re.search(r"^\[", tail, re.M)
    body, rest = (tail[:m.start()], tail[m.start():]) if m else (tail, "")
    body = re.sub(r"^(Hidden|X-GNOME-Autostart-enabled)\s*=.*\n?", "", body, flags=re.M)
    body = body.rstrip("\n") + f"\nHidden={'false' if on else 'true'}\n" + ("\n" if rest else "")
    write_atomic(config_home() / "autostart" / app["file"], head + sep + body + rest)


# --------------------------------------------------------------- power
def power():
    """(current, [profiles], reason). Uses power-profiles-daemon, which needs no root."""
    if not shutil.which("powerprofilesctl"):
        return None, [], T("power-profiles-daemon is not installed.")
    ok, out = run("powerprofilesctl", "list")
    names = re.findall(r"^[ *]*\s([\w-]+):\s*$", out, re.M) if ok else []
    ok2, cur = run("powerprofilesctl", "get")
    return (cur, names[::-1], "") if ok and ok2 and names else (None, [], out or cur)


def set_power(name):
    return run("powerprofilesctl", "set", name)


def governor():
    return _read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
