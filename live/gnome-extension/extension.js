import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { getInputSourceManager } from 'resource:///org/gnome/shell/ui/status/keyboard.js';

const NAME = 'io.github.grammaonlinux.Shell';
const PATH = '/io/github/grammaonlinux/Shell';
const IFACE = `<node><interface name="${NAME}">
  <method name="GetWindow"><arg type="s" direction="out"/></method>
  <method name="Show"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <method name="Press"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <signal name="Hover"><arg type="i"/><arg type="d"/><arg type="d"/></signal>
</interface></node>`;
// Kernel key codes for Ctrl+V and Delete.
const KEYS = { paste: [29, 47], delete: [111] };
// Layouts where the V key is somewhere else.
const OTHER_V = /dvorak|bepo|neo|workman/i;

// Only GrammaOnLinux's own helper may use this interface. It is a barrier, not
// a guarantee: a program that already runs as the same user can imitate it.
const HELPER = /\/live\/monitor\.py$/;
const PRESS_WINDOW = 5e6; // microseconds since the helper last reported

const box = (r) => [r.x, r.y, r.width, r.height];

export default class GrammaOnLinuxExtension extends Extension {
  enable() {
    this._rects = [];
    this._hovered = -1;
    this._helpers = new Map(); // sender -> true or false
    this._reported = 0;
    this._layer = new St.Widget({ reactive: false });
    Main.layoutManager.uiGroup.insert_child_above(this._layer, global.window_group);
    this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
    this._dbus.export(Gio.DBus.session, PATH);
    this._name = Gio.bus_own_name_on_connection(Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    // Old positions are wrong as soon as another window or the overview opens.
    this._focus = global.display.connect('notify::focus-window', () => this._clear());
    this._overview = Main.overview.connect('showing', () => this._clear());
  }

  disable() {
    this._clear();
    if (this._watch) Gio.bus_unwatch_name(this._watch);
    this._watch = 0;
    this._sender = null;
    this._helpers = null;
    if (this._later) GLib.source_remove(this._later);
    if (this._restore) GLib.source_remove(this._restore);
    this._later = this._restore = 0;
    global.display.disconnect(this._focus);
    Main.overview.disconnect(this._overview);
    Gio.bus_unown_name(this._name);
    this._dbus.unexport();
    this._dbus = null;
    this._layer.destroy();
    this._layer = null;
    this._keyboard = null;
  }

  // Run a method for the helper and refuse everyone else.
  _serve(invocation, method) {
    const sender = invocation.get_sender();
    const answer = () => {
      if (this._helpers?.get(sender)) invocation.return_value(new GLib.Variant('(s)', [method(sender)]));
      else invocation.return_dbus_error(`${NAME}.Denied`, 'Only GrammaOnLinux can use this');
    };
    if (this._helpers.has(sender)) { answer(); return; }
    Gio.DBus.session.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'GetConnectionUnixProcessID',
      new GLib.Variant('(s)', [sender]), new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 1000, null, (bus, result) => {
        let ok = false;
        try {
          const [pid] = bus.call_finish(result).deepUnpack();
          const [, bytes] = GLib.file_get_contents(`/proc/${pid}/cmdline`);
          const [program, script] = new TextDecoder().decode(bytes).split('\0');
          ok = /python[\d.]*$/.test(program) && HELPER.test(script ?? '');
        } catch { /* the caller is gone */ }
        if (this._helpers?.size > 100) this._helpers.clear();
        this._helpers?.set(sender, ok);
        answer();
      });
  }

  GetWindowAsync(_args, invocation) { this._serve(invocation, () => this._getWindow()); }
  ShowAsync([json], invocation) { this._serve(invocation, (sender) => this._show(json, sender)); }
  PressAsync([key, text], invocation) { this._serve(invocation, (sender) => this._pressKey(key, text, sender)); }

  _getWindow() {
    const win = global.display.focus_window;
    if (!win) return 'null';
    return JSON.stringify({
      pid: win.get_pid(),
      frame: box(win.get_frame_rect()),
      buffer: box(win.get_buffer_rect()),
      screen: [global.stage.width, global.stage.height],
    });
  }

  _show(json, sender) {
    this._reported = GLib.get_monotonic_time();
    if (sender !== this._sender) {
      // Remove the underlines if GrammaOnLinux quits or crashes.
      if (this._watch) Gio.bus_unwatch_name(this._watch);
      this._sender = sender;
      this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, sender, Gio.BusNameWatcherFlags.NONE, null, () => this._clear());
    }
    if (json === this._shown && this._rects.length) return 'ok';
    this._clear();
    this._shown = json;
    let rects = [];
    try { rects = JSON.parse(json); } catch { /* treated as empty */ }
    if (Array.isArray(rects) && rects.length && !Main.overview.visible) this._draw(rects.slice(0, 200));
    return 'ok';
  }

  _pressKey(key, text, sender) {
    // Keys only while the helper follows a text field.
    if (sender !== this._sender || GLib.get_monotonic_time() - this._reported > PRESS_WINDOW) return 'refused';
    if (!KEYS[key] || !global.display.focus_window || Main.overview.visible || Main.sessionMode.isLocked) return 'refused';
    if (key === 'delete') { this._press(KEYS.delete); return 'ok'; }
    const layout = getInputSourceManager().currentSource?.id ?? '';
    if (!text || OTHER_V.test(layout) || this._restore) return 'refused';
    const clipboard = St.Clipboard.get_default();
    clipboard.get_text(St.ClipboardType.CLIPBOARD, (_c, before) => {
      clipboard.set_text(St.ClipboardType.CLIPBOARD, text);
      this._later = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 40, () => {
        this._later = 0;
        this._press(KEYS.paste);
        return GLib.SOURCE_REMOVE;
      });
      this._restore = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 500, () => {
        this._restore = 0;
        if (before) clipboard.set_text(St.ClipboardType.CLIPBOARD, before);
        return GLib.SOURCE_REMOVE;
      });
    });
    return 'ok';
  }

  _press(keys) {
    this._keyboard ??= Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
    const time = GLib.get_monotonic_time();
    keys.forEach((k) => this._keyboard.notify_key(time, k, Clutter.KeyState.PRESSED));
    [...keys].reverse().forEach((k) => this._keyboard.notify_key(time, k, Clutter.KeyState.RELEASED));
  }

  _draw(rects) {
    this._rects = rects;
    for (const [, x, y, w, h] of rects) {
      const line = new St.Widget({ reactive: false, style: 'background-color: #e01b24; border-radius: 1px;' });
      line.set_position(x, y + h - 1);
      line.set_size(Math.max(w, 4), 2);
      this._layer.add_child(line);
    }
    this._uncover();
    this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 150, () => { this._track(); return GLib.SOURCE_CONTINUE; });
  }

  // Hide underlines that would lie over GrammaOnLinux's own card.
  _uncover() {
    const card = global.get_window_actors().map((a) => a.meta_window)
      .find((w) => w?.title === 'GrammaOnLinux suggestions' && !w.minimized)?.get_frame_rect();
    this._layer.get_children().forEach((line, i) => {
      const [, x, y, w, h] = this._rects[i] ?? [0, 0, 0, 0, 0];
      line.visible = !card || x + w <= card.x || x >= card.x + card.width || y + h <= card.y || y >= card.y + card.height;
    });
  }

  // The underlines let clicks through, so follow the pointer instead.
  _track() {
    this._uncover();
    const [px, py] = global.get_pointer();
    const hit = this._rects.find(([, x, y, w, h]) => px >= x - 2 && px <= x + w + 2 && py >= y && py <= y + h + 4);
    const index = hit ? hit[0] : -1;
    if (index === this._hovered) return;
    this._hovered = index;
    const [, x, y, , h] = hit ?? [0, 0, 0, 0, 0];
    this._dbus.emit_signal('Hover', new GLib.Variant('(idd)', [index, x, y + h + 6]));
  }

  _clear() {
    if (this._timer) GLib.source_remove(this._timer);
    this._timer = 0;
    this._rects = [];
    this._hovered = -1;
    this._layer?.destroy_all_children();
  }
}
