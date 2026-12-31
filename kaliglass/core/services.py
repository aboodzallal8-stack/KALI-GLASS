"""Background services that many desktops never use, and a count of what is running."""
import re

import psutil

from .util import as_root, run

T = lambda s: s
# (unit, name, what stops working without it, safe to suggest)
KNOWN = (
    ("cups-browsed.service", T("Network printer search"), T("New network printers are not found by themselves."), True),
    ("cups.service", T("Printing"), T("You cannot print."), True),
    ("avahi-daemon.service", T("Local network discovery"), T("Devices like printers and TVs on your network do not show up by name."), True),
    ("ModemManager.service", T("Mobile modems"), T("USB and SIM internet sticks do not work. Wi-Fi and cable are not affected."), True),
    ("packagekit.service", T("Software store helper"), T("App stores cannot install software. The apt command still works."), True),
    ("postgresql.service", T("PostgreSQL database"), T("Metasploit's database is off until you start it."), True),
    ("apache2.service", T("Apache web server"), T("Web pages served from this computer are off."), True),
    ("nginx.service", T("nginx web server"), T("Web pages served from this computer are off."), True),
    ("mariadb.service", T("MariaDB database"), T("Programs that use this database stop working."), True),
    ("snapd.service", T("Snap packages"), T("Apps installed as Snap stop working."), False),
    ("docker.service", T("Docker"), T("Containers stop."), False),
    ("libvirtd.service", T("Virtual machines"), T("Virtual machines in virt-manager stop working."), False),
    ("bluetooth.service", T("Bluetooth"), T("Bluetooth headphones, mice and controllers disconnect."), False),
    ("ssh.service", T("Remote login (SSH)"), T("You cannot sign in to this computer from another one."), False),
    ("smbd.service", T("Windows file sharing"), T("Other computers cannot open your shared folders."), False),
    ("tor.service", T("Tor"), T("Programs that use Tor lose their connection."), False),
)
UNITS = {k[0] for k in KNOWN}
PARTNERS = {"cups.service": ("cups.socket", "cups.path"), "avahi-daemon.service": ("avahi-daemon.socket",), "snapd.service": ("snapd.socket",),
            "docker.service": ("docker.socket",), "libvirtd.service": ("libvirtd.socket",), "ssh.service": ("ssh.socket",)}


def listing():
    """Known services that exist here: unit, name, loss, safe, active, tasks, memory."""
    ok, out = run("systemctl", "show", "-p", "Id,LoadState,ActiveState,UnitFileState,TasksCurrent,MemoryCurrent", *[k[0] for k in KNOWN])
    if not ok:
        return []
    found = {}
    for block in out.split("\n\n"):
        d = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if d.get("LoadState") == "loaded":
            found[d.get("Id")] = d
    num = lambda v: int(v) if v and v.isdigit() and int(v) < 2 ** 50 else 0
    return [{"unit": u, "name": n, "loss": loss, "safe": safe, "active": found[u]["ActiveState"] == "active", "enabled": found[u].get("UnitFileState") == "enabled",
             "tasks": num(found[u].get("TasksCurrent")), "mem": num(found[u].get("MemoryCurrent"))} for u, n, loss, safe in KNOWN if u in found]


def switch(units, on):
    """Turn services on or off now and at every start. The system asks for the password once."""
    units = [u for u in units if u in UNITS]
    if not units:
        return True, ""
    ok, out = run("systemctl", "list-unit-files", "--no-legend", *[p for u in units for p in PARTNERS.get(u, ())]) if any(u in PARTNERS for u in units) else (False, "")
    extra = re.findall(r"^(\S+)", out, re.M) if ok else []
    return as_root("systemctl", "enable" if on else "disable", "--now", *units, *extra, timeout=120)


def census():
    """(all, kernel threads, programs). Kernel threads use no memory of their own and cannot be closed."""
    kernel = total = 0
    for p in psutil.process_iter(["pid", "ppid"]):
        total += 1
        kernel += p.info["pid"] == 2 or p.info["ppid"] == 2
    return total, kernel, total - kernel
