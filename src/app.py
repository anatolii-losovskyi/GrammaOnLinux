#!/usr/bin/python3
"""The window of GrammaOnLinux: shows what works, settings, and a field to try it."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

import launchers  # noqa: E402
import system  # noqa: E402
from settings import DIALECTS, VERSION, last_log  # noqa: E402

SERVICE, PATH = "io.github.grammaonlinux.Service", "/io/github/grammaonlinux/Service"
AUTOSTART = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart", "grammaonlinux.desktop")
ISSUES_URL = "https://github.com/anatolii-losovskyi/grammaonlinux/issues"
EXTENSION = {
    "missing": "The GNOME extension is not installed. Install the package again.",
    "turned-off": "The GNOME extension is turned off.",
    "all-off": "Extensions are turned off in GNOME.",
    "relogin": "Log out and log in again. GNOME loads the extension only at login.",
    "too-old": "The extension does not support this version of GNOME. It needs GNOME 45 or newer.",
    "paused": "GNOME has stopped the extension for now, as it does while the screen is locked.",
    "error": "The GNOME extension has a problem.",
}


def ask_service(method, *args):
    params = GLib.Variant("(" + "s" * len(args) + ")", args) if args else None
    return system.call(SERVICE, PATH, SERVICE, method, params, 6000)


def ask_later(done, method, *args):
    """The service reads this window too, so waiting for its answer here would block both."""
    params = GLib.Variant("(" + "s" * len(args) + ")", args) if args else None

    def ready(bus, result):
        try:
            done(bus.call_finish(result).unpack(), None)
        except GLib.Error as err:
            done(None, err.message)
    Gio.bus_get_sync(Gio.BusType.SESSION, None).call(SERVICE, PATH, SERVICE, method, params, None, Gio.DBusCallFlags.NO_AUTO_START, 6000, None, ready)


def start_service():
    subprocess.Popen(["/usr/bin/python3", "-I", os.path.join(HERE, "service.py")], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def get_status():
    try:
        return json.loads(ask_service("Status")[0])
    except GLib.Error as err:
        return {"error": err.message}


def checks(s):
    """The chain from the text to the suggestion, as (ok, title, explanation). ok is None for a hint."""
    if "error" in s:
        return [(False, "Background service", f"It does not run. {s['error']}")]
    out = [(True, "Background service", f"Running, version {s['version']}.")]
    if not s["on"]:
        out.append((False, "Suggestions", "They are turned off in Settings."))
    c = s["checker"]
    out.append((c["ok"], "Grammar checker", "Ready. It works on this computer." if c["ok"] else c["error"] or "It is starting."))
    a = s["accessibility"]
    out.append((a["ok"], "Access to text in apps", "Turned on." if a["ok"] else f"It cannot be turned on. {a['error']}"))
    if s["hidden"]:
        out.append((False, "Apps to restart", f"Quit completely, also from the tray, and open again: {', '.join(s['hidden'])}."))
    e = s["extension"]
    if e == "running":
        out.append((True, "Underlines and badge", "The GNOME extension is running."))
    elif e != "not-needed":
        out.append((False, "Underlines and badge", f"{EXTENSION[e]} {s['extension_error']}".strip()))
    elif s["session"] == "wayland":
        out.append((None, "Underlines and badge", "This desktop does not tell apps where windows are, so only a badge is shown in the corner."))
    else:
        out.append((bool(s["view"]), "Underlines and badge", "Ready." if s["view"] else "They cannot be shown. See the report."))
    last = s["last"]
    if not last:
        out.append((None, "Last text field", "None yet. Write something in another app, or below."))
    elif s["needs_flag"]:
        out.append((False, "Last text field", f"Read in {last['app']}, with a badge but no underlines. Press “Turn on underlines…” below."))
    elif last["why"]:
        out.append((False, "Last text field", f"Read in {last['app'] or 'an unknown app'}, but without underlines: {last['why']}."))
    else:
        out.append((True, "Last text field", f"Read in {last['app'] or 'an unknown app'}, {last['ago']} s ago."))
    return out


def report(s):
    """Text for a bug report. It holds names of apps and numbers, never what the user wrote."""
    lines = [f"GrammaOnLinux {VERSION}"]
    try:
        with open("/etc/os-release", encoding="utf-8") as f:
            lines.append(next(line.split("=", 1)[1].strip().strip('"') for line in f if line.startswith("PRETTY_NAME=")))
    except (OSError, StopIteration):
        pass
    lines += [f"{'OK  ' if ok else 'note' if ok is None else 'FAIL'} {title}: {text}" for ok, title, text in checks(s)]
    if "error" not in s:
        lines.append(f"desktop: {s['desktop']}, {s['session']}, shown with: {s['view']}, extension: {s['extension']}, env: {s['accessibility']['env']}")
        lines.append(f"readable apps: {', '.join(s['visible'])}")
        lines.append(f"turned off in: {', '.join(s['settings']['blocked']) or '-'}")
        if s["last"]:
            lines.append(f"last field: {json.dumps(s['last'])}")
    shell = system.shell_settings()
    if shell:
        try:
            lines.append(f"GNOME Shell: {system.call('org.gnome.Shell', '/org/gnome/Shell', 'org.freedesktop.DBus.Properties', 'Get', GLib.Variant('(ss)', ('org.gnome.Shell', 'ShellVersion')))[0]}")
        except GLib.Error:
            pass
    return "\n".join([*lines, "log:", *(f"  {line}" for line in last_log(15))])


def label(text, bold=False, dim=False):
    out = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, label=text)
    if bold:
        attributes = Pango.AttrList()
        attributes.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
        out.set_attributes(attributes)
    if dim:
        out.get_style_context().add_class("dim-label")
    return out


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="GrammaOnLinux", default_width=640, default_height=620)
        self.filling = False
        self.shown = None
        self.starts = 0
        self.asking = False
        self.status = None
        header = Gtk.HeaderBar(title="GrammaOnLinux", show_close_button=True)
        self.set_titlebar(header)
        grammarly = Gtk.Button(label="Open Grammarly", tooltip_text="Your Grammarly account, in your browser")
        grammarly.connect("clicked", self.open_grammarly)
        header.pack_start(grammarly)
        self.switch = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text="Suggestions in other apps")
        self.switch.connect("notify::active", lambda s, _p: self.change(on=s.get_active()))
        header.pack_end(self.switch)

        stack = Gtk.Stack()
        header.set_custom_title(Gtk.StackSwitcher(stack=stack))
        self.add(stack)

        page = self.page(stack, "status", "Status")
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        frame = Gtk.Frame()
        frame.add(self.list)
        page.add(frame)
        row = Gtk.Box(spacing=8)
        self.repair = Gtk.Button(label="Repair")
        self.repair.connect("clicked", self.on_repair)
        copy = Gtk.Button(label="Copy report")
        copy.connect("clicked", self.on_copy)
        row.add(self.repair)
        row.add(copy)
        underlines = Gtk.Button(label="Turn on underlines…", tooltip_text="For Chrome and Electron apps that show only the badge")
        underlines.connect("clicked", self.on_underlines)
        row.add(underlines)
        self.copied = label("", dim=True)
        row.add(self.copied)
        page.add(row)
        page.add(label("Try it here", bold=True))
        page.add(label("Mistakes should get a red underline. Point at one to see the fix.", dim=True))
        scroll = Gtk.ScrolledWindow(min_content_height=110, shadow_type=Gtk.ShadowType.IN)
        self.field = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=10, right_margin=10, top_margin=10, bottom_margin=10)
        self.field.get_buffer().set_text("We will meet tomorow at the office. ")
        self.field.get_accessible().set_name("Try it here")
        scroll.add(self.field)
        page.add(scroll)

        page = self.page(stack, "settings", "Settings")
        row = Gtk.Box(spacing=12)
        row.add(label("English variant"))
        self.dialect = Gtk.ComboBoxText()
        for name in DIALECTS:
            self.dialect.append(name, name)
        self.dialect.connect("changed", lambda c: self.change(dialect=c.get_active_id()))
        row.add(self.dialect)
        page.add(row)
        self.autostart = Gtk.CheckButton(label="Start at login", active=not self.autostart_is_off())
        self.autostart.connect("toggled", self.on_autostart)
        page.add(self.autostart)
        self.words = self.editor(page, "Your dictionary", "One word on each line.", "words")
        self.blocked = self.editor(page, "Turned off in these apps", "One app on each line. Delete a line to turn suggestions on again.", "blocked")
        reset = Gtk.Button(label="Reset badge position", halign=Gtk.Align.START)
        reset.connect("clicked", lambda _b: self.change(badge={}))
        page.add(reset)

        undo = Gtk.Button(label="Undo “Turn on underlines…”", halign=Gtk.Align.START)
        undo.connect("clicked", self.on_undo)
        page.add(undo)

        page = self.page(stack, "about", "About")
        page.add(label(f"GrammaOnLinux {VERSION}", bold=True))
        page.add(label("Writing suggestions in the apps you use. English text is checked on this computer with Harper, and is not saved or sent anywhere. "
                       "“Open Grammarly” opens your Grammarly account in your browser, for a fuller check."))
        page.add(label("An independent project by Anatolii, co-authored with Claude, Anthropic's AI assistant. It is not made or endorsed by Grammarly, "
                       "whose name is a trademark of its owner. Harper is by Elijah Potter and Automattic.", dim=True))
        page.add(Gtk.LinkButton(uri=ISSUES_URL, label="Report a problem", halign=Gtk.Align.START))
        self.show_all()
        self.field.grab_focus()
        self.refresh()
        GLib.timeout_add_seconds(2, self.refresh)

    @staticmethod
    def page(stack, name, title):
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=20)
        scroll.add(box)
        stack.add_titled(scroll, name, title)
        return box

    def editor(self, page, title, hint, name):
        page.add(label(title, bold=True))
        page.add(label(hint, dim=True))
        scroll = Gtk.ScrolledWindow(min_content_height=90, shadow_type=Gtk.ShadowType.IN)
        view = Gtk.TextView(left_margin=8, right_margin=8, top_margin=8, bottom_margin=8)
        scroll.add(view)
        page.add(scroll)

        def save(_view, _event):
            text = view.get_buffer().get_property("text")
            self.change(**{name: sorted({line.strip() for line in text.splitlines() if line.strip()})})
            return False
        view.connect("focus-out-event", save)
        return view

    # ---------- state ----------

    def refresh(self):
        if not self.asking:
            self.asking = True
            ask_later(lambda out, error: self.show_status(json.loads(out[0]) if out else {"error": error}), "Status")
        return True

    def show_status(self, s):
        self.asking = False
        self.status = s
        if "error" in s and self.starts < 3:
            self.starts += 1
            start_service()
        now = checks(s)
        # Rebuild only when something changed, so that screen readers stay calm.
        if [c for c in now if c[1] != "Last text field"] != self.shown or now[-1] != getattr(self, "shown_last", None):
            self.shown, self.shown_last = [c for c in now if c[1] != "Last text field"], now[-1]
            for row in self.list.get_children():
                row.destroy()
            for ok, title, text in now:
                box = Gtk.Box(spacing=12, margin=10)
                sign, colour = ("✓", "#26a269") if ok else ("i", "#3584e4") if ok is None else ("✗", "#e01b24")
                image = Gtk.Label(width_chars=2)
                image.set_markup(f'<span size="x-large" weight="bold" foreground="{colour}">{sign}</span>')
                image.get_accessible().set_name("Works" if ok else "Note" if ok is None else "Problem")
                box.add(image)
                column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
                column.add(label(title, bold=True))
                column.add(label(text))
                box.add(column)
                self.list.add(box)
            self.list.show_all()
        self.repair.set_sensitive("error" in s or not s["accessibility"]["ok"] or s["extension"] in ("turned-off", "all-off", "error"))
        if "error" not in s:
            self.filling = True
            self.switch.set_active(s["on"])
            self.dialect.set_active_id(s["settings"]["dialect"])
            for view, name in ((self.words, "words"), (self.blocked, "blocked")):
                text = "\n".join(s["settings"][name])
                if not view.has_focus() and view.get_buffer().get_property("text") != text:
                    view.get_buffer().set_text(text)
            self.filling = False

    def change(self, **values):
        if self.filling:
            return
        ask_later(lambda _out, error: error and print(error, file=sys.stderr), "Set", json.dumps(values))

    def on_repair(self, _button):
        ask_later(lambda _out, error: error and start_service(), "Repair")
        GLib.timeout_add(1000, lambda: self.refresh() and False)

    def on_copy(self, _button):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(report(self.status or {"error": "No answer yet."}), -1)
        self.copied.set_text("Copied. It does not contain your text.")

    def message(self, text, more, *buttons):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, text=text, secondary_text=more)
        for i, name in enumerate(buttons):
            dialog.add_button(name, i)
        dialog.set_default_response(len(buttons) - 1)
        answer = dialog.run()
        dialog.destroy()
        return answer

    def on_underlines(self, _button):
        apps, cannot = launchers.find()
        others = f"\n\nThese apps cannot be changed automatically: {', '.join(cannot)}. Add {launchers.FLAG} to their command." if cannot else ""
        if not apps:
            self.message("There are no more apps to change.", "Restart an app that you changed before, completely, also from the tray." + others, "Close")
            return
        names = "\n".join(f"• {a['name']}" for a in apps)
        if self.message("Turn on underlines in these apps?", f"{names}\n\nThey tell where their words are only when they start with an accessibility option. "
                        "GrammaOnLinux adds it to a copy of their launchers, or to a small start script, in your home folder. Other accessibility tools can then read text in these apps too. "
                        "You can undo this in Settings." + others, "Cancel", "Turn on") != 1:
            return
        try:
            launchers.turn_on(apps)
        except OSError as err:
            self.message("The launchers could not be changed.", str(err), "Close")
            return
        self.message("Done. Now restart those apps.", "Quit them completely, also from the tray, and open them again from the app menu.", "Close")

    def on_undo(self, _button):
        n = launchers.undo()
        self.message(f"Removed {n} changed launcher{'' if n == 1 else 's'}." if n else "There is nothing to undo.", "Restart those apps to finish." if n else "", "Close")

    def open_grammarly(self, _button):
        try:
            system.open_grammarly()
        except GLib.Error as err:
            self.message("No browser was found.", err.message, "Close")

    # ---------- start at login ----------

    @staticmethod
    def autostart_is_off():
        try:
            with open(AUTOSTART, encoding="utf-8") as f:
                return "Hidden=true" in f.read()
        except OSError:
            return False

    @staticmethod
    def on_autostart(check):
        """The package starts the service for everyone. A file in the home folder can turn that off."""
        if check.get_active():
            if os.path.exists(AUTOSTART):
                os.remove(AUTOSTART)
        else:
            os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
            with open(AUTOSTART, "w", encoding="utf-8") as f:
                f.write("[Desktop Entry]\nType=Application\nName=GrammaOnLinux\nExec=true\nHidden=true\n")


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="io.github.grammaonlinux.App")
        self.window = None

    def do_activate(self):
        if not self.window:
            self.window = Window(self)
            self.window.connect("destroy", lambda _w: self.quit())
        self.window.present()


def main():
    if "--version" in sys.argv:
        print(VERSION)
    elif "--doctor" in sys.argv:
        print(report(get_status()))
    elif "--grammarly" in sys.argv:
        system.open_grammarly()
    else:
        GLib.set_prgname("grammaonlinux")
        App().run([])


if __name__ == "__main__":
    main()
