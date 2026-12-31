"""What the quick panel does: sound, warm night colours, quiet time, and small sums typed into its search field."""
import ast
import operator
import re
import shutil

from . import display
from .util import run

STEP = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Mod: operator.mod, ast.USub: operator.neg}


def volume():
    """0 to 100, or None when no sound server answers."""
    ok, out = run("pactl", "get-sink-volume", "@DEFAULT_SINK@") if shutil.which("pactl") else (False, "")
    m = re.search(r"(\d+)%", out) if ok else None
    return min(100, int(m[1])) if m else None


def set_volume(n):
    return run("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{max(0, min(100, int(n)))}%")


def night(on):
    """Warmer colours on every screen until turned off or logged out."""
    return [run("xrandr", "--output", s["name"], "--gamma", "1:0.86:0.70" if on else "1:1:1", timeout=20) for s in display.screens()[0] if s["current"]]


QUIET = "-c", "xfce4-notifyd", "-p", "/do-not-disturb"


def quiet():
    ok, out = run("xfconf-query", *QUIET)
    return ok and out.strip() == "true"


def set_quiet(on):
    return run("xfconf-query", *QUIET, "-n", "-t", "bool", "-s", "true" if on else "false")


def total(text):
    """The result of a sum such as 12*(3+4), or None when it is not one."""
    if not re.fullmatch(r"[\d\s.+\-*/%()]{3,60}", text) or not re.search(r"\d\s*[+\-*/%]", text):
        return None

    def go(n):
        if isinstance(n, ast.BinOp):
            return STEP[type(n.op)](go(n.left), go(n.right))
        if isinstance(n, ast.UnaryOp):
            return STEP[type(n.op)](go(n.operand))
        return n.value + 0
    try:
        v = go(ast.parse(text.strip(), mode="eval").body)
        return f"{v:.10g}"
    except (SyntaxError, KeyError, ZeroDivisionError, OverflowError, TypeError, AttributeError, ValueError):
        return None
