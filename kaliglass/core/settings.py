"""The app's own preferences, saved as JSON."""
import json

from .util import config_dir, log, write_json

DEFAULTS = {
    "language": "",            # empty = follow the system
    "theme": "abyss",
    "mode": "theme",           # theme = as designed, or dark / light
    "animations": True,
    "snow": True,              # falls over the window from 15 December to 15 January
    "flowing": False,          # the moving glass; flickers with some graphics drivers, so it is asked for
    "refresh_ms": 1500,
    "system_titlebar": False,
    "auto_backups": 15,
    "flag_target": "sober",
    "flag_custom_path": "",
    "flag_draft": None,
    "map_flags": {},           # {map: preset} used instead of your own flags on that map
    "map_left": [],            # flags of such a set that are still in Sober's file
    "rejoin": False,           # open the same server again when the connection is lost
    "shader": {"style": "", "strength": 70, "sharp": 0, "glass": False},
    "flags_off": {},           # switched off but not forgotten, with their values
    "wallpapers": [],
    "picom": {},
    "glass_all": False,        # every program see-through
    "picom_before": {},
    "window": [1240, 800],
    "auto_update": True,
    "roblox_fullscreen": True,
    "game_screen": "main",     # main, the name of a screen, or empty to leave the game where it opens
    "roblox_power": True,
    "idle_warning": True,      # say so before Roblox closes the game because nobody plays
    "finder": True,            # look for a better server when the ping is high
    "finder_every": True,      # also for maps picked inside Roblox itself
    "finder_taken": False,     # the menu entry was offered once
    "roblox_fps": 9999,
    "sky_picture": "",
    "pointer_color": "#5cc8f5",
    "finder_ping": 0,          # 0 = learn it
    "finder_few": False,
    "finder_country": "",      # two letters, empty = the nearest
    "runner": "sober",         # what opens Roblox: sober, masterstrap or mocktail
    "wallpaper_on": None,      # [picture, layout] put on the desktop by this app, brought back at login
    "finder_watch": "ask",     # while playing: ask, move or off
    "flags_on": None,          # the flags applied last, put back at every start
}


class Settings(dict):
    def __init__(self):
        super().__init__(DEFAULTS)
        self.path = config_dir() / "settings.json"
        self.reload()

    def reload(self):
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            log.error("settings.json is unreadable, using defaults: %s", e)
            try:  # keep the damaged file so nothing the user had is lost
                self.path.replace(self.path.with_suffix(".damaged.json"))
            except OSError:
                pass
            return
        for k, default in DEFAULTS.items():
            v = data.get(k, default) if isinstance(data, dict) else default
            if default is None or type(v) is type(default):
                self[k] = v
        self["auto_backups"] = max(3, min(100, self["auto_backups"]))
        self["refresh_ms"] = max(500, min(10000, self["refresh_ms"]))

    def put(self, key, value):
        self[key] = value
        try:        # only this key: the shell, a running game or an older version may have saved others meanwhile
            old = json.loads(self.path.read_text("utf-8"))
            old = old if isinstance(old, dict) else dict(self)
        except (OSError, ValueError):
            old = dict(self)
        try:
            write_json(self.path, {**old, key: value})
        except OSError as e:
            log.error("cannot save settings: %s", e)
