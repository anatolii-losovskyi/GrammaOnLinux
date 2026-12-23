// Live suggestions: runs monitor.py, checks the focused field with Harper and
// shows the result in a small window that never takes the keyboard focus.
import { BrowserWindow, app, clipboard, ipcMain, screen } from 'electron';
import { spawn } from 'node:child_process';
import path from 'node:path';
import readline from 'node:readline';

const ROOT = path.join(import.meta.dirname, '..');
const SCRIPT = path.join(ROOT, 'live', 'monitor.py').replace('app.asar', 'app.asar.unpacked');
const SMALL = { width: 44, height: 44 };
const CARD = { width: 380, height: 160 }; // the page asks for the height it needs
const MAX_HEIGHT = 420;
const HOUR = 60 * 60 * 1000;

const LETTERS = /\p{L}/gu;
const LATIN = /\p{Script=Latin}/gu;
const count = (text, re) => (text.match(re) ?? []).length;

export function createLive({ lint, isEnglish, addWord, getSettings, saveSettings, onStatus, onReady }) {
  let proc, win, state, pending;
  let open = false;
  let word = null; // issue shown next to its word, or null for the full list
  let inCard = false;
  let cardHeight = CARD.height;
  let note = '';
  let spot; // where the window and the mistakes are
  let drag;
  let lines;
  let pointerTimer;
  let wordTimer;
  const paused = new Map(); // app -> time
  let failures = 0;
  let why = ''; // reason for missing underlines in the last field
  let last; // app and time of the last text field that was read
  let error = '';
  let nextId = 1;
  const dismissed = new Set();
  const replacements = new Map(); // command id -> new text
  const presses = new Map(); // command id -> resolve
  const lists = new Map(); // command id -> resolve

  /* ---------- positions ---------- */

  const allDisplays = () => {
    const b = screen.getAllDisplays().map((d) => d.bounds);
    const x = Math.min(...b.map((d) => d.x));
    const y = Math.min(...b.map((d) => d.y));
    return { x, y, width: Math.max(...b.map((d) => d.x + d.width)) - x, height: Math.max(...b.map((d) => d.y + d.height)) - y };
  };

  // The monitor reports X11 pixels, or units of the Wayland desktop.
  function toDip([x, y, w, h]) {
    const all = allDisplays();
    const s = screen.getPrimaryDisplay().scaleFactor;
    const kx = spot?.screen ? all.width / spot.screen[0] : 1 / s;
    const ky = spot?.screen ? all.height / spot.screen[1] : 1 / s;
    const o = spot?.screen ? all : { x: 0, y: 0 };
    return { x: Math.round(o.x + x * kx), y: Math.round(o.y + y * ky), width: Math.round(w * kx), height: Math.round(h * ky) };
  }

  const clamp = (v, min, max) => Math.max(min, Math.min(v, Math.max(min, max)));

  function inside(rect, size) {
    const { workArea: a } = screen.getDisplayNearestPoint({ x: rect.x, y: rect.y });
    return { x: clamp(rect.x, a.x, a.x + a.width - size.width), y: clamp(rect.y, a.y, a.y + a.height - size.height), ...size };
  }

  // A dragged badge keeps its place in the app's window, or on the screen when
  // the window position is not known.
  function badgeArea() {
    if (spot?.window) return toDip(spot.window);
    return screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  }

  // In the lower right corner of a large text field. A small one has no room for
  // it, so there it goes to the right of the field, or above it.
  function besideField(f, a) {
    const right = f.x + f.width;
    const bottom = f.y + f.height;
    if (f.height >= 100 && f.width >= 200) return { x: right - SMALL.width - 14, y: bottom - SMALL.height - 4 };
    if (right + SMALL.width <= a.x + a.width) return { x: right, y: bottom - SMALL.height };
    return { x: right - SMALL.width, y: f.y - SMALL.height };
  }

  function badgeSpot() {
    const a = badgeArea();
    const saved = getSettings().badge?.[state.app];
    if (!saved && spot?.field) return inside(besideField(toDip(spot.field), a), SMALL);
    const p = saved ?? { x: 0.97, y: 0.94 };
    return inside({ x: Math.round(a.x + p.x * (a.width - SMALL.width)), y: Math.round(a.y + p.y * (a.height - SMALL.height)) }, SMALL);
  }

  function place() {
    if (!win || !state || drag) return;
    const card = { width: CARD.width, height: cardHeight };
    let to = badgeSpot();
    if (open) {
      const at = word === null ? null : spot?.rects.find((q) => q[0] === word);
      if (at) {
        const w = toDip(at.slice(1));
        const { workArea: a } = screen.getDisplayNearestPoint(w);
        const below = w.y + w.height + 6;
        to = inside({ x: w.x, y: below + card.height > a.y + a.height ? w.y - card.height - 6 : below }, card);
      } else {
        // Grow from the corner of the badge that is nearest to the screen edge.
        to = inside({ x: to.x + SMALL.width - card.width, y: to.y + SMALL.height - card.height }, card);
      }
    }
    const now = win.getBounds();
    if (['x', 'y', 'width', 'height'].some((k) => now[k] !== to[k])) win.setBounds(to);
    drawLines();
  }

  /* ---------- underlines on X11 ---------- */

  // This window has the shape of the underlines, so nothing else is covered
  // and it needs no transparency. On GNOME the extension draws them instead.
  function drawLines() {
    const all = spot && !spot.screen && state ? spot.rects.map((q) => ({ index: q[0], ...toDip(q.slice(1)) })) : [];
    // Nothing is drawn over an open card.
    const c = open && win ? win.getBounds() : null;
    const rects = all.filter((q) => !c || q.x + q.width <= c.x || q.x >= c.x + c.width || q.y + q.height <= c.y || q.y >= c.y + c.height);
    clearInterval(pointerTimer);
    if (!rects.length) { lines?.hide(); return; }
    if (!lines) {
      lines = new BrowserWindow({
        ...allDisplays(), show: false, frame: false, resizable: false, hasShadow: false, focusable: false,
        skipTaskbar: true, alwaysOnTop: true, backgroundColor: '#e01b24', title: 'GrammaOnLinux underlines',
      });
      lines.setIgnoreMouseEvents(true);
      lines.on('closed', () => { lines = null; });
    }
    lines.setBounds(allDisplays());
    const o = lines.getBounds();
    lines.setShape(rects.map((q) => ({ x: q.x - o.x, y: q.y + q.height - 1 - o.y, width: Math.max(q.width, 4), height: 2 })));
    lines.showInactive();
    pointerTimer = setInterval(() => {
      const p = screen.getCursorScreenPoint();
      const i = rects.findIndex((q) => p.x >= q.x - 2 && p.x <= q.x + q.width + 2 && p.y >= q.y && p.y <= q.y + q.height + 4);
      onHover(i < 0 ? -1 : rects[i].index);
    }, 150);
  }

  /* ---------- card next to a word ---------- */

  let hovered = -1;
  function onHover(index) {
    if (index === hovered) return;
    hovered = index;
    clearTimeout(wordTimer);
    if (index >= 0) {
      if (open && word === null) return; // the full list is open
      wordTimer = setTimeout(() => {
        if (!state?.issues[index]) return;
        word = index;
        open = true;
        place();
        push();
      }, 250);
    } else leaveWord();
  }

  function leaveWord() {
    clearTimeout(wordTimer);
    if (word === null) return;
    wordTimer = setTimeout(() => { if (!inCard && hovered < 0) closeCard(); }, 700);
  }

  function closeCard() {
    word = null;
    open = false;
    note = '';
    place();
    push();
  }

  function ensureWindow() {
    if (win) return;
    win = new BrowserWindow({
      ...SMALL, show: false, frame: false, transparent: true, resizable: false, hasShadow: false,
      focusable: false, skipTaskbar: true, alwaysOnTop: true, title: 'GrammaOnLinux suggestions',
      webPreferences: { preload: path.join(ROOT, 'live', 'preload.cjs'), sandbox: true, contextIsolation: true, spellcheck: false },
    });
    win.setVisibleOnAllWorkspaces(true);
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    win.webContents.on('will-navigate', (e) => e.preventDefault());
    win.on('closed', () => { win = null; });
    win.webContents.on('did-finish-load', push);
    win.loadFile(path.join(ROOT, 'live', 'live.html'));
  }

  function push() {
    if (!win || !state) return;
    win.webContents.send('state', {
      open, word, app: state.app, note,
      issues: state.issues.map(({ word: w, message, kind, fixes, before, after }) => ({ word: w, message, kind, fixes, before, after })),
    });
  }

  function hide() {
    if (state) command({ type: 'unwatch' });
    state = null;
    spot = null;
    open = false;
    word = null;
    hovered = -1;
    note = '';
    clearTimeout(wordTimer);
    drawLines();
    win?.hide();
  }

  const command = (msg) => { if (proc?.stdin.writable) proc.stdin.write(`${JSON.stringify(msg)}\n`); };
  // The monitor leaves these apps alone.
  const sendBlocked = () => command({ type: 'blocked', apps: getSettings().liveBlocked ?? [] });
  const watch = () => command({ type: 'watch', gen: state.gen, items: state.issues.map((i) => [i.segment, i.start, i.end]) });

  // Harper is English only. Return null for text in another language: another
  // script, or mostly unknown words. English with many typos must still pass.
  async function lintEnglish(text) {
    const letters = count(text, LETTERS);
    if (count(text, LATIN) / letters < 0.7) return null;
    const found = await lint(text);
    const words = text.match(/[\p{L}'’]+/gu)?.length ?? 0;
    const unknown = found.filter((i) => /spelling/i.test(i.kind)).length;
    if (words >= 3 && unknown / words >= 0.5 && !await isEnglish(text)) return null;
    return found;
  }

  async function check(msg) {
    if ((getSettings().liveBlocked ?? []).includes(msg.app) || paused.get(msg.app) > Date.now()) { hide(); return; }
    const issues = [];
    let checked = 0;
    let skipped = 0;
    for (const [segment, text] of msg.segments.entries()) {
      if (!count(text, LETTERS)) continue;
      const found = (await lintEnglish(text))?.sort((a, b) => a.start - b.start);
      if (!found) { skipped++; continue; }
      checked++;
      for (const i of found) {
        const word = text.slice(i.start, i.end);
        if (word.includes('\ufffc') || dismissed.has(word + i.message)) continue;
        if (count(word, LETTERS) !== count(word, LATIN)) continue;
        // Do not flag the word that is still being typed.
        if (i.end === text.length && /spelling|typo/i.test(i.kind)) continue;
        issues.push({ ...i, segment, word, before: text.slice(Math.max(0, i.start - 24), i.start), after: text.slice(i.end, i.end + 24) });
      }
    }
    if (pending !== msg) return; // newer text arrived meanwhile
    // Never show a tick for text that was only partly checked.
    if (!checked || (skipped && !issues.length)) { hide(); return; }
    state = { gen: msg.gen, app: msg.app, issues };
    note = '';
    // The word under an open card may have changed.
    if (!issues.length || word !== null) { open = false; word = null; hovered = -1; }
    ensureWindow();
    push();
    watch(); // the answer places and shows the badge
  }

  // The app did not accept a direct edit, but the word is selected now. Paste
  // the fix over it if the desktop allows that, or let the user press the keys.
  async function finish(result, text, wayland) {
    if (result === 'selected') {
      // On Wayland the GNOME extension sets and restores the clipboard itself,
      // because a copy made here reaches other apps too late.
      const before = text && !wayland ? await clipboard.readText().catch(() => '') : '';
      if (text && !wayland) await clipboard.writeText(text);
      const id = nextId++;
      const pressed = await new Promise((resolve) => {
        presses.set(id, resolve);
        setTimeout(resolve, 3000, 'failed');
        command({ type: 'press', id, key: text ? 'paste' : 'delete', text });
      });
      presses.delete(id);
      if (pressed === 'done') {
        if (before) await clipboard.writeText(before);
        return;
      }
      if (text) await clipboard.writeText(text);
      note = text ? 'Word selected. Press Ctrl+V to replace it.' : 'Text selected. Press Delete to remove it.';
    } else {
      if (text) await clipboard.writeText(text);
      note = text ? 'This app does not allow changes. The fix is copied, paste it yourself.' : 'This app does not allow changes. Remove the text yourself.';
    }
    if (state) { open = true; place(); push(); }
  }

  function onMessage(line) {
    let msg;
    try { msg = JSON.parse(line); } catch { return; }
    if (msg.type === 'ready') {
      failures = 0;
      sendBlocked();
      onStatus('on');
      // Load the checker and the badge now, so the first check is not late.
      ensureWindow();
      lint('Ready.').catch((e) => console.error('Checker failed to load:', e));
      onReady?.({ wasOn: msg.was_on });
    }
    if (msg.type === 'clear') { pending = null; hide(); }
    if (msg.type === 'text') {
      last = { app: msg.app, at: Date.now() };
      pending = msg; check(msg).catch((e) => console.error('Live check failed:', e));
    }
    if (msg.type === 'apps') lists.get(msg.id)?.({ apps: msg.apps, shell: msg.shell });
    if (msg.type === 'pressed') presses.get(msg.id)?.(msg.result);
    if (msg.type === 'hover' && msg.gen === state?.gen) onHover(msg.index);
    if (msg.type === 'place' && msg.gen === state?.gen) {
      spot = msg;
      why = msg.why;
      place();
      if (win && !win.isVisible()) win.showInactive();
    }
    if (msg.type === 'fixed') {
      const text = replacements.get(msg.id);
      replacements.delete(msg.id);
      if (msg.result === 'selected' || msg.result === 'failed') finish(msg.result, text, msg.wayland).catch(console.error);
    }
  }

  function start() {
    if (proc) return;
    const python = process.env.GRAMMAONLINUX_PYTHON || '/usr/bin/python3';
    const child = proc = spawn(python, [SCRIPT], { stdio: ['pipe', 'pipe', 'pipe'] });
    child.stderr.setEncoding('utf8').on('data', (d) => { error = (error + d).slice(-600); process.stderr.write(d); });
    child.stdin.on('error', () => {});
    readline.createInterface({ input: child.stdout }).on('line', onMessage);
    const ended = () => {
      if (proc !== child) return;
      proc = null;
      hide();
      if (++failures < 3) setTimeout(() => { if (getSettings().live !== false) start(); }, 2000);
      else onStatus('failed');
    };
    child.on('error', (err) => { error = err.message; ended(); });
    child.on('exit', ended);
  }

  function stop() {
    const child = proc;
    proc = null;
    pending = null;
    child?.kill();
    hide();
    onStatus('off');
  }

  const on = (name, fn) => ipcMain.on(name, (e, arg) => {
    if (win && e.sender === win.webContents && state) fn(arg);
  });
  on('live-toggle', () => {
    if (open) { closeCard(); return; }
    word = null;
    open = state.issues.length > 0;
    place();
    push();
  });
  on('live-hold', (held) => { inCard = !!held; if (!inCard && hovered < 0) leaveWord(); else clearTimeout(wordTimer); });
  on('live-size', (height) => {
    if (!open || !Number.isFinite(height)) return;
    cardHeight = clamp(Math.ceil(height), 80, MAX_HEIGHT);
    place();
  });
  on('live-drag', ({ phase, x, y }) => {
    if (open || ![x, y].every(Number.isFinite)) return;
    if (phase === 'start') drag = { x, y, from: win.getBounds() };
    if (!drag) return;
    const to = inside({ x: Math.round(drag.from.x + x - drag.x), y: Math.round(drag.from.y + y - drag.y) }, SMALL);
    if (phase === 'move') win.setBounds(to);
    if (phase === 'end') {
      const a = badgeArea();
      drag = null;
      const at = { x: (to.x - a.x) / Math.max(1, a.width - SMALL.width), y: (to.y - a.y) / Math.max(1, a.height - SMALL.height) };
      saveSettings({ badge: { ...getSettings().badge, [state.app]: at } });
    }
  });
  on('live-pause', () => { paused.set(state.app, Date.now() + HOUR); hide(); });
  on('live-fix', ({ issue, fix }) => {
    const i = state.issues[issue];
    const f = i?.fixes[fix];
    if (!f || !proc) return;
    const text = f.kind === 1 ? '' : f.kind === 2 ? i.word + f.text : f.text;
    const id = nextId++;
    replacements.set(id, text);
    command({ type: 'fix', id, gen: state.gen, index: issue, text });
  });
  on('live-ignore', (n) => {
    const i = state.issues[n];
    if (!i) return;
    dismissed.add(i.word + i.message);
    state.issues.splice(n, 1);
    if (!state.issues.length || word !== null) closeCard(); else push();
    watch();
  });
  on('live-add-word', async (n) => {
    const word = state.issues[n]?.word;
    if (!word) return;
    await addWord(word);
    if (pending) check(pending);
  });
  on('live-block', () => {
    saveSettings({ liveBlocked: [...new Set([...(getSettings().liveBlocked ?? []), state.app])] });
    sendBlocked();
    hide();
  });
  app.on('will-quit', () => { const c = proc; proc = null; c?.kill(); });

  const status = () => ({ running: !!proc, last, why, error: error.trim() });

  // Apps that accessibility tools can see now, as [name, process id], or null.
  // Also tells whether the GNOME extension answers.
  async function inspect() {
    if (!proc) return null;
    const id = nextId++;
    const answer = await new Promise((resolve) => {
      lists.set(id, resolve);
      setTimeout(resolve, 5000, null);
      command({ type: 'apps', id });
    });
    lists.delete(id);
    return answer;
  }
  return { start, stop, status, sendBlocked, inspect };
}
