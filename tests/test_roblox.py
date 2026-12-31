"""Server finder, avatar looks and the login screen. Sober, the network and root are stand-ins; the rest is the real code."""
import os
import subprocess
import time
import zipfile

import pytest

from PySide6.QtGui import QImage

from kaliglass.core import display, effects, fastflags as ff, live, login, looks, roblox, servers, themes
from kaliglass.core.settings import Settings

A, B, C, D = (f"{c * 8}-0000-4000-8000-000000000000" for c in "abcd")
PLAY = "roblox-player:1+launchmode:play+gameinfo:SECRET+placelauncherurl:https%3A%2F%2Fwww.roblox.com%2FGame%2FPlaceLauncher.ashx%3Frequest%3D{}%26placeId%3D142823291{}+channel:"


def test_links():
    for text in ("142823291", "https://www.roblox.com/games/142823291/Murder-Mystery-2", "https://www.roblox.com/ar/games/142823291", PLAY.format("RequestGame", ""), servers.link(142823291)):
        assert servers.place_of(text) == 142823291, text
    for text in ("", "hello", "https://example.com/12"):
        with pytest.raises(ValueError):
            servers.place_of(text)
    assert servers.link(5, "x&evil=1") == "roblox://experiences/start?placeId=5"
    assert servers.free_choice(PLAY.format("RequestGame", "%26isPlayTogetherGame%3Dfalse")) and servers.free_choice(servers.link(142823291))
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
sleep .3; echo "Joining game '$job' place 142823291 at 128.116.0.$(echo $job | cut -c1 | tr abcd 1234)" > {logs}/$$.log
i=0; while [ $i -lt 300 ]; do sleep .1; i=$((i+1)); done
""")
    (bin_ / "flatpak").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    monkeypatch.setattr(servers, "say", lambda s: said.append(s))
    monkeypatch.setattr(servers, "guess", lambda ip: None)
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
    monkeypatch.setattr(servers, "public", lambda place, few=False: [{"id": j, "playing": 1, "maxPlayers": 9, "fps": 60, "ping": 50 + i} for i, j in enumerate(listed)])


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
    th = threading.Thread(target=sober.play, args=(servers.link(142823291),))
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
    monkeypatch.setattr(sober, "wait_join", lambda known=(), seconds=0: moves.pop(0))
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
