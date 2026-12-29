"""What this computer needs for suggestions, and what is missing."""
import os
import shutil
import signal

from gi.repository import Gio, GLib

UUID = "grammaonlinux-shell@anatolii-losovskyi.github.io"
OLD_UUIDS = ("grammaonlinux@anatolii-losovskyi.github.io", "grammalinux@anatolii-losovskyi.github.io")
SHELL = "io.github.grammaonlinux.Shell1"
SHELL_PATH = "/io/github/grammaonlinux/Shell1"
PROTOCOL = 1
EXTENSION_DIRS = [os.path.join(d, "gnome-shell/extensions", UUID) for d in
                  [os.path.expanduser("~/.local/share"), *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"), "/usr/share"]]
WAYLAND = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
GNOME = "gnome" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "brave-browser-stable", "microsoft-edge", "microsoft-edge-stable", "vivaldi", "vivaldi-stable")
GRAMMARLY = "https://app.grammarly.com/"


def call(name, path, iface, method, args=None, timeout=2000):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return bus.call_sync(name, path, iface, method, args, None, Gio.DBusCallFlags.NO_AUTO_START, timeout, None).unpack()


# ---------- the GNOME extension ----------

def shell_settings():
    """GNOME Shell's settings, or None on other desktops. A missing schema would end the program."""
    source = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new("org.gnome.shell") if source and source.lookup("org.gnome.shell", True) else None


def extension_state():
    """One of: not-needed, missing, turned-off, all-off, relogin, paused, error, too-old, running."""
    if not (WAYLAND and GNOME):
        return "not-needed", ""
    if not any(os.path.exists(os.path.join(d, "extension.js")) for d in EXTENSION_DIRS):
        return "missing", ""
    settings = shell_settings()
    if settings is None:
        return "missing", ""
    try:
        info = call("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell.Extensions", "GetExtensionInfo", GLib.Variant("(s)", (UUID,)))[0]
    except GLib.Error as err:
        return "error", err.message
    if not info:
        return "relogin", ""
    if settings.get_boolean("disable-user-extensions"):
        return "all-off", ""
    state, error = int(info.get("state", 0)), str(info.get("error", ""))
    if state == 4:
        return "too-old", error
    if state == 3:
        return "error", error
    if UUID not in settings.get_strv("enabled-extensions") or UUID in settings.get_strv("disabled-extensions"):
        return "turned-off", ""
    if state == 2:
        return "paused", ""
    if state != 1:
        return "error", f"state {state} {error}".strip()
    try:
        if call(SHELL, SHELL_PATH, SHELL, "Version")[0] != PROTOCOL:
            return "relogin", ""
    except GLib.Error as err:
        return "error", err.message
    return "running", ""


def enable_extension(also_all=False):
    """also_all turns on the switch for all extensions too. Only when the user asked for a repair."""
    settings = shell_settings()
    if settings is None:
        return
    # Write only what has to change, because GNOME reacts to every write.
    if also_all and settings.get_boolean("disable-user-extensions"):
        settings.set_boolean("disable-user-extensions", False)
    off, on = settings.get_strv("disabled-extensions"), settings.get_strv("enabled-extensions")
    if UUID in off:
        settings.set_strv("disabled-extensions", [u for u in off if u != UUID])
    if UUID not in on:
        settings.set_strv("enabled-extensions", [u for u in on if u not in OLD_UUIDS] + [UUID])
    Gio.Settings.sync()


# ---------- apps that hide their text ----------

def running_apps():
    """Chrome and Electron apps that are open now, as (pid, name, sandboxed)."""
    def info(pid):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = f.read().replace(b"\0", b" ").decode("utf-8", "replace")
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
                return args, int(f.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return None

    found = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        pid, p = int(pid), info(pid)
        if not p or "--type=renderer" not in p[0]:
            continue
        while p and "--type=" in p[0]:
            pid = p[1]
            p = info(pid)
        if p and pid > 1:
            try:
                sandboxed = os.path.exists(f"/proc/{pid}/root/.flatpak-info")
            except OSError:
                sandboxed = False
            found[pid] = (pid, os.path.basename(p[0].split(" ")[0]), sandboxed)
    return list(found.values())


def has_flag(pid):
    """True or False for a Chrome or Electron app, None for others."""
    for p, _, _ in running_apps():
        if p == pid:
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as f:
                    return b"--force-renderer-accessibility" in f.read()
            except OSError:
                return None
    return None


def hidden_apps(running, visible):
    """Names of open apps that cannot be read until they are restarted."""
    pids = {pid for _, pid in visible}
    names = [name.lower() for name, _ in visible if name]
    out = []
    for pid, name, sandboxed in running:
        # Flatpak apps have another process number inside, so go by name.
        known = pid in pids or (sandboxed and any(n in name.lower() or name.lower() in n for n in names))
        if not known and name not in out:
            out.append(name)
    return out


# ---------- Grammarly in the user's browser ----------

def open_grammarly():
    """In a window of its own if the browser can do that. Sign-in works as on the website."""
    # Only the default browser, because that is where the user is signed in.
    default = Gio.AppInfo.get_default_for_uri_scheme("https")
    path = shutil.which(default.get_executable() or "") if default else None
    if path and os.path.basename(path) in BROWSERS:
        GLib.spawn_async([path, f"--app={GRAMMARLY}"], flags=GLib.SpawnFlags.DEFAULT)
        return
    Gio.AppInfo.launch_default_for_uri(GRAMMARLY, None)


# ---------- leftovers of versions before 0.8 ----------

def clean_up_old_versions(log):
    """Old versions kept an extension and an autostart entry in the home folder."""
    home = os.path.expanduser("~")
    for uuid in OLD_UUIDS:
        folder = os.path.join(home, ".local/share/gnome-shell/extensions", uuid)
        if os.path.isdir(folder):
            shutil.rmtree(folder, ignore_errors=True)
            log(f"removed old extension {uuid}")
    settings = shell_settings()
    if settings:
        ids = settings.get_strv("enabled-extensions")
        if any(u in OLD_UUIDS for u in ids):
            settings.set_strv("enabled-extensions", [u for u in ids if u not in OLD_UUIDS])
    for name in ("grammaonlinux", "grammalinux", "gramalinux"):
        file = os.path.join(home, ".config/autostart", f"{name}.desktop")
        try:
            with open(file, encoding="utf-8") as f:
                if "--hidden" in f.read():
                    os.remove(file)
                    log(f"removed old autostart entry {name}")
        except OSError:
            pass
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.readlink(f"/proc/{pid}/exe").startswith("/opt/GrammaOnLinux/"):
                os.kill(int(pid), signal.SIGTERM)
        except OSError:
            pass
