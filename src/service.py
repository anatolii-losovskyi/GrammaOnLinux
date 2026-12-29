#!/usr/bin/python3
"""The background service of GrammaOnLinux.

Follows the text field in use, checks its text on this computer and shows the
mistakes. Nothing that the user writes is saved, logged or sent anywhere.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
WAYLAND = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
# Only X11 lets a program place its own windows.
os.environ["GDK_BACKEND"] = "x11"
# The suggestions are not a text field that should be read.
os.environ["NO_AT_BRIDGE"] = "1"

import gi  # noqa: E402
gi.require_version("Atspi", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

import launchers  # noqa: E402
import suggest  # noqa: E402
import system  # noqa: E402
from checker import Checker  # noqa: E402
from reader import NO_POSITIONS, Reader, a11y_status, spawn  # noqa: E402
from settings import VERSION, Settings, last_log, log, valid  # noqa: E402

NAME, PATH = "io.github.grammaonlinux.Service", "/io/github/grammaonlinux/Service"
IFACE = f"""<node><interface name="{NAME}">
  <method name="Status"><arg type="s" direction="out"/></method>
  <method name="Set"><arg type="s" direction="in"/></method>
  <method name="Check"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <method name="Repair"/>
</interface></node>"""
BADGE = 34
HOUR = 3600


class Service:
    def __init__(self, loop):
        self.loop = loop
        self.settings = Settings()
        self.checker = Checker(log)
        self.reader = Reader(self.on_text, self.on_place, self.on_clear, lambda app: app in self.settings["blocked"])
        self.view = None
        self.views = {}           # kind -> view. Made once, because each one listens for clicks
        self.view_kind = ""
        self.extension = ("not-needed", "")
        self.data = None          # what is shown now
        self.found = []           # issues with their segment, same order as data["issues"]
        self.place = None
        self.rev = 0
        self.last_text = None     # (gen, app, texts)
        self.last = None          # (app, time) of the last field that was read
        self.dismissed = set()
        self.no_positions = self.hinted = 0
        self.needs_flag = ""      # app that shows no underlines without the flag
        self.paused = {}          # app -> time
        self.a11y_error = ""
        self.mtime = os.path.getmtime(os.path.abspath(__file__))
        self.gone = 0
        self.started = time.time()

    # ---------- start ----------

    def start(self):
        log(f"start {VERSION}, {os.environ.get('XDG_CURRENT_DESKTOP', '?')}, {'wayland' if WAYLAND else 'x11'}, python {sys.version.split()[0]}")
        try:
            system.clean_up_old_versions(log)
            launchers.refresh()
        except Exception as err:  # leftovers must not stop the new version
            log(f"clean-up: {err!r}")
        self.turn_on_accessibility()
        if WAYLAND and system.GNOME and not self.settings["extension_enabled_once"]:
            # Once only, so that a user can turn it off for good.
            system.enable_extension()
            self.settings.set(extension_enabled_once=True)
            GLib.timeout_add(1500, lambda: self.choose_view() and False)  # GNOME needs a moment
        else:
            self.choose_view()
        self.checker.check("Ready.", self.settings["dialect"], lambda answer: None)
        if self.settings["on"]:
            self.reader.start()
        GLib.timeout_add_seconds(5, self.watch_over)

    def turn_on_accessibility(self):
        try:
            if not a11y_status():
                a11y_status(value=True)
                log("accessibility was off, turned it on")
            self.a11y_error = ""
        except GLib.Error as err:
            self.a11y_error = err.message
            log(f"accessibility: {err.message}")

    def choose_view(self):
        """Use the GNOME extension when it runs, otherwise windows of our own."""
        self.extension = system.extension_state()
        kind = "gnome" if self.extension[0] == "running" else "x11"
        # GNOME stops extensions while the screen is locked, and starts them again.
        if kind == self.view_kind or (self.extension[0] == "paused" and self.view_kind == "gnome"):
            return
        if self.view:
            self.view.hide()
        try:
            if kind not in self.views:
                if kind == "gnome":
                    from shell_view import ShellView
                    self.views[kind] = ShellView(self.on_action)
                else:
                    from x11_view import X11View
                    self.views[kind] = X11View(self.on_action)
            self.view = self.views[kind]
        except Exception as err:
            if self.view_kind != "failed":  # tried again every few seconds
                log(f"view {kind}: {err!r}")
            self.view, self.view_kind = None, "failed"
            return
        self.view_kind = kind
        self.reader.window = self.view.window if kind == "gnome" else (lambda: None) if WAYLAND else None
        log(f"suggestions are shown with: {kind} (extension: {' '.join(self.extension).strip()})")

    def watch_over(self):
        self.choose_view()
        try:
            if os.path.getmtime(os.path.abspath(__file__)) != self.mtime:
                log("a new version was installed, restarting")
                self.quit()
                os.execv("/usr/bin/python3", ["/usr/bin/python3", "-I", os.path.abspath(__file__)])
            self.gone = 0
        except OSError:  # the package is being replaced, or was removed
            self.gone += 1
            if self.gone > 2:
                log("the package was removed")
                self.quit()
                return False
        return True

    def quit(self):
        if self.view:
            self.view.hide()
        self.checker.stop()
        self.loop.quit()

    # ---------- from text to suggestions ----------

    def on_text(self, gen, app, texts):
        self.last = (app, time.time())
        self.last_text = (gen, app, texts)
        if app in self.settings["blocked"] or self.paused.get(app, 0) > time.time():
            self.hide()
            return
        checked = [(i, text) for i, text in enumerate(texts) if any(c.isalpha() for c in text)]
        if not checked:
            self.hide()
            return
        answers = {}

        def collect(i, answer):
            answers[i] = answer
            if len(answers) == len(checked) and self.last_text and self.last_text[0] == gen:
                self.on_checked(gen, app, [(i, text, answers[i]) for i, text in checked])
        for i, text in checked:
            self.checker.check(text, self.settings["dialect"], lambda answer, i=i: collect(i, answer))

    def on_checked(self, gen, app, results):
        found, skipped, english = [], 0, 0
        for segment, text, answer in results:
            issues = answer and suggest.to_show(text, answer, self.settings["words"])
            if issues is None:
                skipped += 1
                continue
            english += 1
            for issue in issues:
                word = text[issue["start"]:issue["end"]]
                if (word, issue["message"]) not in self.dismissed:
                    found.append({**issue, "segment": segment, "word": word, "text": text})
        # Never show a tick for text that was only partly checked.
        if not english or (skipped and not found):
            self.hide()
            return
        self.show_issues(gen, app, found)

    def show_issues(self, gen, app, found):
        self.rev += 1
        self.no_positions = 0
        self.found = found
        self.data = {"rev": self.rev, "app": app, "note": "", "issues": [{
            "before": i["text"][max(0, i["start"] - 24):i["start"]].replace("\n", " "),
            "word": i["word"],
            "after": i["text"][i["end"]:i["end"] + 24].replace("\n", " "),
            "message": i["message"],
            "fixes": [self.fix_label(fix) for fix in i["fixes"][:3]],
            "spelling": i["kind"] in ("Spelling", "Typo") and " " not in i["word"],
        } for i in found]}
        if not self.reader.watch(gen, [(i["segment"], i["start"], i["end"]) for i in found]):
            self.hide()

    @staticmethod
    def fix_label(fix):
        kind, text = fix
        return "Remove" if kind == "remove" or not text else f"Add “{text}”" if kind == "after" else text

    def on_place(self, _gen, place):
        if not self.data or not self.view:
            return
        self.place = place
        self.add_hint()
        area = place["window"] or (self.view.screen_area() if self.view_kind == "x11" else None)
        if not area:
            self.view.hide()
            return
        self.view.show(self.data, {**place, "badge": self.badge_at(place, area)}, area)

    def add_hint(self):
        """Say why there are no underlines, in the list that the badge opens."""
        if self.reader.why != NO_POSITIONS or self.hinted == self.rev or not self.reader.current:
            return
        self.no_positions += 1
        if self.no_positions < 5:  # Chromium needs a moment after the first question
            return
        self.hinted = self.rev
        if system.has_flag(self.reader.current.get_process_id()) is False:
            self.needs_flag = self.data["app"]
            self.rev += 1
            self.hinted = self.rev
            self.data = {**self.data, "rev": self.rev, "keepOpen": True, "note": "No underlines in this app yet. Open GrammaOnLinux to turn them on."}

    def badge_at(self, place, area):
        """Where the user dragged it, or at the corner of the text field."""
        saved = self.settings["badge"].get(self.data["app"])
        x, y, w, h = area
        if saved:
            to = x + saved[0] * (w - BADGE), y + saved[1] * (h - BADGE)
        elif place["field"]:
            fx, fy, fw, fh = place["field"]
            if fh >= 100 and fw >= 200:       # inside a large field
                to = fx + fw - BADGE - 18, fy + fh - BADGE - 8
            elif fx + fw + BADGE + 6 <= x + w:  # next to a small one
                to = fx + fw + 6, fy + fh - BADGE
            else:                             # or above it
                to = fx + fw - BADGE, fy - BADGE - 6
        else:
            to = x + w - BADGE - 24, y + h - BADGE - 24
        return [round(max(x, min(to[0], x + w - BADGE))), round(max(y, min(to[1], y + h - BADGE)))]

    def on_clear(self):
        self.last_text = None
        self.hide()

    def hide(self):
        self.reader.unwatch()
        self.data = self.place = None
        if self.view:
            self.view.hide()

    # ---------- what the user clicks ----------

    def on_action(self, kind, rev, more):
        if not self.data or rev != self.data["rev"]:
            return
        app, index = self.data["app"], more.get("index", 0)
        if kind == "move":
            x, y, w, h = self.place["window"] or self.view.screen_area()
            at = [max(0, min(1, (more["x"] - x) / max(1, w - BADGE))), max(0, min(1, (more["y"] - y) / max(1, h - BADGE)))]
            self.settings.set(badge={**self.settings["badge"], app: at})
        elif kind == "pause":
            self.paused[app] = time.time() + HOUR
            self.hide()
        elif kind == "block":
            self.settings.set(blocked=sorted({*self.settings["blocked"], app}))
            self.hide()
        elif not 0 <= index < len(self.found):
            return
        elif kind == "fix":
            self.fix(index, more["fix"])
        elif kind in ("ignore", "add"):
            issue = self.found[index]
            if kind == "add":
                self.settings.set(words=sorted({*self.settings["words"], issue["word"]}))
            self.dismissed.add((issue["word"], issue["message"]))
            self.reader.schedule(10)

    def fix(self, index, number):
        issue = self.found[index]
        if not 0 <= number < len(issue["fixes"]):
            return
        kind, text = issue["fixes"][number]
        new = "" if kind == "remove" else issue["word"] + text if kind == "after" else text
        gen, rev = self.reader.gen, self.data["rev"]

        def done(result):
            log(f"fix in {self.last[0] if self.last else '?'}: {result}")
            if result in ("done", "stale") or not self.data or self.data["rev"] != rev:
                return
            self.copy(new)
            self.rev += 1
            self.data = {**self.data, "rev": self.rev, "open": True, "note":
                         ("The word is selected. Press Ctrl+V to replace it." if new else "The text is selected. Press Delete to remove it.")
                         if result == "selected" else
                         ("This app does not allow changes. The fix is copied, paste it yourself." if new else "This app does not allow changes.")}
            if self.place:
                self.on_place(gen, self.place)
        spawn(self.reader.fix(gen, index, new, self.view.press), done)

    @staticmethod
    def copy(text):
        if not text:
            return
        try:
            gi.require_version("Gtk", "3.0")
            gi.require_version("Gdk", "3.0")  # otherwise GTK 4 is loaded where it is installed
            from gi.repository import Gdk, Gtk
            if Gtk.init_check([])[0]:
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        except (ValueError, ImportError):
            pass

    # ---------- for the window of the app ----------

    def status(self):
        self.extension = system.extension_state()
        visible = self.reader.apps() if self.reader.listener else []
        try:
            a11y = bool(a11y_status())
        except GLib.Error as err:
            a11y, self.a11y_error = False, err.message
        return {
            "version": VERSION, "on": self.settings["on"], "uptime": round(time.time() - self.started),
            "desktop": os.environ.get("XDG_CURRENT_DESKTOP", ""), "session": "wayland" if WAYLAND else "x11",
            "checker": {"ok": bool(self.checker.proc) and not self.checker.error, "error": self.checker.error},
            "accessibility": {"ok": a11y, "error": self.a11y_error, "env": os.environ.get("ACCESSIBILITY_ENABLED") == "1"},
            "extension": self.extension[0], "extension_error": self.extension[1], "view": self.view_kind if self.view else "", "needs_flag": self.needs_flag if self.reader.why == NO_POSITIONS else "",
            "last": {"app": self.last[0], "ago": round(time.time() - self.last[1]), "why": self.reader.why, "details": self.reader.details} if self.last else None,
            "visible": sorted({name for name, _ in visible if name}),
            "hidden": system.hidden_apps(system.running_apps(), visible) if self.reader.listener else [],
            "settings": {k: self.settings[k] for k in ("dialect", "words", "blocked", "badge")},
            "log": last_log(),
        }

    def set(self, values):
        values = {k: v for k, v in values.items() if k in ("on", "dialect", "words", "blocked", "badge") and valid(k, v)}
        self.settings.set(**values)
        if "on" in values:
            if values["on"]:
                self.reader.start()
            else:
                self.reader.stop()

    def on_call(self, _bus, _sender, _path, _iface, method, params, invocation):
        try:
            if method == "Status":
                invocation.return_value(GLib.Variant("(s)", (json.dumps(self.status()),)))
            elif method == "Set":
                self.set(json.loads(params.unpack()[0]))
                invocation.return_value(None)
            elif method == "Repair":
                self.turn_on_accessibility()
                system.enable_extension(also_all=True)
                self.choose_view()
                invocation.return_value(None)
            elif method == "Check":
                text = params.unpack()[0]

                def answer(result):
                    issues = suggest.improve(text, result["issues"], self.settings["words"]) if result else None
                    invocation.return_value(GLib.Variant("(s)", (json.dumps(issues),)))
                self.checker.check(text, self.settings["dialect"], answer)
        except Exception as err:
            log(f"{method}: {err!r}")
            invocation.return_dbus_error(f"{NAME}.Failed", str(err))


def main():
    loop = GLib.MainLoop()
    service = Service(loop)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    node = Gio.DBusNodeInfo.new_for_xml(IFACE)
    bus.register_object(PATH, node.interfaces[0], service.on_call, None, None)
    owned = []

    def lost(_bus, _name):
        if owned:  # a newer service took over
            log("another service took over")
            service.quit()
        else:
            print("GrammaOnLinux is already running.", file=sys.stderr)
            loop.quit()

    def acquired(_bus, _name):
        owned.append(True)
        service.start()

    flags = Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | (Gio.BusNameOwnerFlags.REPLACE if "--replace" in sys.argv else Gio.BusNameOwnerFlags.DO_NOT_QUEUE)
    Gio.bus_own_name_on_connection(bus, NAME, flags, acquired, lost)
    for sig in (2, 15):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, service.quit)
    loop.run()


if __name__ == "__main__":
    main()
