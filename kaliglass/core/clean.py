"""Finds files that are safe to delete. Works from a fixed list of places and never follows links."""
import os
import re
import shutil
import time
from pathlib import Path

import psutil

from .util import as_root, config_home, data_home, home, log, run

T = lambda s: s


def _cache():
    v = os.environ.get("XDG_CACHE_HOME", "")
    return Path(v) if v.startswith("/") else home() / ".cache"


def _running(*names):
    return any((p.info["name"] or "").lower().startswith(names) for p in psutil.process_iter(["name"]))


def _size(path):
    """Bytes really used on disk, links not followed."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    total = st.st_blocks * 512
    if os.path.isdir(path) and not os.path.islink(path):
        for folder, dirs, files in os.walk(path, onerror=lambda e: None):
            for n in files + dirs:
                try:
                    total += os.lstat(os.path.join(folder, n)).st_blocks * 512
                except OSError:
                    pass
    return total


def _inside(folder):
    """The contents of a folder; nothing when it is missing or a link to somewhere else."""
    try:
        return [] if folder.is_symlink() else list(folder.iterdir())
    except OSError:
        return []


def _electron():
    """Caches of apps like Discord, except the ones open right now."""
    out = []
    for app in _inside(config_home()):
        if app.is_dir() and not app.is_symlink() and not os.path.lexists(app / "SingletonLock"):
            for n in ("Cache", "Code Cache", "GPUCache", "DawnCache", "DawnWebGPUCache", "DawnGraphiteCache"):
                out += _inside(app / n)
    return out


def _browsers():
    c, out = _cache(), []
    if not _running("firefox"):
        for p in _inside(c / "mozilla/firefox"):
            out += _inside(p / "cache2") + _inside(p / "startupCache")
    for n in ("google-chrome", "chromium", "BraveSoftware/Brave-Browser", "microsoft-edge"):
        if not _running("chrome", "chromium", "brave", "msedge"):
            for p in _inside(c / n):
                out += _inside(p / "Cache") + _inside(p / "Code Cache")
    return out


def _old_logs():
    out = [p for p in (home() / ".xsession-errors.old",) if p.is_file()]
    for folder in (data_home() / "xorg", home() / ".var/app/org.vinegarhq.Sober/data/sober/sober_logs"):
        out += [p for p in _inside(folder) if p.is_file() and (p.suffix == ".old" or time.time() - p.lstat().st_mtime > 7 * 86400)]
    return out


def _half_downloads():
    ok, out = run("xdg-user-dir", "DOWNLOAD")
    folder = Path(out) if ok and out.startswith("/") and Path(out) != home() else home() / "Downloads"          # the home folder itself means: none is set
    return [p for p in _inside(folder) if p.is_file() and p.suffix in (".part", ".crdownload", ".tmp") and time.time() - p.lstat().st_mtime > 3 * 86400]


PLACES = (
    ("thumbs", T("Picture previews"), T("Made again when you open a folder."), True, lambda: _inside(_cache() / "thumbnails")),
    ("browser", T("Browser cache"), T("Copies of web pages. You stay signed in. Browsers that are open are skipped."), True, _browsers),
    ("apps", T("App caches"), T("Temporary files of apps like Discord. Apps that are open are skipped."), True, _electron),
    ("dev", T("Python and Node downloads"), T("Packages kept for reinstalling. Downloaded again when needed."), True,
     lambda: _inside(_cache() / "pip") + _inside(home() / ".npm/_cacache") + _inside(_cache() / "yarn")),
    ("logs", T("Old logs"), T("Log files older than a week."), True, _old_logs),
    ("parts", T("Unfinished downloads"), T("Broken downloads older than three days."), True, _half_downloads),
    ("trash", T("Trash"), T("Everything in your trash. This cannot be undone."), False,
     lambda: _inside(data_home() / "Trash/files") + _inside(data_home() / "Trash/info") + _inside(data_home() / "Trash/expunged")),
)


def scan():
    return [{"id": i, "name": n, "about": a, "on": on, "size": sum(map(_size, find()))} for i, n, a, on, find in PLACES]


def sweep(ids):
    """Delete what the chosen places hold now. Returns (bytes freed, number that could not be removed)."""
    freed, failed = 0, 0
    base = home().resolve()
    for i, _, _, _, find in PLACES:
        if i not in ids:
            continue
        for p in find():
            if base not in p.parent.resolve().parents and p.parent.resolve() != base:
                continue                        # a link led out of the home folder
            n = _size(p)
            try:
                shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
                freed += n
            except OSError as e:
                failed += 1
                log.warning("clean: %s", e)
    log.info("cleaned %s, freed %d bytes, %d failed", ids, freed, failed)
    return freed, failed


# --------------------------------------------------------------- system files, with the user's password
def system_size():
    """(downloaded packages, system journal) in bytes."""
    pk = sum(_size(p) for p in _inside(Path("/var/cache/apt/archives")) if p.suffix == ".deb")
    ok, out = run("journalctl", "--disk-usage")
    m = re.search(r"take up ([\d.]+)([BKMGT])", out) if ok else None
    return pk, int(float(m[1]) * 1024 ** "BKMGT".index(m[2])) if m else 0


def sweep_system():
    """The system asks for the password. Two fixed commands, nothing from user input."""
    return as_root("sh", "-c", "apt-get clean; journalctl --vacuum-time=7d")
