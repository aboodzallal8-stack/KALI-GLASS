"""Everything around running Roblox: full screen, frame rate, graphics card."""
import fcntl
import re
import shutil
import time

from .fastflags import SOBER
from .util import data_dir, data_home, home, log, run, write_atomic

T = lambda s: s
NAMES = ("sober", "mocktail", "roblox")
PRIME = {"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia"}


# --------------------------------------------------------------- full screen
def is_game(w):
    return any(n in c.lower() for c in w["cls"] for n in NAMES) and w["type"].endswith("NORMAL")


def windows(x):
    return [w for w in x.windows() if is_game(w)]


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


F11 = 0xffc8


IDLE = (17 * 60, 19 * 60)          # Roblox ends the game after 20 minutes without a key or the mouse


def idle_watch(stop, tell, step=5):
    """Call tell(minutes left) before Roblox closes the game. Only what is pressed while Roblox is in front counts, as it does for Roblox."""
    from .x11 import X
    try:
        x = X()
    except OSError as e:
        return log.info("idle warning: %s", e)
    last, told = time.time(), 0
    try:
        while not stop.wait(step):
            now, games = time.time(), windows(x)
            if not games:
                last = now
            elif any(w["active"] for w in games):
                last = max(last, now - x.idle())
            due = sum(now - last >= s for s in IDLE)
            if due > told:
                tell(20 - IDLE[due - 1] // 60)
            told = due
    except OSError as e:
        log.info("idle warning: %s", e)
    finally:
        x.close()


def fullscreen_when_open(seconds=150):
    """Keep each window Roblox opens full screen while it starts up: the game's engine can put it back into a window after the first
    request. The moment F11 is pressed the choice is the player's and nothing is asked again."""
    from .x11 import X
    data_dir().mkdir(parents=True, exist_ok=True)
    with open(data_dir() / "fullscreen.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False                     # the glass shell or another start is at it already
        x, end, since, asked, last = X(), time.time() + seconds, {}, {}, 0
        try:
            while time.time() < end:
                time.sleep(.02)              # short enough to catch a key press
                if since and x.pressed(F11):
                    return True
                if (now := time.time()) - last < .4:
                    continue
                last = now
                for w in windows(x):
                    i = w["id"]
                    if i not in since:
                        since[i], end = now, min(end, now + 45)
                    if not w["fullscreen"] and now - since[i] > 1.5 and asked.get(i, (0, 0))[0] < 8 and now - asked.get(i, (0, 0))[1] > 1.2:
                        asked[i] = asked.get(i, (0, 0))[0] + 1, now
                        x.activate(i)
                        x.fullscreen(i)
            return bool(since)
        finally:
            x.close()


# --------------------------------------------------------------- Roblox's own settings, the ones in the game's menu
HOMES = (".var/app/" + SOBER + "/data/sober", ".local/share/mocktail", ".var/app/space.bigrat.mocktail/data/mocktail", ".var/app/space.bigrat.mocktail/.local/share/mocktail")


def _saved_settings():
    """Every settings file Roblox keeps here, the newest first."""
    found = [f for h in HOMES if (home() / h).is_dir() for f in (home() / h).rglob("GlobalBasicSettings_*.xml") if f.suffix == ".xml"]
    return sorted(found, key=lambda f: -f.stat().st_mtime)


def _slot(name):
    return re.compile(rf'(<(int|bool|token|float) name="{name}">)([^<]*)(</)')


def own(name):
    """(value, reason) of one setting."""
    files = _saved_settings()
    if not files:
        return None, T("Roblox has not saved its settings yet. Open a game once, then come back.")
    m = _slot(name).search(files[0].read_text("utf-8", "replace"))
    try:
        return {"bool": lambda v: v == "true", "float": float}.get(m[2], int)(m[3].strip()), ""
    except (TypeError, ValueError):
        return None, T("This Roblox version keeps this setting somewhere else. Set it in the game's menu.")


def set_own(name, value):
    done = False
    for f in _saved_settings():
        text = f.read_text("utf-8")
        if _slot(name).search(text):
            shutil.copy2(f, f.with_name(f.name + ".bak"))
            write_atomic(f, _slot(name).sub(lambda m: f"{m[1]}{str(value).lower()}{m[4]}", text, count=1))
            done = True
    if not done:
        raise ValueError(own(name)[1])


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
