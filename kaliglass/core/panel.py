"""Splits the user's own XFCE top panel into floating groups, and puts it back exactly.

The original panel stays untouched in XFCE's settings. Three extra panels borrow its plugins, and the list
of active panels points at them instead. Undoing it is pointing that list back.
"""
import json
import os
import re
import shutil
import subprocess
import time

import psutil

from .util import config_home, data_dir, log, run, write_atomic, write_json

T = lambda s: s
CH = "xfce4-panel"
LEFT, CENTER, RIGHT = 101, 102, 103
SNAP = {LEFT: 6, CENTER: 9, RIGHT: 2}          # xfce4-panel's numbers for top left, top center, top right
HEIGHT = 42
TOP = 4           # gap between the screen edge and the glass
PADS = {LEFT: (9101, 9102), RIGHT: (9103, 9104)}      # empty separators that keep the ends off the screen edge
SHADOW = "/general/show_dock_shadow"


def _gtk():
    return config_home() / "gtk-3.0"


IMPORT = '@import url("kali-glass-panel.css"); /* KALI GLASS panel, removed when you turn it off */\n'


def write_css(ink):
    """GTK reads the user's gtk.css over any theme, so the panel looks right with whichever theme is set."""
    halo = "rgba(0,0,0,.55)" if ink == "#ffffff" else "rgba(255,255,255,.6)"
    soft, strong = (("rgba(255,255,255,.16)", "rgba(255,255,255,.30)") if ink == "#ffffff" else ("rgba(0,0,0,.10)", "rgba(0,0,0,.20)"))
    write_atomic(_gtk() / "kali-glass-panel.css", f"""/* ink {ink} */
.xfce4-panel.background {{ background: transparent; border: none; box-shadow: none; }}
.xfce4-panel, .xfce4-panel label, .xfce4-panel button {{ color: {ink}; text-shadow: 0 1px 2px {halo}; -gtk-icon-shadow: none; }}
.xfce4-panel button, .xfce4-panel button:backdrop {{
  margin: 0; padding: 0 5px; min-height: 0; border: solid transparent; border-width: 8px 1px 4px 1px;
  border-radius: 19px; background: transparent; background-clip: padding-box; box-shadow: none; outline: none;
}}
.xfce4-panel button:hover {{ background: {soft}; background-clip: padding-box; }}
.xfce4-panel button:checked, .xfce4-panel button:active {{ background: {strong}; background-clip: padding-box; }}
.xfce4-panel wnck-pager {{ background: transparent; color: {ink}; }}
.xfce4-panel wnck-pager:selected {{ background: {strong}; }}
.xfce4-panel frame, .xfce4-panel frame > border {{ background: transparent; border-color: transparent; }}
""")
    css = _gtk() / "gtk.css"
    old = css.read_text("utf-8") if css.exists() else ""
    if "kali-glass-panel.css" not in old:
        write_atomic(css, IMPORT + old)


def current_ink():
    try:
        return re.search(r"ink (#\w+)", (_gtk() / "kali-glass-panel.css").read_text("utf-8"))[1]
    except (OSError, TypeError):
        return None


def drop_css():
    css = _gtk() / "gtk.css"
    if css.exists():
        old = css.read_text("utf-8")
        new = "".join(line for line in old.splitlines(True) if "kali-glass-panel.css" not in line)
        if new.strip():
            write_atomic(css, new) if new != old else None
        elif "kali-glass-panel.css" in old:
            css.unlink()                       # it held nothing but our line
    (_gtk() / "kali-glass-panel.css").unlink(missing_ok=True)


def note_file():
    return data_dir() / "panel-before-glass.json"


def _texts(prop):
    ok, out = run("xfconf-query", "-c", CH, "-p", prop)
    return [v for v in out.splitlines()[2:] if v] if ok and out.startswith("Value is an array") else []


def _array(prop):
    return [int(v) for v in _texts(prop) if v.strip().isdigit()]


def _get(prop):
    ok, out = run("xfconf-query", "-c", CH, "-p", prop)
    return out if ok else None


def _set(prop, kind, value):
    return run("xfconf-query", "-c", CH, "-p", prop, "-n", "-t", kind, "-s", str(value))


def _set_ints(prop, values):
    args = [a for v in values for a in ("-t", "int", "-s", str(v))]
    return run("xfconf-query", "-c", CH, "-p", prop, "-n", "-a", *args)


def is_split():
    return LEFT in _array("/panels")


def groups(plugins):
    """[(id, type, expands)] -> (left, center, right). The window list and the clock go to the middle."""
    kinds = [k for _, k, _ in plugins]
    cut = next((i for i, (_, k, e) in enumerate(plugins) if k in ("tasklist", "windowmenu") or k == "separator" and e), None)
    if cut is None:
        cut = next((i for i, k in enumerate(kinds) if k in ("clock", "datetime")), len(plugins) // 2)
    middle = [i for i, k, _ in plugins if k in ("tasklist", "windowmenu", "clock", "datetime")]
    left = [i for i, _, _ in plugins[:cut] if i not in middle]
    right = [i for i, _, _ in plugins[cut:] if i not in middle]
    return left, middle, right


def hidden():
    """The kinds of buttons the present split left out, or None when it does not say."""
    try:
        return json.loads(note_file().read_text("utf-8")).get("hidden")
    except (OSError, ValueError, AttributeError):
        return None


def trim(members, plugins, hide):
    """Without the hidden kinds, and without lines that would now stand at an end or next to another line."""
    kind, out = {i: k for i, k, _ in plugins}, []
    for i in members:
        if kind[i] not in hide and not (kind[i] == "separator" and (not out or kind[out[-1]] == "separator")):
            out.append(i)
    return out[:-1] if out and kind[out[-1]] == "separator" else out


def _top_panel():
    """The panel along the top edge that holds the most."""
    best = None
    for p in _array("/panels"):
        pos = re.match(r"p=(\d+);", _get(f"/panels/panel-{p}/position") or "")
        n = len(_array(f"/panels/panel-{p}/plugin-ids"))
        if pos and int(pos[1]) in (2, 6, 9, 11) and (best is None or n > best[1]):
            best = p, n
    return best[0] if best else None


def _running():
    return [p for p in psutil.process_iter(["name", "status", "uids"])
            if p.info["name"] == "xfce4-panel" and p.info["status"] != psutil.STATUS_ZOMBIE and p.info["uids"] and p.info["uids"].real == os.getuid()]


def quit_panel():
    """Waits until it is gone: a new panel that meets the old one gives up at once."""
    if not _running():          # --quit would put an error window on the screen and wait for a click
        return
    run("xfce4-panel", "--quit", timeout=8)
    for _ in range(30):
        time.sleep(.1)
        if not _running():
            break


def restart_panel():
    """xfce4-panel reads its layout only when it starts."""
    quit_panel()
    subprocess.Popen(["xfce4-panel", "--disable-wm-check"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def split(ink="#ffffff", hide=()):
    """`hide`: kinds of buttons the glass shell shows in its own way. They stay in the old panel and come back with it."""
    if is_split():
        if hidden() == sorted(hide):
            return True, ""
        ink = current_ink() or ink                   # split by an older version, or for other parts: begin again from the user's own panel
        ok, why = undo()
        if not ok:
            return ok, why
    top = _top_panel()
    if top is None:
        return False, T("No XFCE panel was found along the top edge.")
    ids = _array(f"/panels/panel-{top}/plugin-ids")
    plugins = [(i, _get(f"/plugins/plugin-{i}"), _get(f"/plugins/plugin-{i}/expand") == "true") for i in ids]
    left, middle, right = groups(plugins)
    if "clock" in hide:                          # the island takes the middle
        left, middle = left + middle, []
    parts = {pid: trim(m, plugins, hide) for pid, m in ((LEFT, left), (CENTER, middle), (RIGHT, right))}
    active = _array("/panels")
    # names on window buttons and tiny desktop pictures do not fit into a pill
    tweaks = {f"/plugins/plugin-{i}/{'show-labels' if k == 'tasklist' else 'miniature-view'}": None for i, k, _ in plugins if k in ("tasklist", "pager")}
    tweaks = {p: _get(p) for p in tweaks}
    # the panel throws away launchers whose files it cannot read, so keep a full copy of them
    launchers = {f"/plugins/plugin-{i}/items": _texts(f"/plugins/plugin-{i}/items") for i, k, _ in plugins if k == "launcher"}
    copy = data_dir() / "panel-files"
    shutil.rmtree(copy, ignore_errors=True)
    if (config_home() / "xfce4/panel").is_dir():
        shutil.copytree(config_home() / "xfce4/panel", copy, symlinks=True)
    ok, shadow = run("xfconf-query", "-c", "xfwm4", "-p", SHADOW)
    write_json(note_file(), {"panels": active, "top": top, "tweaks": tweaks, "launchers": launchers, "shadow": shadow if ok else None, "hidden": sorted(hide)})      # written before anything changes
    run("xfconf-query", "-c", "xfwm4", "-p", SHADOW, "-n", "-t", "bool", "-s", "false")
    for pad in PADS[LEFT] + PADS[RIGHT]:
        _set(f"/plugins/plugin-{pad}", "string", "separator")
        _set(f"/plugins/plugin-{pad}/style", "uint", 0)
    write_css(ink)
    for pid, members in parts.items():
        if not members:
            continue
        b = f"/panels/panel-{pid}/"
        for prop, kind, v in (("position", "string", f"p={SNAP[pid]};x=0;y=0"), ("position-locked", "bool", "true"), ("length", "uint", 1), ("length-adjust", "bool", "true"),
                              ("size", "uint", HEIGHT), ("icon-size", "uint", 20), ("background-style", "uint", 1)):
            ok, why = _set(b + prop, kind, v)
            if not ok:
                undo(restart=False)
                return False, why
        run("xfconf-query", "-c", CH, "-p", b + "background-rgba", "-n", "-a", *["-t", "double", "-s", "0"] * 4)
        pads = list(PADS.get(pid, ()))
        _set_ints(b + "plugin-ids", pads + members if pid == LEFT else members + pads)
    for prop in tweaks:
        _set(prop, "bool", "false")
    new = [p for p in active if p != top] + [p for p, m in parts.items() if m]
    ok, why = _set_ints("/panels", new)
    if not ok:
        undo(restart=False)
        return False, why
    restart_panel()
    log.info("panel %s split into %s", top, parts)
    return True, ""


def undo(restart=True):
    """Back to the panel as it was. Safe to call at any time."""
    try:
        note = json.loads(note_file().read_text("utf-8"))
        before = [int(p) for p in note["panels"]]
    except (OSError, ValueError, KeyError, TypeError):
        if not is_split():
            return True, ""
        # the note is gone, but the old panel itself is still in XFCE's settings, only not listed
        ok, out = run("xfconf-query", "-c", CH, "-l")
        note, before = {}, sorted({int(n) for n in re.findall(r"^/panels/panel-(\d+)/plugin-ids$", out, re.M) if int(n) < 100})
        if not before:
            return False, T("The note about your old panel is missing. Use Backup, Restore.")
    if restart:                                      # first, because it writes its layout when it stops
        quit_panel()
    ok, why = _set_ints("/panels", before)
    if not ok:
        if restart:
            restart_panel()
        return ok, why
    for pid in (LEFT, CENTER, RIGHT):
        run("xfconf-query", "-c", CH, "-p", f"/panels/panel-{pid}", "-r", "-R")
    for p, v in note.get("tweaks", {}).items():
        run("xfconf-query", "-c", CH, "-p", p, "-r") if v is None else _set(p, "bool", v)
    for p, items in note.get("launchers", {}).items():
        if items and not _texts(p):
            log.warning("panel lost the launchers in %s, putting them back", p)
            for f in (data_dir() / "panel-files").rglob("*.desktop"):
                there = config_home() / "xfce4/panel" / f.relative_to(data_dir() / "panel-files")
                if not there.exists():
                    write_atomic(there, f.read_bytes())
            run("xfconf-query", "-c", CH, "-p", p, "-n", "-a", *[a for v in items for a in ("-t", "string", "-s", v)])
    for pad in PADS[LEFT] + PADS[RIGHT]:
        run("xfconf-query", "-c", CH, "-p", f"/plugins/plugin-{pad}", "-r", "-R")
    drop_css()
    if note.get("shadow") in ("true", "false"):
        run("xfconf-query", "-c", "xfwm4", "-p", SHADOW, "-s", note["shadow"])
    if restart:
        restart_panel()
    note_file().unlink(missing_ok=True)
    return True, ""
