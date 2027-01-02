"""Light and colour over Roblox with vkBasalt, an open Vulkan layer that Sober supports. Every colour table is computed here."""
import re

from .util import ASSETS, data_home, home, run, write_atomic

T = lambda s: s
SOBER = "org.vinegarhq.Sober"
LAYER = "org.freedesktop.Platform.VulkanLayer.vkBasalt"
MARK = "# made by KALI GLASS"
BUNDLED = ("26.08",)              # Flathub stops at 25.08, so this one is built from the same source by packaging/vkbasalt/build.sh and comes with the app
GNOME = {"47": "24.08", "48": "24.08", "49": "25.08", "50": "25.08", "51": "26.08"}          # which freedesktop version each GNOME one stands on
STEPS = 25                      # points along each side of the colour table
STYLES = {"vivid": T("Vivid"), "sunset": T("Sunset"), "cold": T("Cold"), "night": T("Night"), "cinema": T("Cinema"), "soft": T("Soft"), "bright": T("Bright")}


def grade(style, r, g, b):
    """One colour, each part 0 to 1, as the style shows it. Values may leave 0 to 1; the caller limits them."""
    l = .2126 * r + .7152 * g + .0722 * b
    rich = lambda k: (l + (r - l) * k, l + (g - l) * k, l + (b - l) * k)
    deep = lambda v, k: .5 + (v - .5) * k
    if style == "vivid":
        return tuple(deep(v, 1.1) for v in rich(1.38))
    if style == "sunset":
        r, g, b = rich(1.15)
        return r * 1.1 + .03, g * .99 + .01, b * .8
    if style == "cold":
        r, g, b = rich(.95)
        return r * .88, g * .99, b * 1.1 + .03
    if style == "night":
        r, g, b = rich(.75)
        return r * r * .55 + r * .18, g * g * .55 + g * .24, b * .68 + .03
    if style == "cinema":         # shadows lean to teal, lights to orange
        r, g, b = (deep(v, 1.14) for v in rich(1.05))
        return r + (l - .45) * .13, g + .01, b - (l - .45) * .13
    if style == "soft":
        return tuple(.06 + v * .9 for v in rich(.86))
    if style == "bright":
        return tuple(max(v, 0) ** .74 for v in (r, g, b))
    return r, g, b


def shown(style, strength, rgb):
    k = strength / 100
    return tuple(min(1.0, max(0.0, v + (n - v) * k)) for v, n in zip(rgb, grade(style, *rgb)))


def table(style, strength):
    """A .cube file: red runs fastest, then green, then blue."""
    at = [i / (STEPS - 1) for i in range(STEPS)]
    return f"{MARK}\nLUT_3D_SIZE {STEPS}\n" + "".join("%.5f %.5f %.5f\n" % shown(style, strength, (r, g, b)) for b in at for g in at for r in at)


def _dir():
    return home() / ".var/app" / SOBER / "config/vkBasalt"


def _conf():
    return _dir() / "vkBasalt.conf"


def on():
    try:
        return MARK in _conf().read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def _log():
    return _dir() / "kali-glass.log"


def env():
    """What vkBasalt needs to hear. Its log is the proof that Roblox really draws through it."""
    return ["--env=ENABLE_VKBASALT=1", f"--env=VKBASALT_LOG_FILE={_log()}", "--env=VKBASALT_LOG_LEVEL=debug"]


def _always(want):
    """Tell flatpak itself, so it also works when Sober is opened by its own icon, a browser or another launcher."""
    f = data_home() / "flatpak/overrides" / SOBER
    text = f.read_text("utf-8") if f.is_file() else ""
    if want:
        if f"VKBASALT_LOG_FILE={_log()}" not in text:
            run("flatpak", "override", "--user", *env(), SOBER)
    elif "kali-glass.log" in text:          # only what is ours; the rest of the file is the user's
        write_atomic(f, re.sub(rf"^(ENABLE_VKBASALT=1|VKBASALT_LOG_LEVEL=debug|VKBASALT_LOG_FILE={re.escape(str(_log()))})\n?", "", text, flags=re.M))


def drew(since=0):
    """When Roblox last drew through the layer, or 0."""
    try:
        at = _log().stat().st_mtime
        return at if at >= since and "effectString" in _log().read_text("utf-8", "replace") else 0
    except OSError:
        return 0


def put(style, strength, sharp, glass=False):
    """Used from the next start of Roblox. With nothing chosen, everything is taken out again."""
    own, kept = _conf(), _conf().with_name("vkBasalt.conf.before-kali-glass")
    sheet = _dir() / "kali-glass.fx"
    if not glass:
        sheet.unlink(missing_ok=True)
    _always(style or sharp or glass)
    if not (style or sharp or glass):
        _log().unlink(missing_ok=True)
        if on():
            own.unlink()
            (_dir() / "kali-glass.cube").unlink(missing_ok=True)
            if kept.exists():
                kept.rename(own)
        return
    if own.exists() and not on():
        own.replace(kept)
    cube = _dir() / "kali-glass.cube"
    if style:
        write_atomic(cube, table(style, strength))
    if glass:          # it runs first, since it looks for pure white before colours change; a copy, because Sober sees its own folder and not where this app lives
        write_atomic(sheet, f"#define POWER {strength / 100:.2f}\n" + (ASSETS / "glass.fx").read_text("utf-8"))
    write_atomic(own, f"{MARK}\neffects = {':'.join(n for n, use in (('glass', glass), ('lut', style), ('cas', sharp)) if use)}\nenableOnLaunch = True\ntoggleKey = Home\ncasSharpness = {sharp / 100:.2f}\n" + (f'lutFile = "{cube}"\n' if style else "")
                 + (f'glass = "{sheet}"\nreshadeTexturePath = "{_dir()}"\nreshadeIncludePath = "{_dir()}"\n' if glass else ""))          # without both folders vkBasalt takes the game down


# --------------------------------------------------------------- the layer itself
def branch():
    """The version of the layer that fits the system Sober runs on, or ""."""
    ok, system = run("flatpak", "info", "--show-runtime", SOBER)
    for ref in (SOBER, system) if ok else ():
        meta = run("flatpak", "info", "--show-metadata", ref)[1]
        m = re.search(r"^\[Extension org\.freedesktop\.Platform\.VulkanLayer[^\]]*\]([^\[]*)", meta, re.M)
        found = re.findall(r"\b\d\d\.\d\d\b", " ".join(re.findall(r"^versions?=(.*)$", m[1], re.M))) if m else []
        if found:
            return max(found)
    m = re.match(r"org\.gnome\.Platform/[^/]*/(\d+)", system) if ok else None
    return GNOME.get(m[1], "") if m else ""


def missing():
    """An empty list when the layer is there, otherwise the command that installs it. ValueError tells why neither is known."""
    if not (home() / ".var/app" / SOBER).is_dir():
        raise ValueError(T("Sober, the app that runs Roblox on Linux, is not installed."))
    want = branch()
    if not want:
        raise ValueError(T("Sober's version could not be read, so the right shader layer is not known."))
    ok, rows = run("flatpak", "list", "--runtime", "--columns=application,branch")
    if ok and any(r.split() == [LAYER, want] for r in rows.splitlines()):
        return []
    if want in BUNDLED:
        return ["flatpak", "install", "--user", "-y", "--noninteractive", "--bundle", str(ASSETS / f"vkBasalt-{want}.flatpak")]
    return ["flatpak", "install", "--user", "-y", "--noninteractive", "flathub", f"{LAYER}//{want}"]          # in your own folder no password is needed, and Sober finds it there too


def install(cmd):
    if "--bundle" not in cmd:
        run("flatpak", "remote-add", "--user", "--if-not-exists", "flathub", "https://dl.flathub.org/repo/flathub.flatpakrepo", timeout=60)
    ok, why = run(*cmd, timeout=600)
    if not ok:
        raise OSError(why)


def trouble():
    """Why nothing can show, in words, or ""."""
    from .fastflags import SoberTarget
    try:
        if missing():
            return T("One free part is missing. Press the button and it is put in place.")
        tg = SoberTarget()
        if tg.option("use_opengl", False) or tg.read().get("FFlagDebugGraphicsPreferOpenGL") is True:
            return T("Roblox is set to OpenGL, and this needs Vulkan. Turn OpenGL off under Speed and full screen, or take its flag out.")
    except (OSError, ValueError) as e:
        return str(e)
    return ""
