"""One interface over XFCE, Cinnamon, GNOME and KDE Plasma. Each backend lists only settings its desktop really has."""
import ast
import ctypes
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import themegen
from .util import config_home, data_home, home, log, run

T = lambda s: s   # marks a string for translation


@dataclass
class Setting:
    key: str
    section: str            # desktop | windows | effects
    group: str
    label: str
    kind: str               # bool | int | choice | font
    default: object = None
    lo: int = 0
    hi: int = 100
    choices: object = ()    # [(value, label)] or a function returning it
    unit: str = ""
    help: str = ""
    vtype: str = ""         # storage type for the desktop's own tool
    invert: bool = False    # shown the other way round from how it is stored

    def options(self):
        return list(self.choices() if callable(self.choices) else self.choices)


@dataclass
class Feature:
    name: str
    state: str              # yes | partly | no
    why: str = ""
    command: str = ""


def _theme_roots(kind):
    return [home() / f".{kind}", data_home() / kind, Path("/usr/local/share") / kind, Path("/usr/share") / kind]


def _scan(kind, test):
    names = set()
    for root in _theme_roots(kind):
        try:
            names |= {d.name for d in root.iterdir() if test(d)}
        except OSError:
            pass
    return [(n, n) for n in sorted(names, key=str.lower)]


def gtk_themes():
    return _scan("themes", lambda d: (d / "gtk-3.0" / "gtk.css").exists())


def xfwm_themes():
    return _scan("themes", lambda d: (d / "xfwm4" / "themerc").exists())


def cinnamon_themes():
    return [("cinnamon", "cinnamon")] + _scan("themes", lambda d: (d / "cinnamon" / "cinnamon.css").exists())


def icon_themes():
    def ok(d):
        try:
            return "Directories=" in (d / "index.theme").read_text("utf-8", "replace")
        except OSError:
            return False
    return _scan("icons", ok)


def cursor_themes():
    return _scan("icons", lambda d: (d / "cursors").is_dir())


class Backend:
    id = "none"
    name = "Unknown desktop"
    tools = ()

    def __init__(self):
        self.settings = []

    # --- values -------------------------------------------------------------
    def refresh(self):
        """Drop cached values so the next read is current."""

    def get(self, key):
        raise KeyError(key)

    def _write(self, s, value):
        raise NotImplementedError

    def _reset(self, s):
        raise NotImplementedError

    def find(self, key):
        return next((s for s in self.settings if s.key == key), None)

    def set(self, key, value):
        """Write, then read back. Returns (ok, reason)."""
        s = self.find(key)
        if not s:
            return False, f"Unknown setting: {key}"
        ok, why = self._reset(s) if value is None else self._write(s, value)
        self.refresh()
        if ok and value is not None and self.get(key) != value:
            return False, T("The desktop did not keep the new value")
        return ok, why

    def snapshot(self):
        """Every setting as stored now; None means it was never set."""
        self.refresh()
        return {s.key: self.get(s.key) for s in self.settings}

    def restore(self, values):
        failed = []
        now = self.snapshot()
        for k, v in values.items():
            if self.find(k) and now[k] != v:
                ok, why = self.set(k, v)
                if not ok:
                    failed.append(f"{k}: {why}")
        return failed

    # --- look ---------------------------------------------------------------
    parts = ()   # which of widgets/frames/panel this desktop can take from a theme

    def apply_theme(self, theme, parts):
        """Returns a list of problems; empty when everything was applied."""
        return [self.why_not()]

    def wallpaper_state(self):
        return {}

    def restore_wallpaper(self, state):
        return []

    def set_wallpaper(self, path, mode, screens=()):
        return False, self.why_not()

    def features(self):
        why = self.why_not()
        return [Feature(n, "no", why) for n in (T("Theme"), T("Window frames"), T("Wallpaper"), T("Panel"), T("Background blur"))]

    def why_not(self):
        return T("No supported desktop session was found. KALI GLASS can change XFCE, Cinnamon, GNOME and KDE Plasma.")

    @property
    def usable(self):
        return False


# ---------------------------------------------------------------- XFCE
WALL_MODES = {"zoom": (5, "zoom"), "fit": (4, "scaled"), "stretch": (3, "stretched"), "center": (1, "centered"), "tile": (2, "wallpaper")}
_ONOFF = {"true": True, "false": False}


class Xfce(Backend):
    id, name = "xfce", "XFCE"
    parts = ("widgets", "frames", "panel")

    def __init__(self):
        super().__init__()
        self._cache = {}
        D, W, E = "desktop", "windows", "effects"
        a, wm = "xsettings:", "xfwm4:/general/"
        S = Setting
        look, icons, panel = T("Look"), T("Desktop icons"), T("Panel")
        self.settings = [
            S(a + "/Net/ThemeName", D, look, T("Application theme"), "choice", choices=gtk_themes, vtype="string"),
            S(a + "/Net/IconThemeName", D, look, T("Icons"), "choice", choices=icon_themes, vtype="string"),
            S(a + "/Gtk/CursorThemeName", D, look, T("Mouse pointer"), "choice", choices=cursor_themes, vtype="string"),
            S(a + "/Gtk/CursorThemeSize", D, look, T("Pointer size"), "int", 24, 16, 96, unit="px", vtype="int"),
            S(a + "/Gtk/FontName", D, look, T("Interface font"), "font", "Sans 10", vtype="string"),
            S(a + "/Xft/DPI", D, look, T("Text scale (DPI)"), "int", 96, 72, 240, vtype="int", help=T("96 is normal size. Higher values make all text larger.")),
            S("xfce4-desktop:/desktop-icons/style", D, icons, T("Show on the desktop"), "choice", 2, vtype="int",
              choices=((0, T("Nothing")), (1, T("Minimized windows")), (2, T("Files and launchers")))),
            S("xfce4-desktop:/desktop-icons/icon-size", D, icons, T("Icon size"), "int", 48, 16, 128, unit="px", vtype="uint"),
        ]
        for pid in self._panels():
            b, g = f"xfce4-panel:/panels/panel-{pid}/", f"{panel} {pid}"
            self.settings += [
                S(b + "size", D, g, T("Thickness"), "int", 48, 16, 96, unit="px", vtype="uint"),
                S(b + "icon-size", D, g, T("Icon size"), "int", 0, 0, 64, unit="px", vtype="uint", help=T("0 lets the panel choose.")),
                S(b + "autohide-behavior", D, g, T("Hide automatically"), "choice", 0, vtype="uint",
                  choices=((0, T("Never")), (1, T("When a window needs the space")), (2, T("Always")))),
                S(b + "background-style", D, g, T("Background"), "choice", 0, vtype="uint",
                  choices=((0, T("From the theme")), (1, T("Solid or see-through color")))),
            ]
        frames, focus, move, spaces = T("Title bars"), T("Focus"), T("Moving and snapping"), T("Workspaces")
        self.settings += [
            S(wm + "theme", W, frames, T("Window frames"), "choice", "Default", choices=xfwm_themes, vtype="string"),
            S(wm + "button_layout", W, frames, T("Buttons"), "choice", "O|SHMC", vtype="string", choices=self._layouts),
            S(wm + "title_alignment", W, frames, T("Title position"), "choice", "center", vtype="string",
              choices=(("left", T("Left")), ("center", T("Center")), ("right", T("Right")))),
            S(wm + "title_font", W, frames, T("Title font"), "font", "Sans Bold 9", vtype="string"),
            S(wm + "double_click_action", W, frames, T("Double-click on the title bar"), "choice", "maximize", vtype="string",
              choices=(("maximize", T("Maximize")), ("shade", T("Roll up")), ("hide", T("Minimize")), ("fill", T("Fill free space")), ("none", T("Nothing")))),
            S(wm + "borderless_maximize", W, frames, T("Hide borders when maximized"), "bool", True, vtype="bool"),
            S(wm + "click_to_focus", W, focus, T("Click a window to focus it"), "bool", True, vtype="bool", help=T("When off, focus follows the mouse.")),
            S(wm + "focus_new", W, focus, T("Focus new windows"), "bool", True, vtype="bool"),
            S(wm + "raise_on_click", W, focus, T("Raise a window when clicked"), "bool", True, vtype="bool"),
            S(wm + "tile_on_move", W, move, T("Tile when dragged to a screen edge"), "bool", True, vtype="bool"),
            S(wm + "snap_to_border", W, move, T("Snap to screen edges"), "bool", True, vtype="bool"),
            S(wm + "snap_to_windows", W, move, T("Snap to other windows"), "bool", False, vtype="bool"),
            S(wm + "snap_width", W, move, T("Snap distance"), "int", 10, 5, 100, unit="px", vtype="int"),
            S(wm + "easy_click", W, move, T("Key for dragging windows from anywhere"), "choice", "Alt", vtype="string",
              choices=(("Alt", "Alt"), ("Super", "Super"), ("none", T("None")))),
            S(wm + "placement_mode", W, move, T("Open new windows"), "choice", "center", vtype="string",
              choices=(("center", T("In the center")), ("mouse", T("Under the mouse")))),
            S(wm + "workspace_count", W, spaces, T("Number of workspaces"), "int", 4, 1, 12, vtype="int"),
            S(wm + "wrap_workspaces", W, spaces, T("Switch when the mouse reaches the edge"), "bool", False, vtype="bool"),
            S(wm + "scroll_workspaces", W, spaces, T("Scroll on the desktop to switch"), "bool", True, vtype="bool"),
        ]
        comp, shadow, motion = T("Transparency"), T("Shadows"), T("Motion")
        self.settings += [
            S(wm + "use_compositing", E, comp, T("Compositing"), "bool", True, vtype="bool", help=T("Needed for transparency and shadows. Turn it off to save graphics memory.")),
            S(wm + "inactive_opacity", E, comp, T("Unfocused windows"), "int", 100, 30, 100, unit="%", vtype="int"),
            S(wm + "frame_opacity", E, comp, T("Window frames"), "int", 100, 30, 100, unit="%", vtype="int"),
            S(wm + "move_opacity", E, comp, T("While moving"), "int", 100, 30, 100, unit="%", vtype="int"),
            S(wm + "resize_opacity", E, comp, T("While resizing"), "int", 100, 30, 100, unit="%", vtype="int"),
            S(wm + "popup_opacity", E, comp, T("Menus"), "int", 100, 30, 100, unit="%", vtype="int"),
            S(wm + "show_frame_shadow", E, shadow, T("Under windows"), "bool", True, vtype="bool"),
            S(wm + "show_popup_shadow", E, shadow, T("Under menus"), "bool", False, vtype="bool"),
            S(wm + "show_dock_shadow", E, shadow, T("Under panels"), "bool", True, vtype="bool"),
            S(wm + "shadow_opacity", E, shadow, T("Shadow strength"), "int", 50, 0, 100, unit="%", vtype="int"),
            S(wm + "zoom_desktop", E, motion, T("Zoom the screen with Alt and scroll"), "bool", True, vtype="bool"),
            S(wm + "box_move", E, motion, T("Show window contents while moving"), "bool", False, vtype="bool", invert=True),
            S(wm + "vblank_mode", E, motion, T("Tear-free drawing"), "choice", "auto", vtype="string",
              choices=(("auto", T("Automatic")), ("xpresent", "XPresent"), ("glx", "OpenGL"), ("off", T("Off")))),
        ]

    def _layouts(self):
        """Presets, plus the user's own layout when it is something else."""
        base = [("O|SHMC", T("Right, with menu and roll-up")), ("O|HMC", T("Right, with menu")), ("|HMC", T("Right")), ("CHM|", T("Left"))]
        cur = self.get("xfwm4:/general/button_layout")
        return base if cur is None or cur in dict(base) else base + [(cur, cur)]

    @property
    def usable(self):
        return True

    def refresh(self):
        self._cache.clear()

    def _channel(self, ch):
        if ch not in self._cache:
            ok, out = run("xfconf-query", "-c", ch, "-lv")
            d = {}
            for line in out.splitlines() if ok else ():
                m = re.match(r"(/\S*)\s{2,}(.*)$", line)
                if m:
                    d[m[1]] = m[2]
            self._cache[ch] = d
        return self._cache[ch]

    def _array(self, ch, prop):
        ok, out = run("xfconf-query", "-c", ch, "-p", prop)
        return [x for x in out.splitlines()[2:]] if ok and out.startswith("Value is an array") else []

    def _panels(self):
        return [p for p in self._array("xfce4-panel", "/panels") if p.isdigit() and int(p) < 100]      # 101 to 103 belong to the glass shell

    def get(self, key):
        s = self.find(key)
        ch, prop = key.split(":", 1)
        raw = self._channel(ch).get(prop)
        if raw is None or s is None:
            return None
        if s.kind == "bool":
            return _ONOFF.get(raw)
        if s.vtype in ("int", "uint"):
            try:
                return int(raw)
            except ValueError:
                return None
        return raw

    def _q(self, ch, prop, vtype, value):
        v = {True: "true", False: "false"}[value] if isinstance(value, bool) else str(value)
        return run("xfconf-query", "-c", ch, "-p", prop, "-n", "-t", vtype, "-s", v)

    def _write(self, s, value):
        return self._q(*s.key.split(":", 1), s.vtype, value)

    def _reset(self, s):
        ch, prop = s.key.split(":", 1)
        return run("xfconf-query", "-c", ch, "-p", prop, "-r")

    # Panel colour lives in an array property, so it travels with the wallpaper state in backups.
    def _set_rgba(self, pid, values):
        args = [x for v in values for x in ("-t", "double", "-s", str(v))]
        return run("xfconf-query", "-c", "xfce4-panel", "-p", f"/panels/panel-{pid}/background-rgba", "-n", "-a", *args)

    def apply_theme(self, theme, parts):
        name, bad = themegen.write_desktop_theme(theme), []

        def do(ok_why, what):
            if not ok_why[0]:
                bad.append(f"{what}: {ok_why[1]}")
        if "widgets" in parts:
            if self.get("xsettings:/Net/ThemeName") == name:   # same name, new colours: make apps reload it
                self._q("xsettings", "/Net/ThemeName", "string", "Adwaita")
            do(self.set("xsettings:/Net/ThemeName", name), "GTK")
        if "frames" in parts:
            if self.get("xfwm4:/general/theme") == name:
                self._q("xfwm4", "/general/theme", "string", "Default")
            do(self.set("xfwm4:/general/theme", name), "xfwm4")
            do(self.set("xfwm4:/general/title_alignment", "center"), "xfwm4")
        if "panel" in parts:
            col = [round(c / 255, 4) for c in themegen.rgb(theme.tint)] + [round(min(.9, theme.opacity / 100 + .08), 2)]
            for pid in self._panels():
                do(self._set_rgba(pid, col), T("Panel"))
                do(self.set(f"xfce4-panel:/panels/panel-{pid}/background-style", 1), T("Panel"))
        self.refresh()
        return bad

    def wallpaper_state(self):
        self.refresh()
        st = {f"xfce4-desktop:{k}": v for k, v in self._channel("xfce4-desktop").items()
              if k.startswith("/backdrop/") and k.rsplit("/", 1)[1] in ("last-image", "image-style")}
        for pid in self._panels():
            st[f"xfce4-panel:/panels/panel-{pid}/background-rgba"] = self._array("xfce4-panel", f"/panels/panel-{pid}/background-rgba") or None
        return st

    def current_wallpaper(self, monitor, exact=False):
        """(path, XFCE layout number) on one monitor, as shown on the first workspace. `exact`: nothing when this monitor has none of its own."""
        d = self._channel("xfce4-desktop")
        found = [k for k in d if re.match(r"/backdrop/screen\d+/monitor", k) and k.endswith("/workspace0/last-image")]
        k = next((k for k in found if f"/monitor{monitor}/" in k), found[0] if found and not exact else None)
        if not k:
            return "", 5
        style = d.get(k.rsplit("/", 1)[0] + "/image-style", "5")
        return d[k], int(style) if style.isdigit() else 5

    def restore_wallpaper(self, state):
        bad = []
        for k in self.wallpaper_state().keys() - state.keys():   # added after the backup was made
            if "/backdrop/" in k:
                run("xfconf-query", "-c", "xfce4-desktop", "-p", k.split(":", 1)[1], "-r")
        for k, v in state.items():
            ch, _, prop = k.partition(":")
            m = re.fullmatch(r"/panels/panel-(\d+)/background-rgba", prop)
            if m and ch == "xfce4-panel":
                if m[1] not in self._panels():
                    continue
                try:
                    r = self._set_rgba(m[1], [float(x) for x in v]) if v else run("xfconf-query", "-c", ch, "-p", prop, "-r")
                except (TypeError, ValueError):
                    r = False, "invalid value"
            elif ch == "xfce4-desktop" and re.fullmatch(r"/backdrop/screen\d+/[^/]+/workspace\d+/(last-image|image-style)", prop):
                r = self._q(ch, prop, "string" if prop.endswith("image") else "int", v)
            else:
                continue
            if not r[0]:
                bad.append(f"{prop}: {r[1]}")
        self.refresh()
        return bad

    def set_wallpaper(self, path, mode, screens=()):
        self.refresh()
        bases = {k.rsplit("/", 1)[0] for k in self._channel("xfce4-desktop") if re.match(r"/backdrop/screen\d+/monitor[^/]+/workspace\d+/", k)}
        n = self.get("xfwm4:/general/workspace_count") or 4
        bases |= {f"/backdrop/screen0/monitor{s}/workspace{i}" for s in screens for i in range(n)}
        if not bases:
            return False, T("XFCE reported no monitors")
        for b in sorted(bases):
            for r in (self._q("xfce4-desktop", b + "/last-image", "string", path),
                      self._q("xfce4-desktop", b + "/image-style", "int", WALL_MODES[mode][0])):
                if not r[0]:
                    return r
        self.refresh()
        return True, ""

    def features(self):
        has = shutil.which("picom")
        return [Feature(T("Theme"), "yes"), Feature(T("Window frames"), "yes"), Feature(T("Wallpaper"), "yes"),
                Feature(T("Panel"), "yes" if self._panels() else "no", "" if self._panels() else T("xfce4-panel is not running")),
                Feature(T("Background blur"), "yes" if has else "partly",
                        T("Blur comes from picom. Turn it on in Effects.") if has else T("The XFCE window manager has no blur of its own. picom adds it."),
                        "" if has else "sudo apt install picom")]


# ---------------------------------------------------------------- GNOME
class Gnome(Backend):
    id, name = "gnome", "GNOME"
    parts = ("widgets",)
    ACCENTS = {"blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a", "yellow": "#c88800", "orange": "#ed5b00",
               "red": "#e62d42", "pink": "#d56199", "purple": "#9141ac", "slate": "#6f8396"}

    def __init__(self):
        super().__init__()
        self._cache = {}
        i, w, m = "org.gnome.desktop.interface ", "org.gnome.desktop.wm.preferences ", "org.gnome.mutter "
        D, W, E, S = "desktop", "windows", "effects", Setting
        look, frames, focus, move, spaces = T("Look"), T("Title bars"), T("Focus"), T("Moving and snapping"), T("Workspaces")
        every = [
            S(i + "color-scheme", D, look, T("Light or dark"), "choice", "default", choices=(("default", T("Light")), ("prefer-dark", T("Dark")))),
            S(i + "accent-color", D, look, T("Accent color"), "choice", "blue", choices=tuple((k, T(k.capitalize())) for k in self.ACCENTS)),
            S(i + "gtk-theme", D, look, T("Application theme"), "choice", "Adwaita", choices=gtk_themes, help=T("Used by GTK 3 apps. Newer GNOME apps follow only light or dark and the accent color.")),
            S(i + "icon-theme", D, look, T("Icons"), "choice", "Adwaita", choices=icon_themes),
            S(i + "cursor-theme", D, look, T("Mouse pointer"), "choice", "Adwaita", choices=cursor_themes),
            S(i + "cursor-size", D, look, T("Pointer size"), "int", 24, 16, 96, unit="px"),
            S(i + "font-name", D, look, T("Interface font"), "font", "Cantarell 11"),
            S(i + "show-battery-percentage", D, T("Panel"), T("Show battery percentage"), "bool", False),
            S(i + "clock-show-weekday", D, T("Panel"), T("Show the weekday in the clock"), "bool", False),
            S(w + "button-layout", W, frames, T("Buttons"), "choice", "appmenu:close", choices=self._layouts),
            S(w + "titlebar-font", W, frames, T("Title font"), "font", "Cantarell Bold 11"),
            S(w + "action-double-click-titlebar", W, frames, T("Double-click on the title bar"), "choice", "toggle-maximize",
              choices=(("toggle-maximize", T("Maximize")), ("minimize", T("Minimize")), ("none", T("Nothing")))),
            S(w + "focus-mode", W, focus, T("Focus windows by"), "choice", "click", choices=(("click", T("Clicking")), ("sloppy", T("Moving the mouse over them")), ("mouse", T("Mouse only, even on the desktop")))),
            S(m + "edge-tiling", W, move, T("Tile when dragged to a screen edge"), "bool", False),
            S(m + "center-new-windows", W, move, T("Open new windows in the center"), "bool", False),
            S(m + "dynamic-workspaces", W, spaces, T("Add workspaces as needed"), "bool", True),
            S(w + "num-workspaces", W, spaces, T("Number of workspaces"), "int", 4, 1, 12, help=T("Used when workspaces are not added automatically.")),
            S(i + "enable-animations", E, T("Motion"), T("Animations"), "bool", True),
        ]
        self.settings = [s for s in every if s.key.split(" ")[1] in self._schema(s.key.split(" ")[0])]

    def _layouts(self):
        base = [("appmenu:close", T("Close only")), ("appmenu:minimize,maximize,close", T("Right")), ("close,minimize,maximize:", T("Left"))]
        cur = self.get("org.gnome.desktop.wm.preferences button-layout")
        return base if cur is None or cur in dict(base) else base + [(cur, cur)]

    @property
    def usable(self):
        return True

    def refresh(self):
        self._cache.clear()

    def _schema(self, schema):
        if schema not in self._cache:
            ok, out = run("gsettings", "list-recursively", schema)
            self._cache[schema] = {p[1]: p[2] for p in (l.split(" ", 2) for l in out.splitlines()) if len(p) == 3} if ok else {}
        return self._cache[schema]

    @staticmethod
    def _parse(raw):
        raw = re.sub(r"^(uint32|int32|int64|uint64|double) ", "", raw)
        if raw in _ONOFF:
            return _ONOFF[raw]
        try:
            return ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            return raw

    def get(self, key):
        schema, k = key.split(" ")
        raw = self._schema(schema).get(k)
        return None if raw is None else self._parse(raw)

    def _gset(self, schema, key, value):
        v = str(value).lower() if isinstance(value, bool) else str(value) if isinstance(value, int) else repr(str(value))
        return run("gsettings", "set", schema, key, v)

    def _write(self, s, value):
        return self._gset(*s.key.split(" "), value)

    def _reset(self, s):
        return run("gsettings", "reset", *s.key.split(" "))

    def apply_theme(self, theme, parts):
        if "widgets" not in parts:
            return []
        bad, i = [], "org.gnome.desktop.interface "
        name = themegen.write_desktop_theme(theme)
        if self.get(i + "gtk-theme") == name:
            self._gset("org.gnome.desktop.interface", "gtk-theme", "Adwaita")
        dist = lambda h: sum((a - b) ** 2 for a, b in zip(themegen.rgb(h), themegen.rgb(theme.accent)))
        todo = {"gtk-theme": name, "color-scheme": "prefer-dark" if theme.dark else "default",
                "accent-color": min(self.ACCENTS, key=lambda k: dist(self.ACCENTS[k]))}
        for k, v in todo.items():
            if self.find(i + k):
                ok, why = self.set(i + k, v)
                if not ok:
                    bad.append(f"{k}: {why}")
        return bad

    BG = "org.gnome.desktop.background"

    def wallpaper_state(self):
        self.refresh()
        s = self._schema(self.BG)
        return {k: self._parse(s[k]) for k in ("picture-uri", "picture-uri-dark", "picture-options") if k in s}

    def restore_wallpaper(self, state):
        bad = []
        for k in ("picture-uri", "picture-uri-dark", "picture-options"):
            if isinstance(state.get(k), str) and k in self._schema(self.BG):          # Cinnamon has no picture for dark mode
                ok, why = self._gset(self.BG, k, state[k])
                if not ok:
                    bad.append(f"{k}: {why}")
        self.refresh()
        return bad

    def set_wallpaper(self, path, mode, screens=()):
        uri = Path(path).as_uri()
        bad = self.restore_wallpaper({"picture-uri": uri, "picture-uri-dark": uri, "picture-options": WALL_MODES[mode][1]})
        return not bad, "; ".join(bad)

    def features(self):
        ok, out = run("gnome-extensions", "list", "--enabled")
        blur = ok and "blur-my-shell" in out
        return [Feature(T("Theme"), "partly", T("GTK 3 apps take the full theme. Newer GNOME apps take light or dark and the closest accent color.")),
                Feature(T("Window frames"), "no", T("GNOME draws its own window frames and offers no setting for them.")),
                Feature(T("Wallpaper"), "yes"),
                Feature(T("Panel"), "partly", T("Only the clock and battery can be changed without an extension.")),
                Feature(T("Background blur"), "yes" if blur else "no", T("Provided by the Blur my Shell extension.") if blur else T("GNOME has no blur setting. The Blur my Shell extension adds it."))]


# ---------------------------------------------------------------- Cinnamon
class Cinnamon(Gnome):
    """Linux Mint's desktop. It stores settings the way GNOME does, under its own names."""
    id, name = "cinnamon", "Cinnamon"
    parts = ("widgets", "panel")
    BG = "org.cinnamon.desktop.background"
    I, SHELL, PORTAL = "org.cinnamon.desktop.interface ", "org.cinnamon.theme name", "org.x.apps.portal color-scheme"

    def __init__(self):
        Backend.__init__(self)
        self._cache = {}
        i, w, m, c, n = self.I, "org.cinnamon.desktop.wm.preferences ", "org.cinnamon.muffin ", "org.cinnamon ", "org.nemo.desktop "
        D, W, E, S = "desktop", "windows", "effects", Setting
        look, icons, frames, focus, move, spaces = T("Look"), T("Desktop icons"), T("Title bars"), T("Focus"), T("Moving and snapping"), T("Workspaces")
        every = [
            S(i + "gtk-theme", D, look, T("Application theme"), "choice", "Adwaita", choices=gtk_themes),
            S(self.SHELL, D, look, T("Panel and menu theme"), "choice", "cinnamon", choices=cinnamon_themes),
            S(self.PORTAL, D, look, T("Light or dark"), "choice", "default", help=T("For newer apps, which do not take a full theme."),
              choices=(("default", T("Automatic")), ("prefer-light", T("Light")), ("prefer-dark", T("Dark")))),
            S(i + "icon-theme", D, look, T("Icons"), "choice", "gnome", choices=icon_themes),
            S(i + "cursor-theme", D, look, T("Mouse pointer"), "choice", "Adwaita", choices=cursor_themes),
            S(i + "cursor-size", D, look, T("Pointer size"), "int", 24, 16, 96, unit="px"),
            S(i + "font-name", D, look, T("Interface font"), "font", "Sans 9"),
            S(n + "show-desktop-icons", D, icons, T("Files and launchers"), "bool", True),
            S(w + "button-layout", W, frames, T("Buttons"), "choice", "menu:minimize,maximize,close", choices=self._layouts),
            S(w + "titlebar-font", W, frames, T("Title font"), "font", "Sans Bold 10"),
            S(w + "action-double-click-titlebar", W, frames, T("Double-click on the title bar"), "choice", "toggle-maximize",
              choices=(("toggle-maximize", T("Maximize")), ("toggle-shade", T("Roll up")), ("minimize", T("Minimize")), ("none", T("Nothing")))),
            S(w + "focus-mode", W, focus, T("Focus windows by"), "choice", "click", choices=(("click", T("Clicking")), ("sloppy", T("Moving the mouse over them")), ("mouse", T("Mouse only, even on the desktop")))),
            S(w + "raise-on-click", W, focus, T("Raise a window when clicked"), "bool", True),
            S(m + "edge-tiling", W, move, T("Tile when dragged to a screen edge"), "bool", True),
            S(m + "placement-mode", W, move, T("Open new windows"), "choice", "automatic",
              choices=(("automatic", T("Automatic")), ("center", T("In the center")), ("pointer", T("Under the mouse")), ("manual", T("Where I click")))),
            S(w + "num-workspaces", W, spaces, T("Number of workspaces"), "int", 4, 1, 12),
            S(m + "workspace-cycle", W, spaces, T("Go around from the last workspace to the first"), "bool", False),
            S(c + "desktop-effects", E, T("Motion"), T("Animations"), "bool", True),
            S(c + "desktop-effects-on-menus", E, T("Motion"), T("Animate menus"), "bool", True),
            S(c + "desktop-effects-workspace", E, T("Motion"), T("Slide between workspaces"), "bool", True),
            S(c + "startup-animation", E, T("Motion"), T("Animation at login"), "bool", True),
        ]
        self.settings = [s for s in every if s.key.split(" ")[1] in self._schema(s.key.split(" ")[0])]

    def _layouts(self):
        base = [("menu:minimize,maximize,close", T("Right, with menu")), (":minimize,maximize,close", T("Right")), ("close,minimize,maximize:", T("Left"))]
        cur = self.get("org.cinnamon.desktop.wm.preferences button-layout")
        return base if cur is None or cur in dict(base) else base + [(cur, cur)]

    def apply_theme(self, theme, parts):
        name, todo, bad = themegen.write_desktop_theme(theme), [], []
        if "widgets" in parts:
            todo += [(self.I + "gtk-theme", "Adwaita", name), (self.PORTAL, None, "prefer-dark" if theme.dark else "prefer-light")]
        if "panel" in parts:
            todo += [(self.SHELL, "cinnamon", name)]
        for key, other, value in todo:
            if self.find(key):
                if other and self.get(key) == value:          # same name, new colours: make the desktop reload it
                    self.set(key, other)
                ok, why = self.set(key, value)
                if not ok:
                    bad.append(f"{key.split(' ')[1]}: {why}")
        return bad

    def features(self):
        return [Feature(T("Theme"), "yes"), Feature(T("Window frames"), "yes", T("Cinnamon draws them from the application theme.")),
                Feature(T("Wallpaper"), "yes"), Feature(T("Panel"), "yes", T("The panel and its menus take the theme's colors.")),
                Feature(T("Background blur"), "no", T("Cinnamon has no blur setting."))]


# ---------------------------------------------------------------- KDE Plasma
class Kde(Backend):
    id, name = "kde", "KDE Plasma"
    parts = ("widgets",)

    def __init__(self):
        super().__init__()
        self.v = "6" if shutil.which("kwriteconfig6") else "5"
        self._cache = {}
        D, W, E, S = "desktop", "windows", "effects", Setting
        look, frames, focus, move, spaces = T("Look"), T("Title bars"), T("Focus"), T("Moving and snapping"), T("Workspaces")
        dec, win, plug, glass = "kwinrc|org.kde.kdecoration2|", "kwinrc|Windows|", "kwinrc|Plugins|", T("Transparency")
        self.settings = [
            S("kdeglobals|Icons|Theme", D, look, T("Icons"), "choice", "breeze", choices=icon_themes),
            S("kcminputrc|Mouse|cursorTheme", D, look, T("Mouse pointer"), "choice", "breeze_cursors", choices=cursor_themes, help=T("Used from the next login.")),
            S("kcminputrc|Mouse|cursorSize", D, look, T("Pointer size"), "int", 24, 16, 96, unit="px", help=T("Used from the next login.")),
            S(dec + "ButtonsOnLeft", W, frames, T("Left buttons"), "choice", "MS", choices=(("MS", T("Menu and pin")), ("M", T("Menu")), ("XIA", T("Close, minimize, maximize")), ("", T("None")))),
            S(dec + "ButtonsOnRight", W, frames, T("Right buttons"), "choice", "HIAX", choices=(("HIAX", T("Help, minimize, maximize, close")), ("IAX", T("Minimize, maximize, close")), ("X", T("Close only")), ("", T("None")))),
            S(win + "BorderlessMaximizedWindows", W, frames, T("Hide borders when maximized"), "bool", False),
            S(win + "FocusPolicy", W, focus, T("Focus windows by"), "choice", "ClickToFocus", choices=(("ClickToFocus", T("Clicking")), ("FocusFollowsMouse", T("Moving the mouse over them")))),
            S(win + "Placement", W, move, T("Open new windows"), "choice", "Centered" if self.v == "6" else "Smart",
              choices=(("Centered", T("In the center")), ("Smart", T("In free space")), ("UnderMouse", T("Under the mouse")))),
            S(win + "ElectricBorderTiling", W, move, T("Tile when dragged to a screen edge"), "bool", True),
            S(win + "WindowSnapZone", W, move, T("Snap distance"), "int", 10, 0, 100, unit="px"),
            S(win + "RollOverDesktops", W, spaces, T("Go around from the last workspace to the first"), "bool", False),
            S(plug + "blurEnabled", E, glass, T("Background blur"), "bool", True),
            S("kwinrc|Effect-blur|BlurStrength", E, glass, T("Blur strength"), "int", 7, 1, 15),
            S("kwinrc|Effect-blur|NoiseStrength", E, glass, T("Grain"), "int", 5, 0, 14),
            S(plug + "translucencyEnabled", E, glass, T("See-through windows while moving"), "bool", False),
            S(plug + "wobblywindowsEnabled", E, T("Motion"), T("Wobbly windows"), "bool", False),
            S(plug + "slideEnabled", E, T("Motion"), T("Slide between workspaces"), "bool", True),
            S(plug + "magiclampEnabled", E, T("Motion"), T("Magic lamp when minimizing"), "bool", False),
        ]

    @property
    def usable(self):
        return True

    def refresh(self):
        self._cache.clear()

    def get(self, key):
        if key in self._cache:
            return self._cache[key]
        s = self.find(key)
        f, g, k = key.split("|")
        ok, out = run("kreadconfig" + self.v, "--file", f, "--group", g, "--key", k, "--default", "\x01")
        v = None if not ok or out == "\x01" else out
        if v is not None and s.kind == "bool":
            v = v.lower() in ("true", "1", "yes", "on")
        elif v is not None and s.kind == "int":
            v = int(v) if v.lstrip("-").isdigit() else None
        self._cache[key] = v
        return v

    def _reload(self, f):
        if f == "kwinrc":
            for tool in ("qdbus6", "qdbus", "qdbus-qt5"):
                if shutil.which(tool):
                    return run(tool, "org.kde.KWin", "/KWin", "reconfigure")
        return True, ""

    def _write(self, s, value):
        f, g, k = s.key.split("|")
        v = str(value).lower() if isinstance(value, bool) else str(value)
        r = run("kwriteconfig" + self.v, "--file", f, "--group", g, "--key", k, v)
        return r if not r[0] else self._reload(f)

    def _reset(self, s):
        f, g, k = s.key.split("|")
        r = run("kwriteconfig" + self.v, "--file", f, "--group", g, "--key", k, "--delete")
        return r if not r[0] else self._reload(f)

    def _scheme(self):
        return run("kreadconfig" + self.v, "--file", "kdeglobals", "--group", "General", "--key", "ColorScheme")[1]

    def apply_theme(self, theme, parts):
        if "widgets" not in parts:
            return []
        name = themegen.write_kde_scheme(theme)
        if self._scheme() == name:   # Plasma skips a scheme that is already active
            run("plasma-apply-colorscheme", "BreezeDark" if theme.dark else "BreezeLight")
        ok, why = run("plasma-apply-colorscheme", name, timeout=20)
        return [] if ok else [why]

    def wallpaper_state(self):
        st = {"scheme": self._scheme()}
        try:
            m = re.search(r"^Image=(.+)$", (config_home() / "plasma-org.kde.plasma.desktop-appletsrc").read_text("utf-8", "replace"), re.M)
            if m:
                st["image"] = m[1].removeprefix("file://")
        except OSError:
            pass
        return st

    def restore_wallpaper(self, state):
        bad = []
        if isinstance(state.get("scheme"), str) and re.fullmatch(r"[\w .-]+", state["scheme"]):
            ok, why = run("plasma-apply-colorscheme", state["scheme"], timeout=20)
            bad += [] if ok else [why]
        if isinstance(state.get("image"), str) and state["image"].startswith("/"):
            ok, why = self.set_wallpaper(state["image"], "zoom")
            bad += [] if ok else [why]
        return bad

    def set_wallpaper(self, path, mode, screens=()):
        return run("plasma-apply-wallpaperimage", str(path), timeout=20)

    def features(self):
        return [Feature(T("Theme"), "yes", T("Applied as a Plasma color scheme.")),
                Feature(T("Window frames"), "partly", T("Colors follow the scheme. The frame shape comes from the Plasma window decoration.")),
                Feature(T("Wallpaper"), "partly", T("Plasma chooses how the picture fills the screen.")),
                Feature(T("Panel"), "partly", T("Colors follow the scheme. Edit the layout by right-clicking the panel.")),
                Feature(T("Background blur"), "yes", T("KWin has blur built in."))]


def session_type():
    t = os.environ.get("XDG_SESSION_TYPE", "").lower()
    return t if t in ("x11", "wayland") else "wayland" if os.environ.get("WAYLAND_DISPLAY") else "x11" if os.environ.get("DISPLAY") else "unknown"


def compositor_running():
    """Ask the X server whether anything composites the screen. Wayland always does."""
    if session_type() != "x11":
        return session_type() == "wayland"
    try:
        x = ctypes.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x.XInternAtom.restype = x.XGetSelectionOwner.restype = ctypes.c_ulong
        x.XGetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        d = x.XOpenDisplay(None)
        if not d:
            return False
        owner = x.XGetSelectionOwner(d, x.XInternAtom(d, b"_NET_WM_CM_S0", 0))
        x.XCloseDisplay(d)
        return bool(owner)
    except (OSError, AttributeError):
        return False


def detect():
    cur = f"{os.environ.get('XDG_CURRENT_DESKTOP', '')}:{os.environ.get('DESKTOP_SESSION', '')}".lower()
    for word, cls, tool in (("xfce", Xfce, ("xfconf-query",)), ("cinnamon", Cinnamon, ("gsettings",)), ("kde", Kde, ("kwriteconfig6", "kwriteconfig5")),
                            ("plasma", Kde, ("kwriteconfig6", "kwriteconfig5")), ("gnome", Gnome, ("gsettings",))):
        if word in cur and any(map(shutil.which, tool)):
            log.info("desktop: %s on %s", cls.name, session_type())
            return cls()
    log.info("no supported desktop (XDG_CURRENT_DESKTOP=%r)", cur)
    return Backend()
