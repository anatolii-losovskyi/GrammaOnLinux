"""Shows suggestions through the GrammaOnLinux extension for GNOME Shell."""
import json

from gi.repository import Gio, GLib

from system import SHELL, SHELL_PATH


class ShellView:
    def __init__(self, on_action):
        self.on_action = on_action
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.signal_subscribe(SHELL, SHELL, "Action", SHELL_PATH, None, Gio.DBusSignalFlags.NONE, self.on_signal)

    def on_signal(self, _bus, _sender, _path, _iface, _name, params):
        action = json.loads(params.unpack()[0])
        self.on_action(action.pop("type"), action.pop("rev"), action)

    def call(self, method, *args):
        """The answer, or None if the extension does not run."""
        try:
            params = GLib.Variant("(" + "s" * len(args) + ")", args) if args else None
            return self.bus.call_sync(SHELL, SHELL_PATH, SHELL, method, params, None, Gio.DBusCallFlags.NO_AUTO_START, 500, None).unpack()[0]
        except GLib.Error:
            return None

    def window(self):
        return json.loads(self.call("GetWindow") or "null")

    def show(self, data, place, _area):
        """data changes with the text, place with every move. Only what is needed is sent."""
        place = json.dumps({"rev": data["rev"], **place})
        if self.call("Place", place) == "issues":
            self.call("Issues", json.dumps(data))
            self.call("Place", place)

    def hide(self):
        self.call("Hide")

    def press(self, kind, text):
        return self.call("Press", kind, text) == "ok"
