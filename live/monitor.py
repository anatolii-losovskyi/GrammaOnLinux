#!/usr/bin/python3
"""Watches the focused text field through AT-SPI, the Linux accessibility API.

Writes one JSON message per line to stdout and reads commands from stdin.
Text goes only to the GrammaOnLinux process that started this script. Password
fields and terminals are never read.
"""
import ctypes
import json
import os
import sys
import time

import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, Gio, GLib  # noqa: E402

OBJ = "\ufffc"  # stands for an embedded child, such as a link
DELAY_MS = 450
MAX_CHARS = 20000
MAX_NODES = 300
MAX_LINES = 60     # underlines shown at once
SKIP_ROLES = {Atspi.Role.PASSWORD_TEXT, Atspi.Role.TERMINAL}
OWN_PID = os.getppid()

current = None     # editable root being watched
segments = []      # [(accessible, text)] from the last scan
generation = 0
timer = 0
ignored = set()    # objects known not to be editable
blocked = set()    # names of apps that the user turned off


def send(**msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def key(obj):
    return (obj.app.bus_name if obj.app else "", obj.path)


def has(obj, state):
    return obj.get_state_set().contains(state)


def editable_root(obj):
    """Return the focused editable object that holds obj, or None.

    In a web page this is the whole input box. In LibreOffice it is one
    paragraph, although the document around it is editable as well.
    """
    if obj.get_role() in SKIP_ROLES or not has(obj, Atspi.StateType.EDITABLE):
        return None
    if obj.get_process_id() == OWN_PID:
        return None
    for _ in range(40):
        if has(obj, Atspi.StateType.FOCUSED):
            return obj
        obj = obj.get_parent()
        if obj is None or not has(obj, Atspi.StateType.EDITABLE):
            break
    return None


def collect(obj, out, budget, outer=""):
    if budget["nodes"] <= 0 or budget["chars"] <= 0 or obj.get_role() in SKIP_ROLES:
        return
    budget["nodes"] -= 1
    text = ""
    if obj.get_text_iface():
        text = Atspi.Text.get_text(obj, 0, min(Atspi.Text.get_character_count(obj), budget["chars"]))
    # Rich text lists a paragraph and then its pieces again. Keep the paragraph.
    if text.replace(OBJ, "").strip() and text not in outer:
        out.append((obj, text))
        budget["chars"] -= len(text)
    if not text or OBJ in text:
        for i in range(min(obj.get_child_count(), MAX_NODES)):
            child = obj.get_child_at_index(i)
            if child:
                collect(child, out, budget, text)


def clear():
    global current, segments, generation
    if current is not None:
        current, segments = None, []
        generation += 1
        overlay.stop()
        send(type="clear")


def wake(window):
    """Ask a window for its attributes.

    Chrome and Electron apps publish the text of their pages only after an
    accessibility tool has asked for something like this.
    """
    app = window.get_application()
    if window.get_process_id() != OWN_PID and (app is None or app.get_name() not in blocked):
        window.get_attributes()


def children(obj):
    for i in range(obj.get_child_count()):
        try:
            child = obj.get_child_at_index(i)
        except GLib.Error:  # an app that hangs or has just quit
            continue
        if child:
            yield child


def wake_active():
    """The window in use was opened before this script started."""
    for app in children(Atspi.get_desktop(0)):
        try:
            for window in children(app):
                if has(window, Atspi.StateType.ACTIVE):
                    wake(window)
        except GLib.Error:
            pass


def list_apps():
    """Name and process of every app that accessibility tools can see."""
    found = []
    for app in children(Atspi.get_desktop(0)):
        try:
            found.append([app.get_name() or "", app.get_process_id()])
        except GLib.Error:
            pass
    return found


def scan():
    global timer, segments, generation
    timer = 0
    if current is None:
        return False
    try:
        if not has(current, Atspi.StateType.FOCUSED):
            clear()
            return False
        found = []
        collect(current, found, {"nodes": MAX_NODES, "chars": MAX_CHARS})
        segments = found
        generation += 1
        app = current.get_application()
        send(type="text", gen=generation, app=(app.get_name() if app else "") or "", segments=[t for _, t in found])
    except GLib.Error:
        clear()
    return False


def schedule():
    global timer
    if timer:
        GLib.source_remove(timer)
    timer = GLib.timeout_add(DELAY_MS, scan)


def on_event(event):
    global current
    try:
        src = event.source
        if src is None:
            return
        if event.type.startswith("object:state-changed:focused"):
            if not event.detail1:
                return
            root = editable_root(src)
            if root is None:
                if src.get_process_id() != OWN_PID:
                    clear()
                return
            current = root
            schedule()
        elif event.type.startswith("object:text-changed"):
            k = key(src)
            if k in ignored:
                return
            root = editable_root(src)
            if root is None:
                if not has(src, Atspi.StateType.EDITABLE):
                    if len(ignored) > 5000:
                        ignored.clear()
                    ignored.add(k)
                return
            current = root
            overlay.changed(src)
            schedule()
        elif event.type.startswith(("window:activate", "window:create")):
            wake(src)
        elif event.type.startswith("window:deactivate"):
            clear()
    except GLib.Error:
        pass


def units_to_chars(text, units):
    """JavaScript counts UTF-16 units; AT-SPI counts characters."""
    return len(text.encode("utf-16-le")[: units * 2].decode("utf-16-le", "ignore"))


def full_text(obj):
    return Atspi.Text.get_text(obj, 0, Atspi.Text.get_character_count(obj))


def fix(cmd):
    """Replace a word directly, or select it so that the user can paste."""
    item = overlay.find(cmd["index"]) if cmd["gen"] == overlay.gen else None
    if item is None:
        return "stale"
    obj, start, end = item.part.obj, item.start, item.end
    old, new = item.part.text[start:end], cmd["text"]
    text = full_text(obj)
    if text[start:end] != old:
        schedule()
        return "stale"
    caret = Atspi.Text.get_caret_offset(obj)
    if caret >= end:
        caret += len(new) - len(old)
    if obj.get_editable_text_iface():
        try:
            Atspi.EditableText.delete_text(obj, start, end)
            if new:
                Atspi.EditableText.insert_text(obj, start, new, len(new.encode()))
        except GLib.Error:
            pass
        if wait_for(obj, text[:start] + new + text[end:]):
            # Put the cursor back where the user was writing.
            Atspi.Text.set_caret_offset(obj, max(0, caret))
            schedule()
            return "done"
        if Atspi.Text.get_text(obj, start, end) != old:
            schedule()
            return "failed"
    if Atspi.Text.get_n_selections(obj) > 0:
        selected = Atspi.Text.set_selection(obj, 0, start, end)
    else:
        selected = Atspi.Text.add_selection(obj, start, end)
    if not selected:
        return "failed"
    pasting.update(obj=obj, want=text[:start] + new + text[end:], caret=caret, start=start, end=end)
    return "selected"


pasting = {}


def wait_for(obj, want, tries=8):
    """Some apps apply an edit a moment after they accept it."""
    for _ in range(tries):
        if full_text(obj) == want:
            return True
        time.sleep(0.04)
    return False


def press(key, text):
    """Finish a replacement with a key press, when the desktop allows it."""
    if not pasting:
        return "failed"
    obj, want, caret = pasting["obj"], pasting["want"], pasting["caret"]
    wanted = (pasting["start"], pasting["end"])
    pasting.clear()
    for _ in range(10):  # apps report a new selection a moment later
        span = Atspi.Text.get_selection(obj, 0)
        ready = (span.start_offset, span.end_offset) == wanted
        if ready:
            break
        time.sleep(0.04)
    # Never send keys unless the exact word is still selected in the focused field.
    if current is None or not ready or not has(current, Atspi.StateType.FOCUSED) or not overlay.press(key, text):
        return "failed"
    if not wait_for(obj, want, 15):
        return "failed"
    Atspi.Text.set_caret_offset(obj, max(0, caret))
    schedule()
    return "done"


class Part:
    """A piece of text that has mistakes in it."""

    def __init__(self, obj, text):
        self.obj, self.text = obj, text


class Item:
    """A mistake. The index is its number in the list of the app."""

    def __init__(self, index, part, start, end):
        self.index, self.part, self.start, self.end = index, part, start, end


def moved(old, new, spans):
    """Where words are after an edit. None for a word that the edit touched."""
    limit = min(len(old), len(new))
    head = len(os.path.commonprefix([old, new]))
    tail = min(len(os.path.commonprefix([old[::-1], new[::-1]])), limit - head)
    shift = len(new) - len(old)

    def joined(text, start, end):
        return text[max(0, start - 1):start].isalnum(), text[end:end + 1].isalnum()

    out = []
    for start, end in spans:
        if end <= head:
            to = (start, end)
        elif start >= len(old) - tail:
            to = (start + shift, end + shift)
        else:
            to = None
        out.append(to if to and joined(new, *to) == joined(old, start, end) else None)
    return out


class Overlay:
    """Finds out where the mistakes are on the screen.

    On X11 an app knows its own position. On Wayland only the desktop does, so
    the GrammaOnLinux extension for GNOME Shell reports window positions, draws
    the underlines and sends the keys. Without it there are no underlines.
    """
    NAME, PATH = "io.github.grammaonlinux.Shell", "/io/github/grammaonlinux/Shell"

    def __init__(self):
        self.bus = None
        self.items = []     # sorted by position
        self.parts = {}     # key of the object -> Part
        self.dirty = set()  # keys of parts that were edited
        self.gen = 0        # the scan that the items belong to
        self.sent = None
        self.timer = 0
        self.edit_timer = 0
        self.fast_until = 0
        self.why = ""       # reason for missing underlines
        self.wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))

    def connect(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.signal_subscribe(self.NAME, self.NAME, "Hover", self.PATH, None, Gio.DBusSignalFlags.NONE, self.on_hover)

    def on_hover(self, _bus, _sender, _path, _iface, _name, params):
        index, x, y = params.unpack()
        send(type="hover", gen=self.gen, index=index, x=x, y=y)

    def shell(self, method, *args):
        if self.bus is None:
            return None
        try:
            params = GLib.Variant("(" + "s" * len(args) + ")", args) if args else None
            out = self.bus.call_sync(self.NAME, self.PATH, self.NAME, method, params, None,
                                     Gio.DBusCallFlags.NO_AUTO_START, 500, None).unpack()
            return out[0] if out else ""
        except GLib.Error:
            return None

    def stop(self):
        self.items, self.parts, self.sent = [], {}, None
        self.dirty.clear()
        for timer in (self.timer, self.edit_timer):
            if timer:
                GLib.source_remove(timer)
        self.timer = self.edit_timer = 0
        if self.wayland:
            self.shell("Show", "[]")

    def probe(self):
        """Whether the GNOME extension answers: "ok" or the error."""
        if not self.wayland:
            return "ok"
        try:
            self.bus.call_sync(self.NAME, self.PATH, self.NAME, "GetWindow", None, None, Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
            return "ok"
        except GLib.Error as err:
            return Gio.DBusError.get_remote_error(err) or err.message

    def watch(self, items):
        """Start to follow the mistakes found in the last scan."""
        self.sent, self.gen = None, generation
        self.items, self.parts = [], {}
        parts = [Part(obj, text) for obj, text in segments]
        for index, (segment, start, end) in enumerate(items):
            if 0 <= segment < len(parts):
                part = parts[segment]
                self.items.append((segment, Item(index, part, units_to_chars(part.text, start), units_to_chars(part.text, end))))
                self.parts[key(part.obj)] = part
        # Chromium does not know where words are until it has been asked once.
        self.fast_until = time.monotonic() + 0.5
        self.items = [i for _, i in sorted(self.items, key=lambda q: (q[0], q[1].start))]
        self.run()

    def run(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.tick():
            # Follow a scrolling or moving window more closely.
            self.timer = GLib.timeout_add(100 if time.monotonic() < self.fast_until else 350, self.again)

    def again(self):
        self.timer = 0
        self.run()
        return False

    def find(self, index):
        return next((i for i in self.items if i.index == index), None)

    def changed(self, obj):
        """The user is typing. Move the underlines along until the next scan."""
        if not self.items:
            return
        try:
            for _ in range(4):
                if obj is None or key(obj) in self.parts:
                    break
                obj = obj.get_parent()
        except GLib.Error:
            obj = None
        known = obj is not None and key(obj) in self.parts
        self.dirty.update([key(obj)] if known else self.parts)
        if not self.edit_timer:
            self.edit_timer = GLib.timeout_add(30, self.follow)

    def follow(self):
        self.edit_timer = 0
        for k in self.dirty & set(self.parts):
            part = self.parts[k]
            mine = [i for i in self.items if i.part is part]
            try:
                new = full_text(part.obj)
            except GLib.Error:  # the paragraph is gone
                new = ""
            if new == part.text:
                continue
            for item, to in zip(mine, moved(part.text, new, [(i.start, i.end) for i in mine])):
                if to is None:
                    self.items.remove(item)
                else:
                    item.start, item.end = to
            part.text = new
        self.dirty.clear()
        self.run()
        return False

    def tick(self):
        if current is None:
            return False
        began = time.monotonic()
        try:
            if not has(current, Atspi.StateType.FOCUSED):
                raise GLib.Error("focus moved")
            state = self.measure()
        except GLib.Error:
            clear()
            return False
        if self.wayland:
            # Sent every time, because the desktop drops them on focus changes.
            self.shell("Show", json.dumps(state["rects"]))
        if state != self.sent:
            now = time.monotonic()
            if self.sent and now - began < 0.05:
                self.fast_until = now + 1
            self.sent = state
            send(type="place", gen=self.gen, why=self.why, **state)
        return True

    def in_view(self, coord, clip):
        """Yield the mistakes to underline: all, or the visible ones in a long text."""
        if len(self.items) <= MAX_LINES or not clip:
            yield from self.items[:MAX_LINES]
            return
        low, high = 0, len(self.items)
        while low < high:
            middle = (low + high) // 2
            place = height_of(self.items[middle], coord)
            if place and place[1] < clip[1]:
                low = middle + 1
            else:
                high = middle
        for item in self.items[low:low + MAX_LINES]:
            place = height_of(item, coord)
            if place and place[0] > clip[3]:
                return
            yield item

    def measure(self):
        """Return rectangles in screen units, with the size of the screen."""
        frame = current
        for _ in range(60):
            parent = frame.get_parent()
            if parent is None or parent.get_role() == Atspi.Role.APPLICATION:
                break
            frame = parent
        nothing = {"rects": [], "window": None, "field": None, "screen": None, "underlines": False}
        self.why = ""
        if self.wayland:
            info = json.loads(self.shell("GetWindow") or "null")
            if not info:
                self.why = "GNOME did not tell which window is active"
                return nothing
            if info["pid"] != current.get_process_id():
                self.why = f"the active window belongs to process {info['pid']}, the text to {current.get_process_id()}"
                return nothing
            coord = Atspi.CoordType.WINDOW
            size = Atspi.Component.get_extents(frame, coord)
            if size.width <= 0:
                self.why = "the app does not tell the size of its window"
                return nothing
            # Apps count from their frame, or from the shadow around it.
            whole, inner = info["buffer"], info["frame"]
            base = whole if abs(size.width - whole[2]) < abs(size.width - inner[2]) else inner
            scale = base[2] / size.width
            dx, dy, screen, window = base[0], base[1], info["screen"], inner
        else:
            coord = Atspi.CoordType.SCREEN
            size = Atspi.Component.get_extents(frame, coord)
            if size.width <= 0:
                return nothing
            scale, dx, dy, screen = 1, 0, 0, None
            # GTK 4 does not know its position and reports zero.
            window = [size.x, size.y, size.width, size.height] if size.x or size.y else None

        clip = None
        box = current
        for _ in range(4):  # a scrolled field can report its full height
            if box is None or not box.get_component_iface():
                break
            e = Atspi.Component.get_extents(box, coord)
            if e.width > 0 and e.height > 0:
                area = (e.x, e.y, e.x + e.width, e.y + e.height)
                clip = area if clip is None else (max(clip[0], area[0]), max(clip[1], area[1]), min(clip[2], area[2]), min(clip[3], area[3]))
            box = box.get_parent()

        def to_screen(x, y, w, h):
            return [round(v) for v in (dx + x * scale, dy + y * scale, w * scale, h * scale)]

        # LibreOffice focuses one paragraph, which is not a field of its own.
        field = None
        if clip and window and clip[2] > clip[0] and clip[3] > clip[1] and current.get_role() != Atspi.Role.PARAGRAPH:
            field = to_screen(clip[0], clip[1], clip[2] - clip[0], clip[3] - clip[1])
        rects = []
        for item in self.in_view(coord, clip):
            try:
                boxes = word_boxes(item.part.obj, item.start, item.end, coord)
            except GLib.Error:  # this app cannot tell where its text is
                boxes = []
            for x, y, w, h in boxes:
                if clip and (x + w / 2 < clip[0] or x + w / 2 > clip[2] or y + h / 2 < clip[1] or y + h > clip[3] + 4):
                    continue
                rects.append([item.index, *to_screen(x, y, w, h)])
        if self.items and not rects:
            self.why = "the app does not tell where the words are, or they are out of view"
        return {"rects": rects, "window": window, "field": field, "screen": screen, "underlines": bool(rects) or not self.items}

    def press(self, key, text):
        if self.wayland:
            return self.shell("Press", key, text) == "ok"
        return x11_press(key)


def x11_press(key):
    """Press Shift+Insert or Delete. Both work in every keyboard layout."""
    codes = {"paste": (50, 118), "delete": (119,)}[key]
    try:
        x11, xtst = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXtst.so.6")
    except OSError:
        return False
    x11.XOpenDisplay.restype = ctypes.c_void_p
    display = ctypes.c_void_p(x11.XOpenDisplay(None))
    if not display:
        return False
    for code, down in [(c, 1) for c in codes] + [(c, 0) for c in reversed(codes)]:
        xtst.XTestFakeKeyEvent(display, code, down, ctypes.c_ulong(0))
    x11.XSync(display, 0)
    x11.XCloseDisplay(display)
    return True


def height_of(item, coord):
    """Top and bottom of a word, also when it is scrolled out of view."""
    obj = item.part.obj
    try:
        target = Atspi.Component.get_extents(obj, coord)
        for system in (Atspi.CoordType.SCREEN, Atspi.CoordType.WINDOW):
            home = Atspi.Component.get_extents(obj, system)
            e = Atspi.Text.get_character_extents(obj, item.start, system)
            if e.height > 0 and home.x - 4 <= e.x <= home.x + home.width + 4:
                top = e.y + target.y - home.y
                return top, top + e.height
    except GLib.Error:
        pass
    return None


def word_boxes(obj, start, end, coord):
    """One box for each line that the word is on.

    Apps disagree about where text coordinates start. The right system is the
    one in which the word lies inside its own paragraph.
    """
    if end <= start:
        return []
    target = Atspi.Component.get_extents(obj, coord)
    for system in (Atspi.CoordType.SCREEN, Atspi.CoordType.WINDOW):
        home = Atspi.Component.get_extents(obj, system)
        e = Atspi.Text.get_character_extents(obj, start, system)
        if e.height > 0 and home.x - 4 <= e.x <= home.x + home.width + 4 and home.y - 4 <= e.y <= home.y + home.height + 4:
            break
    else:
        return []
    dx, dy = target.x - home.x, target.y - home.y

    def char(i):
        e = Atspi.Text.get_character_extents(obj, i, system)
        return e.x + dx, e.y + dy, e.width, e.height

    first, last = char(start), char(end - 1)
    if first[3] <= 0 or last[3] <= 0:
        return []
    if abs(first[1] - last[1]) < first[3] / 2:
        left, right = min(first[0], last[0]), max(first[0] + first[2], last[0] + last[2])
        return [(left, first[1], max(right - left, 4), first[3])]
    lines = []
    for i in range(start, min(end, start + 120)):
        x, y, w, h = char(i)
        if h <= 0:
            continue
        if lines and abs(lines[-1][1] - y) < h / 2:
            lines[-1][2] = max(lines[-1][2], x + w - lines[-1][0])
        else:
            lines.append([x, y, w, h])
    return [tuple(line) for line in lines]


overlay = Overlay()


def on_stdin(channel, condition):
    line = channel.readline()
    if not line:
        Atspi.event_quit()
        return False
    try:
        cmd = json.loads(line)
        if cmd["type"] == "watch":
            if cmd["gen"] == generation:
                overlay.watch(cmd["items"])
            return True
        if cmd["type"] == "unwatch":
            overlay.stop()
            return True
        if cmd["type"] == "blocked":
            blocked.clear()
            blocked.update(cmd["apps"])
            wake_active()
            return True
        if cmd["type"] == "apps":
            send(type="apps", id=cmd["id"], apps=list_apps(), shell=overlay.probe())
            return True
        try:
            result = fix(cmd) if cmd["type"] == "fix" else press(cmd["key"], cmd.get("text", ""))
        except GLib.Error:
            result = "failed"
        send(type="fixed" if cmd["type"] == "fix" else "pressed", id=cmd["id"], result=result, wayland=overlay.wayland)
    except Exception as err:  # a bad command must not stop this loop
        print(f"Ignored command: {err}", file=sys.stderr)
    return True


def enable_accessibility():
    """Ask apps to publish their text. Most toolkits look at this flag.

    Returns whether it was on already. If not, apps that are open now may have
    to be restarted.
    """
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    args = GLib.Variant("(ss)", ("org.a11y.Status", "IsEnabled"))
    before = bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Get",
                           args, None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
    bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                  GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", True))),
                  None, Gio.DBusCallFlags.NONE, 3000, None)
    return before


def main():
    was_on = True
    try:
        was_on = enable_accessibility()
    except GLib.Error as err:
        print(f"Could not enable accessibility: {err.message}", file=sys.stderr)
    Atspi.init()
    overlay.connect()
    Atspi.set_timeout(800, 3000)
    listener = Atspi.EventListener.new(on_event)
    for name in ("object:text-changed", "object:state-changed:focused",
                 "window:activate", "window:create", "window:deactivate"):
        listener.register(name)
    GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, on_stdin)
    send(type="ready", was_on=was_on)
    Atspi.event_main()


if __name__ == "__main__":
    main()
