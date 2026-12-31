"""Finds a good Roblox server and stays with the game while it runs.

Roblox's public list says how full and healthy a server is, but not how far it is from you. So the finder lets Roblox place you
first, measures your own ping to that server, and only when it is high tries others and keeps the best one it measured.
Only the public list and Sober's own log are read; no account data is touched.
"""
import json
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from . import perf, roblox, shellctl
from .fastflags import SoberTarget
from .util import data_dir, data_home, home, log, run, write_atomic, write_json

T = lambda s: s
JOB = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
TRIES = 4


# --------------------------------------------------------------- links and the public list
def place_of(text):
    """The game's number from a plain number, a roblox.com address or a roblox link."""
    text = (text or "").strip()
    m = re.fullmatch(r"\d{4,20}", text) or re.search(r"(?:/games/|placeid[=:]|placeId%3D)(\d{4,20})", text, re.I)
    if not m:
        raise ValueError(T("This is not a Roblox game link. Copy the address of the game's page on roblox.com."))
    return int(m[m.lastindex or 0])


def link(place, job=""):
    return f"roblox://experiences/start?placeId={int(place)}" + (f"&gameInstanceId={job}" if re.fullmatch(JOB, job) else "")


def free_choice(url):
    """True when a link asks for any server. Private servers, friends and exact servers are never swapped."""
    low = urllib.request.unquote(url).lower()
    if any(w in low for w in ("gameinstanceid", "requestgamejob", "requestprivate", "requestfollow", "linkcode", "accesscode", "privateserver", "userid=")):
        return False
    return "requestgame" in low or low.startswith("roblox://") and "placeid=" in low


def _page(place, order, cursor=""):
    url = f"https://games.roblox.com/v1/games/{int(place)}/servers/Public?sortOrder={order}&excludeFullGames=true&limit=100" + (f"&cursor={urllib.request.quote(cursor)}" if cursor else "")
    req = urllib.request.Request(url, headers={"User-Agent": "KaliGlass/1.2", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read(3_000_000))
    except urllib.error.HTTPError as e:
        raise ValueError(T("Roblox asks for a short pause. Try again in a minute.") if e.code == 429 else T("Roblox did not give a server list for this game.")) from None


def public(place, few=False, pages=2):
    out, cursor = [], ""
    for _ in range(pages):
        d = _page(place, "Asc" if few else "Desc", cursor)
        out += [s for s in d.get("data") or [] if re.fullmatch(JOB, str(s.get("id", "")))]
        cursor = d.get("nextPageCursor") or ""
        if not cursor:
            break
    return out


def rank(found, seen, few=False):
    """Best first: servers with room that keep up their speed, then your own measured ping, then the ping Roblox reports."""
    def key(s):
        ping = seen.get(s["id"], [s.get("ping") or 999])[0]
        tired = (s.get("fps") or 0) < 50
        return (tired, s["playing"], ping) if few else (tired, ping, s["playing"])
    return sorted((s for s in found if s.get("playing", 0) < s.get("maxPlayers", 0)), key=key)


# --------------------------------------------------------------- what was measured before
def _memory():
    return data_dir() / "servers.json"


def seen():
    """{server: [ping, time]} from the last two days."""
    try:
        d = json.loads(_memory().read_text("utf-8"))
        return {k: v for k, v in d.items() if time.time() - v[1] < 2 * 86400}
    except (OSError, ValueError, AttributeError, TypeError, IndexError):
        return {}


def note(job, ms):
    write_json(_memory(), {**seen(), job: [ms, time.time()]})


def goal(wanted):
    """The ping to be happy with. 0 = learn it: close to the best this connection has reached."""
    best = min((v[0] for v in seen().values()), default=None)
    return wanted or (max(50, round(best * 1.25)) if best else 90)


def ping(ip):
    """Median round trip in ms, or None when the server does not answer."""
    ok, out = run("ping", "-n", "-c", "5", "-i", "0.25", "-W", "1", ip, timeout=8)
    times = [float(v) for v in re.findall(r"time=([\d.]+)", out)]
    return round(statistics.median(times)) if ok and times else None


# --------------------------------------------------------------- Sober's log
def joins(text):
    """[(server, game, address or None)] in the order they were joined."""
    out = []
    for m in re.finditer(rf"Joining game '({JOB})' place (\d+) at ([\d.]+)|UDMUX Address = ([\d.]+)", text):
        if m[1]:
            inside = re.match(r"10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|127\.", m[3])
            out.append((m[1], int(m[2]), None if inside else m[3]))
        elif out:                                     # the public door in front of the server that was just joined
            out[-1] = (*out[-1][:2], m[4])
    return out


def log_text(since):
    folder = home() / ".var/app/org.vinegarhq.Sober/data/sober/sober_logs"
    files = [f for f in folder.glob("*.log") if f.is_file() and f.stat().st_mtime >= since] if folder.is_dir() else []
    return max(files, key=lambda f: f.stat().st_mtime).read_text("utf-8", "replace") if files else ""


def say(text):
    if shutil.which("notify-send"):
        run("notify-send", "-a", "KALI GLASS", "-i", "kali-glass", "-t", "6000", "KALI GLASS", text)
    log.info("server finder: %s", text)


# --------------------------------------------------------------- the session
class Session:
    """One run of Roblox, from the click to closing the game."""

    def __init__(self, settings, words=lambda s, *a: s.format(*a)):
        self.s, self.t, self.sober = settings, words, SoberTarget()

    def launch(self, url):
        self.began = time.time()
        self.sober.start(url)
        if self.s["roblox_fullscreen"]:
            threading.Thread(target=roblox.fullscreen_when_open, daemon=True).start()

    def wait_join(self, known=(), seconds=150):
        """The next join that is not in `known`, or None when Roblox closed or took too long."""
        end, up, half = time.time() + seconds, False, None
        while time.time() < end:
            new = [j for j in joins(log_text(self.began)) if j[0] not in known]
            if new and (new[-1][2] or half and time.time() - half > 4):
                return new[-1]
            half = half or (time.time() if new else None)
            alive = self.sober.running()
            up = up or alive
            if up and not alive or not up and time.time() > self.began + 45:
                return None
            time.sleep(.7)
        return None

    def find(self, first):
        """Keep the first server when it is good, otherwise hop. `first` is the join Roblox made itself."""
        want, tried, now = goal(self.s["finder_ping"]), {}, first
        few = self.s["finder_few"]
        while now:
            job, place, ip = now
            ms = ping(ip) if ip else None
            if ms is None:
                say(self.t("This server does not answer ping, so its distance is unknown. Staying here."))
                return now
            tried[job] = ms
            note(job, ms)
            if ms <= want:
                say(self.t("Good server. Your ping: {} ms", ms))
                return now
            best = min(tried, key=tried.get)
            if len(tried) >= TRIES:
                if best == job:
                    say(self.t("This is the best of {} servers. Your ping: {} ms", len(tried), ms))
                    return now
                pick = best
            else:
                try:
                    pick = next((s["id"] for s in rank(public(place, few), seen(), few) if s["id"] not in tried and seen().get(s["id"], [0])[0] <= ms), best)
                except (OSError, ValueError) as e:
                    log.warning("server list: %s", e)
                    pick = best
                if pick == job:
                    return now
            say(self.t("Ping {} ms is high. Trying a better server ({} of {})", ms, min(len(tried) + 1, TRIES), TRIES))
            if not self.sober.stop():
                return now
            self.launch(link(place, pick))
            now = self.wait_join()
            if not now and self.sober.running() and self.sober.stop():       # that server filled up or closed meanwhile
                self.launch(link(place))
                return self.wait_join()
            if now and now[0] in tried:          # back on the best one
                say(self.t("This is the best of {} servers. Your ping: {} ms", len(tried), tried[now[0]]))
                return now
        return None

    def play(self, url=""):
        if self.sober.running():                 # the game is open already; Sober handles the link itself
            return self.sober.start(url)
        undo = self.speed_up()
        try:
            self.launch(url)
            known, first = set(), True
            while (j := self.wait_join(known, 12 * 3600 if known else 1800)):
                if first and self.s["finder"] and (free_choice(url) or not url and self.s["finder_inside"]):
                    j = self.find(j) or j
                elif j[2] and self.s["finder"] and (ms := ping(j[2])) is not None:
                    note(j[0], ms)
                    say(self.t("Your ping to this server: {} ms", ms))
                known |= {x[0] for x in joins(log_text(self.began))} | {j[0]}
                first = False
        finally:
            for step in undo:
                step()

    def speed_up(self):
        """Full speed while the game runs. Returns the steps that put everything back."""
        undo = []
        if self.s["roblox_power"]:
            if roblox.full_power() is False and roblox.set_full_power(True)[0]:
                undo.append(lambda: roblox.set_full_power(False))
            now, names, _ = perf.power()
            if "performance" in names and now != "performance" and perf.set_power("performance")[0]:
                undo.append(lambda: perf.set_power(now))
        return undo


# --------------------------------------------------------------- taking over the way Roblox is opened
def entry():
    return data_home() / "applications/org.vinegarhq.Sober.desktop"


MARK = "X-KaliGlass=true"


def always():
    try:
        return MARK in entry().read_text("utf-8")
    except OSError:
        return False


def set_always(on):
    """Open Roblox through this app from the menu, the dock and the website. It is one file in your own folder; deleting it undoes it."""
    f = entry()
    if not on:
        if always():
            f.unlink()
        return
    if f.exists() and not always():
        raise ValueError(T("You already have your own menu entry for Sober. KALI GLASS leaves it alone."))
    src = next((p for p in (data_home() / "flatpak/exports/share/applications" / f.name, type(f)("/var/lib/flatpak/exports/share/applications") / f.name) if p.is_file()), None)
    if not src:
        raise ValueError(T("Sober, the app that runs Roblox on Linux, is not installed."))
    script = data_dir() / "play.sh"
    write_atomic(script, f"""#!/bin/sh
# Opens Roblox through KALI GLASS. If KALI GLASS is gone, Sober opens as usual.
if [ -x '{sys.executable}' ] && [ -d '{shellctl._root()}/kaliglass' ] && cd '{shellctl._root()}'; then '{sys.executable}' -m kaliglass --play "$1" && exit; fi
exec flatpak run org.vinegarhq.Sober ${{1:+"$1"}}
""")
    script.chmod(0o755)
    head, sep, rest = src.read_text("utf-8").partition("[Desktop Entry]")
    cut = re.search(r"^\[", rest, re.M)
    body, tail = (rest[:cut.start()], rest[cut.start():]) if cut else (rest, "")
    body = re.sub(r"^Exec=.*$", lambda m: f'Exec="{script}" %u', body, count=1, flags=re.M)
    body = re.sub(r"^(TryExec|DBusActivatable)=.*\n", "", body, flags=re.M).rstrip("\n") + f"\n{MARK}\n"
    write_atomic(f, head + sep + body + ("\n" + tail if tail else ""))
    subprocess.Popen(["update-desktop-database", str(f.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) if shutil.which("update-desktop-database") else None
