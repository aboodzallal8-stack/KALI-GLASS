"""Flag sets other people publish on GitHub. They are fetched when asked for; none is part of this app."""
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, unquote

from .. import __version__
from . import library
from .util import log

T = lambda s: s
RAW = "https://raw.githubusercontent.com/"
SETS = (("dyokism/sober-fastflags", "presets/max-fidelity.json", T("Best looks")), ("dyokism/sober-fastflags", "presets/balanced.json", T("Balanced")), ("dyokism/sober-fastflags", "presets/low-end.json", T("Weak computers")),
        ("ThunderBoltCODMYT/My-JSON-for-Roblox-Rivals", "BetterFPS.json", T("More FPS")), ("ThunderBoltCODMYT/My-JSON-for-Roblox-Rivals", "RobloxRivalsFFlags.json", T("RIVALS")),
        ("Dantezz025/Roblox-Fast-Flags", "README.md#Boost FPS (Comfort To Play)", T("Smooth play")), ("Dantezz025/Roblox-Fast-Flags", "README.md#Absoulutely kills your game graphics", T("Lowest graphics")))


def _read(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": f"KaliGlass/{__version__}"}), timeout=10) as r:
        return r.read(1_000_000).decode("utf-8-sig", "replace")


def _set(name, repo, flags):
    works, extra, fps, left = library.convert(flags)
    return {"name": name, "repo": repo, "flags": {**extra, **works}, "works": len(works), "extra": len(extra) + bool(fps), "fps": fps, "left": left}


def shelf():
    """The sets this app knows about, as they are today."""
    def one(s):
        try:
            path, _, head = s[1].partition("#")
            text = _read(f"{RAW}{s[0]}/HEAD/{path}")
            return _set(s[2], s[0], dict(blocks(text))[head] if head else library.read_text(text))
        except (OSError, ValueError, KeyError) as e:
            log.info("flag set %s: %s", s[1], e)
    with ThreadPoolExecutor(5) as pool:
        found = [s for s in pool.map(one, SETS) if s]
    if not found:
        raise OSError(T("GitHub could not be reached."))
    return found


def blocks(text):
    """[(heading, flags)] of every set written out in a page. The smallest headings are left out, because lists use them for remarks."""
    out, head = [], ""
    for m in re.finditer(r"^#{1,5}\s+([^\n]+)$|^```\w*\s*\n(\{.*?\})\s*^```", text, re.M | re.S):
        if m[1] and not m[2]:
            head = re.sub(r"[^\w\s().,+-]", "", m[1]).strip()[:60]
            continue
        try:
            out.append((head, library.read_text(m[2])))
        except ValueError:
            pass
    return out


def open_link(link):
    """Every set behind a GitHub link, the one with the most working flags first."""
    m = re.match(r"(?:https?://)?(?:www\.)?github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(?:blob|raw|tree)/([^/?#]+)/?([^?#]*))?(?:[?#].*)?/?$", link.strip()) \
        or re.match(r"https://raw\.githubusercontent\.com/([\w.-]+)/([\w.-]+)/([^/?#]+)/([^?#]+)", link.strip())
    if not m:
        raise ValueError(T("This is not a GitHub link."))
    repo, branch, path = f"{m[1]}/{m[2]}", m[3] or "HEAD", unquote(m[4] or "")
    files = [path] if re.search(r"\.(json|md|txt)$", path, re.I) else []
    if not files:
        try:
            tree = json.loads(_read(f"https://api.github.com/repos/{repo}/git/trees/{quote(branch)}?recursive=1"))["tree"]
            files = [f["path"] for f in tree if f.get("type") == "blob" and f["path"].startswith(path) and re.search(r"(\.json|readme\.md)$", f["path"], re.I) and f.get("size", 0) < 500_000][:40]
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.info("files of %s: %s", repo, e)
            files = ["README.md", "ClientAppSettings.json"]

    def one(f):
        try:
            text = _read(f"{RAW}{repo}/{quote(branch)}/{quote(f)}")
            return [(h or f, d) for h, d in blocks(text)] if f.lower().endswith(".md") else [(f.rsplit("/", 1)[-1].rsplit(".", 1)[0], library.read_text(text))]
        except (OSError, ValueError) as e:
            log.info("%s: %s", f, e)
            return []
    with ThreadPoolExecutor(8) as pool:
        found = [_set(name, repo, flags) for sets in pool.map(one, files) for name, flags in sets]
    if not found:
        raise ValueError(T("No flags were found behind this link."))
    return sorted(found, key=lambda s: -(s["works"] + s["extra"]))[:30]
