"""The part of the ping that is made at home: the way to the router, Wi-Fi power saving and other downloads."""
import re
import time
from pathlib import Path

import psutil

from .util import run

T = lambda s: s


def way_out():
    """(network card, router's address) or None."""
    ok, out = run("ip", "-4", "route", "show", "default")
    m = re.search(r"default via (\d+(?:\.\d+){3}) dev (\S+)", out) if ok else None
    return (m[2], m[1]) if m else None


def look():
    """{card, wifi, router: ms or None, saving: True/False/None, busy: Mbit/s used right now}. None without a connection."""
    from .servers import ping, where
    way = way_out()
    if not way:
        return None
    card, router = way
    wifi = Path("/sys/class/net", card, "wireless").exists()
    ok, out = run("iw", "dev", card, "get", "power_save") if wifi else (False, "")
    a, began = psutil.net_io_counters(True).get(card), time.time()
    ms = ping(router)
    if time.time() - began < 1:
        time.sleep(1)
    b, took = psutil.net_io_counters(True).get(card), time.time() - began
    busy = (b.bytes_recv - a.bytes_recv + b.bytes_sent - a.bytes_sent) * 8 / took / 1e6 if a and b else 0
    try:
        city = where()[2]
    except (OSError, ValueError, KeyError, TypeError):
        city = ""
    return {"city": city, "card": card, "wifi": wifi, "router": ms, "saving": out.strip().endswith("on") if ok else None, "busy": round(busy, 1)}


def set_saving(card, on):
    """Wi-Fi power saving, stored in NetworkManager for this network. The connection drops for a moment."""
    ok, name = run("nmcli", "-g", "GENERAL.CONNECTION", "device", "show", card)
    if not ok or not name.strip():
        return False, T("NetworkManager does not manage this connection.")
    ok, why = run("nmcli", "connection", "modify", name.strip(), "802-11-wireless.powersave", "0" if on else "2", timeout=60)
    return run("nmcli", "connection", "up", name.strip(), timeout=60) if ok else (False, why)
