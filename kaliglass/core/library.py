"""Every flag name Roblox has, without the network: search, repair of wrong names, reading whatever people paste, and earlier sets.

The names are facts about Roblox of 1 December 2026, see assets/flag_names.NOTICE.txt. The code is this app's own.
"""
import base64
import binascii
import functools
import gzip
import json
import re
import time
import zlib

from . import fastflags as ff
from .util import ASSETS, data_dir, log, write_json

T = lambda s: s
PREFIX = re.compile(r"(?:D|S)?F(?:Flag|Int|String|Log)(?=[A-Z0-9])")
KEEP = 30                       # earlier sets


def bare(name):
    return PREFIX.sub("", name, count=1)


@functools.lru_cache(maxsize=2)
def _index(fetched):
    """({bare name: full name or "" when its type is not known} of today's Roblox, the same of names only Roblox Studio has)"""
    now, studio = {}, {}
    for l in gzip.decompress((ASSETS / "flag_names.txt.gz").read_bytes()).decode().split():
        if l[0] == "?":
            now[l[1:]] = ""
        elif l[0] == "-":
            studio[bare(l[1:])] = l[1:]
        else:
            now[bare(l)] = l
    for n in ff.every_flag() if fetched else ():          # Roblox's own answer knows the types, and flags newer than this app
        now[bare(n)] = n
    return now, studio


def index():
    try:
        return _index(ff._every_file().stat().st_mtime)
    except OSError:
        return _index(0)


def search(text, limit=300):
    """Names that hold every word, those that start with it first. A name without its type starts with "?"."""
    words = bare(text.strip()).lower().split()
    hits = [(n, full) for n, full in index()[0].items() if all(w in n.lower() for w in words)]
    hits.sort(key=lambda h: (not h[1], bool(words) and not h[0].lower().startswith(words[0]), h[0].lower()))
    return [full or "?" + n for n, full in hits[:limit]], len(hits)


def state(name, allowed=None):
    """works, other (real, but only another launcher hands it over), studio, or none"""
    if name in (ff.allowlist()[0] if allowed is None else allowed):
        return "works"
    now, studio = index()
    n = bare(name)
    return "other" if n in now and now[n] in ("", name) else "studio" if studio.get(n) == name else "none"


def right_name(name):
    """The name Roblox really uses, for one with a wrong or missing beginning or wrong capitals. Unknown names come back as they are."""
    name = name.strip()
    if state(name) != "none":
        return name
    now, studio = index()
    short = bare(name)
    for n in dict.fromkeys((short, name.removeprefix("DFlag"), name.removeprefix("Flag"))):
        full = now.get(n) or studio.get(n)
        if full:
            return full
    low = {k.lower(): v for k, v in (*studio.items(), *now.items()) if v}
    return low.get(re.sub(r"^[ds]?f(flag|int|string|log)", "", name.lower()), low.get(name.lower(), name))


def mend(flags):
    """(flags with right names and values of the right type, [(old name, new name)]). A name that was right wins over a repaired twin."""
    out, moved = {}, []
    for k, v in flags.items():
        n = right_name(k)
        if n != k:
            moved.append((k, n))
            if n in flags:
                continue
        out[n] = ff.natural(n, v)
    return out, moved


LOW = {("RenderShadowIntensity", 0), ("DisablePostFx", True), ("DisablePostFX", True)}
NO_GRASS = {("RenderGrassDetailStrands", 0), ("RenderGrassHeightScaler", 0)}


def convert(flags):
    """A set made for Windows, turned into what Roblox accepts: (flags that work, flags put in for ones that do not, frame limit or None, names left out)."""
    flags = mend(flags)[0]
    works = {k: flags[k] for k in ff.doctor(flags)["works"]}
    extra, fps, left = {}, None, []
    for k, v in flags.items():
        n = bare(k)
        if k in works:
            continue
        if n in ("TaskSchedulerTargetFps", "TargetRefreshRate") and isinstance(v, int) and v > 0:
            fps = max(fps or 0, min(9999, max(30, v)))
        elif (n, v) in LOW:
            extra["DFIntDebugFRMQualityLevelOverride"] = 3          # the highest level without shadows and effects
        elif (n, v) in NO_GRASS:
            extra |= {"FIntFRMMaxGrassDistance": 0, "FIntFRMMinGrassDistance": 0}
        elif n == "DebugTextureManagerSkipMips" and isinstance(v, int) and v > 0 or (n, v) == ("TerrainArraySliceSize", 0):
            extra |= {"DFFlagTextureQualityOverrideEnabled": True, "DFIntTextureQualityOverride": 0}
        else:
            left.append(k)
    return works, {k: v for k, v in extra.items() if k not in works}, fps, left


# --------------------------------------------------------------- what people paste
def _table(d):
    """Flags out of the shapes other launchers use: a plain table, {"flags": table}, or a list of {name, value, enabled}."""
    if isinstance(d, dict) and isinstance(d.get("flags"), (dict, list)):
        d = d["flags"]
    if isinstance(d, list):
        d = {str(f["name"]): f["value"] for f in d if isinstance(f, dict) and "name" in f and f.get("value") is not None and f.get("enabled", True)}
    ff.check(d)
    return d


def read_text(text):
    """Flags from JSON, a share code, or lines such as `FFlagX = True`. Raises ValueError when there are none."""
    text = text.strip()
    if len(text) > ff.MAX_FILE:
        raise ValueError(T("The file is too large"))
    if text[:1] in "{[":
        flags = _table(ff.parse(text, strict=False))
    else:
        try:
            raw = base64.b64decode("".join(text.split()), validate=True)
            z = zlib.decompressobj()
            try:
                raw = z.decompress(raw, ff.MAX_FILE)          # never more, whatever the code claims to hold
            except zlib.error:
                pass
            flags = _table(ff.parse(raw.decode("utf-8"), strict=False))
        except (binascii.Error, UnicodeDecodeError, ValueError):
            flags = dict(re.findall(r"""^[\s"']*([A-Za-z]\w{4,120})["']?\s*[:=]\s*["']?([^"',\n]*?)["',;\s]*$""", text, re.M))
            flags = {k: v for k, v in flags.items() if v and state(right_name(k)) != "none" or ff.FLAG_NAME.fullmatch(k)}
    if not flags:
        raise ValueError(T("No flags were found in this text."))
    return flags


def share(flags):
    """One line that read_text understands, small enough for a chat."""
    return base64.b64encode(zlib.compress(json.dumps({"flags": flags}, separators=(",", ":")).encode(), 9)).decode()


# --------------------------------------------------------------- earlier sets
def _past():
    return data_dir() / "flag-history.json"


def earlier():
    """[{time, flags}], newest first"""
    try:
        rows = json.loads(_past().read_text("utf-8"))
        return [r for r in rows if isinstance(r.get("time"), (int, float)) and isinstance(r.get("flags"), dict)]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def remember(flags):
    """Keep a set that is about to be replaced. Losing this list must never stop the change itself."""
    rows = [r for r in earlier() if r["flags"] != flags]
    if flags:
        try:
            write_json(_past(), [{"time": int(time.time()), "flags": flags}, *rows][:KEEP])
        except OSError as e:
            log.warning("flag history: %s", e)
