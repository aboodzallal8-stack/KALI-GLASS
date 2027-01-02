"""Drives the real windows offscreen: every page, every button, both languages."""
import json

import pytest
from conftest import pump
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QCheckBox, QComboBox, QLabel, QLineEdit, QSlider, QTableWidget

from kaliglass.core import backup, effects, fastflags as ff, perf, themes
from kaliglass.ui import glass, i18n
from kaliglass.ui.glass import D
from kaliglass.ui.window import PAGES, Context, Window

KEYS = [e[0] for e in PAGES if e]


@pytest.fixture
def make(home, app, monkeypatch):
    import kaliglass.ui.pages.flags as F
    import kaliglass.ui.pages.keep as K
    import kaliglass.ui.pages.look as L
    import kaliglass.ui.pages.system as S
    import kaliglass.ui.pages.more as M
    from kaliglass.core import clean, login, services, shellctl, update
    calls = []
    for mod, name, out in ((clean, "sweep_system", (True, "")), (services, "switch", (True, "")), (update, "auto", None), (shellctl, "start", (True, "")), (shellctl, "stop", (True, "")),
                           (M.live, "find_city", {"city": "Riyadh", "lat": 1.0, "lon": 2.0}), (ff.SoberTarget, "start", None), (login, "install", (True, "")), (login, "remove", (True, "")), (F.FlagsPage, "launch", None)):
        monkeypatch.setattr(mod, name, lambda *a, name=name, out=out, **k: calls.append(name) or out)
    monkeypatch.setattr(Context, "restart", lambda self: None)
    for m in (F, K, L, M, S):
        monkeypatch.setattr(m, "confirm", lambda *a, **k: True)
    for m in (F, K, L):
        for fn in ("getSaveFileName", "getOpenFileName", "getOpenFileNames"):
            monkeypatch.setattr(m.QFileDialog, fn, lambda *a, fn=fn, **k: ([] if fn.endswith("s") else "", ""))
    monkeypatch.setattr(K.QDialog, "exec", lambda self: 0)
    monkeypatch.setattr(K.QDesktopServices, "openUrl", lambda u: True)
    monkeypatch.setattr(glass.QColorDialog, "getColor", lambda *a, **k: glass.QColor("#336699"))
    monkeypatch.setattr(perf, "end_process", lambda pid, started: (True, ""))
    monkeypatch.setattr(perf, "set_startup", lambda a, on: None)
    monkeypatch.setattr(ff, "fetch_allowlist", lambda: {"FFlagDebugSkyGray"})
    made = []

    def go(lang="en", sober=False):
        import sys
        errors = []
        monkeypatch.setattr(sys, "excepthook", lambda *a: errors.append(a))
        if sober:
            ff.write_atomic(ff.SoberTarget().path, '{\n  // note\n  "fflags": {}\n}\n')
        c = Context()
        c.settings["language"] = lang
        c.settings["animations"] = D.animations = False
        i18n.set_language(lang)
        app.setLayoutDirection(Qt.RightToLeft if lang == "ar" else Qt.LeftToRight)
        app.setStyleSheet(D.qss())
        w = Window(c)
        w.show()
        w.errors, w.calls = errors, calls
        made.append(c)
        return w
    yield go
    for c in made:
        c.window.close()
        c.window.deleteLater()
    pump(seconds=.1)
    i18n.set_language("en")
    app.setLayoutDirection(Qt.LeftToRight)


def toast(w):
    return w.ctx.window.toast.body.w.text()


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_every_page_builds_and_fits(make, lang):
    w = make(lang, sober=True)
    for size in ((980, 620), (1500, 950)):
        w.resize(*size)
        for k in KEYS:
            p = w.open(k)
            pump(seconds=.25)
            over = p.widget().width() - p.viewport().width()
            assert over <= 1, f"{k} is {over}px too wide at {size}"
            for l in p.findChildren(QLabel):
                if l.isVisible() and l.text() and not l.wordWrap():
                    assert l.width() >= l.sizeHint().width() - 2, (k, size, l.text())
    assert not w.errors


def test_no_english_left_in_arabic(make):
    import re
    w = make("ar")
    bad = []
    skip = re.compile(r"Catalog Avatar Creator|GameMode|Masterstrap|Brookhaven|KALI GLASS|Sober|Linux|\d|FFlag|JSON|picom|XFCE|sudo|flatpak|English|[/_]|D?FInt|PID|–")
    for k in KEYS:
        p = w.open(k)
        pump(seconds=.2)
        roots = [p] if k != "performance" else [x for x in p.findChildren(QLabel) if not p.start.isAncestorOf(x)]
        for l in (roots if k == "performance" else p.findChildren(QLabel)):
            t = l.text().strip()
            if t and re.search("[A-Za-z]{3}", t) and not re.search("[\u0600-\u06ff]", t) and not skip.search(t) and l.property("role") != "mono" and t != perf.machine()["host"]:
                bad.append((k, t))
        bad += [(k, b.text()) for b in p.findChildren(QAbstractButton) if re.search("[A-Za-z]{4}", b.text()) and not re.search("[\u0600-\u06ff]", b.text()) and not skip.search(b.text())]
    assert not bad


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_press_every_button(make, lang):
    w = make(lang, sober=True)
    ctx = w.ctx
    pressed = 0
    for k in KEYS:
        for tab in ("browse", "play", "json", "presets", "compare") if k == "flags" else ("",):
            seen = []
            for _ in range(130):               # pages rebuild parts of themselves, so look again each time
                page = ctx.window.open(k)
                if tab:
                    page.tabs.pick(tab)
                    page.open_tab(tab)
                if not seen:
                    pump(seconds=.3)
                b = next((b for b in page.findChildren(QAbstractButton) if b.isVisible() and b.isEnabled() and b not in seen), None)
                if not b:
                    break
                assert b.accessibleName() or b.text() or b.toolTip(), f"a button on {k} has no name"
                seen.append(b)
                b.click()
                pressed += 1
                pump(seconds=.01)
            pump(seconds=.2)
            assert not w.errors, (k, w.errors)
    assert pressed > 150


def test_controls_have_names(make):
    w = make()
    for k in KEYS:
        p = w.open(k)
        pump(seconds=.2)
        for c in p.findChildren(QLineEdit) + p.findChildren(QComboBox) + p.findChildren(QSlider) + p.findChildren(QTableWidget):
            if c.isVisible() and c.objectName() != "qt_spinbox_lineedit" and not isinstance(c.parent(), QComboBox):
                assert c.accessibleName(), (k, c)


def test_readings_arrive(make):
    w = make()
    p = w.open("dashboard")
    assert pump(lambda: p.m["mem"].text != "–" and p.m["cpu"].text != "–", 6)
    assert len(p.tr["mem"].data) >= 1
    q = w.open("performance")
    assert not p.timer.isActive() and pump(lambda: q.table.rowCount() > 3, 6)
    c = w.open("compat")
    assert pump(lambda: len(c.items) > 7, 8)


def test_flags_from_browse_to_sober(make):
    w = make(sober=True)
    p = w.open("flags")
    r = p.rows["DFIntTextureQualityOverride"]
    r.on.click()
    r.v.n.setValue(3)
    pump(lambda: p.draft == {"DFIntTextureQualityOverride": 3}, 2)
    assert json.loads(p.ed.toPlainText()) == {"DFIntTextureQualityOverride": 3} and p.tab.rowCount() == 1
    p.apply_b.click()
    text = ff.SoberTarget().path.read_text()
    assert ff.SoberTarget().read() == {"DFIntTextureQualityOverride": 3} and "// note" in text
    assert not p.apply_b.isEnabled() and backup.entries()[0]["files"].count("sober") == 1
    p.ed.setPlainText('{\n"FFlagDebugSkyGray": tru\n}')
    assert pump(lambda: not p.valid, 2) and not p.apply_b.isEnabled() and "Line 2" in p.verdict.w.text()
    p.ed.setPlainText('{"FFlagDebugSkyGray": true, "FFlagInvented": true}')
    assert pump(lambda: p.valid and "FFlagInvented" in p.rows, 2)
    assert "FFlagInvented" in p.verdict.w.text() and p.rows["FFlagDebugSkyGray"].on.isChecked()
    p.find.setText("sky")
    shown = [n for n, x in p.rows.items() if not x.isHidden()]
    assert shown == ["FFlagDebugSkyGray"]


def test_flag_import_and_presets(make, home):
    w = make(sober=True)
    p = w.open("flags")
    f = home / "in.json"
    f.write_text('{"FFlagDebugSkyGray": "True"}')
    p.import_file(str(f))
    assert p.draft == {"FFlagDebugSkyGray": True} and p.rows["FFlagDebugSkyGray"].on.isChecked()
    f.write_text("[1]")
    p.import_file(str(f))
    assert p.draft == {"FFlagDebugSkyGray": True}
    p.save_as.setText("Mine")
    p.save_preset()
    assert any(x["name"] == "Mine" for x in ff.presets())
    p.set_file(str(home / "ClientAppSettings.json"))
    p.apply_b.click()
    assert json.loads((home / "ClientAppSettings.json").read_text()) == {"FFlagDebugSkyGray": "True"}


def test_start_button_writes_flags_first(make):
    w = make(sober=True)
    p = w.open("flags")
    p.set_draft({"FFlagDebugSkyGray": True})
    p.play_b.click()
    assert ff.SoberTarget().read() == {"FFlagDebugSkyGray": True} and w.calls == ["launch"]
    p.away_b.click()
    assert ff.SoberTarget().read() == {} and p.draft == {} and "(1)" in p.away_b.text()
    p.away_b.click()
    assert ff.SoberTarget().read() == p.draft == {"FFlagDebugSkyGray": True}


def test_message_shows_all_of_its_text(make):
    w = make()
    box = w.ctx.window.toast
    long = "Something went wrong with a rather long explanation: '/home/someone/.local/share/kali-glass/app-1.2.0' " * 2
    for text in ("Short", long, "Short", "FileNotFoundError: [Errno 2] No such file or directory", long):
        box.show_text(text, "no")
        pump(seconds=.1)
        lab = box.body.w
        need = lab.fontMetrics().boundingRect(0, 0, lab.width(), 9999, Qt.TextWordWrap | Qt.TextWrapAnywhere, text)
        assert need.width() <= lab.width() + 1 and need.height() <= lab.height() + 1, text


def test_easy_mode_sets_everything_in_one_click(make):
    w = make(sober=True)
    p = w.open("flags")
    assert not p.easy_b["clean"].isEnabled() and p.easy_b["full"].isEnabled()        # a fresh Sober is already plain
    p.easy_b["full"].click()
    s = ff.SoberTarget()
    assert s.read() == p.easy_flags("3-sharp") and s.option("graphics_optimization_mode", "") == "quality" and s.option("enable_gamemode", False)
    assert "// note" in s.path.read_text() and not p.easy_b["full"].isEnabled() and p.easy_b["clean"].isEnabled()
    p.easy_b["clean"].click()
    assert s.read() == {} and s.option("graphics_optimization_mode", "") == "balanced"


def test_speed_tab_changes_sober(make):
    w = make(sober=True)
    p = w.open("flags")
    p.tabs.pick("play")
    p.open_tab("play")
    assert pump(lambda: p.speed.findChildren(QComboBox), 5)
    p.sober("graphics_optimization_mode", "performance")
    assert ff.SoberTarget().option("graphics_optimization_mode", "") == "performance"
    pump(seconds=.3)
    assert not w.errors


def test_draft_survives_restart(make):
    w = make(sober=True)
    w.open("flags").set_draft({"FFlagDebugSkyGray": True})
    assert Context().settings["flag_draft"] == {"FFlagDebugSkyGray": True}


def test_studio_saves_and_edits_in_place(make):
    w = make()
    p = w.open("studio")
    p.begin(w.ctx.themes["frost"])
    p.name.setText("Ice")
    p.put(name="Ice", radius=9)
    p.save()
    mine = [t for t in themes.load_all().values() if not t.builtin]
    assert len(mine) == 1 and mine[0].radius == 9 and w.ctx.theme_raw.id == mine[0].id
    w.open("themes").choose(w.ctx.themes[mine[0].id])
    w.open("themes").edit()
    p.put(radius=11)
    p.save()
    mine = [t for t in themes.load_all().values() if not t.builtin]
    assert len(mine) == 1 and mine[0].radius == 11
    w.open("themes").delete()
    assert w.ctx.theme_raw.id == "abyss"


def test_theme_import_refuses_rubbish(make, home):
    w = make()
    p = w.open("themes")
    f = home / "t.json"
    f.write_text('{"name": "X"}')
    p.import_file(str(f))
    assert "must be" in toast(w) and all(t.builtin for t in themes.load_all().values())


def test_language_switch_rebuilds(make, app):
    w = make()
    w.ctx.set_language("ar")
    assert app.layoutDirection() == Qt.RightToLeft and w.ctx.window is not w
    assert w.ctx.window.pages["settings"].findChildren(QLabel)[0].text() == "الإعدادات"
    w.ctx.set_language("en")
    pump(seconds=.2)


def test_search_goes_places(make):
    w = make()
    w.search.index()
    w.search.go("Backup")
    assert w.now is w.pages["backup"]
    w.search.go("Gray sky  (FFlagDebugSkyGray)")
    assert w.now is w.pages["flags"] and w.now.find.text() == "FFlagDebugSkyGray"
    pump(seconds=.1)
    w.search.setFocus()
    QTest.keyClicks(w.search, "Theme: Reef")
    QTest.keyClick(w.search, Qt.Key_Return)
    assert w.now is w.pages["themes"] and w.now.chosen.id == "reef"


def test_unsupported_desktop_says_so(make):
    w = make()
    assert not w.open("themes").apply.isEnabled() and not w.open("wallpaper").go.isEnabled()
    assert effects.problem(w.ctx.backend)
    texts = [l.text() for l in w.open("windows").findChildren(QLabel)]
    assert any("No supported desktop session" in x for x in texts)


def test_checkbox_and_wheel_do_not_change_settings(make):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    w = make()
    s = w.open("settings").findChildren(QSlider)[0]
    v = s.value()
    w.ctx.window.centralWidget().window()
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(s, QWheelEvent(QPointF(5, 5), s.mapToGlobal(QPointF(5, 5)), QPoint(0, 0), QPoint(0, 240), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
    assert s.value() == v
    assert w.open("themes").findChildren(QCheckBox) == []      # nothing to tick without a supported desktop


def test_no_page_is_wider_than_the_window(app, home):
    """Anything wider would be cut off without a scroll bar, on the left in Arabic."""
    from PySide6.QtWidgets import QScrollArea
    from kaliglass.ui.window import PAGES, Context, Window
    for lang_ in ("ar", "en"):
        c = Context()
        c.settings["language"] = lang_
        i18n.set_language(lang_)
        app.setLayoutDirection(Qt.RightToLeft if lang_ == "ar" else Qt.LeftToRight)
        app.setStyleSheet(D.qss())
        w = Window(c)
        w.resize(980, 620)
        w.show()
        wide = []
        for key in [e[0] for e in PAGES if e]:
            p = w.open(key)
            for tab in (list(p.views) if key == "flags" else [""]):
                if tab:
                    p.open_tab(tab)
                pump(seconds=.15)
                wide += [(lang_, key, tab, a.widget().width() - a.viewport().width()) for a in w.findChildren(QScrollArea) if a.isVisible() and a.widget() and a.widget().width() > a.viewport().width()]
        w.close()
        assert not wide


def test_every_flag_can_be_found_pasted_and_shared(make, home):
    from PySide6.QtWidgets import QApplication
    from kaliglass.core import library
    w = make(sober=True)
    p = w.open("flags")
    p.set_draft({})
    p.new.setText("DebugDisplayFPS")
    assert p.names.stringList()[0] == "FFlagDebugDisplayFPS"
    p.all.setCurrentIndex(p.names.index(0))
    assert p.told.kind == "warn"
    p.add_flag()
    assert p.draft == {"FFlagDebugDisplayFPS": True}
    QApplication.clipboard().setText(library.share({"DFFlagDebugSkyGray": "True"}))
    p.paste()
    assert p.draft == {"FFlagDebugDisplayFPS": True, "FFlagDebugSkyGray": True}
    row_ = p.rows["FFlagDebugDisplayFPS"]                        # off keeps the flag and its value, the bin takes it away
    row_.changed(False)
    row_.include(False)
    assert "FFlagDebugDisplayFPS" not in p.draft and "FFlagDebugDisplayFPS" in p.rows and p.ctx.settings["flags_off"] == {"FFlagDebugDisplayFPS": False}
    p.rows["FFlagDebugDisplayFPS"].on.click()
    assert p.draft["FFlagDebugDisplayFPS"] is False and not p.ctx.settings["flags_off"]
    p.forget("FFlagDebugDisplayFPS")
    p.new.setText("taskschedulertargetfps")                      # typed by hand, without its beginning
    p.add_flag()
    assert p.draft["DFIntTaskSchedulerTargetFps"] == 0 and "DFIntTaskSchedulerTargetFps" in p.rows
    p.forget("DFIntTaskSchedulerTargetFps")
    assert "DFIntTaskSchedulerTargetFps" not in p.rows and "FFlagDebugDisplayFPS" not in p.draft
    assert p.apply()
    p.set_draft({"FIntDebugForceMSAASamples": 4})
    assert p.apply() and library.earlier()[0]["flags"] == {"FFlagDebugSkyGray": True}
    p.open_tab("presets")
    assert not p.past.isHidden()


def test_light_and_map_flags(make, home, monkeypatch):
    from kaliglass.core import shader
    asked = []
    monkeypatch.setattr(shader, "missing", lambda: ["flatpak", "install", "x"] if not asked else [])
    monkeypatch.setattr(shader, "install", asked.append)
    w = make(sober=True)
    p = w.open("flags")
    monkeypatch.setattr(p, "fill_shop", lambda *a: None)
    p.shop_asked = True
    p.open_tab("looks")
    pump(lambda: not p.light_b.isHidden())
    assert not p.light.isHidden() and not p.light_b.isHidden()
    p.light_b.click()
    pump(lambda: p.light_s.kind == "yes")
    assert asked == [["flatpak", "install", "x"]] and p.light_b.isHidden()
    p.light_t["night"].click()
    p.sharp.settled.emit(30)
    assert shader.on() and p.ctx.settings["shader"] == {"style": "night", "strength": 70, "sharp": 30, "glass": False} and p.light_t["night"].isChecked()
    assert p.lit("night", 50, 30).pixelColor(5, 3).lightness() < p.lit("", 50, 30).pixelColor(5, 3).lightness()
    p.light_t[""].click()
    p.sharp.settled.emit(0)
    assert not shader.on()
    monkeypatch.setattr(p, "look_up", lambda *a: None)
    p.choose({"id": 1, "place": 55, "name": "Map"})
    p.own_set.pick("2-smooth")
    p.set_for_map()
    assert p.ctx.settings["map_flags"] == {"55": "2-smooth"}
    p.own_set.pick("")
    p.set_for_map()
    assert p.ctx.settings["map_flags"] == {}


# ---------------------------------------------------------------- 1.19: one place for files, live ping
def test_the_tank_takes_every_file(make, home, monkeypatch, tmp_path):
    import tarfile
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDropEvent
    w = make(sober=True)
    p = w.open("flags")
    p.opens.pick("masterstrap")
    p.open_with()
    assert not p.opens_get.isHidden() and p.opens_go.isHidden()

    def drop(f):
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(str(f))])
        p.tank.dropEvent(QDropEvent(QPoint(5, 5), Qt.CopyAction, m, Qt.LeftButton, Qt.NoModifier))
    (tmp_path / "f.json").write_text('{"FFlagDebugSkyGray": "True"}')
    drop(tmp_path / "f.json")
    assert p.draft["FFlagDebugSkyGray"] is True
    p.opens.pick("sober")
    p.open_with()
    (tmp_path / "x").write_text("#!/bin/sh\n")
    with tarfile.open(tmp_path / "Masterstrap-linux-x64.tar.gz", "w:gz") as z:
        z.add(tmp_path / "x", "Masterstrap")
    drop(tmp_path / "Masterstrap-linux-x64.tar.gz")
    assert p.tank.busy
    pump(lambda: not p.tank.busy)
    assert p.ctx.settings["runner"] == "masterstrap" and p.opens_get.isHidden() and not p.opens_go.isHidden()
    (tmp_path / "bad.tar.gz").write_text("no")
    drop(tmp_path / "bad.tar.gz")
    pump(lambda: not p.tank.busy)
    assert p.tank.isEnabled() and p.ctx.settings["runner"] == "masterstrap"          # a wrong file changes nothing
    asked = []
    monkeypatch.setattr(p, "try_shape", lambda ask=False, f=None: asked.append(f))
    drop(tmp_path / "rightleg.mesh")
    assert asked == [str(tmp_path / "rightleg.mesh")]


def test_live_ping_tubes(make, monkeypatch):
    from kaliglass.core import regions
    from kaliglass.ui.wave import Race
    r = Race()
    r.put([("Paris", 30), ("London", 90)])
    r.put([("London", 20), ("Paris", 31)])
    for _ in range(80):
        r.step()
    assert [round(v) for v in r.rows["London"]] == [20, 20, 0, 0] and round(r.rows["Paris"][2]) == 1 and "London 20 ms" in r.accessibleName()
    assert not r.grab().isNull()
    p = make(sober=True).open("flags")
    monkeypatch.setattr(regions, "live", lambda: [("Paris", 30)])
    monkeypatch.setattr(type(p.window()), "isActiveWindow", lambda self: True)
    p.open_tab("easy")
    p.run_race()
    assert not p.racing                                  # nothing is sent while another tab is open
