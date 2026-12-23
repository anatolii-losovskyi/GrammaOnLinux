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

const box = (r) => [r.x, r.y, r.width, r.height];

export default class GrammaOnLinuxExtension extends Extension {
  enable() {
    this._rects = [];
    this._hovered = -1;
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

  GetWindow() {
    const win = global.display.focus_window;
    if (!win) return 'null';
    return JSON.stringify({
      pid: win.get_pid(),
      frame: box(win.get_frame_rect()),
      buffer: box(win.get_buffer_rect()),
      screen: [global.stage.width, global.stage.height],
    });
  }

  ShowAsync([json], invocation) {
    const sender = invocation.get_sender();
    if (sender !== this._sender) {
      // Remove the underlines if GrammaOnLinux quits or crashes.
      if (this._watch) Gio.bus_unwatch_name(this._watch);
      this._sender = sender;
      this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, sender, Gio.BusNameWatcherFlags.NONE, null, () => this._clear());
    }
    if (json === this._shown && this._rects.length) {
      invocation.return_value(new GLib.Variant('(s)', ['ok']));
      return;
    }
    this._clear();
    this._shown = json;
    let rects = [];
    try { rects = JSON.parse(json); } catch { /* treated as empty */ }
    if (Array.isArray(rects) && rects.length && !Main.overview.visible) this._draw(rects.slice(0, 200));
    invocation.return_value(new GLib.Variant('(s)', ['ok']));
  }

  Press(key, text) {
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
    this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 150, () => { this._track(); return GLib.SOURCE_CONTINUE; });
  }

  // The underlines let clicks through, so follow the pointer instead.
  _track() {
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
