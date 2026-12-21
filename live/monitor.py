#!/usr/bin/python3
"""Watches the focused text field through AT-SPI, the Linux accessibility API.

Writes one JSON message per line to stdout and reads commands from stdin.
Text goes only to the GrammaLinux process that started this script. Password
fields and terminals are never read.
"""
import json
import os
import sys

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
    """Return the outermost editable ancestor, or None if this is off limits."""
    if obj.get_role() in SKIP_ROLES or not has(obj, Atspi.StateType.EDITABLE):
        return None
    if obj.get_process_id() == OWN_PID:
        return None
    root = obj
    for _ in range(40):
        parent = root.get_parent()
        if parent is None or not has(parent, Atspi.StateType.EDITABLE):
            break
        root = parent
    return root


def collect(obj, out, budget):
    if budget["nodes"] <= 0 or budget["chars"] <= 0 or obj.get_role() in SKIP_ROLES:
        return
    budget["nodes"] -= 1
    text = ""
    if obj.get_text_iface():
        text = Atspi.Text.get_text(obj, 0, min(Atspi.Text.get_character_count(obj), budget["chars"]))
    if text.replace(OBJ, "").strip():
        out.append((obj, text))
        budget["chars"] -= len(text)
    if not text or OBJ in text:
        for i in range(min(obj.get_child_count(), MAX_NODES)):
            child = obj.get_child_at_index(i)
            if child:
                collect(child, out, budget)


def clear():
    global current, segments, generation
    if current is not None:
        current, segments = None, []
        generation += 1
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
                if len(ignored) > 5000:
                    ignored.clear()
                ignored.add(k)
                return
            if has(root, Atspi.StateType.FOCUSED):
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
    if obj.get_editable_text_iface():
        caret = Atspi.Text.get_caret_offset(obj)
        try:
            Atspi.EditableText.delete_text(obj, start, end)
            if new:
                Atspi.EditableText.insert_text(obj, start, new, len(new.encode()))
            if Atspi.Text.get_text(obj, start, start + len(new)) == new and \
                    Atspi.Text.get_character_count(obj) == len(text) - len(old) + len(new):
                # Put the cursor back where the user was writing.
                if caret >= end:
                    caret += len(new) - len(old)
                Atspi.Text.set_caret_offset(obj, max(0, caret))
                schedule()
                return "done"
        except GLib.Error:
            pass
        if Atspi.Text.get_text(obj, start, end) != old:
            schedule()
            return "failed"
    if Atspi.Text.get_n_selections(obj) > 0 and Atspi.Text.set_selection(obj, 0, start, end):
        return "selected"
    return "selected" if Atspi.Text.add_selection(obj, start, end) else "failed"


def on_stdin(channel, condition):
    line = channel.readline()
    if not line:
        Atspi.event_quit()
        return False
    try:
        cmd = json.loads(line)
        try:
            result = fix(cmd)
        except GLib.Error:
            result = "failed"
        send(type="fixed", id=cmd["id"], result=result)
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
    Atspi.set_timeout(800, 3000)
    listener = Atspi.EventListener.new(on_event)
    for name in ("object:text-changed", "object:state-changed:focused", "window:deactivate"):
        listener.register(name)
    GLib.io_add_watch(sys.stdin, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, on_stdin)
    send(type="ready")
    Atspi.event_main()


if __name__ == "__main__":
    main()
