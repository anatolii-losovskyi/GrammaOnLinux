"""Follows the focused text field through AT-SPI, the Linux accessibility interface.

Knows what the field says, where its words are, and how to replace one. Password
fields and terminals are never read.
"""
import os
import time

import gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi, Gio, GLib  # noqa: E402

NO_POSITIONS = "the app does not tell where its words are"
OBJ = "\ufffc"     # stands for an embedded child, such as a link
DELAY_MS = 450     # pause in typing before a check
MAX_CHARS = 20000
MAX_NODES = 300
MAX_LINES = 60     # underlines shown at once
SKIP_ROLES = {Atspi.Role.PASSWORD_TEXT, Atspi.Role.TERMINAL}
EVENTS = ("object:text-changed", "object:state-changed:focused", "window:activate", "window:create", "window:deactivate")
# Our own window may be read, because it has a field to try things in.
OWN_PID = os.getpid()


def key(obj):
    return (obj.app.bus_name if obj.app else "", obj.path)


def has(obj, state):
    return obj.get_state_set().contains(state)


def full_text(obj):
    return Atspi.Text.get_text(obj, 0, Atspi.Text.get_character_count(obj))


def app_name(obj):
    app = obj.get_application()
    return (app.get_name() if app else "") or ""


def children(obj):
    for i in range(obj.get_child_count()):
        try:
            child = obj.get_child_at_index(i)
        except GLib.Error:  # an app that hangs or has just quit
            continue
        if child:
            yield child


def editable_root(obj):
    """The focused editable object that holds obj, or None.

    In a web page this is the whole input box. In LibreOffice it is one
    paragraph, although the document around it is editable as well.
    """
    if obj.get_role() in SKIP_ROLES or not has(obj, Atspi.StateType.EDITABLE):
        return None
    for _ in range(40):
        if has(obj, Atspi.StateType.FOCUSED):
            return obj
        obj = obj.get_parent()
        if obj is None or not has(obj, Atspi.StateType.EDITABLE):
            break
    return None


def collect(obj, out, budget, outer=""):
    """Add (object, text) for every paragraph in obj."""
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


def wide(text):
    """How many characters take two places in UTF-16, such as emoji."""
    return sum(c > "\uffff" for c in text)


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


class Part:
    """A paragraph that has mistakes in it."""

    def __init__(self, obj, text):
        self.obj, self.text = obj, text


class Item:
    """A mistake. The index is its number in the list that the caller gave."""

    def __init__(self, index, part, start, end):
        self.index, self.part, self.start, self.end = index, part, start, end


class Reader:
    """Calls on_text(gen, app, texts), on_place(gen, place) and on_clear().

    window() must return the active window as the desktop sees it, or None on
    X11, where apps know their own position.
    """

    def __init__(self, on_text, on_place, on_clear, is_blocked, window=None):
        self.on_text, self.on_place, self.on_clear = on_text, on_place, on_clear
        self.is_blocked, self.window = is_blocked, window
        self.current = None      # the editable object being followed
        self.segments = []       # [(object, text)] from the last scan
        self.scan_gen = 0
        self.scan_timer = 0
        self.not_editable = set()
        self.items = []          # sorted by position
        self.parts = {}          # key of the object -> Part
        self.dirty = set()       # keys of parts that were edited
        self.gen = 0             # the scan that the items belong to
        self.sent = None
        self.timer = 0
        self.edit_timer = 0
        self.fast_until = 0
        self.why = ""            # reason for missing underlines
        self.details = {}        # numbers for the report, never text
        self.listener = None

    # ---------- start and stop ----------

    def start(self):
        if self.listener:
            return
        Atspi.init()
        Atspi.set_timeout(800, 3000)
        self.listener = Atspi.EventListener.new(self.on_event)
        for name in EVENTS:
            self.listener.register(name)
        GLib.timeout_add(300, self.wake_active)

    def stop(self):
        if self.listener:
            for name in EVENTS:
                self.listener.deregister(name)
            self.listener = None
        self.clear()

    def apps(self):
        """Name and process of every app that can be read."""
        found = []
        for app in children(Atspi.get_desktop(0)):
            try:
                found.append((app.get_name() or "", app.get_process_id()))
            except GLib.Error:
                pass
        return found

    def wake(self, window):
        """Ask a window for its attributes.

        Chrome and Electron apps publish the text of their pages only after an
        accessibility tool has asked for something like this.
        """
        if window.get_process_id() != OWN_PID and not self.is_blocked(app_name(window)):
            window.get_attributes()

    def wake_active(self):
        """The window in use was opened before this program started."""
        for app in children(Atspi.get_desktop(0)):
            try:
                if app.get_process_id() == OWN_PID:
                    continue
                for window in children(app):
                    if has(window, Atspi.StateType.ACTIVE):
                        self.wake(window)
            except GLib.Error:
                pass
        return False

    # ---------- reading ----------

    def on_event(self, event):
        try:
            src, kind = event.source, event.type
            if src is None or not self.listener:
                return
            if kind.startswith("object:state-changed:focused"):
                if not event.detail1 or src.get_process_id() == OWN_PID:
                    return
                root = editable_root(src)
                if root is None:
                    self.clear()
                    return
                self.not_editable.clear()  # a field can become editable later
                self.current = root
                self.schedule()
            elif kind.startswith("object:text-changed"):
                k = key(src)
                if k in self.not_editable:
                    return
                root = editable_root(src)
                if root is None:
                    if not has(src, Atspi.StateType.EDITABLE):
                        if len(self.not_editable) > 5000:
                            self.not_editable.clear()
                        self.not_editable.add(k)
                    return
                self.current = root
                self.changed(src)
                self.schedule()
            elif kind.startswith(("window:activate", "window:create")):
                self.wake(src)
            elif kind.startswith("window:deactivate") and self.current is not None and key(src)[0] == key(self.current)[0]:
                # Only the app in use, because events of two apps can arrive in any order.
                self.clear()
        except GLib.Error:
            pass

    def schedule(self, delay=DELAY_MS):
        if self.scan_timer:
            GLib.source_remove(self.scan_timer)
        self.scan_timer = GLib.timeout_add(delay, self.scan)

    def scan(self):
        self.scan_timer = 0
        if self.current is None:
            return False
        try:
            if not has(self.current, Atspi.StateType.FOCUSED):
                self.clear()
                return False
            found = []
            collect(self.current, found, {"nodes": MAX_NODES, "chars": MAX_CHARS})
            self.segments = found
            self.scan_gen += 1
            self.on_text(self.scan_gen, app_name(self.current), [text for _, text in found])
        except GLib.Error:
            self.clear()
        return False

    def clear(self):
        if self.current is not None:
            self.current, self.segments = None, []
            self.scan_gen += 1
            self.unwatch()
            self.on_clear()

    # ---------- following the mistakes ----------

    def unwatch(self):
        self.items, self.parts, self.sent = [], {}, None
        self.dirty.clear()
        for timer in (self.timer, self.edit_timer):
            if timer:
                GLib.source_remove(timer)
        self.timer = self.edit_timer = 0

    def watch(self, gen, places):
        """Follow mistakes given as (segment, start, end). Returns False if the text is old."""
        if gen != self.scan_gen or self.current is None:
            return False
        self.unwatch()
        self.gen = gen
        parts = [Part(obj, text) for obj, text in self.segments]
        self.items = [Item(i, parts[segment], start, end) for i, (segment, start, end) in enumerate(places)]
        self.parts = {key(i.part.obj): i.part for i in self.items}
        # Chromium does not know where words are until it has been asked once.
        self.fast_until = time.monotonic() + 0.5
        self.run()
        return True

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
        if self.current is None:
            return False
        began = time.monotonic()
        try:
            if not has(self.current, Atspi.StateType.FOCUSED):
                raise GLib.Error("focus moved")
            place = self.measure()
        except GLib.Error:
            self.clear()
            return False
        if place != self.sent:
            now = time.monotonic()
            if self.sent and now - began < 0.05:
                self.fast_until = now + 1
            self.sent = place
        self.on_place(self.gen, place)
        return self.current is not None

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
        """Rectangles of the mistakes, the window and the field, in screen units."""
        frame = self.current
        for _ in range(60):
            parent = frame.get_parent()
            if parent is None or parent.get_role() == Atspi.Role.APPLICATION:
                break
            frame = parent
        nothing = {"rects": [], "window": None, "field": None}
        self.why = ""
        if self.window:
            info = self.window()
            if not info:
                self.why = "the desktop did not tell where the window is"
                return nothing
            coord = Atspi.CoordType.WINDOW
            size = Atspi.Component.get_extents(frame, coord)
            pid = self.current.get_process_id()
            self.details = {"window_pid": info["pid"], "text_pid": pid, "frame": info["frame"], "buffer": info["buffer"],
                            "app_size": [size.width, size.height], "app_origin": [size.x, size.y], "screen": info["screen"]}
            # Sandboxed apps report another process, so ask also if the window is active.
            if info["pid"] != pid and not has(frame, Atspi.StateType.ACTIVE):
                self.why = f"another window is active (process {info['pid']}, text in {pid})"
                return nothing
            if size.width <= 0:
                self.why = "the app does not tell the size of its window"
                return nothing
            # Apps count from their frame, or from the shadow around it.
            whole, inner = info["buffer"], info["frame"]
            base = whole if abs(size.width - whole[2]) < abs(size.width - inner[2]) else inner
            scale = base[2] / size.width
            dx, dy, window = base[0], base[1], inner
        else:
            coord = Atspi.CoordType.SCREEN
            size = Atspi.Component.get_extents(frame, coord)
            self.details = {"app_size": [size.width, size.height], "app_origin": [size.x, size.y]}
            if size.width <= 0:
                self.why = "the app does not tell the size of its window"
                return nothing
            scale, dx, dy = 1, 0, 0
            # GTK 4 does not know its position and reports zero.
            window = [size.x, size.y, size.width, size.height] if size.x or size.y else None

        def to_screen(x, y, w, h):
            return [round(v) for v in (dx + x * scale, dy + y * scale, w * scale, h * scale)]

        clip = None
        box = self.current
        for _ in range(4):  # a scrolled field can report its full height
            if box is None or not box.get_component_iface():
                break
            e = Atspi.Component.get_extents(box, coord)
            if e.width > 0 and e.height > 0:
                area = (e.x, e.y, e.x + e.width, e.y + e.height)
                clip = area if clip is None else (max(clip[0], area[0]), max(clip[1], area[1]), min(clip[2], area[2]), min(clip[3], area[3]))
            box = box.get_parent()
        # LibreOffice focuses one paragraph, which is not a field of its own.
        field = None
        if clip and window and clip[2] > clip[0] and clip[3] > clip[1] and self.current.get_role() != Atspi.Role.PARAGRAPH:
            field = to_screen(clip[0], clip[1], clip[2] - clip[0], clip[3] - clip[1])
        rects = []
        known = False
        for item in self.in_view(coord, clip):
            try:
                boxes = word_boxes(item.part.obj, item.start, item.end, coord)
            except GLib.Error:  # this app cannot tell where its text is
                boxes = []
            known = known or bool(boxes)
            for x, y, w, h in boxes:
                if clip and (x + w / 2 < clip[0] or x + w / 2 > clip[2] or y + h / 2 < clip[1] or y + h > clip[3] + 4):
                    continue
                rects.append([item.index, *to_screen(x, y, w, h)])
        if self.items and not known:
            self.why = NO_POSITIONS
        return {"rects": rects, "window": window, "field": field}

    # ---------- replacing a word ----------

    def fix(self, gen, index, new, press):
        """Replace a mistake. A coroutine: yields pauses in ms, returns how it went.

        Edits the text directly, or selects the word and lets press(kind, text)
        paste over it. press returns whether the keys were sent.
        """
        item = next((i for i in self.items if i.index == index), None) if gen == self.gen else None
        if item is None:
            return "stale"
        obj, start, end = item.part.obj, item.start, item.end
        old, text = item.part.text[start:end], full_text(obj)
        if text[start:end] != old:
            self.schedule()
            return "stale"
        want = text[:start] + new + text[end:]
        caret = Atspi.Text.get_caret_offset(obj)
        if caret >= end:
            caret += len(new) - len(old)

        def arrived(tries):
            """Some apps apply an edit a moment after they accept it."""
            for _ in range(tries):
                if full_text(obj) == want:
                    return True
                yield 40
            return False

        def finish():
            Atspi.Text.set_caret_offset(obj, max(0, caret))
            self.schedule(50)
            return "done"

        if obj.get_editable_text_iface():
            if Atspi.Text.get_text(obj, start, end) != old:  # the app counts characters in another way
                return "failed"
            try:
                Atspi.EditableText.delete_text(obj, start, end)
                if new:
                    Atspi.EditableText.insert_text(obj, start, new, len(new.encode()))
            except GLib.Error:
                pass
            if (yield from arrived(8)):
                return finish()
            if Atspi.Text.get_text(obj, start, end) != old:
                self.schedule()
                return "failed"
        if Atspi.Text.get_n_selections(obj) > 0:
            selected = Atspi.Text.set_selection(obj, 0, start, end)
        else:
            selected = Atspi.Text.add_selection(obj, start, end)
        if not selected:
            return "failed"
        ready = False
        for _ in range(10):  # apps report a new selection a moment later
            span = Atspi.Text.get_selection(obj, 0)
            # Chromium reports a selection too low by one for each emoji before it.
            lag = start - span.start_offset
            ready = span.end_offset - span.start_offset == end - start and lag in (0, wide(text[:start]))
            if ready:
                break
            yield 40
        # Never send keys unless the exact word is still selected in the focused field.
        if self.current is None or not ready or not has(self.current, Atspi.StateType.FOCUSED):
            return "failed"
        if not press("paste" if new else "delete", new):
            return "selected"
        if (yield from arrived(20)):
            return finish()
        return "selected"


def spawn(coroutine, done):
    """Run a coroutine that yields pauses in milliseconds. done gets its result."""
    def step():
        try:
            pause = next(coroutine)
        except StopIteration as end:
            done(end.value)
        except GLib.Error:
            done("failed")
        else:
            GLib.timeout_add(pause, step)
        return False
    step()


# ---------- the accessibility switch of the desktop ----------

def a11y_status(name="IsEnabled", value=None):
    """Read or set a property of the accessibility bus."""
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    kind, args = ("Get", GLib.Variant("(ss)", ("org.a11y.Status", name))) if value is None else \
        ("Set", GLib.Variant("(ssv)", ("org.a11y.Status", name, GLib.Variant("b", value))))
    out = bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", kind, args, None, Gio.DBusCallFlags.NONE, 3000, None).unpack()
    return out[0] if out else None
