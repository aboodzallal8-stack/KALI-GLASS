"""Finds a good Roblox server and stays with the game while it runs.

Before joining, `regions` tells the city of the servers that have room and the ping to each city, and the best one is joined straight away.
A server Roblox chose is measured, and left only for one that is clearly nearer. When the cities cannot be asked, a few servers are tried
in turn. A server that does not answer ping is judged by its distance. Only public lists and Sober's own log are read; no account data is touched.
"""
import functools
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

from .. import __version__
from . import perf, regions, roblox, route, shader, shellctl
from .fastflags import MocktailTarget, SoberTarget, parse, presets, runner
from .util import cache_dir, data_dir, data_home, home, log, run, write_atomic, write_json

T = lambda s: s
JOB = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
TRIES = 4
GAIN = 15            # ms a server must be nearer before it is worth a new start
AGAIN = 10 * 60      # seconds between looks for a better server while playing
# Murder Mystery 2, as game and as place. github.com/vinegarhq/sober/issues/2630, December 2026
APART = {66654135, 142823291}
APART_WHY = T("Murder Mystery 2 moves players who use Sober to separate servers, mostly with bots. No program can choose the server there. Play it in Roblox on Windows or on a phone.")
STUCK = 60           # seconds Roblox may run without joining before the server counts as full or closed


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


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": f"KaliGlass/{__version__}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read(3_000_000))


def search(name):
    """[{id, name, place, players, by}] of games with this name, from Roblox's own search."""
    d = _get(f"https://apis.roblox.com/search-api/omni-search?searchQuery={urllib.request.quote(name[:80])}&pageType=all&sessionId={uuid.uuid4()}")
    out = []
    for group in d.get("searchResults") or []:
        for g in group.get("contents") or [] if group.get("contentGroupType") == "Game" else []:
            if g.get("universeId") and g.get("rootPlaceId") and not g.get("isSponsored"):
                out.append({"id": int(g["universeId"]), "name": str(g.get("name", ""))[:80], "place": int(g["rootPlaceId"]), "players": int(g.get("playerCount") or 0), "by": str(g.get("creatorName") or "")[:40]})
    return out[:8]


def shop(words, keep):
    """[{id, bundle, name, price}] of things for sale in Roblox's shop whose name or kind fits."""
    d = _get(f"https://catalog.roblox.com/v1/search/items/details?Keyword={urllib.request.quote(words)}&Limit=30&salesTypeFilter=1")
    out = [{"id": int(i["id"]), "bundle": i.get("itemType") == "Bundle", "name": str(i.get("name", ""))[:80], "price": i["price"]}
           for i in d.get("data") or [] if isinstance(i.get("price"), int) and not i.get("isOffSale") and keep(i)]
    return sorted(out, key=lambda i: not i["bundle"])[:6]          # a bundle changes the body itself


def shop_all(phrases, keep):
    """The same for several wordings at once, cheapest first. Fails only when every one of them does."""
    found, trouble = {}, None
    for words in phrases:
        try:
            found.update({(i["bundle"], i["id"]): i for i in shop(words, keep)})
        except (OSError, ValueError) as e:
            trouble = e
    if trouble and not found:
        raise trouble
    return sorted(found.values(), key=lambda i: (i["price"], not i["bundle"]))[:8]


def pictures(ids, kind="games/icons?universeIds"):
    """{id: PNG bytes} from Roblox, kept for a week."""
    folder, out, ask = cache_dir() / re.sub(r"\W", "-", kind), {}, []
    for i in map(int, ids):
        f = folder / f"{i}.png"
        if f.is_file() and time.time() - f.stat().st_mtime < 7 * 86400:
            out[i] = f.read_bytes()
        else:
            ask.append(i)
    if not ask:
        return out
    try:
        urls = {int(d["targetId"]): d["imageUrl"] for d in _get(f"https://thumbnails.roblox.com/v1/{kind}={','.join(map(str, ask))}&size=150x150&format=Png")["data"] if re.match(r"https://[\w.-]+\.rbxcdn\.com/", str(d.get("imageUrl")))}
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.info("pictures: %s", e)
        return out

    def load(i):
        try:
            with urllib.request.urlopen(urllib.request.Request(urls[i], headers={"User-Agent": f"KaliGlass/{__version__}"}), timeout=8) as r:
                write_atomic(folder / f"{i}.png", data := r.read(500_000))
            return i, data
        except OSError as e:
            log.info("picture %s: %s", i, e)
            return i, b""
    with ThreadPoolExecutor(4) as pool:
        return {**out, **{i: d for i, d in pool.map(load, urls) if d}}


@functools.lru_cache(64)
def game(place):
    """{id, name, root} of the whole game a place belongs to. A game can move players between several places of its own."""
    u = int(_get(f"https://apis.roblox.com/universes/v1/places/{int(place)}/universe")["universeId"])
    d = _get(f"https://games.roblox.com/v1/games?universeIds={u}")["data"][0]
    return {"id": u, "name": str(d["name"])[:80], "root": int(d["rootPlaceId"])}


def _page(place, order, cursor=""):
    url = f"https://games.roblox.com/v1/games/{int(place)}/servers/Public?sortOrder={order}&excludeFullGames=true&limit=100" + (f"&cursor={urllib.request.quote(cursor)}" if cursor else "")
    try:
        return _get(url)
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


def quality(ip):
    """(median round trip in ms, how much it jumps in ms, packets lost of ten), or None when the server does not answer."""
    ip = regions.door(ip)
    got = route.burst([ip])
    if got is not None:
        return got.get(ip) or (route.knock(ip) if ip.startswith("128.116.") else None)
    times = [float(v) for v in re.findall(r"time=([\d.]+)", run("ping", "-n", "-c", "10", "-i", "0.2", "-W", "1", ip, timeout=8)[1])]
    if not times:
        return None
    return round(statistics.median(times)), round(statistics.mean(abs(a - b) for a, b in zip(times, times[1:]))) if len(times) > 1 else 0, 10 - len(times)


def ping(ip):
    """Median round trip in ms, or None when the server does not answer."""
    q = quality(ip)
    return q and q[0]


@functools.lru_cache(128)
def where(ip=""):
    """(latitude, longitude, city) of a server, or of this connection."""
    if ip:
        try:        # keeps Roblox's own addresses by hand, so it is right more often
            d = _get(f"{regions.API}geolocation?ip={ip}")["location"]
            return math.radians(float(d["latitude"])), math.radians(float(d["longitude"])), str(d.get("city", ""))[:40]
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.info("place of %s: %s", ip, e)
    d = _get(f"https://ipinfo.io/{ip}/json" if ip else "https://ipinfo.io/json")
    lat, lon = (math.radians(float(v)) for v in d["loc"].split(","))
    return lat, lon, str(d.get("city", ""))[:40]


def guess(ip):
    """Ping worked out from the route and the distance, for servers that do not answer."""
    try:
        me, there = ([math.degrees(v) for v in where(i)[:2]] for i in ("", ip))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return regions.silent(ip, regions.km(me, there), regions.bend(me))


# --------------------------------------------------------------- games played lately
def _lately():
    return data_dir() / "games.json"


def lately():
    try:
        d = json.loads(_lately().read_text("utf-8"))
        return [g for g in d if isinstance(g, dict) and {"root", "name", "time"} <= g.keys()]
    except (OSError, ValueError, TypeError):
        return []


def _playing():
    return data_dir() / "playing.json"


def playing():
    """{name, city, at, ms} of the server you are on now, for the globe. None when no game runs."""
    try:
        d = json.loads(_playing().read_text("utf-8"))
        return d if time.time() - d["time"] < 2 * AGAIN and {"name", "city", "at", "ms"} <= d.keys() else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _wish():
    return data_dir() / "wish.json"


def wished():
    """True when a link to one exact server or a friend was opened in the last three minutes."""
    try:
        return time.time() - json.loads(_wish().read_text("utf-8"))["time"] < 180
    except (OSError, ValueError, KeyError, TypeError):
        return False


def played(place, ms):
    try:
        g = game(place)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        log.info("no name for game %s: %s", place, e)
        return
    old = next((x for x in lately() if x["root"] == g["root"]), {})
    write_json(_lately(), [{**g, "time": time.time(), "ping": ms, "spent": old.get("spent", 0)}, *[x for x in lately() if x["root"] != g["root"]]][:12])


def spend(universe, seconds):
    """Add to the time played on this map."""
    rows = lately()
    for g in rows:
        if g.get("id") == universe:
            g["spent"] = round(g.get("spent", 0) + seconds)
            write_json(_lately(), rows)


# --------------------------------------------------------------- Sober's log
def joins(text, out=None):
    """[(server, game, address or None)] in the order they were joined. Pass the list again to go on with later text."""
    out = [] if out is None else out
    for m in re.finditer(rf"Joining game '({JOB})' place (\d+) at ([\d.]+)|UDMUX Address = ([\d.]+)", text):
        if m[1]:
            inside = re.match(r"10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|127\.", m[3])
            out.append((m[1], int(m[2]), None if inside else m[3]))
        elif out:                                     # the public door in front of the server that was just joined
            out[-1] = (*out[-1][:2], m[4])
    return out


def loaded(text):
    """The flags Sober says it read at this start, or None when its log does not tell."""
    m = re.search(r"using config: (\{.*?^\})", text, re.S | re.M)
    try:
        flags = parse(m[1], strict=False).get("fflags", {}) if m else None
        return flags if isinstance(flags, dict) else None
    except ValueError:
        return None


class Log:
    """Follows the log of one run, reading only what was added since the last look."""

    def __init__(self, since):
        self.since, self.path, self.at, self.rest, self.joined, self.awake, self.flags, self.lost = since, None, 0, "", [], 0, None, False

    def look(self):
        folders = home() / ".var/app/org.vinegarhq.Sober/data/sober/sober_logs", home() / ".local/state/mocktail/logs/sessions"
        files = [f for d in folders if d.is_dir() for f in d.glob("*.log") if f.is_file() and not f.is_symlink() and f.stat().st_mtime >= self.since]
        if not files:
            return self.joined
        new = max(files, key=lambda f: f.stat().st_mtime)
        if new != self.path or new.stat().st_size < self.at:
            self.path, self.at, self.rest = new, 0, ""
        with open(new, "rb") as f:
            f.seek(self.at)
            raw = f.read(20_000_000)
        self.at += len(raw)
        lines, _, self.rest = (self.rest + raw.decode("utf-8", "replace")).rpartition("\n")
        self.flags = loaded(lines) if self.flags is None else self.flags
        if not self.awake and "[FLog::" in lines:
            self.awake = time.time()          # Roblox itself runs now, not the download before it
        ends = [m[0] for m in re.finditer(r"Joining game '|Lost connection to the game server|Sending disconnect with reason: 277\b", lines)]
        if ends:                                  # only a broken line to the server; being kicked, idle or leaving is something else
            self.lost = not ends[-1].startswith("Joining")
        joins(lines, self.joined)
        return self.joined


def ask(text, yes, seconds=25):
    """A message with a button. True when the button was pressed."""
    ok, out = run("notify-send", "-a", "KALI GLASS", "-i", "kali-glass", "-t", str(seconds * 1000), "-A", f"go={yes}", "KALI GLASS", text, timeout=seconds + 10)
    return ok and out.strip() == "go"


def say(text):
    if shutil.which("notify-send"):
        run("notify-send", "-a", "KALI GLASS", "-i", "kali-glass", "-t", "6000", "KALI GLASS", text)
    log.info("server finder: %s", text)


def keep_flags(wanted, ours=()):
    """The flags for this start, in case Sober or another tool took them out. Flags others added stay; `ours` are those of other maps, which go."""
    for tg in (SoberTarget(), MocktailTarget()) if wanted or ours else ():
        if tg.problem() or tg.running():
            continue
        now = tg.read()
        new = {**{k: v for k, v in now.items() if k not in ours}, **(wanted or {})}
        if new != now:
            log.info("putting the flags into %s", tg.label)
            tg.write(new)


def map_flags(settings, url):
    """The set chosen for the map this link opens, or None."""
    try:
        pid = settings["map_flags"].get(str(place_of(urllib.request.unquote(url))))
    except ValueError:
        return None
    return next((p["flags"] for p in presets() if p["id"] == pid), None) if pid else None


# --------------------------------------------------------------- the session
class Session:
    """One run of Roblox, from the click to closing the game."""

    def __init__(self, settings, words=lambda s, *a: s.format(*a)):
        self.s, self.t, self.sober = settings, words, runner(settings)
        self.known, self.next, self.again = {}, 0, []            # {game: (time, servers with their city)}

    def launch(self, url):
        self.began = time.time()
        self.log = Log(self.began)
        self.sober.start(url)
        if self.s["roblox_fullscreen"] or self.s["game_screen"]:
            threading.Thread(target=roblox.fullscreen_when_open, daemon=True).start()

    def wait_join(self, known=(), seconds=150, meanwhile=lambda: False, stuck=0):
        """The next join that is not in `known`, or None when Roblox closed, took too long, or ran for `stuck` seconds without joining.
        `meanwhile` is True when it started Roblox anew."""
        end, up, half = time.time() + seconds, False, None
        while time.time() < end:
            new = [j for j in self.log.look() if j[0] not in known]
            if new and (new[-1][2] or half and time.time() - half > 4):
                return new[-1]
            half = half or (time.time() if new else None)
            alive = self.sober.running()
            up = up or alive
            if up and not alive or not up and time.time() > self.began + self.sober.patience:
                return None
            if stuck and not new and self.log.awake and time.time() > self.log.awake + stuck:
                return None
            if not new and meanwhile():
                up = False
            time.sleep(3 if known and not new else .7)          # during a game there is no hurry
        return None

    def distance(self, ip):
        """(ms, words). Measured when the server answers, otherwise judged by where it stands."""
        ms = ping(ip) if ip else None
        if ms is not None:
            return ms, self.t("Your ping: {} ms", ms)
        ms = guess(ip) if ip else None
        return ms, self.t("About {} ms, worked out from the route", ms) if ms is not None else ""

    def offers(self, place, land=""):
        """Servers with their city, best first. The answer is kept for a minute."""
        at, rows = self.known.get((place, land), (0, []))
        if time.time() - at > 60:
            try:
                rows = regions.offers(place, self.s["finder_few"], land)
            except Exception as e:                       # a stranger's service must never keep Roblox from opening
                log.warning("server cities: %s", e)
                rows = []
            self.known[place, land] = time.time(), rows
        return rows

    def ahead(self, url):
        """The same map on its best server, chosen before Roblox starts. The link comes back unchanged when nothing is known."""
        return self.plan(url)[0]

    def plan(self, url):
        """Links in the order to try them: the four best servers, then the link itself, which leaves the choice to Roblox."""
        try:
            place = place_of(urllib.request.unquote(url))
        except ValueError:
            return [url]
        if place in APART:
            return [url]
        land = self.s["finder_country"]
        rows = self.offers(place, land)
        if land and not rows and (rows := self.offers(place)):
            say(self.t("No server of this map has room in {} right now. Taking the nearest one instead.", self.t(regions.NAMES.get(land, land))))
        if not rows:
            return [url]
        say(self.t("Nearest server with room: {}, {} ms", rows[0]["city"], rows[0]["ms"]))
        return [*(link(place, s["id"]) for s in rows[:4]), url]

    def pick(self, place, ms, tried, want, abroad=False):
        """The server to try next, or None when nothing better is known. `abroad`: the one now is not in the country that was asked for."""
        if abroad and (home_ := next((s["id"] for s in self.offers(place, self.s["finder_country"]) if s["id"] not in tried), None)):
            return home_
        rows = self.offers(place)
        if rows:
            return next((s["id"] for s in rows if s["id"] not in tried and s["ms"] + GAIN <= ms), None)
        if ms <= want and not abroad:
            return None
        few = self.s["finder_few"]
        try:
            return next((s["id"] for s in rank(public(place, few), seen(), few) if s["id"] not in tried and seen().get(s["id"], [0])[0] <= ms), None)
        except (OSError, ValueError) as e:
            log.warning("server list: %s", e)

    def find(self, first):
        """Keep the first server when it is good, otherwise hop. `first` is the join Roblox made itself."""
        want, tried, now, land = goal(self.s["finder_ping"]), {}, first, self.s["finder_country"]          # the goal learned before this server counts
        while now:
            job, place, ip = now
            ms, words = self.distance(ip)
            if ms is None:
                say(self.t("This server tells nothing about its distance. Staying here."))
                return now
            abroad = bool(land) and not self.inside(ip, land)
            tried[job] = abroad, ms
            note(job, ms)
            best = min(tried, key=tried.get)
            pick = None if not abroad and (land or ms <= (self.s["finder_ping"] or 30)) or len(tried) >= TRIES else self.pick(place, tried[best][1], tried, want, tried[best][0])
            if not pick and best == job:
                say((self.t("No server of this map has room in {} right now.", self.t(regions.NAMES.get(land, land))) + " " if abroad else "") + (self.t("Good server.") if len(tried) == 1 else self.t("This is the best of {} servers.", len(tried))) + " " + words)
                return now
            say(words + ". " + self.t("Trying a better server ({} of {})", min(len(tried) + 1, TRIES), TRIES))
            now = self.hop(place, pick or best)
            if now and now[0] in tried:          # back on the best one
                say(self.t("This is the best of {} servers.", len(tried)) + " " + self.t("Your ping: {} ms", tried[now[0]][1]))
                return now
        return None

    def inside(self, ip, land):
        """Whether a server stands in this country. Not known counts as yes, so nobody is moved on a guess."""
        try:
            return regions.country_at([math.degrees(v) for v in where(ip)[:2]]) == land
        except (OSError, ValueError, KeyError, TypeError):
            return True

    def hop(self, place, job):
        """Close Roblox and open it on this server; on any server when that one filled up or closed meanwhile."""
        if not self.sober.stop():
            return self.log.joined[-1] if self.log.joined else None
        self.launch(link(place, job))
        now = self.wait_join(stuck=STUCK)
        if not now and self.sober.running() and self.sober.stop():
            self.launch(link(place))
            now = self.wait_join()
        return now

    def note_playing(self, j, ms):
        """For the globe: which game, which city, which ping."""
        try:
            lat, lon, city = where(j[2])
            name = next((g["name"] for g in lately()), "")
            write_json(_playing(), {"name": name, "city": city, "at": [math.degrees(lat), math.degrees(lon)], "ms": ms, "time": time.time()})
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.info("where am I: %s", e)

    def better(self, j, free):
        """Every few minutes in a game: measure again, and offer (or take) a server that became clearly nearer."""
        if time.time() < self.next:
            return False
        self.next = time.time() + AGAIN
        ms = self.distance(j[2])[0]
        if ms is None:
            return False
        self.note_playing(j, ms)
        mode = self.s["finder_watch"]
        if not free or mode == "off" or ms <= (self.s["finder_ping"] or 30):
            return False
        best = next((s for s in self.offers(j[1], self.s["finder_country"]) if s["id"] != j[0] and s["measured"] and s["playing"] is not None and s["ms"] + 2 * GAIN <= ms), None)
        if not best:
            return False
        words = self.t("Your ping is {} ms. A server in {} has {} ms.", ms, best["city"], best["ms"])
        if mode == "move":
            say(words)
        elif not ask(words, self.t("Move me there")):
            return False
        if not self.sober.stop():
            return False
        self.launch(link(j[1], best["id"]))
        return True

    def rejoin(self, j):
        """The connection broke: the same server again, at most three times in ten minutes."""
        self.again = [x for x in self.again if x > time.time() - 600]
        if not self.s["rejoin"] or not self.log.lost or len(self.again) > 2:
            return False
        self.again.append(time.time())
        say(self.t("The connection was lost. Joining the same server again."))
        return bool(self.hop(j[1], j[0]))

    def play(self, url=""):
        chosen = bool(self.s["finder"] and url and free_choice(url))
        if self.sober.running():                 # Roblox is open already: Sober takes the link, and the run that watches it goes on
            if url and not chosen:                # a server someone picked: the run that watches must leave it alone
                write_json(_wish(), {"time": time.time()})
            self.sober.start(self.ahead(url) if chosen else url)
            if self.s["roblox_fullscreen"] or self.s["game_screen"]:
                roblox.fullscreen_when_open(20)
            return
        try:
            if roblox.own("FramerateCap")[0] not in (None, self.s["roblox_fps"]):
                roblox.set_own("FramerateCap", self.s["roblox_fps"])          # Roblox can only read it before it starts
        except (OSError, ValueError) as e:
            log.warning("frame limit: %s", e)
        mine, one = self.s["flags_on"], map_flags(self.s, url)
        flags = one or mine
        try:
            keep_flags(flags, {*self.s["map_left"], *(mine or () if one else ())})
            self.s.put("map_left", sorted(one or ()))          # so they go even when this run ends badly
        except (OSError, ValueError) as e:
            log.warning("flags: %s", e)
        try:
            if shader.on():
                shader.put(**self.s["shader"])          # also brings a setup made by an older version up to date
        except (OSError, TypeError) as e:
            log.warning("light over Roblox: %s", e)
        undo, over = self.speed_up(), threading.Event()
        if self.s["idle_warning"]:
            threading.Thread(target=roblox.idle_watch, args=(over, lambda n: say(self.t("You have not touched Roblox for a while. It closes the game in about {} min. Move or press a key in it.", n))), daemon=True).start()
        try:
            told = ""
            plan, last, free = self.plan(url) if chosen else [url], None, free_choice(url) if url else self.s["finder_every"]
            for to in plan:                      # a server can fill up or close on the way; then the next one
                self.launch(to)
                # someone who never joined a game from here may still be signing in, so that start is never cut short
                j = self.wait_join(seconds=1800, stuck=STUCK if to != plan[-1] and lately() else 0)
                if j or to == plan[-1] or not self.sober.running():
                    break
                say(self.t("This server did not let you in. Trying the next one."))
                if not self.sober.stop():
                    break
            if j and flags and self.log.flags is not None:          # proof instead of a promise
                got = sum(self.log.flags.get(k) == v for k, v in flags.items())
                say(self.t("Sober read {} of your {} flags.", got, len(flags)))
            if j and self.sober.id == "sober" and shader.on() and not shader.drew(self.log.since):
                say(self.t("Glass and light did not reach Roblox.") + " " + self.t(shader.trouble() or T("Sober started without the shader layer.")))
            while j:
                try:
                    here = game(j[1])["id"]
                except (OSError, ValueError, KeyError, IndexError, TypeError):
                    here = j[1]
                if here != last:                 # a new map; moves inside one game are left alone
                    self.s.reload()              # the country may have been changed in the app meanwhile
                    free = free if last is None else self.s["finder_every"] and not wished()
                    if here in APART and self.s["finder"]:
                        say(self.t(APART_WHY))
                        free = False
                    elif self.s["finder"] and free:
                        j = self.find(j) or j
                    elif self.s["finder"] and (words := self.distance(j[2])[1]) and words != told:          # a game's lobby and its rooms often stand in one place
                        say(words)
                        told = words
                    played(j[1], seen().get(j[0], [None])[0])
                    self.next = time.time() + AGAIN
                    self.note_playing(j, seen().get(j[0], [None])[0])
                last, since = here, time.time()
                j = self.wait_join({x[0] for x in self.log.joined} | {j[0]}, 12 * 3600, lambda j=j: self.rejoin(j) or self.better(j, free))
                spend(here, time.time() - since)
        finally:
            over.set()
            _playing().unlink(missing_ok=True)
            if one and not self.sober.running():
                try:
                    keep_flags(mine, one)
                    self.s.put("map_left", [])
                except (OSError, ValueError) as e:
                    log.warning("flags: %s", e)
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


def opener():
    """The menu entry that opens the play button of roblox.com, or "" when nothing says."""
    ok, out = run("xdg-mime", "query", "default", "x-scheme-handler/roblox-player")
    return out.strip() if ok else ""


def take_over():
    """Once, after an install or update with the finder on: from then on every way of opening Roblox gets the best server."""
    try:
        set_always(True)
        return True
    except (OSError, ValueError) as e:
        log.info("menu entry: %s", e)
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
