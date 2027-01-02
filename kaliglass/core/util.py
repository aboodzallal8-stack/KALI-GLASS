"""Paths, logging, atomic files and subprocess helpers."""
import json
import logging
import logging.handlers
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

log = logging.getLogger("kaliglass")
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def _xdg(var, default) -> Path:
    v = os.environ.get(var, "")
    return Path(v) if v.startswith("/") else home() / default


def config_home() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_home() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def config_dir() -> Path:
    return config_home() / "kali-glass"


def data_dir() -> Path:
    return data_home() / "kali-glass"


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache") / "kali-glass"


def log_file() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state") / "kali-glass" / "kali-glass.log"


def setup_logging():
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handlers = [logging.StreamHandler()]
    try:
        log_file().parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(log_file(), maxBytes=500_000, backupCount=2, encoding="utf-8"))
    except OSError as e:
        print("kali-glass: cannot write log file:", e)
    for h in handlers:
        h.setFormatter(fmt)
        log.addHandler(h)


def write_atomic(path: Path, data):
    """Write through a temp file so a crash never leaves half a file. Follows symlinks, keeps the mode."""
    path = Path(os.path.realpath(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = data if isinstance(data, bytes) else data.encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json(path, obj):
    write_atomic(Path(path), json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def run(*cmd, timeout=10):
    """Run a program without a shell. Returns (ok, stdout, or the reason it failed)."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return False, f"{cmd[0]} is not installed"
    except (subprocess.TimeoutExpired, OSError) as e:
        return False, str(e)
    if p.returncode:
        msg = (p.stderr or p.stdout).strip() or f"{cmd[0]} exited with code {p.returncode}"
        if "does not exist on channel" not in msg:      # an unset XFCE property is normal
            log.warning("%s -> %s", " ".join(map(str, cmd)), msg)
        return False, msg
    return True, p.stdout.strip()


AGENTS = ("/usr/lib/x86_64-linux-gnu/xfce-polkit/xfce-polkit", "/usr/libexec/xfce-polkit", "/usr/lib/xfce-polkit/xfce-polkit", "/usr/lib/policykit-1-gnome/polkit-gnome-authentication-agent-1",
          "/usr/libexec/polkit-gnome-authentication-agent-1", "/usr/libexec/polkit-mate-authentication-agent-1", "/usr/lib/x86_64-linux-gnu/polkit-mate/polkit-mate-authentication-agent-1",
          "/usr/bin/lxqt-policykit-agent", "/usr/bin/lxpolkit", "/usr/lib/x86_64-linux-gnu/libexec/polkit-kde-authentication-agent-1")
TERMINALS = (("qterminal", "-e"), ("xfce4-terminal", "-x"), ("x-terminal-emulator", "-e"), ("konsole", "-e"), ("xterm", "-e"))


def as_root(*cmd, timeout=180):
    """Run one fixed command as root. The system asks for the password itself; this app never sees it.

    Some desktops run nothing that can show the password window. Then the installed helper for it is started,
    and when there is none, sudo asks in a terminal window."""
    def nobody_asks(out):
        return "authentication agent" in out or "/dev/tty" in out or "is not installed" in out
    ok, out = run("pkexec", *cmd, timeout=timeout)
    if ok or not nobody_asks(out):
        return ok, out
    agent = next((a for a in AGENTS if os.access(a, os.X_OK)), None)
    if agent:
        log.info("starting the password window helper %s", agent)
        subprocess.Popen([agent], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(1.5)
        ok, out = run("pkexec", *cmd, timeout=timeout)
        if ok or not nobody_asks(out):
            return ok, out
    term = next((t for t in TERMINALS if shutil.which(t[0])), None)
    if not term or not shutil.which("sudo"):
        return False, out
    d = Path(tempfile.mkdtemp(prefix="kali-glass-"))        # only this user can enter it
    try:
        step, said = d / "step.sh", d / "result"
        step.write_text(f"""#!/bin/sh
trap '[ -e {shlex.quote(str(said))} ] || echo "The window was closed" > {shlex.quote(str(said))}' EXIT HUP INT TERM
echo "KALI GLASS"; echo; echo "Type your password and press Enter. Nothing shows while you type."; echo
if sudo {shlex.join(cmd)}; then echo done > {shlex.quote(str(said))}; else echo "The password was not accepted, or the step failed" > {shlex.quote(str(said))}; sleep 2; fi
""")
        step.chmod(0o700)
        subprocess.Popen([*term, str(step)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        end = time.time() + timeout
        while time.time() < end:
            if said.exists() and (word := said.read_text().strip()):
                return word == "done", "" if word == "done" else word
            time.sleep(.3)
        return False, "No password was typed in time"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def get_part(command, timeout=1200):
    """Install one missing part from the command shown for it. Only apt and flatpak commands, and only plain names."""
    words = shlex.split(command)
    names = [w for w in words if not w.startswith("-")]
    if names[:3] == ["sudo", "apt", "install"] and all(re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", n) for n in names[3:]) and names[3:]:
        return as_root("env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", *names[3:], timeout=timeout)
    if names[:2] == ["flatpak", "install"]:
        if not shutil.which("flatpak"):
            return False, "flatpak is not installed"
        if "--bundle" in words:
            return run(*words, timeout=timeout)
        ok, why = run("flatpak", "remote-add", "--user", "--if-not-exists", "flathub", "https://dl.flathub.org/repo/flathub.flatpakrepo", timeout=60)
        refs = [n for n in names[2:] if n != "flathub"]
        if ok and refs and all(re.fullmatch(r"[\w.-]+(//[\w.-]+)?", n) for n in refs):
            return run("flatpak", "install", "--user", "-y", "--noninteractive", "flathub", *refs, timeout=timeout)          # your own folder needs no password
        return False, why or command
    return False, command


def in_terminal(command):
    """Run a command in a window where everything it does can be read."""
    term = next((x for x in TERMINALS if shutil.which(x[0])), None)
    if not term:
        return False
    step = Path(tempfile.mkdtemp(prefix="kali-glass-")) / "step.sh"
    step.write_text(f"#!/bin/bash\n{command}\necho; read -rp 'Press Enter to close this window. '\nrm -rf {shlex.quote(str(step.parent))}\n")
    step.chmod(0o700)
    subprocess.Popen([*term, str(step)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True


def slug(name: str) -> str:
    return re.sub(r"[^\w]+", "-", name, flags=re.UNICODE).strip("-_").lower() or "untitled"
