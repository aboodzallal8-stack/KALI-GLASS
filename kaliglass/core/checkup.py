"""One look at everything the Roblox part needs, with what was really answered. Nothing is changed and nothing is sent anywhere."""
import time

from .. import __version__
from . import desktop, fastflags as ff, regions, servers, shader
from .util import home, log_file, run

T = lambda s: s
WEB = ((T("Roblox: server list"), f"https://games.roblox.com/v1/games/{regions.BIG}/servers/Public?sortOrder=Desc&limit=10", lambda d: len(d["data"])),
       (T("Roblox: map search"), "https://apis.roblox.com/search-api/omni-search?searchQuery=brookhaven&pageType=all&sessionId=00000000-0000-4000-8000-000000000000", lambda d: len(d["searchResults"])),
       (T("RoValra: cities of the servers"), f"{regions.API}servers/counts?place_id={regions.BIG}", lambda d: len(d["counts"]["detailed_regions"])),
       (T("RoValra: servers of a city"), f"{regions.API}servers/region?place_id={regions.BIG}&country=DE&city=frankfurt%20am%20main&cursor=0", lambda d: len(d["servers"])),
       (T("Your place, by your address"), "https://ipinfo.io/json", lambda d: str(d["city"])))


def look(settings):
    """[(True, False or None for plain news, name, what was found)]"""
    out = [(None, "KALI GLASS", f"{__version__}, {desktop.detect().name}")]
    for name, url, read in WEB:
        began = time.time()
        try:
            out.append((True, name, f"{read(servers._get(url))}, {time.time() - began:.1f} s"))
        except Exception as e:                      # whatever went wrong is the answer
            out.append((False, name, f"{type(e).__name__}: {e}"))
    ms = servers.ping("128.116.44.33")
    out.append((ms is not None, T("Ping to a Roblox server in Frankfurt"), f"{ms} ms" if ms is not None else run("ping", "-n", "-c", "1", "-W", "1", "128.116.44.33")[1][-120:]))
    for tg in (ff.SoberTarget(), ff.MocktailTarget(), ff.Masterstrap()):
        why = tg.problem()
        if why or tg.id == "masterstrap":
            out.append((False if tg.id == "sober" else None, tg.label, why or str(tg.program())))
            continue
        try:
            flags = tg.read()
            d = ff.doctor(flags)
            out.append((True, tg.label, f"{len(flags)} flags in {tg.path}, allowed: {len(d['works'])}, saved {time.strftime('%F %H:%M', time.localtime(tg.path.stat().st_mtime)) if tg.path.exists() else 'never'}"))
        except (OSError, ValueError) as e:
            out.append((False, tg.label, str(e)))
    out.append((None, T("Roblox opens with"), ff.runner(settings).label + (", server finder on" if settings["finder"] else ", server finder off")))
    opener = servers.opener()
    out.append((opener == servers.entry().name and servers.always() or None, T("Play on roblox.com opens with"), (opener or "–") + (", through KALI GLASS" if opener == servers.entry().name and servers.always() else "")))
    logs = sorted((home() / ".var/app/org.vinegarhq.Sober/data/sober/sober_logs").glob("*.log"), key=lambda f: f.stat().st_mtime if f.exists() else 0)
    logs = [f for f in logs if f.is_file() and not f.is_symlink()][-5:]
    joined = [(f, j) for f in logs for j in servers.joins(f.read_text("utf-8", "replace")[:20_000_000])]
    out.append((bool(joined) if logs else None, T("Servers in Sober's last logs"), f"{len(logs)} logs, {len(joined)} servers" + (f", last: map {joined[-1][1][1]} at {joined[-1][1][2]}" if joined else "")))
    for f in reversed(logs):
        got = servers.loaded(f.read_text("utf-8", "replace")[:2_000_000])
        if got is not None:
            want = settings["flags_on"] or {}
            lost = [k for k, v in want.items() if got.get(k) != v]
            out.append((not lost, T("Flags Sober read at its last start"), f"{len(got)}" + (f", missing: {', '.join(lost)}" if lost else "")))
            break
    if shader.on():
        why, at = shader.trouble(), shader.drew()
        out.append((bool(at) and not why, T("Glass and light over Roblox"), why or (f"drawn {time.strftime('%F %H:%M', time.localtime(at))}" if at else "switched on, but Roblox has not drawn with it yet")))
    return out


def text(found):
    """The report to paste somewhere: your home folder's name is left out."""
    lines = [f"[{ {True: 'ok', False: 'NO', None: '--'}[ok] }] {name}: {what}" for ok, name, what in found]
    try:
        lines += ["", *log_file().read_text("utf-8", "replace").splitlines()[-25:]]
    except OSError:
        pass
    return "\n".join(lines).replace(str(home()), "~")
