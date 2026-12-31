"""Theme model: one small set of values drives the app, the GTK theme, window frames and wallpaper."""
import dataclasses
import json
import re
from dataclasses import dataclass, field

from .util import ASSETS, data_dir, log, slug, write_json

HEX = re.compile(r"#[0-9a-fA-F]{6}")
STYLES = ("ribbons", "mesh", "aurora", "dunes", "rings")


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    """a moved t (0..1) of the way to b."""
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(rgb(a), rgb(b)))


def luminance(h):
    c = [v / 255 for v in rgb(h)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def readable(color, bg, target=4.5):
    """Push color toward black or white until it reads on bg."""
    end = "#ffffff" if luminance(bg) < 0.18 else "#000000"
    for i in range(21):
        c = mix(color, end, i / 20)
        if contrast(c, bg) >= target:
            return c
    return end


@dataclass
class Theme:
    id: str = "custom"
    name: str = "My theme"
    name_ar: str = ""
    mode: str = "dark"
    accent: str = "#5cc8f2"
    accent2: str = "#ff9e7a"
    backdrop: list = field(default_factory=lambda: ["#04121f", "#0b3a5b", "#137a9c", "#7fd6e0"])
    tint: str = "#0a1c2b"
    opacity: int = 58
    radius: int = 20
    wallpaper: str = "ribbons"
    seed: int = 7
    builtin: bool = False

    @property
    def dark(self):
        return self.mode == "dark"

    @property
    def text(self):
        return mix("#ffffff", self.backdrop[1], .06) if self.dark else mix("#0c1218", self.accent, .08)

    @property
    def surface(self):
        """Opaque colour closest to the glass, used where no transparency exists."""
        return mix(self.tint, self.backdrop[1], .18 if self.dark else .10)

    @property
    def sub(self):
        base = readable(mix(self.text, self.surface, .32), self.surface, 5.5)
        worst = [mix(b, self.tint, self.opacity / 100) for b in self.backdrop]     # glass over each backdrop colour
        return min((readable(base, w, 3.3) for w in worst), key=lambda c: contrast(c, self.text))

    @property
    def on_accent(self):
        return "#0b1016" if contrast("#0b1016", self.accent) >= contrast("#ffffff", self.accent) else "#ffffff"

    def label(self, lang="en"):
        return self.name_ar if lang == "ar" and self.name_ar else self.name

    def to_dict(self):
        d = dataclasses.asdict(self)
        d.pop("builtin")
        return d

    @classmethod
    def from_dict(cls, d):
        """Validate untrusted JSON. Raises ValueError with a message meant for people."""
        if not isinstance(d, dict):
            raise ValueError("A theme must be a JSON object")
        t = cls()
        for k in ("name", "name_ar"):
            v = d.get(k, "")
            if not isinstance(v, str) or len(v) > 60 or re.search(r"[\x00-\x1f]", v):
                raise ValueError(f"'{k}' must be text up to 60 characters")
            setattr(t, k, v.strip())
        if not t.name:
            raise ValueError("The theme has no name")
        t.id = slug(str(d.get("id") or t.name))[:60]
        for k in ("accent", "accent2", "tint"):
            v = d.get(k)
            if not isinstance(v, str) or not HEX.fullmatch(v):
                raise ValueError(f"'{k}' must be a colour like #5cc8f2")
            setattr(t, k, v.lower())
        b = d.get("backdrop")
        if not isinstance(b, list) or len(b) != 4 or not all(isinstance(c, str) and HEX.fullmatch(c) for c in b):
            raise ValueError("'backdrop' must be a list of 4 colours")
        t.backdrop = [c.lower() for c in b]
        for k, allowed in (("mode", ("dark", "light")), ("wallpaper", STYLES)):
            if d.get(k) not in allowed:
                raise ValueError(f"'{k}' must be one of: {', '.join(allowed)}")
            setattr(t, k, d[k])
        for k, lo, hi in (("opacity", 40, 95), ("radius", 0, 32), ("seed", 0, 9999)):
            v = d.get(k)
            if type(v) is not int or not lo <= v <= hi:
                raise ValueError(f"'{k}' must be a whole number from {lo} to {hi}")
            setattr(t, k, v)
        return t


def in_mode(t, mode):
    """The same theme in the other brightness. 'theme' leaves it as designed."""
    if mode not in ("dark", "light") or mode == t.mode:
        return t
    if mode == "light":
        tint = mix("#ffffff", t.backdrop[2], .05)
        b = t.backdrop
        back = [mix(b[2], "#ffffff", .88), mix(b[2], "#ffffff", .70), mix(b[2], "#ffffff", .50), mix(t.accent, "#ffffff", .78)]
    else:
        deep = mix(t.accent, "#05070c", .90)
        tint = mix(t.accent, "#080b12", .88)
        back = [deep, mix(t.accent, "#080b12", .66), mix(t.backdrop[1], t.accent, .62), t.backdrop[2]]
    return dataclasses.replace(t, id=f"{t.id}-{mode}", mode=mode, tint=tint, backdrop=back,
                               accent=readable(t.accent, tint, 4.5), accent2=readable(t.accent2, tint, 3))


def user_dir():
    return data_dir() / "themes"


def load_all():
    out = {}
    for folder, builtin in ((ASSETS / "themes", True), (user_dir(), False)):
        for f in sorted(folder.glob("*.json")) if folder.is_dir() else ():
            try:
                t = Theme.from_dict(json.loads(f.read_text("utf-8")))
            except (OSError, ValueError) as e:
                log.warning("skipping theme %s: %s", f, e)
                continue
            t.builtin = builtin
            if not builtin:
                t.id = f.stem
            out[t.id] = t
    return out


def save_user(theme):
    """Save as a user theme. Never shadows a built-in one."""
    theme = dataclasses.replace(theme, builtin=False)
    if (ASSETS / "themes" / f"{theme.id}.json").exists():
        theme.id = f"my-{theme.id}"
    write_json(user_dir() / f"{theme.id}.json", theme.to_dict())
    return theme


def unique_id(name):
    base, n = slug(name)[:50], 2
    have = load_all()
    out = base
    while out in have:
        out, n = f"{base}-{n}", n + 1
    return out


def delete_user(theme_id):
    (user_dir() / f"{slug(theme_id)}.json").unlink(missing_ok=True)
