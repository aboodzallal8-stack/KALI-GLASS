"""What the desktop cards show: the playing track (MPRIS) and the weather (Open-Meteo, only for a city the user typed)."""
import json
import re
import urllib.parse
import urllib.request

from .util import run

T = lambda s: s
BUS = ("gdbus", "call", "--session", "--timeout", "2")


def players():
    ok, out = run(*BUS, "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus", "--method", "org.freedesktop.DBus.ListNames")
    return re.findall(r"'(org\.mpris\.MediaPlayer2\.[^']+)'", out) if ok else []


def _text(raw):
    """A GVariant string literal without its quotes."""
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", lambda m: chr(int(m[1][1:], 16)) if m[1][0] == "u" and len(m[1]) == 5 else {"n": " ", "t": " "}.get(m[1], m[1]), raw[1:-1])


STR = r"('(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")"


def track(out):
    """gdbus's printout of all player properties -> a small dict."""
    def one(key, rx=STR):
        m = re.search(rf"'{re.escape(key)}': <(?:\[)?(?:\w+ )?{rx}", out)
        return m[1] if m else None
    s = {k: _text(v) if (v := one(k)) else "" for k in ("PlaybackStatus", "xesam:title", "xesam:artist", "mpris:artUrl")}
    length, pos = one("mpris:length", r"(\d+)"), one("Position", r"(-?\d+)")
    return {"title": s["xesam:title"], "artist": s["xesam:artist"], "art": s["mpris:artUrl"], "playing": s["PlaybackStatus"] == "Playing",
            "status": s["PlaybackStatus"], "length": int(length) / 1e6 if length else 0, "pos": max(0, int(pos)) / 1e6 if pos else 0}


def now_playing():
    """The playing track, or a paused one, or None."""
    best = None
    for name in players():
        ok, out = run(*BUS, "--dest", name, "--object-path", "/org/mpris/MediaPlayer2", "--method", "org.freedesktop.DBus.Properties.GetAll", "org.mpris.MediaPlayer2.Player")
        if ok:
            t = {**track(out), "player": name}
            if t["title"] and t["status"] != "Stopped" and (best is None or t["playing"] and not best["playing"]):
                best = t
    return best


def control(player, action):
    if action in ("PlayPause", "Next", "Previous") and re.fullmatch(r"org\.mpris\.MediaPlayer2\.[\w.-]+", player):
        run(*BUS, "--dest", player, "--object-path", "/org/mpris/MediaPlayer2", "--method", f"org.mpris.MediaPlayer2.Player.{action}")


def _json(url, **q):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "KaliGlass/1.3 (https://github.com/aboodzallal8-stack/KALI-GLASS)"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read(500_000))


# --------------------------------------------------------------- the words of a song, from LRCLIB, a free community library
EXTRA = re.compile(r"\s*[(\[{|][^)\]}|]*(?:official|video|audio|lyric|clip|visuali|\bhd\b|4k|remaster|كليب|فيديو|كلمات|حصري)[^)\]}|]*[)\]}]?", re.I)


def tidy(title, artist):
    """What a browser reports for a music video -> (song, singer)."""
    title, artist = EXTRA.sub("", title).strip(" -|"), re.sub(r"\s*(?:- Topic|VEVO|Official)\s*$", "", artist, flags=re.I).strip()
    m = re.match(r"(.+?)\s+[-–—]\s+(.+)", title)
    return (m[2].strip(), m[1].strip()) if m else (title, artist)


def timed(text):
    """LRC text -> [(second, line)]."""
    out = []
    for row in text.splitlines():
        stamps = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", row)
        words = re.sub(r"\[[^\]]*\]|<\d+:[\d.]+>", "", row).strip()
        out += [(int(m) * 60 + float(s), words) for m, s in stamps]
    return sorted(out)


def lyrics(title, artist, length):
    """Timed lines for the playing song, or an empty list. The length must fit, or the lines would run beside the music."""
    song, singer = tidy(title, artist)
    if not song:
        return []
    url = "https://lrclib.net/api/search"
    for q in ({"track_name": song, "artist_name": singer} if singer else {"track_name": song}, {"q": f"{singer} {song}".strip()}):
        fit = [h for h in _json(url, **q) if h.get("syncedLyrics") and (not length or abs((h.get("duration") or 0) - length) <= 6)]
        if fit:
            return timed(min(fit, key=lambda h: abs((h.get("duration") or 0) - length))["syncedLyrics"])
    return []


def find_city(name, lang="en"):
    hits = _json("https://geocoding-api.open-meteo.com/v1/search", name=name, count=1, language=lang).get("results") or []
    if not hits:
        raise ValueError(T("No city with this name was found."))
    c = hits[0]
    return {"city": str(c["name"])[:60], "lat": float(c["latitude"]), "lon": float(c["longitude"])}


def kind(code):
    """WMO weather code -> icon name."""
    return ("sun" if code <= 1 else "cloud" if code <= 3 else "fog" if code <= 48 else "rain" if code <= 67 or 80 <= code <= 82 else "snow" if code <= 86 else "storm")


def weather(lat, lon):
    d = _json("https://api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon, current="temperature_2m,weather_code,is_day",
              hourly="temperature_2m,weather_code,is_day", forecast_hours=6, timezone="auto")
    return parse_weather(d)


def parse_weather(d):
    def look(code, day):
        k = kind(int(code))
        return "moon" if k == "sun" and not day else k
    c, h = d["current"], d["hourly"]
    return {"temp": round(c["temperature_2m"]), "icon": look(c["weather_code"], c["is_day"]),
            "hours": [(t[11:13], look(w, y), round(x)) for t, w, y, x in list(zip(h["time"], h["weather_code"], h["is_day"], h["temperature_2m"]))[1:5]]}
