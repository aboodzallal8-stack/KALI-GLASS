"""Updates from GitHub without root: a newer copy goes into the user's own folder, is tried out, and is used from the next start."""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from .. import __version__
from .util import data_dir, log, write_json

T = lambda s: s
REPO = "aboodzallal8-stack/KALI-GLASS"
BASE = f"https://raw.githubusercontent.com/{REPO}/main/release/"
MAX = 60_000_000


def number(v):
    return tuple(int(x) for x in v.split(".")) if isinstance(v, str) and re.fullmatch(r"\d+(\.\d+){1,3}", v) else ()


def pointer():
    return data_dir() / "update.json"


def installed():
    """(version, folder) of the copy fetched earlier, when it is newer than this one and complete."""
    try:
        d = json.loads(pointer().read_text("utf-8"))
        folder = data_dir() / f"app-{d['version']}"
        if number(d["version"]) > number(__version__) and (folder / "kaliglass/__main__.py").is_file():
            return d["version"], folder
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def hand_over(argv):
    """Continue as the newer copy, if there is one. Returns only when there is not."""
    new = installed()
    if new:
        os.chdir(new[1])           # -m looks in the current folder first
        os.execve(sys.executable, [sys.executable, "-B", "-m", "kaliglass", *argv], {**os.environ, "KALIGLASS_COPY": new[0]})


def _get(name, limit=MAX):
    req = urllib.request.Request(BASE + name, headers={"User-Agent": f"KaliGlass/{__version__}", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise OSError(T("The GitHub project cannot be read. It may still be private.") if e.code in (401, 403, 404) else str(e)) from None
    if len(data) > limit:
        raise OSError(T("The update is larger than expected"))
    return data


def latest():
    d = json.loads(_get("version.json", 20_000))
    if not isinstance(d, dict) or not number(d.get("version")) or not re.fullmatch(r"[0-9a-f]{64}", str(d.get("sha256"))):
        raise ValueError(T("The update information is damaged"))
    if not re.fullmatch(r"kali-glass-app[\w.-]*\.zip", str(d.get("file", "kali-glass-app.zip"))):
        raise ValueError(T("The update information is damaged"))
    return d


def have():
    """The newest version on this computer."""
    new = installed()
    return new[0] if new else __version__


def fetch(info):
    """Download, verify, unpack beside the old copy, start it once as a test, then switch."""
    v = info["version"]
    raw = _get(info.get("file") or "kali-glass-app.zip")        # a name of its own per version: GitHub keeps handing out an old file for minutes
    if hashlib.sha256(raw).hexdigest() != info["sha256"]:
        raise OSError(T("The download is damaged. Try again later."))
    folder, tmp = data_dir() / f"app-{v}", data_dir() / f"app-{v}.new"
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for i in z.infolist():
            if not re.fullmatch(r"kaliglass/(?:[\w.-]+/)*[\w.-]*", i.filename) or ".." in i.filename or i.file_size > MAX:
                raise OSError(T("The update holds unexpected files"))
        z.extractall(tmp)
    env = {**os.environ, "KALIGLASS_COPY": v}
    p = subprocess.run([sys.executable, "-B", "-m", "kaliglass", "--check"], cwd=tmp, env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    if p.returncode or v not in p.stdout:
        log.error("update %s failed its test: %s", v, p.stderr[-1500:])
        shutil.rmtree(tmp, ignore_errors=True)
        raise OSError(T("The new version does not start on this computer, so the present one stays."))
    shutil.rmtree(folder, ignore_errors=True)
    tmp.rename(folder)
    old = installed()
    write_json(pointer(), {"version": v})
    keep = {folder, Path(old[1]) if old else folder}
    for d in data_dir().glob("app-*"):
        if d not in keep:
            shutil.rmtree(d, ignore_errors=True)
    log.info("updated to %s", v)
    return v


def auto():
    """Look and fetch in one go. Returns the new version or None."""
    info = latest()
    return fetch(info) if number(info["version"]) > number(have()) else None
