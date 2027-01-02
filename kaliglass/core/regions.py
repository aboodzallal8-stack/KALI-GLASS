"""Where Roblox's servers stand and how far each city really is, known before joining.

Roblox's own list tells who has room, but not where a server is. RoValra, a free public service, tells the city and the address
of a server. Game servers do not answer ping, but each of Roblox's networks also holds a machine that does, in the same building: that one
is measured. Servers Roblox rents from Amazon are judged by Amazon's own address in the same city. Sent out: the game's number, server
numbers and the pings themselves, nothing else.
"""
import functools
import json
import math
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import quote

from . import route
from .util import ASSETS, data_dir, log, write_json

T = lambda s: s

API = "https://apis.rovalra.com/v1/"
FRESH = 15 * 60                      # how long a measured ping is believed
NEAR = 10                            # cities asked for by name, so a rare near one is never missed
WHOLE = 400                          # servers of Roblox's list whose city is looked up
BIG = 4924922222                     # Brookhaven has servers in every city Roblox really uses, so it tells which cities are in use
# the networks of each city, whose machine number 3 answers. Found by github.com/Maneetbal/roblox-server-locations, November 2026
DOORS = {"Amsterdam": (21,), "Ashburn": (56, 102), "Atlanta": (2,), "Chicago": (48,), "Dallas": (14, 95), "Frankfurt am Main": (5, 44), "London": (31,), "Los Angeles": (63, 116), "Miami": (45, 127), "Mumbai": (47,),
         "New York City": (30, 32), "Paris": (13,), "Seattle": (115,), "Singapore": (46, 50, 54, 97), "Sydney": (51,), "São Paulo": (86,), "Tokyo": (120,)}
CLOUD = {"Boardman": "us-west-2", "Cape Town": "af-south-1", "Columbus": "us-east-2", "Dublin": "eu-west-1", "Jakarta": "ap-southeast-3", "Kuala Lumpur": "ap-southeast-5", "Milan": "eu-south-1", "Osaka": "ap-northeast-3",
         "San Jose": "us-west-1", "Santiago de Querétaro": "mx-central-1", "Tel Aviv": "il-central-1", "Zürich": "eu-central-2"}
NAMES = {"AR": T("Argentina"), "AU": T("Australia"), "BR": T("Brazil"), "CH": T("Switzerland"), "CL": T("Chile"), "DE": T("Germany"), "FR": T("France"), "GB": T("United Kingdom"), "GR": T("Greece"),
         "ID": T("Indonesia"), "IE": T("Ireland"), "IL": T("Israel"), "IN": T("India"), "IT": T("Italy"), "JP": T("Japan"), "MX": T("Mexico"), "MY": T("Malaysia"), "NL": T("Netherlands"),
         "PE": T("Peru"), "PH": T("Philippines"), "PL": T("Poland"), "QA": T("Qatar"), "SG": T("Singapore"), "TR": T("Türkiye"), "US": T("United States"), "ZA": T("South Africa")}


@functools.lru_cache(1)
def cities():
    """[{city, country, at: (lat, lon)}], today's list or the one shipped with the app."""
    from .servers import _get
    try:
        found = [{"city": str(d["location"]["city"])[:40], "country": str(d["location"]["country"])[:2], "at": tuple(float(v) for v in d["location"]["latLong"])}
                 for d in _get(API + "datacenters/list") if not d.get("inactive")]
        if len(found) > 5:
            return found
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.info("server cities: %s", e)
    return shipped()


_counts = {}
trouble = {}                         # {game: why its cities are not known}, "" when RoValra does not follow the game


def counts(place):
    """{city: servers of this game there now}, or None when RoValra does not follow this game. Kept for five minutes."""
    from .servers import _get
    at, got = _counts.get(place, (0, None))
    if time.time() - at > 300:
        got = None
        try:
            d = _get(f"{API}servers/counts?place_id={int(place)}")
            trouble[place] = ""
            if not d.get("disabled"):
                got = {}
                for r in d["counts"]["detailed_regions"].values():
                    for city, n in r["cities"].items():
                        got[str(city)[:40]] = got.get(str(city)[:40], 0) + int(n)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.info("servers per city: %s", e)
            trouble[place] = str(e)
        _counts[place] = time.time(), got or None
    return got or None


def country_at(at):
    """The country of the server city closest to (lat, lon)."""
    return min(cities(), key=lambda c: km(at, c["at"]))["country"]


def shipped():
    return [{**c, "at": tuple(c["at"])} for c in json.loads((ASSETS / "cities.json").read_text("utf-8"))]


def km(a, b):
    """Great-circle distance between two (lat, lon) in degrees."""
    (a, b), (c, d) = (map(math.radians, a), map(math.radians, b))
    return 12742 * math.asin(math.sqrt(math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2))


def by_distance(far):
    """Ping judged by distance: light in fibre, detours included."""
    return round(12 + far * .0155)


def bend(me, old=None):
    """How much longer your ping is than distance alone says, learned from the cities that do answer. 1 until two are known."""
    at = {c["city"]: c["at"] for c in cities()}
    ratio = [k["ms"] / by_distance(km(me, at[c])) for c, k in (known() if old is None else old).items() if k["ms"] is not None and c in at]
    return min(2.5, max(.6, statistics.median(ratio))) if len(ratio) > 1 else 1


def silent(ip, far, bent=1):
    """Ping to a server that does not answer. The farthest router on the way counts when it is so far off that it must stand near the server."""
    judged = by_distance(far) * bent
    try:
        ms, arrived = route.farthest(ip) or (0, False)
    except OSError as e:
        log.info("route to %s: %s", ip, e)
        ms, arrived = 0, False
    return ms if arrived or max(far / 100, judged * .6) <= ms <= judged * 2 else round(judged)          # light in fibre needs 1 ms for 100 km and back


# --------------------------------------------------------------- what is known about each city
def _book():
    return data_dir() / "cities.json"


def known():
    """{city: {ip, ms or None, time}} measured from this computer."""
    try:
        d = json.loads(_book().read_text("utf-8"))
        return {k: v for k, v in d.items() if {"ip", "ms", "time"} <= v.keys()}
    except (OSError, ValueError, AttributeError):
        return {}


def note(found):
    """{city: (address, (ms, jumps, lost) or None for a silent server, the worked-out ping of a silent one)}"""
    now = time.time()
    write_json(_book(), {**known(), **{c: {"ip": ip, "ms": got and got[0], "jumps": got[1] if got else 0, "lost": got[2] if got else 0, "about": about, "time": now} for c, (ip, got, about) in found.items()}})


def door(ip):
    """The machine to ask about a server: the one that answers in the same Roblox network, or the server itself anywhere else."""
    return re.sub(r"^(128\.116\.\d+)\.\d+$", r"\1.3", ip)


def measure(ips):
    """{ip: (ms, jumps, lost)} of those that answer, by themselves or through their door."""
    from . import servers
    doors = list(dict.fromkeys(map(door, ips)))
    got = route.burst(doors)
    with ThreadPoolExecutor(12) as pool:
        if got is None:          # no ping of our own allowed: the system's ping program, one run for each
            got = {ip: q for ip, q in zip(doors, pool.map(servers.quality, doors[:24])) if q}
        shut = [d for d in doors if d not in got and d.startswith("128.116.")]          # some networks stop ping, but never the web
        got.update((ip, q) for ip, q in zip(shut, pool.map(route.knock, shut)) if q)
    return {ip: got[door(ip)] for ip in ips if door(ip) in got}


_scanned = [0.0]


def scan():
    """Measure every city that has something that answers, all at once, so the near ones are known before any game is asked for."""
    if time.time() - _scanned[0] < FRESH:
        return
    _scanned[0] = time.time()
    with ThreadPoolExecutor(len(CLOUD) + 1) as pool:
        job = pool.submit(measure, [f"128.116.{n}.3" for nets in DOORS.values() for n in nets])
        found = {c: (f"{r}.amazonaws.com", q, None) for (c, r), q in zip(CLOUD.items(), pool.map(lambda r: route.knock(f"dynamodb.{r}.amazonaws.com"), CLOUD.values())) if q}
        got = job.result()
    for c, nets in DOORS.items():
        if ips := [ip for n in nets if (ip := f"128.116.{n}.3") in got]:
            best = min(ips, key=lambda ip: got[ip][0])
            found[c] = best, got[best], None
    if found:
        note(found)
    else:
        _scanned[0] = 0          # no internet yet; ask again next time


def live():
    """[(city, ms)] of the six nearest of Roblox's own cities at this moment, from three quick pings each."""
    at = {f"128.116.{n}.3": c for c, nets in DOORS.items() for n in nets}
    best = {}
    for ip, (ms, *_) in (route.burst(list(at), 3) or {}).items():
        best[at[ip]] = min(ms, best.get(at[ip], ms))
    return sorted(best.items(), key=lambda r: r[1])[:6]


def table(place=0):
    """Every city, the nearest one in use first: [{city, country, at, ms, measured, n}]. n = servers of this game there, 0 = none, None = not known.
    Without a game it tells whether the city is in use at all, so an empty data center is never called the nearest."""
    from .servers import where
    scan()
    old, out = known(), []
    try:
        me = [math.degrees(v) for v in where()[:2]]
    except (OSError, ValueError, KeyError, TypeError):
        me = None
    n = counts(place) if place else None
    usual = n is None and counts(BIG) or {}
    bent = bend(me, old) if me else 1
    for c in cities():
        k = old.get(c["city"], {})
        ms = k.get("ms")
        out.append({**c, "ms": next((v for v in (ms, k.get("about")) if v is not None), round(by_distance(km(me, c["at"])) * bent) if me else None), "measured": ms is not None,
                    "n": n.get(c["city"], 0) if n else 0 if usual and c["city"] not in usual else None})
    return sorted(out, key=lambda c: (c["n"] == 0, 9999 if c["ms"] is None else c["ms"])), me


def lands(rows):
    """[(country, ping of its nearest city, servers or None)], nearest first, countries without a server last."""
    out = {}
    for c in rows:
        ms, n = out.get(c["country"], (None, 0))
        if c["n"] != 0 or c["country"] not in out:
            out[c["country"]] = min((v for v in (ms, c["ms"]) if v is not None), default=None), None if c["n"] is None or n is None else n + c["n"]
    return sorted(((k, *v) for k, v in out.items()), key=lambda r: (r[2] == 0, 9999 if r[1] is None else r[1]))


# --------------------------------------------------------------- servers with their city
def _spots(url):
    from . import servers
    try:
        d = servers._get(API + url)
        return [s for s in d.get("servers") or [] if s.get("server_id") and s.get("city") and servers.re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", str(s.get("ip_address")))]
    except (OSError, ValueError, AttributeError) as e:
        log.info("server places: %s", e)
        return []


def minutes(stamp):
    """How long ago RoValra first saw a server, or None."""
    try:
        return max(0, round((time.time() - datetime.fromisoformat(stamp).timestamp()) / 60))
    except (TypeError, ValueError):
        return None


def risk(s):
    """Milliseconds a server may lose for the chance that it is full before Roblox has opened."""
    if s["playing"] is None:
        return 15
    return 0 if s["maxPlayers"] - s["playing"] >= max(1, min(3, s["maxPlayers"] // 4)) else 25


def rough(s):
    """Milliseconds a server loses because its ping jumps or packets get lost. One lost of ten can be chance."""
    return s["jumps"] + 12 * max(0, s["lost"] - 1)


def slow(s):
    """Milliseconds for a server that does not keep up its 60 steps a second: everything in the map then answers late, whatever the ping."""
    return 0 if not s.get("fps") else max(0, round((58 - s["fps"]) * 3))


def _listed(place, emptiest):
    from . import servers
    try:
        return {s["id"]: s for s in servers.public(place, emptiest) if s.get("playing", 0) < s.get("maxPlayers", 0) and (s.get("fps") or 0) >= 50}
    except (OSError, ValueError) as e:
        log.info("server list: %s", e)
        return {}


def offers(place, few=False, land=""):
    """Servers worth joining, best first, in one country when `land` is given: [{id, city, country, ip, ms, measured, playing, maxPlayers, age}]. playing is None when only the city is known."""
    from . import servers
    with ThreadPoolExecutor(12) as pool:
        # everything that waits for the network goes at the same time
        lists = [pool.submit(_listed, place, e) for e in (few, not few)]          # both ends of the list: the fullest ones alone have no room left in a big game
        for job in [pool.submit(scan), pool.submit(servers.where), pool.submit(counts, place), pool.submit(cities)]:
            job.exception()                                                       # table() asks again and handles what went wrong
        rows, me = table(place)
        old = known()
        listed = {**lists[0].result(), **lists[1].result()}
        ids = list(listed)[:WHOLE]
        asks = [f"servers/details?place_id={int(place)}&server_ids={','.join(ids[i:i + 40])}" for i in range(0, len(ids), 40)]
        asks += [f"servers/region?place_id={int(place)}&country={quote(c['country'])}&city={quote(c['city'].lower())}&cursor=0" for c in ([c for c in rows if c["country"] == land] if land else [c for c in rows if c["n"] != 0][:NEAR])]
        found = {s["server_id"]: s for answer in pool.map(_spots, asks) for s in answer if servers.re.fullmatch(servers.JOB, str(s["server_id"]))}
        away = {c["city"]: c for c in rows}
        if land:
            found = {i: s for i, s in found.items() if away.get(str(s["city"])[:40], {}).get("country") == land}
        doors = {}
        for s in found.values():
            doors.setdefault(str(s["city"])[:40], []).append(str(s["ip_address"]))
        near = sorted(doors, key=lambda c: away.get(c, {}).get("ms") or 9999)[:12]          # the distance of the others already rules them out
        got = measure(list(dict.fromkeys(ip for c in near for ip in doors[c]))[:80])          # each network by itself, not one for the whole city
        best = {c: min((ip for ip in doors[c] if ip in got), key=lambda ip: got[ip][0], default=None) for c in near}
        mute = [c for c in near[:8] if not best[c] and me and c in away and old.get(c, {}).get("time", 0) < time.time() - FRESH]
        bent = bend(me) if me else 1
        about = dict(zip(mute, pool.map(lambda c: silent(doors[c][0], km(me, away[c]["at"]), bent), mute)))
        note({**{c: (ip, got[ip], None) for c, ip in best.items() if ip}, **{c: (doors[c][0], None, ms) for c, ms in about.items()}})
    now, out = known(), []
    for i, s in found.items():
        city, row = str(s["city"])[:40], listed.get(i, {})
        k, own = now.get(city, {}), got.get(str(s["ip_address"]))
        if own:
            k = {**k, "ms": own[0], "jumps": own[1], "lost": own[2]}
        ms = k.get("ms")
        guessed = k["about"] if k.get("about") is not None else away.get(city, {}).get("ms")
        if ms is None and guessed is None:
            continue
        out.append({"id": i, "city": city, "country": str(s.get("country") or "")[:40], "ip": str(s["ip_address"]), "ms": guessed if ms is None else ms, "measured": ms is not None, "jumps": k.get("jumps", 0), "lost": k.get("lost", 0),
                    "playing": row.get("playing"), "maxPlayers": row.get("maxPlayers"), "age": minutes(s.get("first_seen")), "fps": row.get("fps")})
    if not out:
        return out
    top = min(s["ms"] for s in out)

    def key(s):
        """A server that surely has room beats a slightly nearer one that may be full."""
        ms, young = s["ms"] + risk(s) + rough(s) + slow(s), 9999 if s["age"] is None else s["age"]          # a young server is surely still there and seldom full
        return (ms > top + 25, s["playing"] if s["playing"] is not None else 99, ms, young) if few else (ms, -(s["playing"] or 0), young)
    return sorted(out, key=key)
