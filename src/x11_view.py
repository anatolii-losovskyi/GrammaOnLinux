"""Shows suggestions with small windows of its own, on X11 or through XWayland.

The windows are of the popup kind, so that they never take the keyboard focus.
"""
import ctypes
import math

import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

BADGE, PER_PAGE = 34, 3
OPEN_AFTER, CLOSE_AFTER, POLL = 250, 700, 100
CSS = b"""
.gol-badge { min-width: 30px; min-height: 30px; padding: 0; margin: 0; border-radius: 0; border: 2px solid #fff; background: #e95420; box-shadow: none; }
.gol-badge label { color: #fff; font-weight: bold; }
.gol-badge.gol-ok { background: #0e8420; }
.gol-card { background: #2a2a2e; border: 1px solid #4a4a50; }
.gol-card label { color: #f4f4f5; }
.gol-card label.gol-message { color: #b8b8c0; font-size: 90%; }
.gol-card label.gol-note { color: #ffd479; }
.gol-card label.gol-title { font-weight: bold; }
.gol-card button { background: none; border: none; box-shadow: none; text-shadow: none; padding: 4px 8px; border-radius: 8px; }
.gol-card button label { color: #b8b8c0; }
.gol-card button:hover { background: #3a3a40; }
.gol-card button.gol-fix { background: #3d6df2; padding: 4px 12px; }
.gol-card button.gol-fix label { color: #fff; font-weight: bold; }
.gol-card button.gol-fix:hover { background: #5a84f7; }
.gol-lines { background: #e01b24; }
"""


def styled(widget, *classes):
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def text_label(text, *classes, markup=False):
    label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=44)
    if markup:
        label.set_markup(text)
    else:
        label.set_text(text)
    return styled(label, *classes)


def inside(at, box, by=0):
    x, y, w, h = box
    return x - by <= at[0] <= x + w + by and y - by <= at[1] <= y + h + by


class X11View:
    """All rectangles that come in are in X11 pixels."""

    def __init__(self, on_action):
        self.on_action = on_action
        ok, _ = Gtk.init_check([])
        self.display = Gdk.Display.get_default() if ok else None
        if self.display is None:
            raise RuntimeError("There is no X11 display.")
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.data = self.place = None
        self.open = None        # None, "list", or the index of a mistake
        self.page = self.ms = self.timer = 0
        self.over = self.drag = None
        self.before = None      # what the user had copied, while a fix is pasted
        self.restore = 0
        self.lines = self.make("GrammaOnLinux underlines", "gol-lines")
        self.lines.realize()
        self.lines.get_window().input_shape_combine_region(cairo.Region(), 0, 0)
        self.badge = self.make("GrammaOnLinux badge")
        self.count = Gtk.Label()
        face = styled(Gtk.EventBox(), "gol-badge")
        face.add(self.count)
        self.face = face
        self.badge.add(face)
        self.badge.set_default_size(BADGE, BADGE)
        self.badge.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.badge.connect("button-press-event", self.start_drag)
        self.card = self.make("GrammaOnLinux card", "gol-card")
        self.card_box = (0, 0, 0, 0)

    @staticmethod
    def make(title, *classes):
        window = Gtk.Window(type=Gtk.WindowType.POPUP, title=title, accept_focus=False, resizable=False)
        window.set_type_hint(Gdk.WindowTypeHint.TOOLTIP)
        return styled(window, *classes)

    # ---------- interface ----------

    def show(self, data, place, _area):
        k = self.scale = self.badge.get_scale_factor()
        place = {"rects": [[i, *(v / k for v in r)] for i, *r in place["rects"]], "badge": [v / k for v in place["badge"]]}
        if data is not self.data:
            keep = self.data is not None and (self.data["rev"] == data["rev"] or data.get("keepOpen"))
            if not keep or not data["issues"]:
                self.open = None
            self.page = 0
            if data.get("open"):
                self.open = "list"
        if data is not self.data or place != self.place:
            self.data, self.place = data, place
            self.draw()
        if not self.timer:
            self.timer = GLib.timeout_add(POLL, self.follow)

    def hide(self):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = self.ms = 0
        self.data = self.place = self.open = None
        for window in (self.lines, self.badge, self.card):
            window.hide()

    def press(self, kind, text):
        """Press Shift+Insert or Delete. Both work in every keyboard layout."""
        if kind == "paste":
            clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            if self.restore:  # a second fix right after the first one
                GLib.source_remove(self.restore)
            else:
                self.before = clipboard.wait_for_text()
            clipboard.set_text(text, -1)
            self.restore = GLib.timeout_add(1200, self.put_back)
        # Let the main loop hand out the clipboard before the key arrives.
        GLib.timeout_add(40, self.send, (50, 118) if kind == "paste" else (119,))
        return True

    def put_back(self):
        if self.before:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.before, -1)
        self.before, self.restore = None, 0
        return False

    @staticmethod
    def send(codes):
        try:
            x11, xtst = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
        except OSError:
            return False
        x11.XOpenDisplay.restype = ctypes.c_void_p
        display = ctypes.c_void_p(x11.XOpenDisplay(None))
        if display:
            for code, down in [(c, 1) for c in codes] + [(c, 0) for c in reversed(codes)]:
                xtst.XTestFakeKeyEvent(display, code, down, ctypes.c_ulong(0))
            x11.XSync(display, 0)
            x11.XCloseDisplay(display)
        return False

    # ---------- drawing ----------

    def pointer(self):
        _, x, y = self.display.get_default_seat().get_pointer().get_position()
        return x, y

    def draw(self):
        n = len(self.data["issues"])
        self.count.set_text(str(n) if n else "✓")
        context = self.face.get_style_context()
        (context.remove_class if n else context.add_class)("gol-ok")
        if not self.drag:
            self.badge.move(*map(round, self.place["badge"]))
        self.draw_card()

    def draw_lines(self):
        cover = self.card_box if self.open is not None else None
        region = cairo.Region()
        for _, x, y, w, h in self.place["rects"]:
            if cover and x + w > cover[0] and x < cover[0] + cover[2] and y + h > cover[1] and y < cover[1] + cover[3]:
                continue
            region.union(cairo.RectangleInt(round(x), round(y + h) - 1, max(round(w), 4), 2))
        if region.is_empty():
            self.lines.hide()
            return
        # The shape is cut to the size of the window, so set the size first.
        root = Gdk.get_default_root_window()
        self.lines.set_size_request(root.get_width(), root.get_height())
        self.lines.get_window().move_resize(0, 0, root.get_width(), root.get_height())
        self.lines.show()
        self.lines.get_window().shape_combine_region(region, 0, 0)

    def draw_card(self):
        child = self.card.get_child()
        if child:
            child.destroy()
        issues, note = self.data["issues"], self.data["note"]
        if self.open is None or not (issues or note):
            self.open = None
            self.card.hide()
            self.badge.show_all()
            self.draw_lines()
            return
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=12)
        one = self.open != "list"
        start = self.open if one else self.page * PER_PAGE
        if not one:
            column.add(text_label("1 suggestion" if len(issues) == 1 else f"{len(issues)} suggestions", "gol-title"))
        if note:
            column.add(text_label(note, "gol-note"))
        for i, issue in enumerate(issues[start:start + (1 if one else PER_PAGE)], start):
            self.add_issue(column, issue, i)
        if not one:
            row = Gtk.Box(spacing=4)
            pages = math.ceil(len(issues) / PER_PAGE)
            if pages > 1:
                self.button(row, f"Next ({self.page + 1}/{pages})", self.turn_page, pages)
            self.button(row, "Pause 1 h", self.act, "pause")
            self.button(row, "Turn off here", self.act, "block")
            self.button(row, "Hide", self.close)
            column.add(row)
        self.card.add(column)
        column.show_all()
        _, size = self.card.get_preferred_size()
        w, h = size.width, size.height
        bx, by = self.place["badge"]
        word = one and next((r for r in self.place["rects"] if r[0] == self.open), None)
        x, y = (word[1], word[2] + word[4] + 5) if word else (bx + BADGE - w, by + BADGE - h)
        area = self.display.get_monitor_at_point(round(x + w / 2), round(y)).get_workarea()
        if word and y + h > area.y + area.height:
            y = word[2] - h - 5
        x = max(area.x, min(x, area.x + area.width - w))
        y = max(area.y, min(y, area.y + area.height - h))
        self.card_box = (x, y, w, h)
        self.card.move(round(x), round(y))
        self.card.resize(w, h)
        self.card.show()
        if one:
            self.badge.show_all()
        else:
            self.badge.hide()
        self.draw_lines()

    def add_issue(self, column, issue, index):
        bits = [GLib.markup_escape_text(issue[k]) for k in ("before", "word", "after")]
        column.add(text_label('{}<b><span foreground="#ff8a80">{}</span></b>{}'.format(*bits), markup=True))
        column.add(text_label(issue["message"], "gol-message"))
        row = Gtk.Box(spacing=6)
        for i, text in enumerate(issue["fixes"]):
            styled(self.button(row, text, self.act, "fix", {"index": index, "fix": i}), "gol-fix")
        column.add(row)
        row = Gtk.Box(spacing=4)
        if issue["spelling"]:
            self.button(row, "Add to dictionary", self.act, "add", {"index": index})
        self.button(row, "Ignore", self.act, "ignore", {"index": index})
        column.add(row)

    @staticmethod
    def button(row, text, action, *args):
        button = Gtk.Button(label=text, can_focus=False)
        # The button is destroyed by most actions, so run them after the click.
        button.connect("clicked", lambda _b: GLib.idle_add(lambda: action(*args) and False))
        row.add(button)
        return button

    def act(self, kind, more=None):
        if self.data:
            self.on_action(kind, self.data["rev"], more or {})

    def turn_page(self, pages):
        self.page = (self.page + 1) % pages
        if self.data:
            self.draw_card()

    def close(self):
        self.open, self.ms = None, 0
        if self.data:
            self.data["note"] = ""
            self.draw_card()

    # ---------- pointer ----------

    def follow(self):
        """The underlines let clicks through, so follow the pointer instead."""
        if self.drag or self.open == "list":
            return True
        at = self.pointer()
        index = next((i for i, *r in self.place["rects"] if inside(at, r, 2)), None)
        if self.open is not None:
            stay = index == self.open or inside(at, self.card_box, 8)
            self.ms = 0 if stay else self.ms + POLL
            if self.ms >= CLOSE_AFTER:
                self.close()
            return True
        self.ms = self.ms + POLL if index is not None and index == self.over else 0
        self.over = index
        if index is not None and self.ms >= OPEN_AFTER and index < len(self.data["issues"]):
            self.open, self.ms = index, 0
            self.draw_card()
        return True

    def start_drag(self, _widget, event):
        """A press that moves drags the badge. One that does not move is a click."""
        if event.button != 1 or self.drag or not self.data:
            return True
        begin, home = self.pointer(), self.place["badge"]
        self.drag = {"moved": False}

        def step():
            _, x, y, mask = Gdk.get_default_root_window().get_device_position(self.display.get_default_seat().get_pointer())
            dx, dy = x - begin[0], y - begin[1]
            if math.hypot(dx, dy) >= 5:
                self.drag["moved"] = True
            to = [home[0] + dx, home[1] + dy]
            if self.drag["moved"]:
                self.badge.move(*map(round, to))
            if mask & Gdk.ModifierType.BUTTON1_MASK:
                return True
            moved, self.drag = self.drag["moved"], None
            if moved:
                self.act("move", {"x": to[0] * self.scale, "y": to[1] * self.scale})
            elif self.data:
                self.open = "list" if self.data["issues"] else None
                self.page = 0
                self.draw_card()
            return False

        GLib.timeout_add(16, step)
        return True

    def screen_area(self):
        """Free area of the screen that the pointer is on, in X11 pixels."""
        monitor = self.display.get_monitor_at_point(*self.pointer())
        a, k = monitor.get_workarea(), monitor.get_scale_factor()
        return [a.x * k, a.y * k, a.width * k, a.height * k]
