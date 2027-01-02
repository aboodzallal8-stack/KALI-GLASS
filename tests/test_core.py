import dataclasses
import json
import os
import subprocess
import sys
import zipfile

import psutil
import pytest
import strings

from kaliglass.core import backup, desktop, effects, fastflags as ff, library, perf, settings, themegen, themes, wallpaper
from kaliglass.core.util import ASSETS, write_atomic

SOBER = '''// !!! STOP !!!
// "fflags": {"trap": 1}
{
    "close_on_leave": true, /* keep */
    "fflags": {
        "FFlagDebugSkyGray": true, // mine
    },
    "touch_mode": "off", "url": "https://x/y"
}
'''


def sober(home, text=SOBER):
    t = ff.SoberTarget()
    write_atomic(t.path, text)
    return t


class Fake(desktop.Backend):
    """A desktop kept in memory."""
    id, name, usable = "fake", "Fake", True

    def __init__(self):
        self.v, self.wall = {"a": 1, "b": None}, {"img": "one"}
        self.settings = [desktop.Setting(k, "desktop", "G", k, "int") for k in self.v]

    def get(self, k):
        return self.v[k]

    def _write(self, s, value):
        self.v[s.key] = value
        return True, ""

    def _reset(self, s):
        self.v[s.key] = None
        return True, ""

    def wallpaper_state(self):
        return dict(self.wall)

    def restore_wallpaper(self, st):
        self.wall = dict(st)
        return []


# ---------------------------------------------------------------- files and settings
def test_atomic_write_keeps_symlink_and_mode(tmp_path):
    real, link = tmp_path / "real", tmp_path / "link"
    real.write_text("old")
    real.chmod(0o600)
    link.symlink_to(real)
    write_atomic(link, "new")
    assert link.is_symlink() and real.read_text() == "new" and real.stat().st_mode & 0o777 == 0o600
    assert sorted(p.name for p in tmp_path.iterdir()) == ["link", "real"]


def test_settings_survive_damage_and_wrong_types(home):
    s = settings.Settings()
    s.put("theme", "frost")
    assert settings.Settings()["theme"] == "frost"
    s.path.write_text('{"theme": 5, "auto_backups": 0, "refresh_ms": 1, "junk": 1}')
    t = settings.Settings()
    assert t["theme"] == "abyss" and t["auto_backups"] == 3 and t["refresh_ms"] == 500 and "junk" not in t
    s.path.write_text("{broken")
    assert settings.Settings()["theme"] == "abyss"
    assert s.path.with_suffix(".damaged.json").read_text() == "{broken"


# ---------------------------------------------------------------- themes
@pytest.mark.parametrize("mode", ["theme", "dark", "light"])
def test_every_builtin_theme_is_readable(mode):
    all_ = themes.load_all()
    assert len(all_) == 12
    for t in all_.values():
        t = themes.in_mode(t, mode)
        glass = [themes.mix(b, t.tint, t.opacity / 100) for b in t.backdrop] + [t.surface]
        for bg in glass:
            assert themes.contrast(t.text, bg) >= 4.5, (t.id, bg)
            assert themes.contrast(t.sub, bg) >= 3, (t.id, bg)
        assert themes.contrast(t.on_accent, t.accent) >= 4.5, t.id
        assert themes.Theme.from_dict(t.to_dict()) == dataclasses.replace(t, builtin=False)


@pytest.mark.parametrize("change", [{"accent": "red"}, {"accent": "#12345\n"}, {"opacity": 5}, {"opacity": True}, {"backdrop": ["#000000"]}, {"wallpaper": "../x"},
                                    {"name": ""}, {"name": "x" * 99}, {"name": 'a"\n}'}, {"mode": None}])
def test_bad_theme_is_refused(change):
    good = json.loads((ASSETS / "themes/abyss.json").read_text())
    with pytest.raises(ValueError):
        themes.Theme.from_dict({**good, **change})


def test_user_theme_never_replaces_builtin(home):
    t = dataclasses.replace(themes.load_all()["abyss"], name="Mine", accent="#ff0000")
    saved = themes.save_user(t)
    everything = themes.load_all()
    assert saved.id == "my-abyss" and everything["abyss"].accent != "#ff0000" and not everything[saved.id].builtin
    assert themes.unique_id("Mine") != themes.unique_id("abyss")
    themes.delete_user(saved.id)
    assert "my-abyss" not in themes.load_all()


def test_desktop_theme_files(home, app):
    for t in themes.load_all().values():
        d = home / ".themes" / themegen.write_desktop_theme(t)
        css = (d / "gtk-3.0/gtk.css").read_text()
        assert css.count("{") == css.count("}") and "None" not in css
        have = {p.name for p in (d / "xfwm4").iterdir()}
        assert {"themerc", "close-active.png", "title-3-inactive.png", "top-left-active.png", "bottom-right-active.png"} <= have
    name = themegen.write_kde_scheme(t)
    text = (home / f".local/share/color-schemes/{name}.colors").read_text()
    assert "[Colors:Window]" in text and f"ColorScheme={name}" in text


def test_wallpapers_render_and_repeat(home, app):
    t = themes.load_all()["reef"]
    for style in themes.STYLES:
        a, b = (wallpaper.render(t, 320, 180, style, 5) for _ in range(2))
        assert a == b and a != wallpaper.render(t, 320, 180, style, 6)
        assert len({a.pixel(x, y) for x in range(0, 320, 16) for y in range(0, 180, 12)}) > 20
    f = wallpaper.export(t, 640, 360, "dunes", 3)
    assert f.stat().st_size > 5000 and home in f.parents


# ---------------------------------------------------------------- FastFlags
def test_sober_file_keeps_comments_and_other_settings(home):
    t = sober(home)
    assert t.read() == {"FFlagDebugSkyGray": True}
    new = {"DFIntTextureQualityOverride": 2, "FFlagDebugSkyGray": False}
    t.write(new)
    text = t.path.read_text()
    assert t.read() == new
    assert text.startswith('// !!! STOP !!!\n// "fflags": {"trap": 1}\n') and "/* keep */" in text and '"url": "https://x/y"' in text
    t.write({})
    assert t.read() == {} and ff.parse(t.path.read_text())["touch_mode"] == "off"


@pytest.mark.parametrize("text", ["{}", "{ }", '{"a": 1}', '{\n  "a": [1, {"fflags": 3}],\n}', "// c\n{\n}\n", '{"s": "\\"fflags\\": {}"}'])
def test_flags_section_is_added_when_missing(text):
    before = ff.parse(text)
    after = ff.parse(ff.replace_member(text, "fflags", {"FFlagX1": True}))
    assert after.pop("fflags") == {"FFlagX1": True} and after == before


@pytest.mark.parametrize("text", ["[]", "3", "{", '{"a": }', "/* open", "", "nul", "[" * 100000])
def test_damaged_json_is_refused_and_file_left_alone(home, text):
    t = sober(home, text)
    with pytest.raises(ValueError):
        t.write({"FFlagDebugSkyGray": True})
    assert t.path.read_text() == text


def test_parse_reports_line_and_twins():
    with pytest.raises(ValueError, match="Line 2"):
        ff.parse('{\n "a" 1}')
    with pytest.raises(ValueError, match="twice"):
        ff.parse('{"a": 1, "a": 2}')
    assert ff.parse('{"a": "x // y, }", "b": [1,2,],}') == {"a": "x // y, }", "b": [1, 2]}


def test_check_warns_about_what_roblox_ignores(home):
    w = dict(ff.check({"FFlagNotReal": True, "hello": 1, "DFIntTextureQualityOverride": 9, "FFlagDebugSkyGray": "maybe", "FIntDebugForceMSAASamples": "4"}))
    assert set(w) == {"FFlagNotReal", "hello", "DFIntTextureQualityOverride", "FFlagDebugSkyGray"}
    for bad in ([1], {"FFlagA12": {}}, {"FFlagA12": None}):
        with pytest.raises(ValueError):
            ff.check(bad)


def test_catalog_and_presets_are_clean(home):
    names = [f["name"] for f in ff.catalog()["flags"]]
    assert len(names) == len(set(names)) == 23 and all(ff.FLAG_NAME.fullmatch(n) for n in names)
    ps = ff.presets()
    assert len(ps) == 11 and not any(library.state(n) == "none" for n in [*names, *(k for p in ps for k in p["flags"])])
    for p in ps:
        assert bool(ff.check(p["flags"])) == p["note"].startswith("For Mocktail only"), p["name"]


def test_user_presets_roundtrip(home):
    a, b = ff.save_preset("My set", {"FFlagDebugSkyGray": True}), ff.save_preset("My set", {})
    assert a != b and len(ff.presets()) == 13
    ff.delete_preset(a)
    assert len(ff.presets()) == 12
    assert ff.parse_preset({"FFlagDebugSkyGray": True}, "x")["name"] == "x"


def test_diff_sees_type_changes():
    assert ff.diff({"a": 1, "b": 1}, {"a": True, "c": 2}) == [("a", 1, True), ("b", 1, None), ("c", None, 2)]


def test_file_target_keeps_a_copy(home):
    f = home / "ClientAppSettings.json"
    f.write_text('{"FFlagDebugSkyGray": "True"}')
    t = ff.FileTarget(str(f))
    assert t.read() == {"FFlagDebugSkyGray": True}
    t.write({"FFlagDebugSkyGray": False})
    assert json.loads(f.read_text()) == {"FFlagDebugSkyGray": "False"}
    assert (home / "ClientAppSettings.json.bak").read_text() == '{"FFlagDebugSkyGray": "True"}'


def test_live_allowlist_over_http(home):
    import http.server
    import threading
    import base64
    names = {"FFlagBrandNew", "DFIntDebugFRMQualityLevelOverride"}
    table = base64.b64encode(json.dumps({"Signature": "x", "Allowed": sorted(names)}).encode()).decode()      # the way Roblox packs it
    body = [json.dumps({"applicationSettings": {"DFStringAllowedPublicFlags": table, "DFIntOther1": "7", "NotAFlag": "1"}}).encode()]

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body[0])

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/"
    assert ff.allowlist()[1] is None
    assert ff.fetch_allowlist(url) == names
    assert ff.allowlist()[0] == names and ff.allowlist()[1]
    assert ff.every_flag()["DFIntOther1"] == "7" and "NotAFlag" not in ff.every_flag()
    body[0] = b'{"nothing": 1}'
    with pytest.raises(ValueError):
        ff.fetch_allowlist(url)
    assert "FFlagBrandNew" in ff.allowlist()[0]
    srv.shutdown()


# ---------------------------------------------------------------- backup
def test_backup_restores_desktop_flags_and_app(home):
    be, t, s = Fake(), sober(home), settings.Settings()
    s.put("theme", "reef")
    themes.save_user(dataclasses.replace(themes.Theme(), name="Kept", id="kept"))
    bid = backup.create(be, "test")
    be.v, be.wall = {"a": 5, "b": 6}, {"img": "two"}
    t.write({})
    s.put("theme", "frost")
    themes.delete_user("kept")
    assert backup.restore(be, bid) == []
    assert be.v == {"a": 1, "b": None} and be.wall == {"img": "one"}
    assert t.path.read_text() == SOBER and settings.Settings()["theme"] == "reef" and "kept" in themes.load_all()
    newest = backup.entries()[0]
    assert newest["auto"] and newest["settings"] == {"a": 5, "b": 6}       # the way back


def test_only_old_automatic_backups_are_pruned(home):
    be = Fake()
    mine = backup.create(be, "mine")
    autos = [backup.create(be, f"auto {i}", auto=True, keep=3) for i in range(6)]
    left = {b["id"] for b in backup.entries()}
    assert left == {mine, autos[0], autos[-2], autos[-1]}
    backup.restore(be, autos[-2], keep=3)
    assert autos[-2] in {b["id"] for b in backup.entries()}


def test_other_desktop_is_not_restored(home):
    be = Fake()
    bid = backup.create(be, "x")
    other = Fake()
    other.id, other.v = "other", {"a": 9, "b": 9}
    assert backup.restore(other, bid) and other.v == {"a": 9, "b": 9}


def test_backup_zip_roundtrip_and_hostile_zip(home):
    be = Fake()
    sober(home)
    z = home / "b.zip"
    bid = backup.create(be, "x", auto=True)
    backup.export(bid, z)
    backup.delete(bid)
    new = backup.import_zip(z)
    assert [b["id"] for b in backup.entries()] == [new] and not backup.entries()[0]["auto"]
    man = zipfile.ZipFile(z).read("manifest.json")
    for name in ("../evil", "/etc/x", "themes/../../x.json", "themes/a.sh"):
        with zipfile.ZipFile(home / "bad.zip", "w") as bad:
            bad.writestr("manifest.json", man)
            bad.writestr(name, "x")
        with pytest.raises(ValueError):
            backup.import_zip(home / "bad.zip")
    (home / "no.zip").write_text("no")
    with pytest.raises(ValueError):
        backup.import_zip(home / "no.zip")
    with pytest.raises(ValueError):
        backup.delete("../../x")


# ---------------------------------------------------------------- system
def test_readings_are_real(home):
    s = perf.Sampler().sample()
    assert 0 <= s["cpu"] <= 100 and s["mem"].total == psutil.virtual_memory().total and s["uptime"] > 0
    rows = perf.processes(500)
    assert any(r["pid"] == os.getpid() for r in rows)


def test_end_process_guards(home):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    started = psutil.Process(p.pid).create_time()
    assert not perf.end_process(p.pid, started - 50)[0] and p.poll() is None
    assert not perf.end_process(os.getpid(), psutil.Process().create_time())[0]
    assert perf.end_process(p.pid, started)[0]
    assert p.wait(5) != 0


def test_startup_switch_is_reversible(home):
    d = home / ".config/autostart"
    d.mkdir(parents=True)
    f = d / "a.desktop"
    f.write_text("# note\n[Desktop Entry]\nName=App A\nExec=a\n\n[Desktop Action x]\nName=Other\nHidden=false\n")
    find = lambda: next(a for a in perf.startup_apps("xfce") if a["file"] == "a.desktop")
    assert find()["on"] and find()["name"] == "App A"
    perf.set_startup(find(), False)
    assert not find()["on"]
    perf.set_startup(find(), False)
    perf.set_startup(find(), True)
    text = f.read_text()
    assert find()["on"] and text.count("Hidden=") == 2 and "# note" in text and "[Desktop Action x]" in text


def test_picom_values_are_clamped():
    v = effects.clean({"blur": 99, "radius": "x", "inactive": 0, "shadow": True})
    assert v == {"blur": 12, "radius": 14, "active": 100, "inactive": 50, "shadow": 40}


# ---------------------------------------------------------------- KDE and GNOME: the exact commands
def recorder(monkeypatch, answers):
    calls = []

    def fake(*cmd, timeout=10):
        calls.append(cmd)
        return True, answers(cmd)
    monkeypatch.setattr(desktop, "run", fake)
    return calls


def test_kde_commands(home, app, monkeypatch):
    store = {}

    def ans(c):
        if c[0].startswith("kwriteconfig"):
            store[c[2], c[4], c[6]] = c[7]
        if c[0].startswith("kreadconfig"):
            return store.get((c[2], c[4], c[6]), c[8] if len(c) > 8 else "")
        return ""
    calls = recorder(monkeypatch, ans)
    be = desktop.Kde()
    k = "kwinrc|Plugins|blurEnabled"
    assert be.get(k) is None and be.set(k, True) == (True, "") and be.get(k) is True
    assert any(c[0].startswith("kwriteconfig") and c[-1] == "true" for c in calls)
    assert be.apply_theme(themes.Theme(), ["widgets"]) == [] and calls[-1] == ("plasma-apply-colorscheme", "KaliGlass-custom")
    assert be.set_wallpaper("/a b.png", "zoom")[0] and calls[-1] == ("plasma-apply-wallpaperimage", "/a b.png")


def test_gnome_values(monkeypatch):
    raw = {"color-scheme": "'default'", "cursor-size": "24", "enable-animations": "true", "font-name": "'Cantarell 11'"}

    def ans(c):
        if c[1] == "set":
            raw[c[3]] = c[4]
        return "\n".join(f"{c[2]} {k} {v}" for k, v in raw.items()) if c[1] == "list-recursively" else ""
    recorder(monkeypatch, ans)
    be, i = desktop.Gnome(), "org.gnome.desktop.interface "
    assert be.get(i + "enable-animations") is True and be.get(i + "cursor-size") == 24
    assert be.set(i + "color-scheme", "prefer-dark") == (True, "") and raw["color-scheme"] == "'prefer-dark'"
    assert be.set(i + "enable-animations", False) == (True, "") and raw["enable-animations"] == "false"
    assert not be.find(i + "accent-color")       # absent in this schema, so not offered


def test_cinnamon(home, monkeypatch):
    store = {"org.cinnamon.desktop.interface": {"gtk-theme": "'Mint-Y'", "cursor-size": "24"}, "org.cinnamon.theme": {"name": "'Mint-Y'"}, "org.x.apps.portal": {"color-scheme": "'default'"},
             "org.cinnamon.desktop.background": {"picture-uri": "'file:///a.png'", "picture-options": "'zoom'"}}

    def ans(c):
        if c[1] == "set":
            store[c[2]][c[3]] = c[4]
        return "\n".join(f"{c[2]} {k} {v}" for k, v in store.get(c[2], {}).items()) if c[1] == "list-recursively" else ""
    recorder(monkeypatch, ans)
    monkeypatch.setattr(desktop.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "X-Cinnamon")
    be = desktop.detect()
    assert be.id == "cinnamon" and len(be.settings) == 4          # only what this version of Cinnamon has
    before, wall = be.snapshot(), be.wallpaper_state()
    assert be.apply_theme(themes.Theme(), be.parts) == []
    assert be.get(be.I + "gtk-theme") == be.get(be.SHELL) == "KaliGlass-custom"
    css = (home / ".themes/KaliGlass-custom/cinnamon/cinnamon.css").read_text()
    assert "@import" in css and css.count("{") == css.count("}") and ("KaliGlass-custom", "KaliGlass-custom") in desktop.cinnamon_themes()
    assert be.set_wallpaper("/b.png", "fit") == (True, "") and be.wallpaper_state() == {"picture-uri": "file:///b.png", "picture-options": "scaled"}
    assert be.restore(before) == be.restore_wallpaper(wall) == [] and be.snapshot() == before and be.wallpaper_state() == wall


# ---------------------------------------------------------------- Arabic
def test_every_string_has_arabic():
    ar = json.loads((ASSETS / "ar.json").read_text("utf-8"))
    want = strings.collect()
    assert not want - ar.keys()
    assert not [k for k, v in ar.items() if k.count("{}") != v.count("{}")]


# ---------------------------------------------------------------- 1.1: Roblox
def test_mocktail_speaks_text_values(home):
    t = ff.MocktailTarget()
    assert t.problem()
    f = home / ".config/mocktail/fflags.json"
    f.parent.mkdir(parents=True)
    f.write_text('{"FFlagDebugSkyGray": "True", "DFIntTextureQualityOverride": "2"}')
    assert t.problem() == "" and t.path == f and t.read() == {"FFlagDebugSkyGray": True, "DFIntTextureQualityOverride": 2}
    t.write({"FFlagDebugSkyGray": False, "DFIntTextureQualityOverride": 3})
    assert json.loads(f.read_text()) == {"FFlagDebugSkyGray": "False", "DFIntTextureQualityOverride": "3"}
    (home / ".var/app/space.bigrat.mocktail").mkdir(parents=True)
    assert ".var/app" in str(t.path)


def test_flags_out_and_back(home):
    t = sober(home)
    with pytest.raises(ValueError):
        ff.bring_back(t)
    ff.take_out(t)
    assert t.read() == {} and ff.put_away(t) == {"FFlagDebugSkyGray": True}
    with pytest.raises(ValueError):
        ff.take_out(t)                       # an empty set must not replace what was put away
    assert ff.put_away(t)
    t.write({"FFlagDebugSkyGray": False, "DFIntTextureQualityOverride": 1})
    ff.bring_back(t)
    assert t.read() == {"FFlagDebugSkyGray": False, "DFIntTextureQualityOverride": 1} and ff.put_away(t) is None


def test_sober_option_keeps_the_rest(home):
    t = sober(home)
    assert t.option("graphics_optimization_mode", "balanced") == "balanced"
    t.set_option("graphics_optimization_mode", "performance")
    t.set_option("close_on_leave", False)
    assert t.option("graphics_optimization_mode", "") == "performance" and t.option("close_on_leave", True) is False
    assert t.read() == {"FFlagDebugSkyGray": True} and "/* keep */" in t.path.read_text()


def test_frame_cap(home):
    from kaliglass.core import roblox
    assert roblox.own("FramerateCap")[0] is None
    f = home / ".var/app/org.vinegarhq.Sober/data/sober/x/GlobalBasicSettings_13.xml"
    write_atomic(f, '<a><int name="FramerateCap">-1</int><int name="Other">-1</int></a>')
    assert roblox.own("FramerateCap") == (-1, "")
    roblox.set_own("FramerateCap", 240)
    assert roblox.own("FramerateCap") == (240, "") and '<int name="Other">-1</int>' in f.read_text()
    f.write_text("<a/>")
    with pytest.raises(ValueError):
        roblox.set_own("FramerateCap", 60)


# ---------------------------------------------------------------- 1.1: screen, panel, cards
def test_xrandr_report():
    from kaliglass.core import display
    s = display.parse("""Screen 0: minimum 8 x 8
DP-0 connected primary 1920x1080+0+0 (normal left) 527mm x 296mm
   1920x1080     60.00 + 239.96*  143.98
   1280x720      60.00    59.94
HDMI-0 disconnected (normal left)
   999x999      1.00
DP-2 connected (normal left)
   800x600      75.00
""")
    assert [x["name"] for x in s] == ["DP-0", "DP-2"] and s[0]["current"] == (1920, 1080, 239.96, "1920x1080") and s[0]["rect"] == (1920, 1080, 0, 0)
    assert len(s[0]["modes"]) == 5 and s[1]["current"] is None
    assert display.cvt_rb(1920, 1080, 60)[:9] == ["138.50", 1920, 1968, 2000, 2080, 1080, 1083, 1088, 1111]      # the published CVT value


def test_panel_groups():
    from kaliglass.core import panel
    kali = [(1, "whiskermenu", False), (2, "launcher", False), (3, "pager", False), (4, "tasklist", False), (5, "separator", True), (6, "systray", False), (7, "clock", False), (8, "actions", False)]
    assert panel.groups(kali) == ([1, 2, 3], [4, 7], [5, 6, 8])
    assert panel.groups([(1, "launcher", False), (2, "clock", False)]) == ([1], [2], [])
    for n in range(1, 9):       # nothing is ever lost
        assert sorted(sum(panel.groups(kali[:n]), [])) == [i for i, _, _ in kali[:n]]


def test_panel_css_leaves_user_file_alone(home):
    from kaliglass.core import panel
    css = home / ".config/gtk-3.0/gtk.css"
    write_atomic(css, "/* mine */\n")
    panel.write_css("#ffffff")
    panel.write_css("#101820")
    assert css.read_text().count("kali-glass-panel.css") == 1 and css.read_text().endswith("/* mine */\n") and panel.current_ink() == "#101820"
    panel.drop_css()
    assert css.read_text() == "/* mine */\n" and panel.current_ink() is None
    css.unlink()
    panel.write_css("#ffffff")
    panel.drop_css()
    assert not css.exists()


def test_player_and_weather_parsing():
    from kaliglass.core import live
    t = live.track("({'PlaybackStatus': <'Paused'>, 'Metadata': <{'mpris:trackid': <objectpath '/a'>, 'mpris:length': <int64 61000000>, "
                   "'xesam:title': <\"It's \\\"on\\\"\">, 'xesam:artist': <['A\\u0628', 'B']>}>, 'Position': <int64 5000000>},)")
    assert t == {"title": "It's \"on\"", "artist": "A\u0628", "art": "", "playing": False, "status": "Paused", "length": 61.0, "pos": 5.0}
    w = live.parse_weather({"current": {"temperature_2m": 11.4, "weather_code": 0, "is_day": 0},
                            "hourly": {"time": [f"2026-12-31T{h}:00" for h in range(10, 16)], "weather_code": [3, 61, 71, 95, 45, 0], "is_day": [1] * 6, "temperature_2m": [1, 2.6, 3, 4, 5, 6]}})
    assert w == {"temp": 11, "icon": "moon", "hours": [("11", "rain", 3), ("12", "snow", 3), ("13", "storm", 4), ("14", "fog", 5)]}


def test_lens_bends_the_rim(app):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter
    from kaliglass.core import lens
    wall = QImage(400, 300, QImage.Format_RGB32)
    p = QPainter(wall)
    for i in range(0, 400, 20):
        p.fillRect(i, 0, 20, 300, QColor("white") if i % 40 else QColor("black"))
    p.end()
    g = lens.pane(wall, QRect(40, 40, 200, 100), 24, "#000000", 0.0, 0)
    assert g.pixelColor(0, 0).alpha() == 0 and g.pixelColor(100, 50).alpha() == 255
    assert abs(g.pixelColor(110, 50).lightness() - wall.pixelColor(150, 90).lightness()) < 40        # clear in the middle
    assert any(abs(g.pixelColor(x, 50).lightness() - wall.pixelColor(40 + x, 90).lightness()) > 120 for x in range(1, 14))      # folded at the rim
    for r in (QRect(-10, -5, 60, 20), QRect(380, 290, 90, 40), QRect(0, 0, 9, 9)):
        assert not lens.pane(wall, r, 30, "#123456", .2, 3, True, r.y() > 200).isNull()


# ---------------------------------------------------------------- 1.1: cleaner
def test_cleaner_touches_only_its_places(home, monkeypatch):
    from kaliglass.core import clean
    monkeypatch.setattr(clean, "_running", lambda *a: False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    big = "x" * 50_000
    precious = home / "Documents/keep.txt"
    for f in (precious, home / ".cache/thumbnails/large/a.png", home / ".cache/mozilla/firefox/p/cache2/e/1", home / ".config/discord/Cache/f", home / ".config/open/Cache/f",
              home / ".config/discord/settings.json", home / ".local/share/Trash/files/t", home / "Downloads/new.part", home / "Downloads/old.part", home / "Downloads/film.mkv"):
        write_atomic(f, big)
    os.utime(home / "Downloads/old.part", (1, 1))
    (home / ".config/open/SingletonLock").symlink_to("host-123")           # this app is running
    (home / ".cache/pip").symlink_to(home / "Documents")                     # a trap
    (home / ".cache/thumbnails/link").symlink_to(home / "Documents")
    sizes = {i["id"]: i["size"] for i in clean.scan()}
    assert sizes["thumbs"] >= 50_000 and sizes["dev"] == 0 and sizes["trash"] >= 50_000
    freed, failed = clean.sweep(["thumbs", "browser", "apps", "dev", "logs", "parts"])
    assert freed >= 200_000 - 4096 and failed == 0
    left = {str(p.relative_to(home)) for p in home.rglob("*") if p.is_file()}
    assert left == {"Documents/keep.txt", ".config/open/Cache/f", ".config/discord/settings.json", ".local/share/Trash/files/t", "Downloads/new.part", "Downloads/film.mkv"}


def test_service_switch_takes_only_known_units(monkeypatch):
    from kaliglass.core import services
    calls = []
    monkeypatch.setattr(services, "run", lambda *c, **k: calls.append(c) or (True, "cups.socket enabled enabled"))
    monkeypatch.setattr(services, "as_root", services.run)
    assert services.switch(["evil.service; rm"], False) == (True, "") and not calls
    services.switch(["cups.service", "nope.service"], False)
    assert calls[-1] == ("systemctl", "disable", "--now", "cups.service", "cups.socket")
    total, kernel, rest = services.census()
    assert total == kernel + rest and rest > 0


# ---------------------------------------------------------------- 1.1: updates
@pytest.fixture
def github(home, monkeypatch):
    """A stand-in for the GitHub project."""
    import hashlib
    import io
    from kaliglass.core import update
    files = {}

    def release(version, break_it=False, extra=None):
        root, buf = ASSETS.parent, io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for f in root.rglob("*"):
                if f.is_file() and "__pycache__" not in f.parts:
                    data = f.read_bytes()
                    if f.name == "__init__.py" and f.parent == root:
                        data = f'__version__ = "{version}"\n'.encode() + (b"raise SystemExit(3)\n" if break_it else b"")
                    z.writestr("kaliglass/" + f.relative_to(root).as_posix(), data)
            if extra:
                z.writestr(extra, "x")
        files["kali-glass-app.zip"] = buf.getvalue()
        files["version.json"] = json.dumps({"version": version, "sha256": hashlib.sha256(buf.getvalue()).hexdigest()}).encode()

    def get(name, limit=0):
        return files[name]
    monkeypatch.setattr(update, "_get", get)
    release.files = files
    return release


def test_update_is_fetched_tested_and_used(home, github):
    from kaliglass.core import update
    github("0.9.0")
    assert update.auto() is None and update.installed() is None
    github("9.0.0")
    assert update.auto() == "9.0.0" and update.have() == "9.0.0" and update.auto() is None
    env = {k: v for k, v in os.environ.items() if k != "KALIGLASS_COPY"}
    run = lambda *a: subprocess.run([sys.executable, "-m", "kaliglass", *a], cwd=ASSETS.parent.parent, env=env, capture_output=True, text=True, timeout=60).stdout
    assert "KALI GLASS 9.0.0" in run("--check") and "9.0.0" not in run("--safe", "--check")


def test_update_leaves_the_running_copy_alone(home, github, monkeypatch):
    from kaliglass.core import update
    for v in ("8.0.0", "9.0.0"):
        github(v)
        update.auto()
        monkeypatch.setattr(update, "__version__", v)          # that copy is the one running now
    github("9.1.0")
    assert update.auto() == "9.1.0"
    assert {d.name for d in (home / ".local/share/kali-glass").glob("app-*")} == {"app-9.0.0", "app-9.1.0"}


def test_bad_updates_change_nothing(home, github):
    from kaliglass.core import update
    github("9.0.0", break_it=True)
    with pytest.raises(OSError, match="does not start"):
        update.auto()
    github("9.0.0", extra="../evil")
    with pytest.raises(OSError, match="unexpected"):
        update.auto()
    github("9.0.0")
    github.files["kali-glass-app.zip"] += b"x"
    with pytest.raises(OSError, match="damaged"):
        update.auto()
    github("9.0.0")
    github.files["version.json"] = github.files["version.json"].replace(b'{', b'{"file": "../../elsewhere.zip", ')
    with pytest.raises(ValueError):
        update.auto()
    github.files["version.json"] = b'{"version": "../../x", "sha256": "0"}'
    with pytest.raises(ValueError):
        update.auto()
    assert update.installed() is None and not list((home / ".local/share/kali-glass").glob("app-*"))


# ---------------------------------------------------------------- the flag library
def test_library_finds_and_judges_names(home):
    found, n = library.search("shadow bias")
    assert found and n >= len(found) and all("shadow" in f.lower() and "bias" in f.lower() for f in found)
    assert len(library.index()[0]) > 15_000 and library.search("")[1] == len(library.index()[0])
    assert [library.state(x) for x in ("FFlagDebugSkyGray", "FFlagDebugDisplayFPS", "FFlagDisablePostFx", "FFlagNobodyEverMadeThis")] == ["works", "other", "none", "none"]


def test_library_repairs_names_and_values(home):
    fixed, moved = library.mend({"DFFlagDebugSkyGray": "True", "TaskSchedulerTargetFps": "240", "fflagdebugdisplayfps": "false", "FFlagMine": "x", "DFIntDebugFRMQualityLevelOverride": "1"})
    assert fixed == {"FFlagDebugSkyGray": True, "DFIntTaskSchedulerTargetFps": 240, "FFlagDebugDisplayFPS": False, "FFlagMine": "x", "DFIntDebugFRMQualityLevelOverride": 1} and len(moved) == 3
    assert library.mend({"DFFlagDebugSkyGray": False, "FFlagDebugSkyGray": True})[0] == {"FFlagDebugSkyGray": True}


def test_library_reads_what_people_paste(home):
    want = {"FFlagDebugSkyGray": "True", "FIntDebugForceMSAASamples": "4"}
    rows = [{"name": k, "value": v, "type": "x"} for k, v in want.items()] + [{"name": "FFlagOff", "value": "1", "enabled": False}]
    assert library.read_text(json.dumps(want)) == library.read_text(json.dumps(rows)) == library.read_text(json.dumps({"name": "n", "flags": rows})) == library.read_text(library.share(want)) == want
    assert library.read_text("my flags\nFFlagDebugSkyGray = True\n\"FIntDebugForceMSAASamples\": \"4\",\nhello: world") == want
    for bad in ("", "hello there", "{}", "[1, 2]", "aGVsbG8="):
        with pytest.raises(ValueError):
            library.read_text(bad)
    import base64, zlib
    with pytest.raises(ValueError):                                       # a small code that unpacks to very much
        library.read_text(base64.b64encode(zlib.compress(b"[" + b" " * 50_000_000)).decode())


def test_library_keeps_earlier_sets(home):
    for n in range(library.KEEP + 5):
        library.remember({"FIntA1": n})
    library.remember({"FIntA1": 10})
    library.remember({})
    assert [r["flags"]["FIntA1"] for r in library.earlier()][:2] == [10, 34] and len(library.earlier()) == library.KEEP
    library._past().write_text("{broken")
    assert library.earlier() == []


def test_text_values_reach_sober_as_real_ones(home):
    f = ff.SoberTarget().path
    f.parent.mkdir(parents=True)
    f.write_text("{}")
    ff.SoberTarget().write({"FFlagDebugSkyGray": "True", "FIntDebugForceMSAASamples": "4"})
    assert ff.SoberTarget().read() == {"FFlagDebugSkyGray": True, "FIntDebugForceMSAASamples": 4}


def test_panel_leaves_out_what_the_shell_shows():
    from kaliglass.core import panel
    plugins = [(1, "whiskermenu", False), (2, "separator", False), (3, "tasklist", False), (4, "separator", True), (5, "cpugraph", False), (6, "separator", False), (7, "systray", False), (8, "separator", False)]
    assert panel.trim([1, 2, 3, 4, 5, 6, 7, 8], plugins, {"tasklist", "cpugraph"}) == [1, 2, 7]
    assert panel.trim([2, 4], plugins, set()) == []


def test_island_never_outgrows_the_gap():
    from kaliglass.ui import island
    w = {"date": 90, "weather": 50, "time": 45, "ping": 60, "music": 200}
    assert island.fit(w, 2000)[0] == ["date", "weather", "time", "ping", "music"]
    for room in range(0, 700, 7):
        parts, used = island.fit(w, room)
        assert not parts or used <= room
        assert not parts or "time" in parts


def test_snow_only_in_winter():
    import datetime
    from kaliglass.ui import snow
    for month, day, on in ((12, 14, False), (12, 15, True), (1, 1, True), (1, 15, True), (1, 16, False), (7, 1, False)):
        assert snow.in_season(datetime.date(2027, month, day)) is on


def test_preset_takes_the_current_set(home):
    from kaliglass.core import fastflags as ff
    pid = ff.save_preset("Mine", {"FIntDebugForceMSAASamples": 1})
    ff.update_preset(pid, {"DFIntDebugFRMQualityLevelOverride": 0})
    got = next(p for p in ff.presets() if p["id"] == pid)
    assert got["name"] == "Mine" and got["flags"] == {"DFIntDebugFRMQualityLevelOverride": 0}
