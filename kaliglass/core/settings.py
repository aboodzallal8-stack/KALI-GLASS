"""The app's own preferences, saved as JSON."""
import json

from .util import config_dir, log, write_json

DEFAULTS = {
    "language": "",            # empty = follow the system
    "theme": "abyss",
    "mode": "theme",           # theme = as designed, or dark / light
    "animations": True,
    "refresh_ms": 1500,
    "system_titlebar": False,
    "auto_backups": 15,
    "flag_target": "sober",
    "flag_custom_path": "",
    "flag_draft": None,
    "wallpapers": [],
    "picom": {},
    "window": [1240, 800],
    "auto_update": True,
    "roblox_fullscreen": True,
    "roblox_power": True,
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
        try:
            write_json(self.path, dict(self))
        except OSError as e:
            log.error("cannot save settings: %s", e)
