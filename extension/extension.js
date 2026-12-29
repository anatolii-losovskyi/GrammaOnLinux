// Draws what the GrammaOnLinux service sends, and tells it what the user clicks.
// All decisions are made in the service, so that this file rarely changes: GNOME
// loads a new version only at the next login.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';
import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import { getInputSourceManager } from 'resource:///org/gnome/shell/ui/status/keyboard.js';

const PROTOCOL = 1;
const NAME = 'io.github.grammaonlinux.Shell1';
const PATH = '/io/github/grammaonlinux/Shell1';
const IFACE = `<node><interface name="${NAME}">
  <method name="Version"><arg type="i" direction="out"/></method>
  <method name="GetWindow"><arg type="s" direction="out"/></method>
  <method name="Issues"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <method name="Place"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <method name="Hide"><arg type="s" direction="out"/></method>
  <method name="Press"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
  <signal name="Action"><arg type="s"/></signal>
</interface></node>`;
// Only the installed service may use this interface. It is a barrier, not a
// guarantee: a program that already runs as the same user can imitate it.
const SERVICE = '/usr/lib/grammaonlinux/service.py';
const PRESS_WINDOW = 5e6; // microseconds since the service last sent a place
// Kernel key codes for Ctrl+V and Delete.
const KEYS = { paste: [29, 47], delete: [111] };
// Layouts where the V key is somewhere else.
const OTHER_V = /dvorak|bepo|neo|workman/i;
const BADGE = 34;
const CARD = 392;
const PER_PAGE = 3;
const OPEN_AFTER = 250; // ms that the pointer rests on a word
const CLOSE_AFTER = 700; // ms that the pointer is away from the word and its card
const POLL = 100;

const box = (r) => [r.x, r.y, r.width, r.height];
const inside = ([px, py], [x, y, w, h], by = 0) => px >= x - by && px <= x + w + by && py >= y - by && py <= y + h + by;
const clamp = (v, min, max) => Math.max(min, Math.min(v, Math.max(min, max)));
const escape = (text) => GLib.markup_escape_text(text, -1);

function column(style) {
  const b = new St.BoxLayout({ style_class: style });
  if ('orientation' in b) b.orientation = Clutter.Orientation.VERTICAL;
  else b.vertical = true;
  return b;
}

function label(style, text, markup) {
  const l = new St.Label({ style_class: style, text: markup ? '' : text });
  l.clutter_text.set({ line_wrap: true, line_wrap_mode: Pango.WrapMode.WORD_CHAR, ellipsize: Pango.EllipsizeMode.NONE });
  if (markup) l.clutter_text.set_markup(markup);
  return l;
}

function button(style, text, onClick) {
  const b = new St.Button({ style_class: style, label: text, can_focus: false, reactive: true, track_hover: true });
  b.connect('clicked', onClick);
  return b;
}

export default class GrammaOnLinuxExtension extends Extension {
  enable() {
    // GNOME can call this twice when several of its settings change at once.
    if (this._layer) this.disable();
    this._senders = new Map(); // bus name -> is it the service
    this._place = null; // { rev, rects, window, field, badge }
    this._data = null; // { rev, app, note, issues, open }
    this._open = null; // null, 'list', or the index of an issue
    this._page = 0;
    this._placedAt = 0;
    this._ms = 0;
    // Above the windows, below the panel, menus and the overview.
    this._layer = new St.Widget({ reactive: false });
    Main.layoutManager.uiGroup.insert_child_above(this._layer, global.window_group);
    this._lines = new St.Widget({ reactive: false });
    this._badge = new St.Button({ style_class: 'gol-badge', can_focus: false, reactive: true, visible: false });
    this._badge.connect('button-press-event', () => { this._startDrag(); return Clutter.EVENT_STOP; });
    this._layer.add_child(this._lines);
    this._layer.add_child(this._badge);
    this._card = null;
    this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
    this._dbus.export(Gio.DBus.session, PATH);
    this._name = Gio.bus_own_name_on_connection(Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    // Old positions are wrong as soon as another window or the overview opens.
    this._focus = global.display.connect('notify::focus-window', () => this._hide());
    this._overview = Main.overview.connect('showing', () => this._hide());
  }

  disable() {
    if (!this._layer) return;
    this._hide();
    if (this._watch) Gio.bus_unwatch_name(this._watch);
    for (const id of [this._later, this._restore, this._drag]) if (id) GLib.source_remove(id);
    this._watch = this._later = this._restore = this._drag = 0;
    this._service = null;
    global.display.disconnect(this._focus);
    Main.overview.disconnect(this._overview);
    Gio.bus_unown_name(this._name);
    this._dbus.unexport();
    this._dbus = null;
    this._layer.destroy();
    this._layer = this._lines = this._badge = this._card = null;
    this._keyboard = null;
    this._senders = null;
    this._data = null;
  }

  /* ---------- requests of the service ---------- */

  Version() { return PROTOCOL; }
  GetWindowAsync(_args, invocation) { this._serve(invocation, () => this._getWindow()); }
  IssuesAsync([json], invocation) { this._serve(invocation, () => this._setIssues(JSON.parse(json))); }
  PlaceAsync([json], invocation) { this._serve(invocation, () => this._setPlace(JSON.parse(json))); }
  HideAsync(_args, invocation) { this._serve(invocation, () => { this._hide(); this._data = null; return 'ok'; }); }
  PressAsync([key, text], invocation) { this._serve(invocation, () => this._pressKey(key, text)); }

  _serve(invocation, method) {
    const sender = invocation.get_sender();
    const answer = () => {
      if (!this._senders?.get(sender)) {
        invocation.return_dbus_error(`${NAME}.Denied`, 'Only GrammaOnLinux can use this');
        return;
      }
      if (sender !== this._service) {
        // Remove everything if the service quits or crashes.
        if (this._watch) Gio.bus_unwatch_name(this._watch);
        this._service = sender;
        this._watch = Gio.bus_watch_name(Gio.BusType.SESSION, sender, Gio.BusNameWatcherFlags.NONE, null, () => this._hide());
      }
      let result;
      try { result = method(); } catch (e) { logError(e, 'GrammaOnLinux'); result = `error: ${e.message}`; }
      invocation.return_value(new GLib.Variant('(s)', [result]));
    };
    if (this._senders.has(sender)) { answer(); return; }
    Gio.DBus.session.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'GetConnectionUnixProcessID',
      new GLib.Variant('(s)', [sender]), new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 1000, null, (bus, result) => {
        let ok = false;
        try {
          const [pid] = bus.call_finish(result).deepUnpack();
          const [, bytes] = GLib.file_get_contents(`/proc/${pid}/cmdline`);
          const [program, ...args] = new TextDecoder().decode(bytes).split('\0');
          ok = /^\/usr\/bin\/python3[\d.]*$/.test(program) && args.find((a) => !a.startsWith('-')) === SERVICE;
        } catch { /* the caller is gone */ }
        if (this._senders?.size > 100) this._senders.clear();
        this._senders?.set(sender, ok);
        answer();
      });
  }

  _getWindow() {
    const win = global.display.focus_window;
    if (!win || Main.overview.visible) return 'null';
    return JSON.stringify({
      pid: win.get_pid(), frame: box(win.get_frame_rect()), buffer: box(win.get_buffer_rect()),
      screen: [global.stage.width, global.stage.height],
    });
  }

  _setIssues(data) {
    // Close first, because that clears the note of the data it finds.
    if (this._open !== null && !data.keepOpen) this._close();
    this._data = data;
    if (data.open) this._open = 'list';
    this._page = 0;
    return 'ok';
  }

  // Answers "issues" when the service has to send the issues first.
  _setPlace(place) {
    this._placedAt = GLib.get_monotonic_time();
    if (this._data?.rev !== place.rev) return 'issues';
    if (Main.overview.visible || !global.display.focus_window) return 'ok';
    const changed = JSON.stringify(place) !== JSON.stringify(this._place) || this._drawn !== this._data;
    this._place = place;
    if (changed) {
      this._drawn = this._data;
      this._draw();
    }
    if (!this._timer) {
      this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL, () => { this._follow(); return GLib.SOURCE_CONTINUE; });
    }
    return 'ok';
  }

  _act(type, more = {}) {
    if (!this._service || !this._data) return;
    const json = JSON.stringify({ type, rev: this._data.rev, ...more });
    Gio.DBus.session.emit_signal(this._service, PATH, NAME, 'Action', new GLib.Variant('(s)', [json]));
  }

  /* ---------- drawing ---------- */

  _area() {
    const at = Math.max(0, global.display.focus_window?.get_monitor() ?? Main.layoutManager.primaryIndex);
    return box(Main.layoutManager.getWorkAreaForMonitor(at));
  }

  _draw() {
    const { rects, badge } = this._place;
    this._lines.destroy_all_children();
    for (const [, x, y, w, h] of rects) {
      const line = new St.Widget({ reactive: false, style_class: 'gol-underline' });
      line.set_position(x, y + h - 1);
      line.set_size(Math.max(w, 4), 2);
      this._lines.add_child(line);
    }
    const n = this._data.issues.length;
    this._badge.label = n ? String(n) : '✓';
    if (n) this._badge.remove_style_class_name('gol-ok');
    else this._badge.add_style_class_name('gol-ok');
    if (!this._drag) this._badge.set_position(badge[0], badge[1]);
    this._badge.visible = this._open !== 'list';
    this._drawCard();
  }

  _drawCard() {
    this._card?.destroy();
    this._card = null;
    const { issues, app, note } = this._data;
    if (this._open === null || (!issues.length && !note)) { this._open = null; this._badge.visible = true; this._uncover(); return; }
    const card = column('gol-card');
    card.reactive = true; // clicks must not reach the window behind
    const one = this._open !== 'list';
    const from = one ? this._open : this._page * PER_PAGE;
    const shown = issues.slice(from, one ? from + 1 : from + PER_PAGE);
    if (!one) card.add_child(label('gol-title', issues.length === 1 ? '1 suggestion' : `${issues.length} suggestions`));
    if (note) card.add_child(label('gol-note', note));
    shown.forEach((issue, i) => card.add_child(this._issue(issue, from + i)));
    if (!one) {
      const row = new St.BoxLayout({ style_class: 'gol-row' });
      if (issues.length > PER_PAGE) {
        const pages = Math.ceil(issues.length / PER_PAGE);
        row.add_child(button('gol-quiet', `Next (${this._page + 1}/${pages})`, () => { this._page = (this._page + 1) % pages; this._drawCard(); }));
      }
      row.add_child(button('gol-quiet', 'Pause 1 h', () => this._act('pause')));
      const off = button('gol-quiet', 'Turn off here', () => this._act('block'));
      off.accessible_name = `Turn off in ${app}`;
      row.add_child(off);
      row.add_child(button('gol-quiet', 'Hide', () => this._close()));
      card.add_child(row);
    }
    this._layer.add_child(card);
    this._card = card;
    const [, height] = card.get_preferred_height(CARD);
    const [, width] = card.get_preferred_width(-1);
    const [ax, ay, aw, ah] = this._area();
    let x, y;
    const word = one && this._place.rects.find((r) => r[0] === this._open);
    if (word) {
      [, x, y] = word;
      y = y + word[4] + 5;
      if (y + height > ay + ah) y = word[2] - height - 5;
    } else {
      x = this._place.badge[0] + BADGE - width;
      y = this._place.badge[1] + BADGE - height;
    }
    card.set_position(Math.round(clamp(x, ax, ax + aw - width)), Math.round(clamp(y, ay, ay + ah - height)));
    this._cardBox = [card.x, card.y, width, height];
    this._badge.visible = one;
    this._uncover();
  }

  _issue(issue, index) {
    const part = column('gol-issue');
    part.add_child(label('', '', `${escape(issue.before)}<b><span foreground="#ff8a80">${escape(issue.word)}</span></b>${escape(issue.after)}`));
    part.add_child(label('gol-message', issue.message));
    const row = new St.BoxLayout({ style_class: 'gol-row' });
    issue.fixes.forEach((text, fix) => row.add_child(button('gol-fix', text, () => this._act('fix', { index, fix }))));
    part.add_child(row);
    const more = new St.BoxLayout({ style_class: 'gol-row' });
    if (issue.spelling) more.add_child(button('gol-quiet', 'Add to dictionary', () => this._act('add', { index })));
    more.add_child(button('gol-quiet', 'Ignore', () => this._act('ignore', { index })));
    part.add_child(more);
    return part;
  }

  // Underlines must not lie over the card.
  _uncover() {
    this._lines.get_children().forEach((line, i) => {
      const [, x, y, w, h] = this._place?.rects[i] ?? [0, 0, 0, 0, 0];
      const c = this._card && this._cardBox;
      line.visible = !c || x + w <= c[0] || x >= c[0] + c[2] || y + h <= c[1] || y >= c[1] + c[3];
    });
  }

  _close() {
    this._open = null;
    this._ms = 0;
    if (this._data) this._data.note = '';
    if (this._place && this._data) this._drawCard();
  }

  _hide() {
    if (this._timer) GLib.source_remove(this._timer);
    this._timer = 0;
    this._place = null;
    this._drawn = null;
    this._open = null;
    this._ms = 0;
    this._card?.destroy();
    this._card = null;
    this._lines?.destroy_all_children();
    if (this._badge) this._badge.visible = false;
  }

  /* ---------- pointer ---------- */

  // The underlines let clicks through, so follow the pointer instead.
  _follow() {
    if (!this._place || this._drag || this._open === 'list') return;
    const at = global.get_pointer();
    const hit = this._place.rects.find(([, ...r]) => inside(at, r, 2));
    const index = hit ? hit[0] : null;
    if (this._open !== null) {
      const stay = index === this._open || inside(at, this._cardBox, 8);
      this._ms = stay ? 0 : this._ms + POLL;
      if (this._ms >= CLOSE_AFTER) this._close();
      return;
    }
    this._ms = index !== null && index === this._over ? this._ms + POLL : 0;
    this._over = index;
    if (index !== null && this._ms >= OPEN_AFTER && this._data.issues[index]) {
      this._open = index;
      this._ms = 0;
      this._drawCard();
    }
  }

  // A press that moves drags the badge. One that does not move is a click.
  _startDrag() {
    if (this._drag || !this._place) return;
    const from = global.get_pointer();
    const [bx, by] = [this._badge.x, this._badge.y];
    let moved = false;
    this._drag = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
      const [x, y, mods] = global.get_pointer();
      if (!moved && Math.hypot(x - from[0], y - from[1]) >= 5) moved = true;
      if (moved) this._badge.set_position(bx + x - from[0], by + y - from[1]);
      if (mods & Clutter.ModifierType.BUTTON1_MASK) return GLib.SOURCE_CONTINUE;
      this._drag = 0;
      if (moved) {
        if (this._place) this._place.badge = [this._badge.x, this._badge.y];
        this._act('move', { x: this._badge.x, y: this._badge.y });
      } else if (this._place) {
        this._open = this._data.issues.length ? 'list' : null;
        this._page = 0;
        this._drawCard();
      }
      return GLib.SOURCE_REMOVE;
    });
  }

  /* ---------- keys ---------- */

  _pressKey(key, text) {
    if (!KEYS[key] || !global.display.focus_window || Main.overview.visible || Main.sessionMode.isLocked) return 'refused';
    if (GLib.get_monotonic_time() - this._placedAt > PRESS_WINDOW) return 'refused';
    if (key === 'delete') { this._send(KEYS.delete); return 'ok'; }
    const layout = getInputSourceManager().currentSource?.id ?? '';
    if (!text || OTHER_V.test(layout) || this._restore) return 'refused';
    const clipboard = St.Clipboard.get_default();
    clipboard.get_text(St.ClipboardType.CLIPBOARD, (_c, before) => {
      if (!this._layer) return;
      clipboard.set_text(St.ClipboardType.CLIPBOARD, text);
      this._later = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 40, () => {
        this._later = 0;
        this._send(KEYS.paste);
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

  _send(keys) {
    this._keyboard ??= Clutter.get_default_backend().get_default_seat().create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
    const time = GLib.get_monotonic_time();
    keys.forEach((k) => this._keyboard.notify_key(time, k, Clutter.KeyState.PRESSED));
    [...keys].reverse().forEach((k) => this._keyboard.notify_key(time, k, Clutter.KeyState.RELEASED));
  }
}
