"""Settings and log in the user's home. The log never holds what the user writes."""
import json
import os
import time

VERSION = "0.8.1"
CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "grammaonlinux")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "grammaonlinux")
FILE = os.path.join(CONFIG, "settings.json")
LOG = os.path.join(STATE, "log")
DEFAULTS = {"on": True, "dialect": "American", "words": [], "blocked": [], "badge": {}, "extension_enabled_once": False}
DIALECTS = ("American", "British", "Canadian", "Australian")


def valid(name, value):
    """Whether a value has the right form. The file can be edited by hand."""
    if name not in DEFAULTS or type(value) is not type(DEFAULTS[name]):
        return False
    if name == "dialect":
        return value in DIALECTS
    if name == "badge":
        return all(isinstance(at, list) and len(at) == 2 and all(type(n) in (int, float) for n in at) for at in value.values())
    return not isinstance(value, list) or all(isinstance(v, str) for v in value)


class Settings:
    def __init__(self):
        self.data = dict(DEFAULTS)
        try:
            with open(FILE, encoding="utf-8") as f:
                self.data.update({k: v for k, v in json.load(f).items() if valid(k, v)})
        except (OSError, ValueError, AttributeError):
            pass

    def __getitem__(self, name):
        return self.data[name]

    def set(self, **values):
        self.data.update(values)
        os.makedirs(CONFIG, mode=0o700, exist_ok=True)
        with open(FILE + ".new", "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        os.replace(FILE + ".new", FILE)


def log(message):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}"
    print(line, flush=True)
    try:
        os.makedirs(STATE, mode=0o700, exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > 200_000:
            os.replace(LOG, LOG + ".old")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def last_log(lines=15):
    try:
        with open(LOG, encoding="utf-8") as f:
            return f.read().splitlines()[-lines:]
    except OSError:
        return []
