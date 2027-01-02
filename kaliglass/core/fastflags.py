"""Roblox FastFlags: catalog, JSON-with-comments handling, targets, presets and comparison.

Written from scratch for Linux. It edits documented configuration files only and never touches a running Roblox process.
"""
import base64
import json
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import time
import urllib.request
from pathlib import Path

import psutil

from . import shader
from .util import ASSETS, config_home, data_dir, data_home, home, log, run, slug, write_atomic, write_json

T = lambda s: s
MASTERSTRAP_GET = "curl -fsSL https://dl.masterstrap.org/linux/install.sh | bash"          # the command its own page gives
FLAG_NAME = re.compile(r"(?:D|S)?F(?:Flag|Int|String|Log)[A-Za-z0-9_]{2,120}")
LIVE_URL = "https://clientsettingscdn.roblox.com/v2/settings/secured-settings/PCDesktopClient"
SOBER = "org.vinegarhq.Sober"
MAX_FILE = 5_000_000


def catalog():
    return json.loads((ASSETS / "flags.json").read_text("utf-8"))


def kind_of(name):
    m = re.match(r"(?:D|S)?F(Flag|Int|String|Log)", name)
    return {"Flag": "bool", "Int": "int", "Log": "int", "String": "text"}.get(m[1]) if m else None


# --------------------------------------------------------------- allowlist
def _live_file():
    return data_dir() / "allowlist.json"


def allowlist():
    """(names, date or None). The copy fetched from Roblox wins over the one shipped with the app."""
    try:
        d = json.loads(_live_file().read_text("utf-8"))
        names = {n for n in d["flags"] if FLAG_NAME.fullmatch(n)}
        if names:
            return names, d["date"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {f["name"] for f in catalog()["flags"] if f["category"] != "extra"}, None


def fetch_allowlist(url=LIVE_URL):
    """Ask Roblox for its current list. Only runs when the user presses the button."""
    req = urllib.request.Request(url, headers={"User-Agent": "KaliGlass/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read(MAX_FILE))
    data = data.get("applicationSettings", data) if isinstance(data, dict) else {}
    try:        # one text value holds a signed table, packed as base64
        found = {n for n in json.loads(base64.b64decode(data["DFStringAllowedPublicFlags"]))["Allowed"] if FLAG_NAME.fullmatch(n)}
    except (KeyError, TypeError, ValueError):
        found = set()
    if not found:
        raise ValueError(T("Roblox answered, but the answer holds no flag names. The built-in list stays in use."))
    write_json(_live_file(), {"date": time.strftime("%Y-%m-%d"), "flags": sorted(found)})
    write_json(_every_file(), {k: str(v)[:80] for k, v in data.items() if FLAG_NAME.fullmatch(k)})
    return found


def _every_file():
    return data_dir() / "every-flag.json"


def every_flag():
    """{name: value Roblox uses now} for every flag in Roblox's own settings, once the list was fetched."""
    try:
        d = json.loads(_every_file().read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# --------------------------------------------------------------- JSON with comments
def blank_comments(text):
    """Replace // and /* */ comments and trailing commas with spaces, so every offset stays the same."""
    out, i, n = list(text), 0, len(text)
    while i < n:
        if text[i] == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
            i += 1
        elif text.startswith("//", i) or text.startswith("/*", i):
            if text[i + 1] == "/":
                end = text.find("\n", i)
                end = n if end < 0 else end
            else:
                end = text.find("*/", i + 2)
                if end < 0:
                    raise ValueError("A /* comment is never closed")
                end += 2
            for k in range(i, end):
                if out[k] != "\n":
                    out[k] = " "
            i = end
        else:
            i += 1
    text, i = "".join(out), 0
    while i < n:   # trailing commas, outside strings only
        if text[i] == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif text[i] == "," and re.match(r"\s*[}\]]", text[i + 1:i + 1 + 100_000]):
            out[i] = " "
        i += 1
    return "".join(out)


def _no_twins(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError(f'"{k}" appears twice')
        d[k] = v
    return d


def parse(text, strict=True):
    """Parse JSON or JSON with comments. Raises ValueError that names the line."""
    try:
        return json.loads(blank_comments(text.lstrip("\ufeff")), object_pairs_hook=_no_twins if strict else None)
    except json.JSONDecodeError as e:
        raise ValueError(f"Line {e.lineno}, column {e.colno}: {e.msg}") from None
    except RecursionError:
        raise ValueError("The JSON is nested too deeply") from None


def member_span(text, name):
    """Offsets of the value of a top-level key, or None."""
    clean, dec = blank_comments(text), json.JSONDecoder()
    ws = re.compile(r"\s*")
    i = clean.index("{") + 1
    while True:
        i = ws.match(clean, i).end()
        if clean[i] == "}":
            return None
        key, i = dec.raw_decode(clean, i)
        i = ws.match(clean, i).end() + 1          # the colon
        i = ws.match(clean, i).end()
        _, end = dec.raw_decode(clean, i)
        if key == name:
            return i, end
        i = ws.match(clean, end).end()
        if clean[i] == ",":
            i += 1


def replace_member(text, name, value):
    """Change one top-level value and leave every other character, comments included, as it was."""
    if not isinstance(parse(text, strict=False), dict):
        raise ValueError(T("The file does not hold a JSON object"))
    body = json.dumps(value, indent=4, ensure_ascii=False).replace("\n", "\n    ")
    span = member_span(text, name)
    if span:
        return text[:span[0]] + body + text[span[1]:]
    at = blank_comments(text).index("{") + 1
    rest = "" if blank_comments(text)[at:].strip() == "}" else ","
    return f'{text[:at]}\n    "{name}": {body}{rest}{text[at:]}'


# --------------------------------------------------------------- values
def check(flags):
    """Raise ValueError when something is not a flag table; return warnings for what will simply not work."""
    if not isinstance(flags, dict):
        raise ValueError(T("Flags must be a JSON object: { \"FlagName\": value }"))
    known, warn = {f["name"]: f for f in catalog()["flags"]}, []
    allowed = allowlist()[0]
    for k, v in flags.items():
        if isinstance(v, (dict, list)) or v is None:
            raise ValueError(f"{k}: the value must be true, false, a number or text")
        if not FLAG_NAME.fullmatch(k):
            warn.append((k, T("This is not a FastFlag name.")))
            continue
        if k not in allowed:
            warn.append((k, T("Not on Roblox's allowlist: Sober ignores it. Mocktail hands it to Roblox, and Masterstrap adds flags in its own way.")))
        kind, s = kind_of(k), str(v).strip().lower()
        if kind == "bool" and s not in ("true", "false"):
            warn.append((k, T("Should be true or false.")))
        elif kind == "int" and not (k == "FIntGrassMovementReducedMotionFactor" and s in ("true", "false")):   # Sober documents it as true/false
            if not re.fullmatch(r"-?\d+", s):
                warn.append((k, T("Should be a whole number.")))
            elif k in known and "min" in known[k] and not known[k]["min"] <= int(s) <= known[k]["max"]:
                warn.append((k, f"{known[k]['min']} - {known[k]['max']}"))
    return warn


INSTEAD = {          # flags people still pass around, and what does the same job today
    "TaskSchedulerTargetFps": T("Use the frame limit under Speed. It goes up to 9999."),
    "TargetRefreshRate": T("Use the frame limit under Speed. It goes up to 9999."),
    "RenderShadowIntensity": T("Graphics level 1 to 3 turns shadows off."),
    "DisablePostFX": T("Graphics level 1 to 3 turns these effects off."),
    "DebugForceFutureIsBright": T("Lighting is now chosen by each game."),
    "TerrainArraySliceSize": T("Texture quality 0 has the closest effect."),
    "ConnectionMTU": T("No flag reaches the network any more. Use Best server."),
}


def instead(name):
    return next((why for part, why in INSTEAD.items() if part.lower() in name.lower()), "")


def doctor(flags):
    """What each flag of a set really does: works, elsewhere (allowed, but not on Linux), ignored by Roblox, or not a flag at all."""
    from . import library
    allowed = allowlist()[0]
    linux = {f["name"]: f["linux"] for f in catalog()["flags"]}
    out = {"works": [], "elsewhere": [], "ignored": [], "unreal": []}
    for n in flags:
        out["works" if n in allowed and linux.get(n, True) else "elsewhere" if n in allowed else "unreal" if not FLAG_NAME.fullmatch(n) or library.state(n, allowed) == "none" else "ignored"].append(n)
    return out


def diff(old, new):
    """[(name, old or None, new or None)] for flags that differ."""
    return [(k, old.get(k), new.get(k)) for k in sorted(old.keys() | new.keys())
            if k not in old or k not in new or old[k] != new[k] or type(old[k]) is not type(new[k])]


# --------------------------------------------------------------- targets
class SoberTarget:
    id, label = "sober", "Sober"
    flatpak = SOBER
    patience = 45              # seconds until its window has to be there

    @property
    def path(self):
        return home() / ".var/app" / SOBER / "config/sober/config.json"

    def problem(self):
        if self.path.is_file():
            return ""
        if (home() / ".var/app" / SOBER).is_dir() or (shutil.which("flatpak") and run("flatpak", "info", SOBER)[0]):
            return T("Sober is installed but has no settings file yet. Open Sober once, then come back.")
        return T("Sober, the app that runs Roblox on Linux, is not installed.")

    def running(self):
        for p in psutil.process_iter(["name", "cmdline"]):
            if (p.info["name"] or "") in (self.id, f"{self.id}_services") or self.flatpak in (p.info["cmdline"] or [])[:12]:
                return True
        return False

    def _text(self):
        if self.path.stat().st_size > MAX_FILE:
            raise ValueError(T("The file is too large to be a settings file"))
        return self.path.read_text("utf-8")

    def read(self):
        data = parse(self._text(), strict=False)
        flags = data.get("fflags", {}) if isinstance(data, dict) else None
        if not isinstance(flags, dict):
            raise ValueError(T("The \"fflags\" section of Sober's settings is damaged"))
        return flags

    def render(self, flags):
        return replace_member(self._text(), "fflags", flags)

    def write(self, flags):
        check(flags)
        flags = {k: natural(k, v) for k, v in flags.items()}          # sets from Windows launchers hold "True" and "120" as text
        write_atomic(self.path, self.render(flags))
        if self.read() != flags:
            raise OSError(T("The file did not keep the new flags"))

    def stop(self):
        """Close Roblox and wait until it is really gone, so it cannot write over the new settings."""
        run("flatpak", "kill", self.flatpak)
        for _ in range(40):
            if not self.running():
                return True
            time.sleep(.2)
        return False

    def start(self, link=""):
        if not shutil.which("flatpak"):
            raise OSError(T("flatpak is not installed, so Roblox cannot be started from here."))
        cmd = ["flatpak", "run", *(shader.env() if self.id == "sober" and shader.on() else []), self.flatpak, *([link] if link else [])]
        if Path("/run/systemd/system").is_dir():          # started by a browser's own process Roblox can crash while joining: vinegarhq/sober issue 2625
            keep = [f"--setenv={k}={os.environ[k]}" for k in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "LANG") if os.environ.get(k)]
            if run("systemd-run", "--user", "--collect", "--quiet", *keep, *cmd)[0]:
                return
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    # --- Sober's own options ------------------------------------------------
    def option(self, name, default):
        data = parse(self._text(), strict=False)
        v = data.get(name, default) if isinstance(data, dict) else default
        return v if type(v) is type(default) else default

    def set_option(self, name, value):
        write_atomic(self.path, replace_member(self._text(), name, value))
        if self.option(name, value) != value:
            raise OSError(T("The file did not keep the new value"))


class MocktailTarget(SoberTarget):
    """Another way to run Roblox, which Masterstrap used until version 3.3.8. Its flags are a plain JSON file with text values."""
    id, label, flatpak = "mocktail", "Mocktail", "space.bigrat.mocktail"

    @property
    def path(self):
        inside = home() / ".var/app" / self.flatpak
        return (inside / "config" if inside.is_dir() else config_home()) / "mocktail" / "fflags.json"

    def problem(self):
        native = shutil.which("mocktail") or (config_home() / "mocktail").is_dir()
        if self.path.parent.is_dir() or (home() / ".var/app" / self.flatpak).is_dir() or native:
            return ""
        return T("Mocktail is not installed. Masterstrap does not need it any more: it runs Roblox through Sober now.")

    def read(self):
        if not self.path.exists():
            return {}
        flags = parse(self._text(), strict=False)
        check(flags)
        return {k: natural(k, v) for k, v in flags.items()}

    def render(self, flags):
        return json.dumps({k: str(v) for k, v in flags.items()}, indent=4, ensure_ascii=False) + "\n"

    def write(self, flags):
        check(flags)
        write_atomic(self.path, self.render(flags))
        if self.read() != {k: natural(k, v) for k, v in flags.items()}:
            raise OSError(T("The file did not keep the new flags"))

    def stop(self):
        for p in psutil.process_iter(["name"]):
            if p.info["name"] == self.id:
                try:
                    p.terminate()
                except psutil.Error:
                    pass
        return super().stop()

    def start(self, link=""):
        if shutil.which("flatpak") and (home() / ".var/app" / self.flatpak).is_dir():
            return super().start(link)
        if not shutil.which("mocktail"):
            raise OSError(T("Mocktail's program was not found. Start Roblox from Masterstrap."))
        subprocess.Popen(["mocktail", *([link] if link else [])], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


class Masterstrap(SoberTarget):
    """Roblox opened by Masterstrap, with whatever flags Masterstrap itself adds. This app only hands it the link."""
    id, label, patience = "masterstrap", "Masterstrap", 600

    @staticmethod
    def program():
        """Where its installer puts it, what its menu entry starts, or an unpacked download. None when it is nowhere."""
        runs = lambda p: p.is_file() and os.access(p, os.X_OK)
        for name in ("masterstrap", "Masterstrap"):
            if found := shutil.which(name):
                return found
        spots = [home() / ".local/bin/masterstrap"]
        for d in (data_home() / "applications", Path("/usr/local/share/applications"), Path("/usr/share/applications"), home() / "Desktop"):
            for f in d.glob("*.desktop") if d.is_dir() else ():
                try:
                    m = re.search(r"^Exec=(.+)$", f.read_text("utf-8", "replace"), re.M)
                    first = shlex.split(m[1])[0] if m else ""
                except (OSError, ValueError, IndexError):
                    continue
                if "masterstrap" in Path(first).name.lower():
                    spots.append(Path(first))
        spots += [home() / ".local/lib/masterstrap/app/Masterstrap", Path("/opt/masterstrap/Masterstrap")]
        for d in (home() / "Downloads", home() / "Desktop", home(), home() / "Applications"):
            if d.is_dir():
                spots += [*sorted(d.glob("[Mm]asterstrap*")), *sorted(d.glob("[Mm]asterstrap*/Masterstrap")), *sorted(d.glob("[Mm]asterstrap*/*/Masterstrap"))]
        return next((str(p) for p in spots if runs(p) and p.suffix.lower() not in (".sh", ".gz", ".zip", ".png")), None)

    @classmethod
    def fetch(cls):
        """Its own installer. What it says is kept for the message when it fails."""
        ok, said = run("bash", "-c", "set -o pipefail; " + MASTERSTRAP_GET, timeout=900)
        if not ok or not cls.program():
            raise OSError(said or T("Masterstrap was not found on this computer."))

    @staticmethod
    def unpack(path):
        """A downloaded Masterstrap-linux-x64.tar.gz, put where its own installer puts it."""
        lib = home() / ".local/lib/masterstrap"
        new, old = lib / "app.new", lib / "app.old"
        shutil.rmtree(new, ignore_errors=True)
        try:
            with tarfile.open(path) as z:
                z.extractall(new, filter="data")          # nothing can land outside this folder
            exe = next((p for p in sorted(new.rglob("*")) if p.name.lower() == "masterstrap" and p.is_file()), None)
            if not exe:
                raise ValueError(T("Masterstrap is not inside this file. The right one is called Masterstrap-linux-x64.tar.gz."))
            exe.chmod(0o755)
            shutil.rmtree(old, ignore_errors=True)
            if (lib / "app").exists():
                (lib / "app").rename(old)
            exe.rename(exe.with_name("Masterstrap"))
            exe.parent.rename(lib / "app")
        except tarfile.TarError as e:
            raise ValueError(T("Masterstrap is not inside this file. The right one is called Masterstrap-linux-x64.tar.gz.")) from e
        finally:
            shutil.rmtree(new, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)

    def problem(self):
        return "" if self.program() else T("Masterstrap was not found on this computer.")

    def running(self):
        return SoberTarget().running() or MocktailTarget().running()

    def stop(self):
        return all([SoberTarget().stop(), MocktailTarget().stop()])

    def start(self, link=""):
        if self.problem():
            raise OSError(self.problem())
        subprocess.Popen([self.program(), *([link] if link else [])], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def runner(settings):
    """The program that opens Roblox. One that is gone counts as Sober, so Roblox always opens."""
    r = {"mocktail": MocktailTarget, "masterstrap": Masterstrap}.get(settings["runner"], SoberTarget)()
    return SoberTarget() if r.problem() else r


def natural(name, v):
    """'True' and '120' as other tools write them -> true and 120."""
    s = str(v).strip()
    if kind_of(name) == "bool" and s.lower() in ("true", "false"):
        return s.lower() == "true"
    return int(s) if kind_of(name) == "int" and re.fullmatch(r"-?\d+", s) else v


class FileTarget(SoberTarget):
    """A plain ClientAppSettings.json chosen by the user, for Roblox under Wine or on another computer."""
    id, label = "file", "ClientAppSettings.json"

    def __init__(self, path=""):
        self._path = path

    @property
    def path(self):
        return Path(self._path)

    def problem(self):
        if not self._path:
            return T("Choose a ClientAppSettings.json file first.")
        return "" if self.path.parent.is_dir() else T("The folder of this file no longer exists.")

    def running(self):
        return False

    def start(self):
        raise OSError(T("This is only a file. Start Roblox yourself."))

    def read(self):
        if not self.path.exists():
            return {}
        flags = parse(self._text(), strict=False)
        check(flags)
        return {k: natural(k, v) for k, v in flags.items()}

    def render(self, flags):
        return json.dumps({k: str(v) for k, v in flags.items()}, indent=4, ensure_ascii=False) + "\n"          # text values, as Windows launchers write them

    def write(self, flags):
        if self.path.exists():   # this file is outside the app's backups, so keep a copy beside it
            shutil.copy2(self.path, self.path.with_name(self.path.name + ".bak"))
        super().write(flags)


def target(settings):
    if settings["flag_target"] == "file":
        return FileTarget(settings["flag_custom_path"])
    return MocktailTarget() if settings["flag_target"] == "mocktail" else SoberTarget()


# --------------------------------------------------------------- take all flags out, bring them back
def _shelf(tg):
    return data_dir() / f"flags-put-away-{tg.id}.json"


def put_away(tg):
    """The flags taken out earlier, or None."""
    try:
        flags = json.loads(_shelf(tg).read_text("utf-8"))
        check(flags)
        return flags or None
    except (OSError, ValueError):
        return None


def take_out(tg):
    flags = tg.read()
    if not flags:
        raise ValueError(T("Roblox has no flags right now"))
    write_json(_shelf(tg), flags)            # kept first, removed second
    tg.write({})
    return flags


def bring_back(tg):
    """Flags set in the meantime win over the ones brought back."""
    flags = put_away(tg)
    if not flags:
        raise ValueError(T("No flags were put away"))
    tg.write({**flags, **tg.read()})
    _shelf(tg).unlink(missing_ok=True)
    return flags

# --------------------------------------------------------------- presets
def presets_dir():
    return data_dir() / "flag-presets"


def parse_preset(data, fallback="Imported"):
    """Accept our preset files and plain flag tables from other tools."""
    if isinstance(data, dict) and isinstance(data.get("flags"), dict):
        flags, name = data["flags"], data.get("name")
    else:
        flags, name = data, None
    check(flags)
    name = re.sub(r"[\x00-\x1f]", "", name).strip()[:60] if isinstance(name, str) else ""
    note = data.get("note", "") if flags is not data else ""
    return {"name": name or fallback, "name_ar": data.get("name_ar", "") if flags is not data and isinstance(data.get("name_ar", ""), str) else "",
            "note": note if isinstance(note, str) else "", "flags": flags}


def presets():
    out = []
    for folder, builtin in ((ASSETS / "flag_presets", True), (presets_dir(), False)):
        for f in sorted(folder.glob("*.json")) if folder.is_dir() else ():
            try:
                out.append({**parse_preset(parse(f.read_text("utf-8")), f.stem), "id": f.stem, "builtin": builtin})
            except (OSError, ValueError) as e:
                log.warning("skipping preset %s: %s", f, e)
    return out


def save_preset(name, flags):
    check(flags)
    base, n = slug(name)[:60], 2
    pid = base
    while (presets_dir() / f"{pid}.json").exists():
        pid, n = f"{base}-{n}", n + 1
    write_json(presets_dir() / f"{pid}.json", {"name": name.strip()[:60], "flags": flags})
    return pid


def update_preset(pid, flags):
    """Put these flags into one of the user's own presets; its name stays."""
    check(flags)
    f = presets_dir() / f"{Path(pid).name}.json"
    write_json(f, {**parse(f.read_text("utf-8")), "flags": flags})


def delete_preset(pid):
    (presets_dir() / f"{Path(pid).name}.json").unlink(missing_ok=True)
