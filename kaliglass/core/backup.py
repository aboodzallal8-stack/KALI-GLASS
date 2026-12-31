"""Backups of everything the app can change: desktop settings, wallpaper, Roblox flags and its own files."""
import io
import json
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import fastflags, themes
from .util import config_dir, data_dir, log, write_atomic, write_json

T = lambda s: s
ID = re.compile(r"\d{8}-\d{6}-\d+")


def root():
    return data_dir() / "backups"


def _files():
    """Logical name -> real path. A backup can only ever write to these places."""
    return {"sober": fastflags.SoberTarget().path, "app": config_dir() / "settings.json"}


def _folders():
    return {"themes": themes.user_dir(), "flag-presets": fastflags.presets_dir()}


def _new_dir(when):
    """Folder names sort by time, down to the microsecond, and are never used twice."""
    us = int(when * 1_000_000)
    while True:
        d = root() / f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(us // 1_000_000))}-{us % 1_000_000:06d}"
        if not d.exists():
            return d
        us += 1


def create(backend, reason, auto=False, keep=15):
    now = time.time()
    d = _new_dir(now)
    d.mkdir(parents=True)
    man = {"version": 1, "created": now, "reason": reason, "auto": auto, "desktop": backend.id, "desktop_name": backend.name,
           "settings": backend.snapshot(), "wallpaper": backend.wallpaper_state(), "files": []}
    for name, path in _files().items():
        if path.is_file():
            shutil.copyfile(path, d / name)
            man["files"].append(name)
    for name, folder in _folders().items():
        for f in folder.glob("*.json") if folder.is_dir() else ():
            (d / name).mkdir(exist_ok=True)
            shutil.copyfile(f, d / name / f.name)
    write_json(d / "manifest.json", man)     # written last: a folder without it is not a backup
    log.info("backup %s: %s", d.name, reason)
    if auto:
        autos = [b for b in entries() if b["auto"]]
        for old in autos[max(1, keep - 1):-1]:      # the very first one shows the desktop before the app, so it always stays
            delete(old["id"])
    return d.name


def entries():
    out = []
    for d in sorted(root().iterdir(), reverse=True) if root().is_dir() else ():
        try:
            m = json.loads((d / "manifest.json").read_text("utf-8"))
            out.append({**_checked(m), "id": d.name})
        except (OSError, ValueError) as e:
            log.warning("skipping backup %s: %s", d.name, e)
    return out


def _checked(m):
    ok = isinstance(m, dict) and all(isinstance(m.get(k), t) for k, t in (
        ("created", (int, float)), ("reason", str), ("auto", bool), ("desktop", str), ("settings", dict), ("wallpaper", dict), ("files", list)))
    if not ok:
        raise ValueError(T("This is not a KALI GLASS backup"))
    return m


def _dir(bid):
    if not ID.fullmatch(bid):
        raise ValueError("bad backup id")
    return root() / bid


def restore(backend, bid, desktop=True, flags=True, app=True, keep=15):
    """Put things back. The present state is backed up first. Returns a list of problems."""
    d = _dir(bid)
    man = _checked(json.loads((d / "manifest.json").read_text("utf-8")))
    # room for one more: making this safety copy must never push out the backup being restored
    create(backend, T("Before restoring a backup"), auto=True, keep=max(keep, 2 + sum(b["auto"] for b in entries())))
    bad = []
    if desktop:
        if man["desktop"] == backend.id and backend.usable:
            bad += backend.restore(man["settings"])
            bad += backend.restore_wallpaper(man["wallpaper"])
        elif man["desktop"] != "none":
            bad.append(T("The desktop settings were made on a different desktop and were left out."))
    paths = _files()
    if flags and "sober" in man["files"] and (d / "sober").is_file():
        try:
            fastflags.parse((d / "sober").read_text("utf-8"), strict=False)
            write_atomic(paths["sober"], (d / "sober").read_bytes())
        except (OSError, ValueError) as e:
            bad.append(f"Sober: {e}")
    if app:
        try:
            if (d / "app").is_file():
                json.loads((d / "app").read_text("utf-8"))
                write_atomic(paths["app"], (d / "app").read_bytes())
            for name, folder in _folders().items():    # adds back what is missing or changed, removes nothing
                for f in (d / name).glob("*.json") if (d / name).is_dir() else ():
                    write_atomic(folder / f.name, f.read_bytes())
        except (OSError, ValueError) as e:
            bad.append(str(e))
    log.info("restored %s, problems: %s", bid, bad)
    return bad


def delete(bid):
    shutil.rmtree(_dir(bid))


def export(bid, dest):
    d, buf = _dir(bid), io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(d.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(d).as_posix())
    write_atomic(Path(dest), buf.getvalue())


def import_zip(src):
    """Take in an exported backup. Only expected file names are unpacked."""
    ok = re.compile(r"manifest\.json|sober|app|(?:themes|flag-presets)/[\w-]+\.json")
    try:
        with zipfile.ZipFile(src) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > 500 or sum(i.file_size for i in infos) > 20_000_000 or not all(ok.fullmatch(i.filename) for i in infos):
                raise ValueError(T("This is not a KALI GLASS backup"))
            data = {i.filename: z.read(i) for i in infos}
        man = _checked(json.loads(data.pop("manifest.json")))
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(T("This is not a KALI GLASS backup")) from None
    man["auto"] = False
    try:
        d = _new_dir(man["created"])
    except (ValueError, OverflowError, OSError):
        raise ValueError(T("This is not a KALI GLASS backup")) from None
    for name, raw in data.items():
        write_atomic(d / name, raw)
    write_json(d / "manifest.json", man)
    return d.name
