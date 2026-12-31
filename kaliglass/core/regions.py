"""Where Roblox's servers stand and how far each city really is, known before joining.

Roblox's own list tells who has room, but not where a server is. RoValra, a free public service, tells the city and the address
of a server; the ping to that address is then measured from this computer. Sent out: the game's number and server numbers, nothing else.
"""
import functools
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from .util import ASSETS, data_dir, log, write_json

API = "https://apis.rovalra.com/v1/"
FRESH = 15 * 60                      # how long a measured ping is believed
NEAR = 4                             # cities asked for by name, so a rare near one is never missed
WHOLE = 200                          # servers of Roblox's list whose city is looked up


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


def shipped():
    return [{**c, "at": tuple(c["at"])} for c in json.loads((ASSETS / "cities.json").read_text("utf-8"))]


def km(a, b):
    """Great-circle distance between two (lat, lon) in degrees."""
    (a, b), (c, d) = (map(math.radians, a), map(math.radians, b))
    return 12742 * math.asin(math.sqrt(math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2))


def by_distance(far):
    """Ping judged by distance: light in fibre, detours included."""
    return round(12 + far * .0155)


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


def note(city, ip, ms):
    write_json(_book(), {**known(), city: {"ip": ip, "ms": ms, "time": time.time()}})


def table():
    """Every city with its ping, nearest first: [{city, country, at, ms, measured}]. Reads what is known; asks only for the map and your own place."""
    from .servers import where
    old, out = known(), []
    try:
        me = [math.degrees(v) for v in where()[:2]]
    except (OSError, ValueError, KeyError, TypeError):
        me = None
    for c in cities():
        k = old.get(c["city"], {})
        ms = k.get("ms")
        out.append({**c, "ms": ms if ms is not None else by_distance(km(me, c["at"])) if me else None, "measured": ms is not None})
    return sorted(out, key=lambda c: 9999 if c["ms"] is None else c["ms"]), me


# --------------------------------------------------------------- servers with their city
def _spots(url):
    from . import servers
    try:
        d = servers._get(API + url)
        return [s for s in d.get("servers") or [] if s.get("server_id") and s.get("city") and servers.re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", str(s.get("ip_address")))]
    except (OSError, ValueError, AttributeError) as e:
        log.info("server places: %s", e)
        return []


def offers(place, few=False):
    """Servers worth joining, best first: [{id, city, country, ip, ms, measured, playing, maxPlayers}]. playing is None when only the city is known."""
    from . import servers
    rows, me = table()
    try:
        listed = {s["id"]: s for s in servers.public(place, few, 3) if s.get("playing", 0) < s.get("maxPlayers", 0) and (s.get("fps") or 0) >= 50}
    except (OSError, ValueError) as e:
        log.info("server list: %s", e)
        listed = {}
    ids = list(listed)[:WHOLE]
    asks = [f"servers/details?place_id={int(place)}&server_ids={','.join(ids[i:i + 40])}" for i in range(0, len(ids), 40)]
    asks += [f"servers/region?place_id={int(place)}&country={quote(c['country'])}&city={quote(c['city'].lower())}&cursor=0" for c in rows[:NEAR]]
    with ThreadPoolExecutor(6) as pool:
        found = {s["server_id"]: s for answer in pool.map(_spots, asks) for s in answer if servers.re.fullmatch(servers.JOB, str(s["server_id"]))}
        away = {c["city"]: c for c in rows}
        first = {}
        for s in found.values():
            first.setdefault(str(s["city"])[:40], str(s["ip_address"]))
        # only the nearest ones are worth a measurement; the distance of the others already rules them out
        near = sorted(first, key=lambda c: away.get(c, {}).get("ms") or 9999)[:8]
        old = known()
        ask = [c for c in near if old.get(c, {}).get("time", 0) < time.time() - FRESH]
        for c, ms in zip(ask, pool.map(lambda c: servers.ping(first[c]), ask)):
            note(c, first[c], ms)
    now, out = known(), []
    for i, s in found.items():
        city, row = str(s["city"])[:40], listed.get(i, {})
        ms = now.get(city, {}).get("ms")
        guessed = away.get(city, {}).get("ms")
        if ms is None and guessed is None:
            continue
        out.append({"id": i, "city": city, "country": str(s.get("country") or "")[:40], "ip": str(s["ip_address"]), "ms": guessed if ms is None else ms, "measured": ms is not None,
                    "playing": row.get("playing"), "maxPlayers": row.get("maxPlayers")})
    if not out:
        return out
    top = min(s["ms"] for s in out)

    def key(s):
        """A server that surely has room beats a slightly nearer one that may be full."""
        ms = s["ms"] + (15 if s["playing"] is None else 0)
        return (ms > top + 25, s["playing"] if s["playing"] is not None else 99, ms) if few else (ms, -(s["playing"] or 0))
    return sorted(out, key=key)
