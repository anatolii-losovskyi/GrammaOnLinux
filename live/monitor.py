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
SKIP_ROLES = {Atspi.Role.PASSWORD_TEXT, Atspi.Role.TERMINAL}
OWN_PID = os.getppid()

current = None     # editable root being watched
segments = []      # [(accessible, text)] from the last scan
generation = 0
timer = 0
ignored = set()    # objects known not to be editable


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
        overlay.watch([])
        send(type="clear")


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
            schedule()
        elif event.type.startswith("window:deactivate"):
            clear()
    except GLib.Error:
        pass


def units_to_chars(text, units):
    """JavaScript counts UTF-16 units; AT-SPI counts characters."""
    return len(text.encode("utf-16-le")[: units * 2].decode("utf-16-le", "ignore"))


def fix(cmd):
    """Replace a word directly, or select it so that the user can paste."""
    if cmd["gen"] != generation or not 0 <= cmd["segment"] < len(segments):
        return "stale"
    obj, text = segments[cmd["segment"]]
    start = units_to_chars(text, cmd["start"])
    end = units_to_chars(text, cmd["end"])
    old, new = text[start:end], cmd["text"]
    if Atspi.Text.get_text(obj, start, end) != old:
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
        if Atspi.Text.get_text(obj, 0, Atspi.Text.get_character_count(obj)) == want:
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


class Overlay:
    """Finds out where the mistakes are on the screen.

    On X11 an app knows its own position. On Wayland only the desktop does, so
    the GrammaOnLinux extension for GNOME Shell reports window positions, draws
    the underlines and sends the keys. Without it there are no underlines.
    """
    NAME, PATH = "io.github.grammaonlinux.Shell", "/io/github/grammaonlinux/Shell"

    def __init__(self):
        self.bus = None
        self.items = []
        self.sent = None
        self.timer = 0
        self.wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))

    def connect(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.signal_subscribe(self.NAME, self.NAME, "Hover", self.PATH, None, Gio.DBusSignalFlags.NONE, self.on_hover)

    def on_hover(self, _bus, _sender, _path, _iface, _name, params):
        index, x, y = params.unpack()
        send(type="hover", gen=generation, index=index, x=x, y=y)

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

    def watch(self, items):
        self.items = items
        self.sent = None
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if current is None:
            if self.wayland:
                self.shell("Show", "[]")
            return
        self.tick()
        self.timer = GLib.timeout_add(350, self.tick)

    def tick(self):
        if current is None:
            self.timer = 0
            return False
        try:
            if not has(current, Atspi.StateType.FOCUSED):
                raise GLib.Error("focus moved")
            state = self.measure()
        except GLib.Error:
            self.timer = 0
            clear()
            return False
        if self.wayland and state["screen"]:
            # Sent every time, because the desktop drops them on focus changes.
            self.shell("Show", json.dumps(state["rects"]))
        if state != self.sent:
            self.sent = state
            send(type="place", gen=generation, **state)
        return True

    def measure(self):
        """Return rectangles in screen units, with the size of the screen."""
        frame = current
        for _ in range(60):
            parent = frame.get_parent()
            if parent is None or parent.get_role() == Atspi.Role.APPLICATION:
                break
            frame = parent
        nothing = {"rects": [], "window": None, "screen": None, "underlines": False}
        if self.wayland:
            info = json.loads(self.shell("GetWindow") or "null")
            if not info or info["pid"] != current.get_process_id():
                return nothing
            coord = Atspi.CoordType.WINDOW
            size = Atspi.Component.get_extents(frame, coord)
            if size.width <= 0:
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
        rects = []
        for index, (segment, start, end) in enumerate(self.items[:60]):
            if not 0 <= segment < len(segments):
                continue
            obj, text = segments[segment]
            try:
                boxes = word_boxes(obj, units_to_chars(text, start), units_to_chars(text, end), coord)
            except GLib.Error:  # this app cannot tell where its text is
                boxes = []
            for x, y, w, h in boxes:
                if clip and (x + w / 2 < clip[0] or x + w / 2 > clip[2] or y + h / 2 < clip[1] or y + h > clip[3] + 4):
                    continue
                rects.append([index, *(round(v) for v in (dx + x * scale, dy + y * scale, w * scale, h * scale))])
        return {"rects": rects, "window": window, "screen": screen, "underlines": bool(rects) or not self.items}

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
        try:
            result = fix(cmd) if cmd["type"] == "fix" else press(cmd["key"], cmd.get("text", ""))
        except GLib.Error:
            result = "failed"
        send(type="fixed" if cmd["type"] == "fix" else "pressed", id=cmd["id"], result=result, wayland=overlay.wayland)
    except Exception as err:  # a bad command must not stop this loop
        print(f"Ignored command: {err}", file=sys.stderr)
    return True


def enable_accessibility():
    """Ask apps to publish their text. Most toolkits look at this flag."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                  GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", True))),
                  None, Gio.DBusCallFlags.NONE, 3000, None)


def main():
    try:
        enable_accessibility()
    except GLib.Error as err:
        print(f"Could not enable accessibility: {err.message}", file=sys.stderr)
    Atspi.init()
    overlay.connect()
    Atspi.set_timeout(800, 3000)
    listener = Atspi.EventListener.new(on_event)
    for name in ("object:text-changed", "object:state-changed:focused", "window:deactivate"):
        listener.register(name)
    GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, on_stdin)
    send(type="ready")
    Atspi.event_main()


if __name__ == "__main__":
    main()
