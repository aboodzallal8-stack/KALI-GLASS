"""Everything around running Roblox: full screen, frame rate, graphics card."""
import re
import shutil
import time

from .fastflags import SOBER
from .util import data_home, home, log, run, write_atomic

T = lambda s: s
CLASSES = ("sober", "org.vinegarhq.sober", "mocktail", "space.bigrat.mocktail", "roblox")
PRIME = {"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia"}


# --------------------------------------------------------------- full screen
def windows(x):
    return [w for w in x.windows() if any(c.lower() in CLASSES for c in w["cls"]) and w["type"].endswith("NORMAL")]


def toggle_fullscreen():
    """Ask the window manager directly, so it works even when F11 does not."""
    from .x11 import X
    x = X()
    try:
        ws = windows(x)
        if not ws:
            raise ValueError(T("Roblox is not open"))
        on = not all(w["fullscreen"] for w in ws)
        for w in ws:
            x.fullscreen(w["id"], on)
        return on
    finally:
        x.close()


def fullscreen_when_open(seconds=120):
    """Wait for Roblox's window after a start and make it full screen once."""
    from .x11 import X
    x, end, calm = X(), time.time() + seconds, None
    try:
        while time.time() < end:
            ws = windows(x)
            if ws:
                calm = calm or time.time()
                for w in ws:
                    if not w["fullscreen"]:
                        x.fullscreen(w["id"])
                if time.time() - calm > 12:       # the first window can be replaced by the game's own
                    return True
            time.sleep(.7)
        return False
    finally:
        x.close()


# --------------------------------------------------------------- frame rate
def _saved_settings():
    root = home() / ".var/app" / SOBER / "data/sober"
    files = [f for f in root.rglob("GlobalBasicSettings_*.xml")] if root.is_dir() else []
    return max(files, key=lambda f: f.stat().st_mtime) if files else None


def _slot(name):
    return re.compile(rf'(<(?:int|bool) name="{name}">)(-?\w+)(</)')


def own(name):
    """(value, reason) of one of Roblox's own settings, the same ones as in the game's menu."""
    f = _saved_settings()
    if not f:
        return None, T("Roblox has not saved its settings yet. Open a game once, then come back.")
    m = _slot(name).search(f.read_text("utf-8", "replace"))
    if not m:
        return None, T("This Roblox version keeps this setting somewhere else. Set it in the game's menu.")
    return (m[2] == "true" if m[2] in ("true", "false") else int(m[2])), ""


def set_own(name, value):
    f = _saved_settings()
    text = f.read_text("utf-8") if f else ""
    if not _slot(name).search(text):
        raise ValueError(own(name)[1])
    shutil.copy2(f, f.with_name(f.name + ".bak"))
    write_atomic(f, _slot(name).sub(lambda m: f"{m[1]}{str(value).lower()}{m[3]}", text, count=1))


# --------------------------------------------------------------- graphics card
def nvidia_driver():
    ok, out = run("nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader", timeout=5) if shutil.which("nvidia-smi") else (False, "")
    return out.splitlines()[0].strip() if ok and out else None


def driver_match():
    """Sober brings its own copy of the NVIDIA driver, and it must be the same version as the system's.

    Returns (state, text, command) or None when there is no NVIDIA card or no flatpak."""
    v = nvidia_driver()
    if not v or not shutil.which("flatpak"):
        return None
    ok, out = run("flatpak", "list", "--runtime", "--columns=application")
    want = "org.freedesktop.Platform.GL.nvidia-" + v.replace(".", "-")
    if ok and want in out.split():
        return "yes", T("Sober has the same NVIDIA driver as your system."), ""
    return "no", T("Sober is missing the NVIDIA driver that matches your system. This makes it slow or shows graphics warnings."), f"flatpak install -y flathub {want}"


def cards():
    ok, out = run("lspci") if shutil.which("lspci") else (False, "")
    return [line.split(": ", 1)[-1] for line in out.splitlines() if re.search(r"VGA|3D controller|Display controller", line)] if ok else []


def _overrides():
    try:
        return (data_home() / "flatpak/overrides" / SOBER).read_text("utf-8")
    except OSError:
        return ""


def nvidia_forced():
    return all(f"{k}={v}" in _overrides() for k, v in PRIME.items())


def force_nvidia(on):
    """The fix Sober's own guide gives for computers with two graphics chips."""
    args = [f"--env={k}={v}" for k, v in PRIME.items()] if on else [f"--unset-env={k}" for k in PRIME]
    return run("flatpak", "override", "--user", *args, SOBER)


def full_power():
    """True/False for NVIDIA's 'prefer maximum performance', None when it cannot be read."""
    if not shutil.which("nvidia-settings"):
        return None
    ok, out = run("nvidia-settings", "-t", "-q", "[gpu:0]/GPUPowerMizerMode", timeout=8)
    return out.strip() == "1" if ok and out.strip().isdigit() else None


def set_full_power(on):
    ok, why = run("nvidia-settings", "-a", f"[gpu:0]/GPUPowerMizerMode={1 if on else 2}", timeout=8)
    if not ok or full_power() is not on:
        log.warning("PowerMizer: %s", why)
        return False, T("The NVIDIA driver did not accept this setting.")
    return True, ""
