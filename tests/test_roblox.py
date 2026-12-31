"""Server finder, avatar looks and the login screen. Sober, the network and root are stand-ins; the rest is the real code."""
import os
import subprocess
import time
import zipfile

import pytest

from kaliglass.core import effects, display, looks, login, servers, themes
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
def test_looks(home):
    with pytest.raises(ValueError):
        looks.put("headless", True)                     # nothing is written where it would do nothing
    apk = home / ".var/app/org.vinegarhq.Sober/data/sober/packages/x/com.roblox.client/base.apk"
    apk.parent.mkdir(parents=True)
    with zipfile.ZipFile(apk, "w") as z:
        for n in ("heads/head.mesh", "heads/headA.mesh", "meshes/rightleg.mesh", "meshes/leftleg.mesh"):
            z.writestr("assets/content/avatar/" + n, "x")
    looks.put("headless", True)
    looks.put("slimleg", True)
    made = sorted(p.name for p in looks.overlay().rglob("*.mesh"))
    assert made == ["head.mesh", "headA.mesh", "rightleg.mesh"] and set(looks.made()) == {"headless", "slimleg"}
    for p in looks.overlay().rglob("*.mesh"):
        ver, n, body = p.read_text().split("\n", 2)
        assert ver == "version 1.01" and body.count("[") == int(n) * 9
    looks.put("headless", False)
    looks.put("slimleg", False)
    assert not list(looks.overlay().rglob("*.mesh"))
    (looks.overlay() / "content/avatar/meshes/rightleg.mesh").write_text("someone else's")
    with pytest.raises(ValueError):
        looks.put("slimleg", True)
    looks.put("slimleg", False)
    assert (looks.overlay() / "content/avatar/meshes/rightleg.mesh").read_text() == "someone else's"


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
    assert effects.refresh(Be, {}) and "window_type = 'dock'" in effects.config_file().read_text() and not effects.refresh(Be, {})
