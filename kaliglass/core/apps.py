"""Installed applications, matched to their windows."""
import re
import shutil
import subprocess
from pathlib import Path

from .perf import _entry
from .util import data_home, home

PINS = (("thunar",), ("qterminal", "xfce4-terminal"), ("firefox-esr", "firefox"), ("org.vinegarhq.Sober",), ("kali-glass",))


def folders():
    return [data_home() / "applications", data_home() / "flatpak/exports/share/applications", Path("/var/lib/flatpak/exports/share/applications"),
            Path("/usr/local/share/applications"), Path("/usr/share/applications")]


def installed():
    """{id: {id, name, icon, path, keys}}; the user's own entries win over the system's."""
    out = {}
    for folder in folders():
        for f in sorted(folder.glob("*.desktop")) if folder.is_dir() else ():
            if f.stem in out:
                continue
            e = _entry(f)
            if e.get("Type", "Application") != "Application" or not e.get("Exec"):
                continue
            words = [w for w in e["Exec"].replace('"', "").split() if "=" not in w and w != "env"]
            keys = {f.stem.lower(), f.stem.lower().rsplit(".", 1)[-1], e.get("StartupWMClass", "").lower(), Path(words[0]).name.lower() if words else ""}
            out[f.stem] = {"id": f.stem, "name": e.get("Name", f.stem), "icon": e.get("Icon", ""), "path": str(f), "keys": keys - {"", "flatpak", "sh", "bash", "python3"},
                           "shown": e.get("NoDisplay", "").lower() != "true"}
    return out


def match(classes, apps):
    """The app a window belongs to, or None. Visible entries are preferred."""
    names = [c.lower() for c in classes]
    for test in (lambda a: any(n in a["keys"] for n in names), lambda a: any(n.rsplit(".", 1)[-1] in a["keys"] for n in names)):
        hits = [a for a in apps.values() if test(a)]
        if hits:
            return max(hits, key=lambda a: (a["shown"], a["id"].lower() in names))
    return None


def default_pins(apps):
    return [i for group in PINS for i in group[:] if i in apps and i == next((g for g in group if g in apps), None)]


def launch(app):
    if shutil.which("gio"):
        cmd = ["gio", "launch", app["path"]]
    else:
        cmd = ["gtk-launch", app["id"]]
    subprocess.Popen(cmd, cwd=str(home()), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def icon_name(app):
    return re.sub(r"\.(png|svg|xpm)$", "", app["icon"]) if not app["icon"].startswith("/") else app["icon"]
