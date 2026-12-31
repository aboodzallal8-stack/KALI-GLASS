"""Paths, logging, atomic files and subprocess helpers."""
import json
import logging
import logging.handlers
import os
import re
import subprocess
import tempfile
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


def slug(name: str) -> str:
    return re.sub(r"[^\w]+", "-", name, flags=re.UNICODE).strip("-_").lower() or "untitled"
