"""Where Roblox's servers stand and how far each city really is, known before joining.

Roblox's own list tells who has room, but not where a server is. RoValra, a free public service, tells the city and the address
of a server; the ping to that address is then measured from this computer. Sent out: the game's number and server numbers, nothing else.
"""
import functools
import json
import math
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


def note(city, ip, got, about=None):
    """`got` = (ms, jumps, lost) as measured, or None for a silent server, with the worked-out ping in `about`."""
    ms, jumps, lost = got or (None, 0, 0)
    write_json(_book(), {**known(), city: {"ip": ip, "ms": ms, "jumps": jumps, "lost": lost, "about": about, "time": time.time()}})


def table(place=0):
    """Every city, the nearest one in use first: [{city, country, at, ms, measured, n}]. n = servers of this game there, 0 = none, None = not known.
    Without a game it tells whether the city is in use at all, so an empty data center is never called the nearest."""
    from .servers import where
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


def offers(place, few=False, land=""):
    """Servers worth joining, best first, in one country when `land` is given: [{id, city, country, ip, ms, measured, playing, maxPlayers, age}]. playing is None when only the city is known."""
    from . import servers
    rows, me = table(place)
    listed = {}
    for emptiest in (few, not few):              # both ends of the list: the fullest ones alone have no room left in a big game
        try:
            listed.update({s["id"]: s for s in servers.public(place, emptiest) if s.get("playing", 0) < s.get("maxPlayers", 0) and (s.get("fps") or 0) >= 50})
        except (OSError, ValueError) as e:
            log.info("server list: %s", e)
    ids = list(listed)[:WHOLE]
    asks = [f"servers/details?place_id={int(place)}&server_ids={','.join(ids[i:i + 40])}" for i in range(0, len(ids), 40)]
    asks += [f"servers/region?place_id={int(place)}&country={quote(c['country'])}&city={quote(c['city'].lower())}&cursor=0" for c in ([c for c in rows if c["country"] == land] if land else [c for c in rows if c["n"] != 0][:NEAR])]
    with ThreadPoolExecutor(8) as pool:
        found = {s["server_id"]: s for answer in pool.map(_spots, asks) for s in answer if servers.re.fullmatch(servers.JOB, str(s["server_id"]))}
        away = {c["city"]: c for c in rows}
        if land:
            found = {i: s for i, s in found.items() if away.get(str(s["city"])[:40], {}).get("country") == land}
        first = {}
        for s in found.values():
            first.setdefault(str(s["city"])[:40], str(s["ip_address"]))
        # only the nearest ones are worth a measurement; the distance of the others already rules them out
        near = sorted(first, key=lambda c: away.get(c, {}).get("ms") or 9999)[:8]
        old = known()
        ask = [c for c in near if old.get(c, {}).get("time", 0) < time.time() - FRESH]
        bent = bend(me) if me else 1

        def look(c):
            got = servers.quality(first[c])
            return got, None if got or not me or c not in away else silent(first[c], km(me, away[c]["at"]), bent)
        for c, (got, about) in zip(ask, pool.map(look, ask)):
            note(c, first[c], got, about)
    now, out = known(), []
    for i, s in found.items():
        city, row = str(s["city"])[:40], listed.get(i, {})
        k = now.get(city, {})
        ms = k.get("ms")
        guessed = k["about"] if k.get("about") is not None else away.get(city, {}).get("ms")
        if ms is None and guessed is None:
            continue
        out.append({"id": i, "city": city, "country": str(s.get("country") or "")[:40], "ip": str(s["ip_address"]), "ms": guessed if ms is None else ms, "measured": ms is not None, "jumps": k.get("jumps", 0), "lost": k.get("lost", 0),
                    "playing": row.get("playing"), "maxPlayers": row.get("maxPlayers"), "age": minutes(s.get("first_seen"))})
    if not out:
        return out
    top = min(s["ms"] for s in out)

    def key(s):
        """A server that surely has room beats a slightly nearer one that may be full."""
        ms, young = s["ms"] + risk(s) + rough(s), 9999 if s["age"] is None else s["age"]          # a young server is surely still there and seldom full
        return (ms > top + 25, s["playing"] if s["playing"] is not None else 99, ms, young) if few else (ms, -(s["playing"] or 0), young)
    return sorted(out, key=key)
