"""Runs against a real, running XFCE session. It changes that desktop and puts it back.

    KALIGLASS_LIVE=1 python3 -m pytest tests/test_live_xfce.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

import pytest
from conftest import LIVE, pump

pytestmark = pytest.mark.skipif(not LIVE or not shutil.which("xfconf-query") or not os.environ.get("DISPLAY"), reason="needs KALIGLASS_LIVE=1 inside XFCE")

from kaliglass.core import backup, desktop, effects, themes, wallpaper  # noqa: E402


def xq(channel, prop):
    return subprocess.run(["xfconf-query", "-c", channel, "-p", prop], capture_output=True, text=True).stdout.strip()


@pytest.fixture
def be(tmp_path, monkeypatch, app):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    b = desktop.detect()
    assert b.id == "xfce"
    bid = backup.create(b, "test")
    before = b.snapshot(), b.wallpaper_state()
    yield b
    assert backup.restore(b, bid) == []
    assert (b.snapshot(), b.wallpaper_state()) == before


def test_every_setting_reaches_xfce(be):
    for s in be.settings:
        now = be.get(s.key)
        if s.kind == "bool":
            new = not (s.default if now is None else now)
        elif s.kind == "int":
            new = s.lo + 1 if now != s.lo + 1 else s.lo + 2
        elif s.kind == "choice":
            new = next((v for v, _ in s.options() if v != now), None)
        else:
            new = "Readex Pro 11"
        if new is None:
            continue
        assert be.set(s.key, new) == (True, ""), s.key
        raw = xq(*s.key.split(":", 1))
        assert raw == (str(new).lower() if s.kind == "bool" else str(new)), s.key


def test_theme_and_wallpaper(be):
    from PySide6.QtGui import QGuiApplication
    names = [s.name() for s in QGuiApplication.screens()]
    t = themes.load_all()["aurora"]
    assert be.apply_theme(t, ["widgets", "frames", "panel"]) == []
    assert xq("xsettings", "/Net/ThemeName") == xq("xfwm4", "/general/theme") == "KaliGlass-aurora"
    assert be.apply_theme(t, ["widgets", "frames"]) == []       # twice in a row must work too
    assert xq("xsettings", "/Net/ThemeName") == "KaliGlass-aurora"
    pic = wallpaper.export(t, 800, 500, "aurora", 1)
    assert be.set_wallpaper(str(pic), "zoom", names) == (True, "")
    paths = [v for k, v in be.wallpaper_state().items() if k.endswith("last-image")]
    assert paths and set(paths) == {str(pic)}
    pic.unlink()


def test_change_through_the_window(be, app):
    from kaliglass.ui.glass import D
    from kaliglass.ui.window import Context, Window
    app.setStyleSheet(D.qss())
    w = Window(Context())
    w.show()
    p = w.open("windows")
    key = "xfwm4:/general/workspace_count"
    p.rows[key].w.n.setValue(7)
    assert pump(lambda: xq("xfwm4", "/general/workspace_count") == "7", 5)
    assert any(b["reason"].startswith("Before the first change") for b in backup.entries())
    # another program changes it: the page shows the real value when opened again
    subprocess.run(["xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_count", "-s", "3"], check=True)
    w.open("themes")
    w.open("windows")
    assert p.rows[key].w.value() == 3
    w.close()
    w.deleteLater()
    pump(seconds=.2)


@pytest.mark.skipif(not shutil.which("picom"), reason="picom is not installed")
def test_picom_takes_over_and_hands_back(be):
    assert effects.problem(be) == ""
    assert effects.start(be, {"blur": 4, "radius": 12, "inactive": 90, "shadow": 30}) == (True, "")
    assert len(effects.ours()) == 1 and xq("xfwm4", "/general/use_compositing") == "false"
    assert effects.start(be, {"blur": 0}) == (True, "") and len(effects.ours()) == 1
    log = re.sub(r"\x1b\[[0-9;]*m", "", (effects.config_dir() / "picom.log").read_text())
    assert not re.search(r"FATAL|deprecat|unrecogni|parse", log, re.I), log
    assert effects.stop(be)[0]
    time.sleep(.3)
    assert desktop.compositor_running() and not effects.ours() and xq("xfwm4", "/general/use_compositing") == "true"


def _dock_height(win):
    """Height of the part of the dock that can be seen and clicked."""
    out = subprocess.run(["xwininfo", "-shape", "-id", str(win)], capture_output=True, text=True).stdout
    m = re.search(r"Window shape extents:\s+\d+x(\d+)", out)
    return int(m[1]) if m else 0


def test_glass_shell_and_way_back(be, monkeypatch):
    from kaliglass.core import panel, shellctl
    from kaliglass.core.x11 import X
    monkeypatch.delenv("XDG_CONFIG_HOME")          # the panel reads its launchers from there
    items = lambda: {p: panel._texts(p) for p in (f"/plugins/plugin-{i}/items" for i in ids())}
    # the panel's own settings, minus defaults that plugins write by themselves
    dump = lambda: {k: v for k, v in (ln.split(None, 1) for ln in subprocess.run(["xfconf-query", "-c", "xfce4-panel", "-lv"], capture_output=True, text=True).stdout.splitlines() if len(ln.split(None, 1)) == 2)
                    if k.startswith("/panels") or k.count("/") == 2}
    ids = lambda: panel._array("/panels/panel-1/plugin-ids")
    before, had, starters = dump(), ids(), items()
    assert any(starters.values())
    shellctl.save(**shellctl.DEFAULTS)
    assert shellctl.start(be) == (True, "")
    try:
        assert panel.is_split() and len(shellctl.processes()) == 1
        assert shellctl.start(be) == (True, "") and len(shellctl.processes()) == 1       # twice is harmless
        kept = [i for p in (101, 102, 103) for i in panel._array(f"/panels/panel-{p}/plugin-ids") if i < 9000]
        gone = {panel._get(f"/plugins/plugin-{i}") for i in set(had) - set(kept)}
        assert set(kept) < set(had) and {"clock", "tasklist"} <= gone <= {"clock", "tasklist", "cpugraph", "separator"}       # the shell shows these itself
        x = X()
        want = {"KALI GLASS panel", "KALI GLASS dock", "KALI GLASS vitals", "KALI GLASS island"}
        assert pump(lambda: want <= {w["title"] for w in x.windows()}, 15)
        dock = next(w for w in x.windows() if w["title"] == "KALI GLASS dock")
        room = lambda: x.prop(dock["id"], "_NET_WM_STRUT_PARTIAL")[3]
        assert room() == 0                                     # it hides in apps, so they get the whole height
        seen = lambda: _dock_height(dock["id"]) > 40
        assert pump(seen, 5)
        app_ = subprocess.Popen([sys.executable, "-c", "from PySide6.QtWidgets import *\na=QApplication(['mine'])\nw=QLabel('mine');w.resize(300,200);w.show()\na.exec()"], stderr=subprocess.DEVNULL)
        try:
            assert pump(lambda: _dock_height(dock["id"]) <= 2, 12)
        finally:
            app_.kill()
        assert pump(seen, 8)
        shellctl.save(tuck=False)
        assert pump(lambda: room() > 40, 8)
        shellctl.save(tuck=True)
        kind = lambda: {panel._get(f"/plugins/plugin-{i}") for p in (101, 102, 103) for i in panel._array(f"/panels/panel-{p}/plugin-ids")}
        assert not {"clock", "tasklist"} & kind()
        note = json.loads(panel.note_file().read_text())
        del note["hidden"]                                                          # as an older version left it
        panel.note_file().write_text(json.dumps(note))
        assert shellctl.set_part("island", False) == (True, "") and "clock" in kind() and "tasklist" not in kind()
        shellctl.save(dock=False)
        assert pump(lambda: "KALI GLASS dock" not in {w["title"] for w in x.windows()}, 8)
        x.close()
    finally:
        shellctl.save(dock=True, island=True)
        assert shellctl.stop() == (True, "")
    assert not shellctl.processes() and dump() == before and ids() == had and items() == starters
    time.sleep(3)
    assert items() == starters       # and the panel that is running again agrees


def test_refresh_rate_is_real_and_remembered(be):
    from kaliglass.core import display
    s = display.screens()[0][0]
    old, fast = s["current"], max(s["modes"], key=lambda m: m[2])
    try:
        assert display.apply(s["name"], fast) == (True, "")
        now = display.screens()[0][0]["current"]
        assert now[:2] == fast[:2] and abs(now[2] - fast[2]) < .01
        assert display.remember(s["name"], fast, s["rect"], True)[0]
        display.apply(s["name"], old)
        subprocess.run(["pkill", "-x", "xfsettingsd"])               # what happens at the next login
        time.sleep(1)
        subprocess.Popen(["xfsettingsd"], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert pump(lambda: abs(display.screens()[0][0]["current"][2] - fast[2]) < .01, 8)
    finally:
        display.apply(s["name"], old)
        display.mend_desktop()
        assert pump(display.painter_running, 5)
        subprocess.run(["xfconf-query", "-c", "displays", "-p", "/Default", "-r", "-R"])


def test_roblox_window_goes_full_screen(be):
    from kaliglass.core import roblox
    from kaliglass.core.x11 import X
    code = "import sys\nfrom PySide6.QtWidgets import *\na=QApplication(['sober'])\nw=QLabel('game');w.resize(500,300);w.show()\na.exec()"
    import sys
    p = subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.DEVNULL)
    try:
        x = X()
        assert pump(lambda: roblox.windows(x), 10)
        assert roblox.toggle_fullscreen() is True
        assert pump(lambda: roblox.windows(x)[0]["fullscreen"], 5)
        time.sleep(.5)
        assert x.rect(roblox.windows(x)[0]["id"])[2:] == tuple(x.rect(x.root)[2:])
        assert roblox.toggle_fullscreen() is False
        assert pump(lambda: not roblox.windows(x)[0]["fullscreen"], 5)
        x.close()
    finally:
        p.kill()
        p.wait()
    with pytest.raises(ValueError):
        roblox.toggle_fullscreen()
