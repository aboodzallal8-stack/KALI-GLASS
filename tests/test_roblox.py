"""Server finder, avatar looks and the login screen. Sober, the network and root are stand-ins; the rest is the real code."""
import json
import os
import struct
import subprocess
import time
import urllib.parse
import zipfile

import pytest

from PySide6.QtGui import QImage

from kaliglass.core import display, effects, fastflags as ff, live, login, looks, regions, roblox, servers, shader, themes
from kaliglass.core.settings import Settings

A, B, C, D = (f"{c * 8}-0000-4000-8000-000000000000" for c in "abcd")
PLAY = "roblox-player:1+launchmode:play+gameinfo:SECRET+placelauncherurl:https%3A%2F%2Fwww.roblox.com%2FGame%2FPlaceLauncher.ashx%3Frequest%3D{}%26placeId%3D4924922222{}+channel:"


def test_links():
    for text in ("4924922222", "https://www.roblox.com/games/4924922222/Murder-Mystery-2", "https://www.roblox.com/ar/games/4924922222", PLAY.format("RequestGame", ""), servers.link(4924922222)):
        assert servers.place_of(text) == 4924922222, text
    for text in ("", "hello", "https://example.com/12"):
        with pytest.raises(ValueError):
            servers.place_of(text)
    assert servers.link(5, "x&evil=1") == "roblox://experiences/start?placeId=5"
    assert servers.free_choice(PLAY.format("RequestGame", "%26isPlayTogetherGame%3Dfalse")) and servers.free_choice(servers.link(4924922222))
    for url in (PLAY.format("RequestPrivateGame", "%26accessCode%3Dx"), PLAY.format("RequestFollowUser", "%26userId%3D1"), PLAY.format("RequestGameJob", "%26gameId%3Dx"), servers.link(1, A), ""):
        assert not servers.free_choice(url), url


def test_log_and_rank(home):
    log = f"x! Joining game '{A}' place 11 at 10.2.0.1\n[FLog::Network] UDMUX Address = 128.116.1.9, Port = 5\nJoining game '{B}' place 12 at 128.116.7.7"
    assert servers.joins(log) == [(A, 11, "128.116.1.9"), (B, 12, "128.116.7.7")]
    rows = [{"id": A, "playing": 3, "maxPlayers": 12, "fps": 60, "ping": 90}, {"id": B, "playing": 9, "maxPlayers": 12, "fps": 60, "ping": 50},
            {"id": C, "playing": 1, "maxPlayers": 12, "fps": 14, "ping": 10}, {"id": D, "playing": 12, "maxPlayers": 12, "fps": 60, "ping": 5}]
    assert [s["id"] for s in servers.rank(rows, {})] == [B, A, C]                    # full is out, a struggling one is last
    assert [s["id"] for s in servers.rank(rows, {}, few=True)] == [A, B, C]
    assert servers.rank(rows, {A: [30, 0]})[0]["id"] == A                            # what was measured beats what Roblox says
    assert servers.goal(0) == 90
    servers.note(A, 60)
    assert servers.goal(0) == 75 and servers.goal(120) == 120


SCAN, KNOCK = regions.scan, servers.route.knock          # the real ones; the tests that do not ask for them must stay off the network


@pytest.fixture(autouse=True)
def no_real_ping(monkeypatch):
    monkeypatch.setattr(servers.route, "burst", lambda ips, count=12: None)
    monkeypatch.setattr(servers.route, "knock", lambda host, port=443, count=5: None)
    monkeypatch.setattr(regions, "scan", lambda: None)


@pytest.fixture
def sober(home, monkeypatch, tmp_path):
    """A pretend flatpak: `run` writes Sober's log line and stays open, `kill` ends it."""
    logs = home / ".var/app/org.vinegarhq.Sober/data/sober/sober_logs"
    logs.mkdir(parents=True)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    pids = tmp_path / "pids"
    (bin_ / "flatpak").write_text(f"""#!/bin/sh
if [ "$1" = kill ]; then kill $(cat {pids}); exit; fi
echo $$ > {pids}; echo "$3" >> {tmp_path}/links
job=$(echo "$3" | sed -n 's/.*gameInstanceId=//p'); job=${{job:-{A}}}
sleep .3; echo "Joining game '$job' place 4924922222 at 128.116.0.$(echo $job | cut -c1 | tr abcd 1234)" > {logs}/$$.log
i=0; while [ $i -lt 300 ]; do sleep .1; i=$((i+1)); done
""")
    (bin_ / "flatpak").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    monkeypatch.setattr(servers, "say", lambda s: said.append(s))
    monkeypatch.setattr(servers, "guess", lambda ip: None)
    monkeypatch.setattr(servers, "ping", lambda ip: None)
    monkeypatch.setattr(regions, "offers", lambda place, few=False, land="": [])                  # the cities cannot be asked
    monkeypatch.setattr(servers, "game", lambda place: {"id": place // 10, "name": f"Game {place}", "root": place})
    monkeypatch.setattr(servers.roblox, "full_power", lambda: None)
    monkeypatch.setattr(servers.perf, "power", lambda: (None, [], ""))
    said = []
    s = Settings()
    s["roblox_fullscreen"] = False
    session = servers.Session(s)
    session.said, session.links = said, lambda: (tmp_path / "links").read_text().split()
    yield session
    if pids.exists():
        subprocess.run(["sh", "-c", f"kill $(cat {pids})"], stderr=subprocess.DEVNULL)


def world(monkeypatch, pings, listed=(B, C, D)):
    monkeypatch.setattr(servers, "ping", lambda ip: pings["abcd"[int(ip[-1]) - 1]])
    monkeypatch.setattr(servers, "public", lambda place, few=False, land="": [{"id": j, "playing": 1, "maxPlayers": 9, "fps": 60, "ping": 50 + i} for i, j in enumerate(listed)])


def first(session):
    session.launch("")
    return session.wait_join(seconds=10)


def test_a_good_first_server_is_kept(sober, monkeypatch):
    world(monkeypatch, {"a": 40})
    assert sober.find(first(sober))[0] == A and len(sober.said) == 1 and "40" in sober.said[0]


def test_finder_hops_to_a_better_server(sober, monkeypatch):
    world(monkeypatch, {"a": 200, "b": 150, "c": 45})
    assert sober.find(first(sober))[0] == C
    assert [u[-36:] for u in sober.links()] == [B, C] and servers.seen()[C][0] == 45


def test_finder_returns_to_the_best_it_measured(sober, monkeypatch):
    world(monkeypatch, {"a": 200, "b": 130, "c": 170, "d": 160})
    assert sober.find(first(sober))[0] == B and sober.links()[-1].endswith(B) and "130" in sober.said[-1]


def test_finder_stays_when_ping_is_unknown_or_the_list_fails(sober, monkeypatch):
    world(monkeypatch, {"a": None})
    j = first(sober)
    assert sober.find(j) == j and sober.links() == []
    world(monkeypatch, {"a": 300})
    monkeypatch.setattr(servers, "public", lambda *a, **k: (_ for _ in ()).throw(ValueError("down")))
    assert sober.find(j)[0] == A


def test_play_waits_for_the_game_and_puts_things_back(sober, monkeypatch):
    world(monkeypatch, {"a": 40})
    steps = []
    monkeypatch.setattr(sober, "speed_up", lambda: [lambda: steps.append("back")])
    import threading
    th = threading.Thread(target=sober.play, args=(servers.link(4924922222),))
    th.start()
    time.sleep(3)
    assert th.is_alive() and steps == [] and sober.said
    subprocess.run(["flatpak", "kill", "org.vinegarhq.Sober"])
    th.join(10)
    assert not th.is_alive() and steps == ["back"]


def test_every_new_map_is_searched_but_not_moves_inside_a_game(sober, monkeypatch):
    world(monkeypatch, {"a": 40})
    seen_, alive = [], [True]
    moves = [(A, 100, "1.1.1.1"), (B, 101, "1.1.1.1"), (C, 200, "1.1.1.1"), None]          # same game, then another one
    monkeypatch.setattr(sober, "launch", lambda url: setattr(sober, "log", servers.Log(0)))
    monkeypatch.setattr(sober, "wait_join", lambda *a, **k: moves.pop(0))
    monkeypatch.setattr(sober.sober, "running", lambda: False)
    monkeypatch.setattr(sober, "find", lambda j: seen_.append(j[0]) or j)
    sober.play("")
    assert seen_ == [A, C] and [g["name"] for g in servers.lately()] == ["Game 200", "Game 101"][:1] + ["Game 100"] and alive
    moves[:] = [(A, 100, "1.1.1.1"), None]
    seen_.clear()
    sober.play(PLAY.format("RequestPrivateGame", ""))
    assert seen_ == []


def test_menu_entry_takeover_and_back(home, monkeypatch):
    with pytest.raises(ValueError):
        servers.set_always(True)
    src = home / ".local/share/flatpak/exports/share/applications/org.vinegarhq.Sober.desktop"
    src.parent.mkdir(parents=True)
    src.write_text("[Desktop Entry]\nName=Sober\nExec=/usr/bin/flatpak run org.vinegarhq.Sober @@u %u @@\nMimeType=x-scheme-handler/roblox-player;\nActions=config\n\n[Desktop Action config]\nExec=flatpak run org.vinegarhq.Sober config\n")
    servers.set_always(True)
    text = servers.entry().read_text()
    assert servers.always() and "play.sh\" %u" in text and "roblox-player" in text and "Exec=flatpak run org.vinegarhq.Sober config" in text
    fake = home / "bin"
    fake.mkdir()
    (fake / "flatpak").write_text(f'#!/bin/sh\necho "$@" > {home}/opened\n')
    (fake / "flatpak").chmod(0o755)
    sh = home / ".local/share/kali-glass/play.sh"
    sh.write_text(sh.read_text().replace("[ -x '", "[ -x '/gone"))                       # KALI GLASS was removed: Roblox still opens
    subprocess.run([str(sh), "roblox://a b"], env={"PATH": f"{fake}:/usr/bin:/bin"}, check=True)
    assert (home / "opened").read_text().strip() == "run org.vinegarhq.Sober roblox://a b"
    servers.set_always(False)
    assert not servers.entry().exists()
    servers.entry().write_text("mine")
    with pytest.raises(ValueError):
        servers.set_always(True)
    servers.set_always(False)
    assert servers.entry().read_text() == "mine"


# ---------------------------------------------------------------- looks
def test_pointers(home, app):
    with pytest.raises(ValueError):
        looks.put("ring", "#ffffff")                     # nothing is written where it would do nothing
    apk = home / ".var/app/org.vinegarhq.Sober/data/sober/packages/x/com.roblox.client/base.apk"
    apk.parent.mkdir(parents=True)
    with zipfile.ZipFile(apk, "w") as z:
        for n in ("textures/Cursors/KeyboardMouse/ArrowCursor.png", "textures/MouseLockedCursor.png", "textures/other.png"):
            z.writestr("assets/content/" + n, "x")
    for k in looks.STYLES:
        looks.put(k, "#5cc8f5")
        files = {p.name for p in looks.overlay().rglob("*.png")}
        assert files == {"ArrowCursor.png", "MouseLockedCursor.png"} and looks.now() == k
        img = QImage(str(next(looks.overlay().rglob("ArrowCursor.png"))))
        assert img.width() == 64 and any(img.pixelColor(x, 32 + y).alpha() for x in range(20, 44) for y in range(-12, 13))
    looks.put("", "")
    assert not list(looks.overlay().rglob("*.png")) and looks.now() == ""
    mine = looks.overlay() / "content/textures/MouseLockedCursor.png"
    mine.write_text("someone else's")
    with pytest.raises(ValueError):
        looks.put("dot", "#ffffff")
    assert mine.read_text() == "someone else's"


def test_shapes_of_an_older_version_are_taken_out(home):
    old = looks.overlay() / "content/avatar/heads/head.mesh"
    old.parent.mkdir(parents=True)
    old.write_text("x")
    looks.write_json(looks._note(), {"headless": ["content/avatar/heads/head.mesh"]})
    looks.retire()
    assert not old.exists() and looks.made() == {}


def test_shop_asks_with_several_words(monkeypatch):
    def one(words, keep):
        if words == "bad":
            raise OSError("down")
        return [{"id": 1, "bundle": True, "name": "a", "price": 90}, {"id": len(words), "bundle": False, "name": words, "price": 5}]
    monkeypatch.setattr(servers, "shop", one)
    assert [i["id"] for i in servers.shop_all(("bad", "four", "fives"), None)] == [4, 5, 1]
    with pytest.raises(OSError):
        servers.shop_all(("bad",), None)


def test_own_body_file(home, tmp_path, monkeypatch):
    good = tmp_path / "rightleg.mesh"
    good.write_bytes(looks._nothing())
    with pytest.raises(ValueError, match="Open Roblox"):
        looks.put_shape(good)
    apk = home / ".var/app/org.vinegarhq.Sober/data/sober/packages/x/com.roblox.client/base.apk"
    apk.parent.mkdir(parents=True)

    def pack(*names):
        with zipfile.ZipFile(apk, "w") as z:
            for n in names:
                z.writestr("assets/content/" + n, "x")
    pack("textures/a.png")
    with pytest.raises(ValueError, match="no longer holds"):
        looks.put_shape(good)
    pack("avatar/meshes/rightleg.mesh", "avatar/meshes/leftleg.mesh", "avatar/heads/head.mesh", "avatar/heads/headA.mesh", "fonts/BuilderSans-Regular.otf", "textures/Cursors/KeyboardMouse/ArrowCursor.png")
    bad = tmp_path / "cut.mesh"
    for data in (b"", b"<html>", looks._nothing()[:-4]):
        bad.write_bytes(data)
        with pytest.raises(ValueError, match="whole"):
            looks.put_shape(bad)
    assert looks.put_shape(good) == (1, 2) and looks.put_shape(good) == (1, 2)          # again with another file is fine
    assert len(list(looks.overlay().rglob("*.mesh"))) == 3
    looks.retire()                                       # the clean-up of old versions leaves it alone
    assert len(looks.shape()) == 3
    assert looks.shape_seen() == ""                      # no map joined since
    monkeypatch.setattr(looks.os, "statvfs", lambda p: type("V", (), {"f_flag": 0}))
    logs, clock = looks._root() / "sober_logs", [time.time()]
    logs.mkdir(parents=True)
    monkeypatch.setattr(looks.time, "time", lambda: clock[0])
    log_ = logs / "a.log"

    def say(text):
        log_.write_text(text)
        os.utime(log_, (clock[0] + 60,) * 2)
    opened = lambda fs, yes=True: [os.utime(f, (f.stat().st_mtime + (30 if yes else 0), f.stat().st_mtime)) for f in fs]
    body = lambda: [looks.overlay() / n for n in looks.shape()]
    spare = lambda: [looks.overlay() / n for n in looks._probe()[0]]
    say("starting")
    assert looks.shape_seen() == ""                      # the menu alone loads no body
    say("Joining game 'x' place 1 at 1.1.1.1")
    assert looks.shape_seen() == ""                      # still loading
    assert len(spare()) == 2 and spare()[0].read_bytes() == b"x"
    opened(spare()[:1])
    clock[0] += 26
    assert looks.shape_seen() == "none" and not spare() and not list(looks.overlay().rglob("*.otf"))
    assert looks.shape_seen() == "none"                  # remembered after the test files are gone
    opened(body()[:1])
    assert looks.shape_seen() == "leg"                   # a later map did use it
    opened(body()[1:2])
    assert looks.shape_seen() == "both"
    looks.put_shape(good)
    say("Joining game 'x' place 1 at 1.1.1.1")
    opened(body() + spare(), False)
    looks.shape_seen()
    clock[0] += 26
    assert looks.shape_seen() == "dead"
    looks.put_shape(good)
    clock[0] += 90000
    looks.retire()
    assert not spare() and len(looks.shape()) == 3       # old test files go at the next start, the try stays
    monkeypatch.setattr(looks.os, "statvfs", lambda p: type("V", (), {"f_flag": os.ST_NOATIME}))
    say("Joining game 'x' place 1 at 1.1.1.1")
    assert looks.shape_seen() == "blind"
    (home / "Downloads").mkdir()
    (home / "Downloads/rightleg(1).mesh").write_bytes(good.read_bytes())
    (home / "Downloads/rightleg.mesh").write_bytes(b"cut")
    assert looks.find_mesh().name == "rightleg(1).mesh"
    looks.clear_shape()
    assert looks.shape_seen() == ""
    assert not list(looks.overlay().rglob("*.mesh")) and looks.shape() == []
    foreign = looks.overlay() / looks.LEG
    foreign.write_text("someone else's")
    with pytest.raises(ValueError, match="Another tool"):
        looks.put_shape(good)
    assert foreign.read_text() == "someone else's"


# ---------------------------------------------------------------- Roblox's own settings, flags, words
def test_own_settings(home):
    f = home / ".var/app/org.vinegarhq.Sober/data/sober/appData/GlobalBasicSettings_13.xml"
    f.parent.mkdir(parents=True)
    f.write_text('<roblox><int name="FramerateCap">240</int><bool name="ReducedMotion">false</bool><token name="SavedQualityLevel">3</token><float name="MasterVolume">0.5</float></roblox>')
    for name, was, new in (("FramerateCap", 240, 9999), ("ReducedMotion", False, True), ("SavedQualityLevel", 3, 0), ("MasterVolume", .5, .25)):
        assert roblox.own(name) == (was, "")
        roblox.set_own(name, new)
        assert roblox.own(name)[0] == new
    assert roblox.own("Nothing")[0] is None and f.read_text().count("<") == 10


def test_flag_doctor(home):
    ff.write_json(ff._every_file(), {"DFIntTaskSchedulerTargetFps": "60", "FFlagDebugSkyGray": "False"})
    d = ff.doctor({"FFlagDebugSkyGray": True, "DFIntTaskSchedulerTargetFps": 9999, "FFlagMadeUpByAVideo": True, "FFlagDebugGraphicsPreferD3D11": True})
    assert d == {"works": ["FFlagDebugSkyGray"], "ignored": ["DFIntTaskSchedulerTargetFps"], "unreal": ["FFlagMadeUpByAVideo"], "elsewhere": ["FFlagDebugGraphicsPreferD3D11"]}
    assert "9999" in ff.instead("DFIntTaskSchedulerTargetFps") and ff.instead("FFlagDebugSkyGray") == ""


def test_song_names_and_timed_words(monkeypatch):
    assert live.tidy("Some Singer - A Song (Official Video)", "SomeSingerVEVO") == ("A Song", "Some Singer")
    assert live.tidy("A Song [Lyrics]", "Some Singer - Topic") == ("A Song", "Some Singer")
    assert live.timed("[ar:x]\n[00:02.50]two\n[00:01.00][00:03.00]one\nplain") == [(1.0, "one"), (2.5, "two"), (3.0, "one")]
    hits = [{"duration": 300, "syncedLyrics": "[00:01.00]other version"}, {"duration": 201, "syncedLyrics": "[00:01.00]right"}, {"duration": 200, "syncedLyrics": None}]
    monkeypatch.setattr(live, "_json", lambda url, **q: hits)
    assert live.lyrics("A Song", "Some Singer", 200) == [(1.0, "right")] and live.lyrics("A Song", "Some Singer", 100) == []


def test_distance_guess(monkeypatch):
    import math
    spots = {"": (24.7, 46.7, "Riyadh"), "1": (50.1, 8.7, "Frankfurt"), "2": (37.4, -122.1, "Palo Alto")}
    monkeypatch.setattr(servers, "where", lambda ip="": (math.radians(spots[ip][0]), math.radians(spots[ip][1]), spots[ip][2]))
    assert 60 < servers.guess("1") < 100 < servers.guess("2") < 260


def test_password_window_falls_back_to_a_terminal(tmp_path, monkeypatch):
    from kaliglass.core import util
    (tmp_path / "pkexec").write_text('#!/bin/sh\necho "Error creating textual authentication agent: Error opening current controlling terminal for the process (/dev/tty)" >&2; exit 127\n')
    (tmp_path / "xterm").write_text('#!/bin/sh\nshift; exec "$@"\n')
    (tmp_path / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
    for n in ("pkexec", "xterm", "sudo"):
        (tmp_path / n).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setattr(util, "AGENTS", ())
    monkeypatch.setattr(util, "TERMINALS", (("xterm", "-e"),))
    assert util.as_root("sh", "-c", 'echo "$1" > "$2"', "x", "it's here", str(tmp_path / "made")) == (True, "")
    assert (tmp_path / "made").read_text() == "it's here\n"
    assert not util.as_root("false")[0]


# ---------------------------------------------------------------- login screen
def test_login_files_and_way_back(home, app, tmp_path, monkeypatch):
    conf, kept, theme = tmp_path / "greeter.conf", tmp_path / "greeter.conf.old", tmp_path / "theme"
    before = "# note\n[greeter]\n#background=\nbackground = /old.png\nkeyboard = onboard\n\n[monitor: DP-1]\nbackground = /b.png\n"
    conf.write_text(before)
    monkeypatch.setattr(login, "CONF", conf)
    monkeypatch.setattr(login, "KEPT", kept)
    d = login.prepare(themes.load_all()["abyss"], 1280, 720)
    for _ in range(2):                                   # twice: the kept copy must stay the original
        subprocess.run(["sh", "-c", login.INSTALL, "x", str(d), str(conf), str(kept), str(theme)], check=True)
    now = conf.read_text()
    assert "keyboard = onboard" in now and "/old.png" not in now and "[monitor: DP-1]\nbackground = /b.png" in now and "theme-name = KALI-GLASS-Login" in now
    assert kept.read_text() == before and {p.name for p in theme.rglob("*.*")} >= {"gtk.css", "pane.png", "login.png", "face.png"}
    subprocess.run(["sh", "-c", login.REMOVE, "x", str(conf), str(kept), str(theme)], check=True)
    assert conf.read_text() == before and not kept.exists() and not theme.exists()


# ---------------------------------------------------------------- screen and blur
def test_monitor_speaks_for_itself():
    raw = bytearray(128)
    raw[54:72] = b"\0\0\0\xfc\0Z-EDGE UG27\n  "[:18].ljust(18, b" ")
    raw[72:90] = b"\0\0\0\xfd\0" + bytes([48, 240]) + bytes(11)
    hexed = "\n".join("\t\t" + raw[i:i + 16].hex() for i in range(0, 128, 16))
    text = f"HDMI-0 connected primary 1920x1080+0+0\n\tEDID: \n{hexed}\n\tCTM: 0\n   1920x1080 60.00*+ 165.00\nDP-0 disconnected\n"
    assert display.edids(text) == {"HDMI-0": ("Z-EDGE UG27", 240)}
    assert [m[2] for m in display.parse(text)[0]["modes"]] == [60.0, 165.0]


def test_old_blur_settings_are_renewed(home):
    class Be:
        id = "xfce"
    assert not effects.refresh(Be, {})                   # never used: nothing is created
    effects.write_atomic(effects.config_file(), 'blur-background-exclude = [ "window_type = \'desktop\'" ];')
    assert effects.refresh(Be, {}) and "window_type = 'dock'" in effects.config_file().read_text() and "!focused" in effects.config_file().read_text() and not effects.refresh(Be, {})


# ---------------------------------------------------------------- cities, before joining
RIYADH = (24.7, 46.7)


def globe_world(monkeypatch, pings, listed, region=()):
    """The web as it answered on 2026-12-31, with other names in it."""
    pings = {**pings, **{regions.door(ip): ms for ip, ms in pings.items()}}          # the machine beside each server answers for it
    import math
    monkeypatch.setattr(servers, "where", lambda ip="": (*(math.radians(v) for v in RIYADH), "Riyadh"))
    monkeypatch.setattr(servers, "ping", lambda ip: pings.get(ip))
    monkeypatch.setattr(servers, "quality", lambda ip: pings.get(ip) and (pings[ip], 0, 0))
    monkeypatch.setattr(regions.route, "farthest", lambda ip: None)
    regions.cities.cache_clear()
    sites = {A: ("Frankfurt am Main", "128.116.44.33"), B: ("Mumbai", "128.116.50.33"), C: ("Doha", "128.116.60.33"), D: ("Singapore", "128.116.70.33")}
    entry = lambda i: {"server_id": i, "city": sites[i][0], "country": "x", "ip_address": sites[i][1], "datacenter_id": 1}

    def get(url):
        if "datacenters/list" in url:
            raise OSError("down")                          # the shipped list steps in
        if "/servers/Public" in url:
            return {"data": [{"id": i, "playing": n, "maxPlayers": 12, "fps": 60, "ping": 9} for i, n in listed.items()]}
        if "servers/details" in url:
            return {"status": "success", "servers": [entry(i) for i in url.split("server_ids=")[1].split(",")]}
        if "servers/region" in url:
            return {"status": "success", "disabled": False, "servers": [entry(i) for i in region if sites[i][0].lower() in urllib.parse.unquote(url)]}
        raise OSError(url)
    monkeypatch.setattr(servers, "_get", get)


def test_nearest_server_is_known_before_joining(home, monkeypatch):
    globe_world(monkeypatch, {"128.116.44.33": 95, "128.116.50.33": 60}, {A: 3, B: 11, D: 2})
    got = regions.offers(1)
    assert [(s["city"], s["ms"], s["measured"]) for s in got][:2] == [("Mumbai", 60, True), ("Frankfurt am Main", 95, True)] and got[2]["city"] == "Singapore" and not got[2]["measured"]
    rows, me = regions.table()
    assert rows[0]["city"] == "Doha" and {r["city"]: r["ms"] for r in rows}["Mumbai"] == 60 and round(me[0], 1) == 24.7
    globe_world(monkeypatch, {"128.116.60.33": 14}, {A: 3, B: 11}, region=(C,))                  # a rare near city, not in Roblox's short list
    assert regions.offers(1)[0]["id"] == C and regions.offers(1)[0]["playing"] is None
    monkeypatch.setattr(servers, "_get", lambda url: (_ for _ in ()).throw(OSError("offline")))
    regions.cities.cache_clear()
    assert regions.offers(1) == []


def test_addresses_from_outside_are_checked(monkeypatch):
    monkeypatch.setattr(servers, "_get", lambda url: {"servers": [{"server_id": A, "city": "X", "ip_address": "-f 1.1.1.1"}, {"server_id": B, "city": "X", "ip_address": "1.2.3.4"}]})
    assert [s["server_id"] for s in regions._spots("x")] == [B]


def rows(*what):
    return [{"id": i, "city": c, "ms": ms, "measured": True, "playing": 1, "maxPlayers": 9} for i, c, ms in what]


def test_the_link_opens_on_the_best_server_and_a_near_first_one_is_left_for_a_nearer(sober, monkeypatch):
    monkeypatch.setattr(regions, "offers", lambda place, few=False, land="": rows((C, "Doha", 20), (B, "Mumbai", 60)))
    assert sober.ahead(PLAY.format("RequestGame", "")).endswith(f"placeId=4924922222&gameInstanceId={C}")
    world(monkeypatch, {"a": 80, "c": 21})
    assert sober.find(first(sober))[0] == C and len(sober.links()) == 1
    assert sober.pick(4924922222, 30, {}, 0) is None                          # 10 ms are not worth a new start


def test_a_website_link_goes_straight_to_the_best_server(sober, monkeypatch):
    import threading
    monkeypatch.setattr(regions, "offers", lambda place, few=False, land="": rows((C, "Doha", 20)))
    monkeypatch.setattr(servers, "where", lambda ip="": (.4, .9, "Doha"))
    world(monkeypatch, {"c": 21})
    th = threading.Thread(target=sober.play, args=(PLAY.format("RequestGame", ""),))
    th.start()
    end = time.time() + 15
    while not servers.playing() and time.time() < end:
        time.sleep(.2)
    assert servers.playing()["city"] == "Doha" and servers.playing()["ms"] == 21 and len(sober.links()) == 1 and sober.links()[0].endswith(C)
    subprocess.run(["flatpak", "kill", "org.vinegarhq.Sober"])
    th.join(10)
    assert not th.is_alive() and servers.playing() is None


def test_a_better_server_while_playing(sober, monkeypatch):
    monkeypatch.setattr(regions, "offers", lambda place, few=False, land="": rows((C, "Doha", 20)))
    monkeypatch.setattr(sober, "note_playing", lambda *a: None)
    world(monkeypatch, {"a": 90})
    j, asked = first(sober), []
    monkeypatch.setattr(servers, "ask", lambda *a: asked.append(a) or False)
    assert not sober.better(j, True) and asked and not sober.better(j, True) and len(asked) == 1            # once per ten minutes
    sober.next, sober.s["finder_watch"] = 0, "move"
    assert not sober.better(j, False)                                      # a friend's or a private server
    sober.next = 0
    assert sober.better(j, True) and sober.wait_join({A}, 10)[0] == C


def test_flags_are_written_again(home):
    f = ff.SoberTarget().path
    f.parent.mkdir(parents=True)
    f.write_text('{"fflags": {"FFlagOther": true}}')
    servers.keep_flags({"FFlagDebugSkyGray": True})
    assert ff.SoberTarget().read() == {"FFlagOther": True, "FFlagDebugSkyGray": True}
    servers.keep_flags(None)


# ---------------------------------------------------------------- any size at the full rate
def test_stretched_size(home, tmp_path, monkeypatch):
    (tmp_path / "xrandr").write_text(f"""#!/bin/sh
echo "$@" >> {tmp_path}/calls
case "$*" in *scale-from*) [ ! -e {tmp_path}/refuse ]; exit;; --prop) cat {tmp_path}/now;; esac
""")
    (tmp_path / "xrandr").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setattr(display, "session_type", lambda: "x11")
    monkeypatch.setattr(display.time, "sleep", lambda s: None)
    two = "DP-4 connected primary {}+0+0\n   1920x1080 240.00*+ 60.00\nHDMI-0 connected 1920x1080+{}+0\n   1920x1080 60.00*+\n"
    (tmp_path / "now").write_text(two.format("1920x1080", 1920))
    mode = (1920, 1080, 240.0, "1920x1080")
    assert display.apply("DP-4", mode, (1280, 960))[0]
    call = (tmp_path / "calls").read_text().splitlines()[-1]
    assert call == "--output DP-4 --mode 1920x1080 --rate 240.00 --scale-from 1280x960 --output HDMI-0 --pos 1280x0"
    (tmp_path / "now").write_text(two.format("1280x960", 1280))
    assert display.fake_size(display.screens()[0][0]) == (1280, 960) and display.fake_size(display.screens()[0][1]) is None
    display.keep_fake("DP-4", mode, (1280, 960))
    assert display.bring_back()[0] and "--screen" in display._login().read_text()
    assert display.apply("DP-4", mode)[0] and (tmp_path / "calls").read_text().splitlines()[-1].endswith("--scale 1x1 --output HDMI-0 --pos 1920x0")
    display.forget_fake()
    assert not display._login().exists() and not display.bring_back()[0]
    (tmp_path / "refuse").touch()
    assert not display.apply("DP-4", mode, (1024, 768))[0]
    assert (tmp_path / "calls").read_text().splitlines()[-1] == "--output DP-4 --mode 1920x1080 --rate 240.00"         # never left dark


def test_the_earth_is_closed_from_every_side(app):
    """Known land and sea from views that have land right behind the Earth."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter
    from kaliglass.ui import globe
    for (lat, lon), green in (((0, -170), False), ((0, 20), True), ((-60, 20), False), ((55, 90), True), ((-25, 134), True), ((30, -40), False), ((-85, 60), True)):
        img = QImage(200, 200, QImage.Format_RGB32)
        img.fill(0)
        p = QPainter(img)
        globe.paint(p, QRectF(0, 0, 200, 200), lat, lon)
        p.end()
        c = img.pixelColor(100, 100)
        assert (c.green() > c.blue()) == green, (lat, lon, c.name())


# ---------------------------------------------------------------- 1.5: country, search, sky, wallpaper, settings
def counted(monkeypatch, n):
    monkeypatch.setattr(regions, "counts", lambda place: n if place != regions.BIG else {"Frankfurt am Main": 9, "Mumbai": 9, "Singapore": 9})


def test_a_country_is_kept_and_an_empty_city_is_never_the_nearest(home, monkeypatch):
    globe_world(monkeypatch, {"128.116.44.33": 95, "128.116.50.33": 60}, {A: 3, B: 11, D: 2})
    counted(monkeypatch, None)
    rows, _ = regions.table()
    assert rows[0]["city"] == "Mumbai" and next(r for r in rows if r["city"] == "Doha")["n"] == 0          # Roblox lists it, but runs nothing there
    counted(monkeypatch, {"Frankfurt am Main": 40, "Mumbai": 7})
    assert [(k, n) for k, _, n in regions.lands(regions.table(1)[0])][:2] == [("IN", 7), ("DE", 40)] and regions.lands(regions.table(1)[0])[-1][2] == 0
    assert {s["id"] for s in regions.offers(1, land="DE")} == {A} and regions.offers(1, land="QA") == []
    assert regions.country_at((25.3, 51.5)) == "QA" and set(regions.NAMES) == {c["country"] for c in regions.shipped()}


def test_the_finder_goes_on_until_the_country_is_right(sober, monkeypatch):
    monkeypatch.setattr(regions, "offers", lambda place, few=False, land="": rows((C, "Mumbai", 60)) if land == "IN" else [] if land else rows((B, "Paris", 20)))
    monkeypatch.setattr(sober, "inside", lambda ip, land: ip.endswith(".3"))
    world(monkeypatch, {"a": 20, "b": 20, "c": 60})
    sober.s["finder_country"] = "IN"
    assert sober.ahead(PLAY.format("RequestGame", "")).endswith(C)
    assert sober.find(first(sober))[0] == C                       # 60 ms in the right country beats 20 ms in the wrong one
    sober.s["finder_country"], said = "QA", []
    monkeypatch.setattr(servers, "say", said.append)
    assert sober.ahead(PLAY.format("RequestGame", "")).endswith(B) and "Qatar" in said[0]       # nothing there: said, not silent


def test_a_server_picked_by_hand_is_left_alone(sober, monkeypatch):
    assert not servers.wished()
    monkeypatch.setattr(sober.sober, "running", lambda: True)
    monkeypatch.setattr(sober.sober, "start", lambda url="": None)
    monkeypatch.setitem(sober.s, "roblox_fullscreen", False)
    sober.play(servers.link(1234, C))
    assert servers.wished()


def test_search_and_shop_answers(monkeypatch):
    game = {"universeId": 66, "rootPlaceId": 4924922222, "name": "Murder Mystery 2", "playerCount": 5, "creatorName": "N"}
    monkeypatch.setattr(servers, "_get", lambda url: {"searchResults": [{"contentGroupType": "Game", "contents": [game, {**game, "isSponsored": True}]}, {"contentGroupType": "User", "contents": [{}]}]})
    assert servers.search("murder & 2") == [{"id": 66, "name": "Murder Mystery 2", "place": 4924922222, "players": 5, "by": "N"}]
    thing = {"id": 5, "itemType": "Asset", "assetType": 8, "name": "Headless Head", "price": 95}
    monkeypatch.setattr(servers, "_get", lambda url: {"data": [thing, {**thing, "price": None}, {**thing, "isOffSale": True}, {**thing, "id": 6, "itemType": "Bundle", "bundleType": 4}]})
    assert [(i["id"], i["bundle"]) for i in servers.shop("x", lambda i: True)] == [(6, True), (5, False)]


def test_pictures_come_only_from_roblox(home, monkeypatch):
    monkeypatch.setattr(servers, "_get", lambda url: {"data": [{"targetId": 1, "imageUrl": "https://evil.example/rbxcdn.com/x"}, {"targetId": 2, "imageUrl": "file:///etc/passwd"}]})
    assert servers.pictures([1, 2]) == {}


def test_settings_keep_what_others_saved(home):
    from kaliglass.core.settings import Settings
    a, b = Settings(), Settings()
    a.put("finder_country", "QA")
    b.put("roblox_fps", 144)                                       # another process, started before
    f = json.loads(a.path.read_text())
    a.path.write_text(json.dumps({**f, "from_the_future": 1}))     # a newer version ran here once
    b.put("finder_few", True)
    f = json.loads(a.path.read_text())
    assert (f["finder_country"], f["roblox_fps"], f["finder_few"], f["from_the_future"]) == ("QA", 144, True, 1)


def ktx(w, h, steps):
    out, data = struct.pack("<12s13I", b"\xabKTX 11\xbb\r\n\x1a\n", 0x04030201, 0, 1, 0, 0x8D64, 0x1907, w, h, 0, 0, 1, steps, 8) + b"extra..!", 0
    for k in range(steps):
        n = max(1, (w >> k) + 3 >> 2) * max(1, (h >> k) + 3 >> 2) * 8
        out += struct.pack("<I", n) + bytes(n)
    return out


def test_sky_is_packed_like_roblox_packs_it(home, app):
    from kaliglass.core import looks, sky
    from PySide6.QtGui import QColor, QImage
    plain = QImage(64, 64, QImage.Format_RGB32)
    plain.fill(QColor(200, 100, 50))
    own = ktx(64, 64, 7)
    got = sky.like(own, plain)
    assert len(got) == len(own) and got[:72] == own[:72] and got != own
    r, g, b = ((got[76] >> 3) * 255 // 31, (got[77] >> 3) * 255 // 31, (got[78] >> 3) * 255 // 31)
    assert abs(r - 200) < 9 and abs(g - 100) < 9 and abs(b - 50) < 9
    dds = b"DDS " + struct.pack("<7I", 124, 0, 64, 64, 0, 0, 1) + bytes(52) + b"DXT1" + bytes(40) + bytes(16 * 16 * 8)
    assert len(dds) == 128 + 2048 and len(sky.like(dds, plain)) == len(dds)
    with pytest.raises(ValueError):
        sky.like(b"something new", plain)

    apk = home / ".var/app/org.vinegarhq.Sober/data/sober/packages/x/com.roblox.client/base.apk"
    apk.parent.mkdir(parents=True)
    with zipfile.ZipFile(apk, "w") as z:
        for side in sky.FACES:
            z.writestr(f"assets/android/textures/sky/sky512_{side}.tex", ktx(16, 16, 1))
    folder = looks.overlay() / "android/textures/sky"
    sky.put("nebula")
    assert sky.now()["sky"] == "nebula" and len(list(folder.glob("*.tex"))) == 6
    sky.put("sunset")
    sky.put("")
    assert not list(folder.glob("*.tex")) and sky.now() == {}
    (folder / "sky512_up.tex").write_bytes(b"someone else's")
    with pytest.raises(ValueError):
        sky.put("stars")
    assert (folder / "sky512_up.tex").read_bytes() == b"someone else's"


def test_wallpaper_comes_back_at_login(home, monkeypatch):
    from kaliglass.core.settings import Settings
    pic, mine = home / "a.png", home / "mine.png"
    pic.touch(), mine.touch()
    Settings().put("wallpaper_on", [str(pic), "zoom"])
    display.at_login()
    assert "--screen" in display._login().read_text()
    shown = {}

    class Desk:
        refresh = lambda self: None
        current_wallpaper = lambda self, n, exact: (shown.get(n, ""), 5)

        def set_wallpaper(self, path, mode, names):
            shown.update(dict.fromkeys(names, path))
            return True, ""
    monkeypatch.setattr(display.time, "sleep", lambda s: None)
    monkeypatch.setattr(display, "painter_running", lambda: True)
    monkeypatch.setattr(display, "screens", lambda: ([{"name": "DP-4", "current": 1}, {"name": "HDMI-0", "current": 1}], ""))
    assert display.bring_back_wallpaper(Desk()) and shown == {"DP-4": str(pic), "HDMI-0": str(pic)}
    shown["DP-4"] = str(mine)                                      # chosen by hand in XFCE
    display.bring_back_wallpaper(Desk())
    assert shown["DP-4"] == str(mine)
    Settings().put("wallpaper_on", None)
    display.at_login()
    assert not display._login().exists()


def test_masterstrap_gets_the_link_and_a_missing_one_falls_back(home, monkeypatch):
    s = {"runner": "masterstrap"}
    monkeypatch.setattr(ff.shutil, "which", lambda n: None)
    assert ff.runner(s).id == "sober"
    exe = home / ".local/bin/masterstrap"
    exe.parent.mkdir(parents=True)
    exe.write_text(f'#!/bin/sh\necho "$1" > {home}/got\n')
    exe.chmod(0o755)
    ff.runner(s).start("roblox://experiences/start?placeId=5")
    end = time.time() + 5
    while not (home / "got").exists() and time.time() < end:
        time.sleep(.05)
    time.sleep(.1)
    assert (home / "got").read_text().strip() == "roblox://experiences/start?placeId=5"


def test_sums():
    from kaliglass.core import quick
    assert quick.total("12*(3+4)") == "84" and quick.total("10/4") == "2.5"
    assert [quick.total(x) for x in ("5", "9**9**9", "1/0", "__import__('os')", "2024-")] == [None] * 5


# ---------------------------------------------------------------- 1.6: servers that let you in, flags that still exist, the self-check
def test_an_almost_full_server_is_not_the_first_choice(home, monkeypatch):
    globe_world(monkeypatch, {"128.116.44.33": 62, "128.116.50.33": 60}, {A: 5, B: 12 - 1})
    assert [s["id"] for s in regions.offers(1)] == [A, B]                # one free place is gone before Roblox has opened
    now = time.strftime("%Y-%m-%dT%H:%M:%S.5Z", time.gmtime(time.time() - 600))
    assert regions.minutes(now) in (9, 10, 11) and regions.minutes(None) is None and regions.minutes("x") is None


def test_one_end_of_the_list_is_enough(home, monkeypatch):
    globe_world(monkeypatch, {"128.116.44.33": 62}, {A: 5})
    both = servers._get
    monkeypatch.setattr(servers, "_get", lambda url: (_ for _ in ()).throw(OSError("429")) if "sortOrder=Asc" in url else both(url))
    assert regions.offers(1)[0]["playing"] == 5


def test_a_server_that_does_not_open_is_left_for_the_next(sober, monkeypatch):
    import threading
    monkeypatch.setattr(regions, "offers", lambda place, few=False, land="": rows((B, "Mumbai", 60), (C, "Mumbai", 61)))
    monkeypatch.setattr(servers, "STUCK", 1)
    monkeypatch.setattr(servers, "lately", lambda: [{"root": 1, "name": "x", "time": 0}])
    monkeypatch.setattr(servers, "joins", lambda text, out: real(text.replace(B, "full"), out))
    real = servers.joins.__wrapped__ if hasattr(servers.joins, "__wrapped__") else JOINS
    monkeypatch.setattr(sober, "note_playing", lambda *a: None)
    world(monkeypatch, {"c": 61})
    log = servers.Log.look
    monkeypatch.setattr(servers.Log, "look", lambda self: (log(self), setattr(self, "awake", self.awake or self.path and time.time() or 0))[0])
    th = threading.Thread(target=sober.play, args=(PLAY.format("RequestGame", ""),))
    th.start()
    end = time.time() + 20
    while len(sober_links(sober)) < 2 and time.time() < end:
        time.sleep(.2)
    time.sleep(1.5)
    assert [u[-36:] for u in sober.links()] == [B, C] and any("did not let you in" in s for s in sober.said)
    subprocess.run(["flatpak", "kill", "org.vinegarhq.Sober"])
    th.join(10)
    assert not th.is_alive()


JOINS = servers.joins


def sober_links(s):
    try:
        return s.links()
    except OSError:
        return []


def test_disabled_and_silent_are_told_apart(monkeypatch):
    regions._counts.clear()
    monkeypatch.setattr(servers, "_get", lambda url: {"disabled": True, "counts": {}})
    assert regions.counts(7) is None and regions.trouble[7] == ""
    regions._counts.clear()
    monkeypatch.setattr(servers, "_get", lambda url: (_ for _ in ()).throw(OSError("403")))
    assert regions.counts(7) is None and regions.trouble[7] == "403"


def test_self_check_tells_what_it_found(home, monkeypatch):
    from kaliglass.core import checkup
    f = ff.SoberTarget().path
    f.parent.mkdir(parents=True)
    f.write_text('{"fflags": {"FFlagDebugSkyGray": true, "FFlagDisablePostFx": true}}')
    monkeypatch.setattr(servers, "_get", lambda url: {"data": [1, 2]} if "Public" in url else (_ for _ in ()).throw(OSError("403")))
    monkeypatch.setattr(servers, "ping", lambda ip: 95)
    t = checkup.text(checkup.look(Settings()))
    assert "[ok] Roblox: server list: 2," in t and "[NO] RoValra: cities of the servers: OSError: 403" in t and "2 flags in ~/" in t and "allowed: 1" in t and str(home) not in t
    assert ff.doctor({"FFlagDisablePostFx": True})["unreal"]


# ---------------------------------------------------------------- 1.6.1: what Sober read, maps that sort their players, a start of its own
SAID = """info: app: fs_init
info: app: using config: {
    "use_opengl": false,
    "fflags": {
        "FFlagDebugSkyGray": true,
        "DFIntTextureQualityOverride": 3
    },
    "enable_gamemode": true
}
info: app: lifecycle: check_security delta=1ms
"""


def test_flags_sober_says_it_read(home):
    assert servers.loaded(SAID) == {"FFlagDebugSkyGray": True, "DFIntTextureQualityOverride": 3} and servers.loaded("nothing") is None and servers.loaded("using config: {\n  broken\n}\n") is None
    from kaliglass.core import checkup
    d = home / ".var/app/org.vinegarhq.Sober/data/sober/sober_logs"
    d.mkdir(parents=True)
    (d / "a.log").write_text(SAID)
    s = Settings()
    s["flags_on"] = {"FFlagDebugSkyGray": True, "FIntDebugForceMSAASamples": 4}
    assert (False, "Flags Sober read at its last start", "2, missing: FIntDebugForceMSAASamples") in checkup.look(s)


def test_a_map_that_sorts_its_players_is_left_alone(sober, monkeypatch):
    monkeypatch.setattr(regions, "offers", lambda *a, **k: 1 / 0)
    assert sober.plan(servers.link(142823291)) == [servers.link(142823291)]
    moves = [(A, 142823291, "1.1.1.1"), None]
    monkeypatch.setattr(servers, "game", lambda place: {"id": 66654135, "name": "MM2", "root": place})
    monkeypatch.setattr(sober, "launch", lambda url: setattr(sober, "log", servers.Log(0)))
    monkeypatch.setattr(sober, "wait_join", lambda *a, **k: moves.pop(0))
    monkeypatch.setattr(sober.sober, "running", lambda: False)
    monkeypatch.setattr(sober, "find", lambda j: 1 / 0)
    sober.play("")
    assert any("Windows" in s for s in sober.said)


def test_sober_starts_on_its_own(home, monkeypatch, tmp_path):
    (tmp_path / "systemd-run").write_text(f'#!/bin/sh\necho "$@" > {tmp_path}/call\n')
    (tmp_path / "flatpak").write_text("#!/bin/sh\n")
    for n in ("systemd-run", "flatpak"):
        (tmp_path / n).chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("DISPLAY", ":7")
    monkeypatch.setattr(ff.Path, "is_dir", lambda self: True)
    ff.SoberTarget().start("roblox://x")
    call = (tmp_path / "call").read_text()
    assert "--user" in call and "--setenv=DISPLAY=:7" in call and call.strip().endswith("flatpak run org.vinegarhq.Sober roblox://x")


# ---------------------------------------------------------------- 1.8: shader, flags of one map, joining again
def test_shader_files_and_start(home, monkeypatch, tmp_path):
    from kaliglass.core import shader
    conf = home / ".var/app/org.vinegarhq.Sober/config/vkBasalt/vkBasalt.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("effects = smaa\n")                                   # the user's own file is kept and comes back
    (tmp_path / "flatpak").write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/calls\n')
    (tmp_path / "flatpak").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    shader.put("sunset", 50, 40)
    text = conf.read_text()
    assert shader.on() and "effects = lut:cas" in text and "casSharpness = 0.40" in text and str(conf.with_name("kali-glass.cube")) in text
    rows = [l for l in conf.with_name("kali-glass.cube").read_text().splitlines() if l[0].isdigit()]
    assert len(rows) == shader.STEPS ** 3 and all(0 <= float(v) <= 1 for l in rows for v in l.split())
    ff.SoberTarget().start("roblox://x")
    shader.put("", 50, 0)
    assert not shader.on() and conf.read_text() == "effects = smaa\n" and not conf.with_name("kali-glass.cube").exists()
    ff.SoberTarget().start("roblox://y")
    time.sleep(.5)
    calls = sorted((tmp_path / "calls").read_text().splitlines())
    assert [c for c in calls if c.startswith("run")] == ["run " + " ".join(shader.env()) + " org.vinegarhq.Sober roblox://x", "run org.vinegarhq.Sober roblox://y"]
    assert [c for c in calls if c.startswith("override")] == ["override --user " + " ".join(shader.env()) + " org.vinegarhq.Sober"]
    for s in shader.STYLES:
        assert shader.shown(s, 0, (.2, .5, .8)) == (.2, .5, .8) and shader.shown(s, 100, (.2, .5, .8)) != (.2, .5, .8)


def test_shader_layer_that_fits_sober(home, monkeypatch, tmp_path):
    from kaliglass.core import shader
    (home / ".var/app/org.vinegarhq.Sober").mkdir(parents=True)
    (tmp_path / "flatpak").write_text(f"""#!/bin/sh
case "$*" in
  "info --show-runtime org.vinegarhq.Sober") echo org.gnome.Platform/x86_64/49;;
  "info --show-metadata org.vinegarhq.Sober") printf '[Application]\\nname=x\\n';;
  "info --show-metadata org.gnome.Platform/x86_64/49") printf '[Extension org.freedesktop.Platform.VulkanLayer]\\nversion=25.08\\ndirectory=lib\\n\\n[Extension org.x]\\nversion=99.99\\n';;
  "list"*) cat {tmp_path}/list;;
  "info --show-origin org.vinegarhq.Sober") echo flathub;;
  *) exit 1;;
esac
""")
    (tmp_path / "flatpak").chmod(0o755)
    (tmp_path / "list").write_text("org.gnome.Platform\t49\norg.freedesktop.Platform.VulkanLayer.vkBasalt\t24.08\n")
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert shader.missing() == ["flatpak", "install", "--user", "-y", "--noninteractive", "flathub", "org.freedesktop.Platform.VulkanLayer.vkBasalt//25.08"]
    (tmp_path / "list").write_text("org.freedesktop.Platform.VulkanLayer.vkBasalt\t25.08\n")
    assert shader.missing() == []


def test_one_map_has_its_own_flags(sober, home):
    f = ff.SoberTarget().path
    f.parent.mkdir(parents=True)
    f.write_text('{"fflags": {"FFlagOther": true, "FFlagDebugSkyGray": true}}')
    sober.s["flags_on"] = {"FFlagDebugSkyGray": True}
    one = next(p for p in ff.presets() if p["id"] == "3-sharp")["flags"]
    sober.s["map_flags"] = {"4924922222": "3-sharp"}
    assert servers.map_flags(sober.s, servers.link(4924922222, A)) == one and servers.map_flags(sober.s, servers.link(5)) is None and servers.map_flags(sober.s, "") is None
    import threading
    th = threading.Thread(target=sober.play, args=(servers.link(4924922222, A),))
    th.start()
    end = time.time() + 15
    while not sober_links(sober) and time.time() < end:
        time.sleep(.1)
    assert ff.SoberTarget().read() == {"FFlagOther": True, **one}
    time.sleep(2)
    subprocess.run(["flatpak", "kill", "org.vinegarhq.Sober"])
    th.join(15)
    assert not th.is_alive() and ff.SoberTarget().read() == {"FFlagOther": True, "FFlagDebugSkyGray": True} and not sober.s["map_left"]


BROKEN = "2026-01-19T04:35:47.008Z,236.0,4686e6c0,7,Warning [FLog::Network] Lost connection with reason : Lost connection to the game server, please reconnect\n2026-01-19T04:35:47.008Z,236.0,471926c0,7 [FLog::Network] Sending disconnect with reason: 277\n"


def test_only_a_broken_line_joins_again(sober, home, monkeypatch):
    logs = home / ".var/app/org.vinegarhq.Sober/data/sober/sober_logs"
    f, join = logs / "x.log", f"Joining game '{A}' place 7 at 128.116.0.1\n"
    for text, lost in ((join, False), (join + BROKEN, True), (join + BROKEN + join, False), (join + "Lost connection with reason : You have been kicked from the game\nSending disconnect with reason: 267\n", False),
                       (join + "Sending disconnect with reason: 278\n", False)):
        f.write_text(text)
        sober.log = servers.Log(0)
        sober.log.look()
        assert sober.log.lost is lost, text
    f.write_text(join + BROKEN)
    hops = []
    monkeypatch.setattr(sober, "hop", lambda place, job: hops.append((place, job)) or (job, place, None))
    sober.log = servers.Log(0)
    sober.log.look()
    assert not sober.rejoin((A, 7, None))                                # off until asked for
    sober.s["rejoin"] = True
    assert [sober.rejoin((A, 7, None)) for _ in range(4)] == [True, True, True, False] and hops == [(7, A)] * 3


def test_glass_over_the_game(home):
    from kaliglass.core import shader
    d = home / ".var/app/org.vinegarhq.Sober/config/vkBasalt"
    shader.put("", 70, 0, True)
    text = (d / "vkBasalt.conf").read_text()
    assert "effects = glass\n" in text and f'reshadeIncludePath = "{d}"' in text and f'reshadeTexturePath = "{d}"' in text and "technique" in (d / "kali-glass.fx").read_text()
    shader.put("night", 70, 20, True)
    assert "effects = glass:lut:cas\n" in (d / "vkBasalt.conf").read_text()
    shader.put("", 70, 0)
    assert not list(d.iterdir())


def test_silent_servers_and_steady_ones(home, monkeypatch):
    from kaliglass.core import regions, route
    way = {"r": None}
    monkeypatch.setattr(route, "farthest", lambda ip: way["r"])
    far = regions.by_distance(5000)
    assert regions.silent("1.1.1.1", 5000) == round(far)                        # nobody answered
    way["r"] = (round(far * 1.3), False)
    assert regions.silent("1.1.1.1", 5000) == round(far * 1.3)                  # a router near the server
    way["r"] = (9, False)
    assert regions.silent("1.1.1.1", 5000) == round(far)                        # a router near home says nothing
    way["r"] = (20, True)
    assert regions.silent("1.1.1.1", 5000) == 20
    me = [50.0, 8.0]
    two = regions.cities()[:2]
    old = {c["city"]: {"ms": regions.by_distance(regions.km(me, c["at"])) * 1.5} for c in two}
    assert 1.4 < regions.bend(me, old) < 1.6 and regions.bend(me, {}) == 1
    assert regions.rough({"jumps": 0, "lost": 1}) == 0 and regions.rough({"jumps": 30, "lost": 3}) == 54
    out = "\n".join(f"64 bytes: time={v} ms" for v in (40, 42, 40, 42))
    monkeypatch.setattr(servers, "run", lambda *a, **k: (True, out))
    assert servers.quality("1.1.1.1") == (41, 2, 6)
    monkeypatch.setattr(servers, "run", lambda *a, **k: (False, ""))
    assert servers.quality("1.1.1.1") is None


def test_time_played_adds_up(home, monkeypatch):
    monkeypatch.setattr(servers, "game", lambda p: {"id": p + 1, "name": "Map", "root": p})
    servers.played(5000, 40)
    servers.spend(5001, 90)
    servers.played(6000, 40)
    servers.played(5000, 30)
    servers.spend(5001, 30)
    assert servers.lately()[0]["spent"] == 120 and servers.lately()[1]["spent"] == 0


def test_idle_warning_comes_twice_and_starts_over(monkeypatch):
    from kaliglass.core import roblox, x11
    now, told, front = [0.0], [], [True]

    class FakeX:
        def windows(self):
            return [{"cls": ["sober"], "type": "_NET_WM_WINDOW_TYPE_NORMAL", "active": front[0]}]

        def idle(self):
            return now[0] if now[0] < 1300 else now[0] - 1300

        def close(self):
            pass

    class Stop:
        def wait(self, s):
            now[0] += 60
            return now[0] > 2000
    monkeypatch.setattr(x11, "X", FakeX)
    monkeypatch.setattr(roblox.time, "time", lambda: now[0])
    roblox.idle_watch(Stop(), told.append)
    assert told == [3, 1]
    now[0], front[0], told[:] = 0.0, False, []          # busy in another window does not count as playing
    roblox.idle_watch(Stop(), told.append)
    assert told == [3, 1]


def test_the_layer_order_stays_with_sober_and_leaves_again(home, monkeypatch):
    from kaliglass.core import shader
    f = home / ".local/share/flatpak/overrides/org.vinegarhq.Sober"
    f.parent.mkdir(parents=True)
    ours = "".join(e.removeprefix("--env=") + "\n" for e in shader.env())
    f.write_text("[Context]\nsockets=x11;\n\n[Environment]\nMINE=1\n" + ours)
    shader._always(False)
    assert f.read_text() == "[Context]\nsockets=x11;\n\n[Environment]\nMINE=1\n"
    f.write_text("[Environment]\nENABLE_VKBASALT=1\n")          # set by the user, not by this app
    shader._always(False)
    assert f.read_text() == "[Environment]\nENABLE_VKBASALT=1\n"
    shader._dir().mkdir(parents=True)
    shader._log().write_text("vkBasalt info:  effects = glass\n")
    assert not shader.drew()                                      # loaded, but no picture was drawn
    shader._log().write_text("vkBasalt debug: current effectString glass\n")
    assert shader.drew() and not shader.drew(time.time() + 9)


def test_windows_sets_become_what_roblox_accepts():
    from kaliglass.core import library, market
    works, extra, fps, left = library.convert({"DFIntTaskSchedulerTargetFps": "240", "FIntRenderShadowIntensity": "0", "FIntRenderGrassDetailStrands": 0, "FFlagDebugSkyGray": "True",
                                               "DFIntConnectionMTUSize": 1472, "FIntTerrainArraySliceSize": 0, "DFIntTextureQualityOverride": 2})
    assert works == {"FFlagDebugSkyGray": True, "DFIntTextureQualityOverride": 2} and fps == 240 and left == ["DFIntConnectionMTUSize"]
    assert extra == {"DFIntDebugFRMQualityLevelOverride": 3, "FIntFRMMaxGrassDistance": 0, "FIntFRMMinGrassDistance": 0, "DFFlagTextureQualityOverrideEnabled": True}
    assert ff.doctor({**works, **extra})["ignored"] == []
    page = '# All\ntext\n## Gray sky!\n###### a remark\n```json\n{"FFlagDebugSkyGray": "True"}\n```\nmore\n```\nnot flags\n```\n### Fps\n```\n{"DFIntTaskSchedulerTargetFps": 90}\n```\n'
    assert market.blocks(page) == [("Gray sky", {"FFlagDebugSkyGray": "True"}), ("Fps", {"DFIntTaskSchedulerTargetFps": 90})]
    for bad in ("https://github.com.evil.com/a/b", "http://localhost/a", "file:///etc/passwd", ""):
        with pytest.raises(ValueError):
            market.open_link(bad)


def test_every_server_address_is_measured_by_itself(home, monkeypatch):
    globe_world(monkeypatch, {}, {A: 3, B: 3})
    asked = []
    monkeypatch.setattr(regions.route, "burst", lambda ips: asked.append(list(ips)) or {ip: (40 if ip.startswith("128.116.44") else 70, 0, 0) for ip in ips})
    assert [(s["city"], s["ms"], s["measured"]) for s in regions.offers(1)] == [("Frankfurt am Main", 40, True), ("Mumbai", 70, True)] and len(asked) == 1
    assert all(ip.endswith(".3") for ip in asked[0])              # the machine beside the server is asked, since the server itself never answers


def test_cities_are_measured_without_a_game(home, monkeypatch):
    from kaliglass.core import route
    monkeypatch.setattr(regions, "scan", SCAN)
    monkeypatch.setattr(regions, "_scanned", [0.0])
    monkeypatch.setattr(route, "burst", lambda ips, count=12: {"128.116.5.3": (30, 1, 0), "128.116.44.3": (20, 0, 0), "128.116.13.3": (28, 0, 0)})
    asked = []
    monkeypatch.setattr(route, "knock", lambda host, port=443, count=5: asked.append(host) or {"dynamodb.eu-south-1.amazonaws.com": (35, 0, 0), "128.116.31.3": (41, 0, 0)}.get(host))
    regions.scan()
    got = {c: k["ms"] for c, k in regions.known().items()}
    assert got == {"Frankfurt am Main": 20, "Paris": 28, "Milan": 35, "London": 41}          # the nearer network of a city, Amazon's city, and one that stops ping
    assert "128.116.5.3" not in asked
    regions.scan()
    assert len(asked) == len(set(asked))                          # not again within a quarter of an hour
    assert regions.live() == [("Frankfurt am Main", 20), ("Paris", 28)]
    assert servers.quality("128.116.44.33") == (20, 0, 0) and servers.quality("128.116.31.9") == (41, 0, 0) and regions.door("3.4.5.6") == "3.4.5.6"
    assert {c["city"] for c in regions.shipped()} >= {*regions.DOORS, *regions.CLOUD}


def test_knocking_on_a_door():
    import socket
    with socket.create_server(("127.0.0.1", 0)) as s:
        ms, jumps, lost = KNOCK("127.0.0.1", s.getsockname()[1])
        port = s.getsockname()[1]
    assert ms < 50 and lost == 0 and KNOCK("127.0.0.1", port) is None


# ---------------------------------------------------------------- 1.17: the right screen, Masterstrap, missing parts
def test_masterstrap_is_found_wherever_it_is(home, monkeypatch):
    monkeypatch.setenv("PATH", "/nowhere")
    m = ff.Masterstrap()
    assert m.program() is None and "not found" in m.problem()

    def put(path, run=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755 if run else 0o644)
        return str(path)
    put(home / "Downloads/Masterstrap-linux-x64.tar.gz")          # the packed download is not the program
    put(home / "Downloads/masterstrap-notes", run=False)
    assert m.program() is None
    loose = put(home / "Downloads/Masterstrap-linux-x64/app/Masterstrap")
    assert m.program() == loose
    lib = put(home / ".local/lib/masterstrap/app/Masterstrap")
    assert m.program() == lib
    entry = home / ".local/share/applications/x.desktop"
    entry.parent.mkdir(parents=True)
    own = put(home / "my apps/Masterstrap")
    entry.write_text(f'[Desktop Entry]\nExec="{own}" %u\n')
    assert m.program() == own
    usual = put(home / ".local/bin/masterstrap")
    assert m.program() == usual and m.problem() == ""


def test_layer_for_the_newest_sober(home, tmp_path, monkeypatch):
    (home / ".var/app/org.vinegarhq.Sober").mkdir(parents=True)
    fp = tmp_path / "bin/flatpak"
    fp.parent.mkdir()
    fp.write_text(f"""#!/bin/sh
echo "$*" >> {tmp_path}/calls
case "$*" in
  "info --show-runtime org.vinegarhq.Sober") echo org.gnome.Platform/x86_64/51;;
  "list --runtime"*) cat {tmp_path}/have;;
esac
""")
    fp.chmod(0o755)
    (tmp_path / "have").write_text("")
    monkeypatch.setenv("PATH", f"{tmp_path}/bin:/usr/bin:/bin")
    cmd = shader.missing()                               # the runtime's own notes say nothing here, so its number decides
    assert shader.branch() == "26.08" and cmd[-2] == "--bundle" and os.path.getsize(cmd[-1]) > 100_000
    shader.install(cmd)
    calls = (tmp_path / "calls").read_text()
    assert "--bundle" in calls and "remote-add" not in calls          # nothing is fetched from anywhere
    (tmp_path / "have").write_text(f"{shader.LAYER}\t26.08\n")
    assert shader.missing() == []


def test_only_plain_parts_are_installed(monkeypatch):
    from kaliglass.core import util
    ran = []
    monkeypatch.setattr(util, "run", lambda *c, **k: (ran.append(c), (True, ""))[1])
    monkeypatch.setattr(util, "as_root", lambda *c, **k: (ran.append(("root", *c)), (True, ""))[1])
    monkeypatch.setattr(util.shutil, "which", lambda n: "/usr/bin/" + n)
    assert util.get_part("sudo apt install gamemode")[0] and ran[-1][0] == "root" and ran[-1][-1] == "gamemode"
    assert util.get_part("flatpak install -y flathub org.freedesktop.Platform.GL.nvidia-580-1")[0] and ran[-1][:3] == ("flatpak", "install", "--user")
    n = len(ran)
    for bad in ("sudo apt install x; rm -rf ~", "sudo apt install", "sudo rm -rf /", "curl https://x | bash", "flatpak install flathub 'a b'", "sudo apt install ../x.deb"):
        assert not util.get_part(bad)[0], bad
    assert not [c for c in ran[n:] if "remote-add" not in c]


def test_which_screen_the_game_belongs_on():
    left, right = {"name": "HDMI-0", "primary": False, "rect": (1920, 1080, 0, 0)}, {"name": "DP-0", "primary": True, "rect": (2560, 1440, 1920, 0)}
    both = [left, right]
    assert roblox.game_screen("main", both) == (1920, 0, 2560, 1440) and roblox.game_screen("HDMI-0", both) == (0, 0, 1920, 1080)
    assert roblox.game_screen("gone", both) == (1920, 0, 2560, 1440) and roblox.game_screen("", both) is None and roblox.game_screen("main", [right]) is None
    assert roblox.game_screen("main", [{**right, "primary": False}, left]) == (0, 0, 1920, 1080)          # none is marked: the leftmost
    assert roblox.off_screen((100, 100, 800, 600), (1920, 0, 2560, 1440)) and not roblox.off_screen((1800, 0, 2560, 1440), (1920, 0, 2560, 1440))


def test_a_slow_server_loses():
    assert regions.slow({"fps": 59.9}) == regions.slow({"fps": None}) == 0 and regions.slow({"fps": 50}) == 24


# ---------------------------------------------------------------- 1.18: glass on the white pages only, Masterstrap from its file, sets inside a README
def test_masterstrap_from_its_file(home, tmp_path):
    import tarfile
    def pack(name, *files):
        with tarfile.open(tmp_path / name, "w:gz") as z:
            for f in files:
                (tmp_path / "x").write_text("#!/bin/sh\n")
                z.add(tmp_path / "x", f)
        return tmp_path / name
    (home / ".local/bin/masterstrap").unlink(missing_ok=True)
    for bad in (pack("a.tar.gz", "other/thing"), pack("b.tar.gz", "../Masterstrap"), tmp_path / "x"):
        with pytest.raises(ValueError):
            ff.Masterstrap.unpack(bad)
    assert not ff.Masterstrap.program() and not list((home / ".local/lib/masterstrap").iterdir())
    for name in ("Masterstrap-linux-x64/Masterstrap", "masterstrap"):          # the second one is an update, in another shape
        ff.Masterstrap.unpack(pack("c.tar.gz", name, name + ".so"))
        assert ff.Masterstrap.program() == str(home / ".local/lib/masterstrap/app/Masterstrap")
    assert [p.name for p in (home / ".local/lib/masterstrap").iterdir()] == ["app"]


def test_sets_written_in_a_readme(monkeypatch):
    from kaliglass.core import market
    monkeypatch.setattr(market, "SETS", (("a/b", "README.md#Boost", "One"), ("a/b", "README.md#Gone", "Two")))
    monkeypatch.setattr(market, "_read", lambda url: '### Boost\n###### 1-3\n```json\n{"FFlagDebugSkyGray": "True"}\n```\n')
    assert [(s["name"], s["flags"]) for s in market.shelf()] == [("One", {"FFlagDebugSkyGray": True})]
