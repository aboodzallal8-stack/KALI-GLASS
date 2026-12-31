"""English source strings, Arabic from assets/ar.json."""
import json
import re

from PySide6.QtCore import QLocale

from ..core.util import ASSETS

_ar = json.loads((ASSETS / "ar.json").read_text("utf-8")) if (ASSETS / "ar.json").exists() else {}
_lang = "en"


def set_language(code):
    global _lang
    _lang = code if code in ("en", "ar") else "ar" if QLocale.system().language() == QLocale.Arabic else "en"


def lang():
    return _lang


def t(s, *args):
    if _lang == "ar":
        m = re.fullmatch(r"(.+?) (\d+)", s)     # "Panel 1"
        s = _ar.get(s) or (f"{_ar[m[1]]} {m[2]}" if m and m[1] in _ar else s)
        if re.match(r"[A-Za-z{]", s) and re.search("[\u0600-\u06ff]", s):
            s = "\u200f" + s                     # starts with a Latin word but reads right to left
    return s.format(*args) if args else s
