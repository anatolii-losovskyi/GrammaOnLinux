// Live suggestions: runs monitor.py, checks the focused field with Harper and
// shows the result in a small window that never takes the keyboard focus.
import { BrowserWindow, app, clipboard, ipcMain, screen } from 'electron';
import { spawn } from 'node:child_process';
import path from 'node:path';
import readline from 'node:readline';

const ROOT = path.join(import.meta.dirname, '..');
const SCRIPT = path.join(ROOT, 'live', 'monitor.py').replace('app.asar', 'app.asar.unpacked');
const SMALL = { width: 64, height: 64 };
const LARGE = { width: 360, height: 420 };

const LETTERS = /\p{L}/gu;
const LATIN = /\p{Script=Latin}/gu;
const count = (text, re) => (text.match(re) ?? []).length;

export function createLive({ lint, isEnglish, addWord, getSettings, saveSettings, onStatus }) {
  let proc, win, state, pending;
  let open = false;
  let failures = 0;
  let last; // app and time of the last text field that was read
  let error = '';
  let nextId = 1;
  const dismissed = new Set();
  const replacements = new Map(); // command id -> new text

  function place() {
    const { workArea: a } = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
    const size = open ? LARGE : SMALL;
    win.setBounds({ x: a.x + a.width - size.width - 20, y: a.y + a.height - size.height - 20, ...size });
  }

  function ensureWindow() {
    if (win) return;
    win = new BrowserWindow({
      ...SMALL, show: false, frame: false, transparent: true, resizable: false, hasShadow: false,
      focusable: false, skipTaskbar: true, alwaysOnTop: true, title: 'GrammaLinux suggestions',
      webPreferences: { preload: path.join(ROOT, 'live', 'preload.cjs'), sandbox: true, contextIsolation: true, spellcheck: false },
    });
    win.setVisibleOnAllWorkspaces(true);
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    win.webContents.on('will-navigate', (e) => e.preventDefault());
    win.on('closed', () => { win = null; });
    win.webContents.on('did-finish-load', push);
    win.loadFile(path.join(ROOT, 'live', 'live.html'));
  }

  function push(note) {
    if (!win || !state) return;
    win.webContents.send('state', {
      open, app: state.app, note: typeof note === 'string' ? note : '',
      issues: state.issues.map(({ word, message, kind, fixes, before, after }) => ({ word, message, kind, fixes, before, after })),
    });
  }

  function hide() {
    state = null;
    open = false;
    win?.hide();
  }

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
    if ((getSettings().liveBlocked ?? []).includes(msg.app)) { hide(); return; }
    const issues = [];
    let checked = 0;
    let skipped = 0;
    for (const [segment, text] of msg.segments.entries()) {
      if (!count(text, LETTERS)) continue;
      const found = await lintEnglish(text);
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
    if (!issues.length) open = false;
    ensureWindow();
    place();
    push();
    win.showInactive();
  }

  // Use the clipboard only when the app did not accept a direct edit.
  async function offerPaste(result, text) {
    if (text) await clipboard.writeText(text);
    if (result === 'selected') push(text ? 'Word selected. Press Ctrl+V to replace it.' : 'Text selected. Press Delete to remove it.');
    else push(text ? 'This app does not allow changes. The fix is copied, paste it yourself.' : 'This app does not allow changes. Remove the text yourself.');
  }

  function onMessage(line) {
    let msg;
    try { msg = JSON.parse(line); } catch { return; }
    if (msg.type === 'ready') {
      failures = 0;
      onStatus('on');
      // Load the checker and the badge now, so the first check is not late.
      ensureWindow();
      lint('Ready.').catch((e) => console.error('Checker failed to load:', e));
    }
    if (msg.type === 'clear') { pending = null; hide(); }
    if (msg.type === 'text') {
      last = { app: msg.app, at: Date.now() };
      pending = msg; check(msg).catch((e) => console.error('Live check failed:', e));
    }
    if (msg.type === 'fixed') {
      const text = replacements.get(msg.id);
      replacements.delete(msg.id);
      if (msg.result === 'selected' || msg.result === 'failed') offerPaste(msg.result, text).catch(console.error);
    }
  }

  function start() {
    if (proc) return;
    const python = process.env.GRAMMALINUX_PYTHON || '/usr/bin/python3';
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
  on('live-toggle', () => { open = !open && state.issues.length > 0; place(); push(); });
  on('live-fix', ({ issue, fix }) => {
    const i = state.issues[issue];
    const f = i?.fixes[fix];
    if (!f || !proc) return;
    const text = f.kind === 1 ? '' : f.kind === 2 ? i.word + f.text : f.text;
    const id = nextId++;
    replacements.set(id, text);
    proc.stdin.write(JSON.stringify({ id, gen: state.gen, segment: i.segment, start: i.start, end: i.end, text }) + '\n');
  });
  on('live-ignore', (n) => {
    const i = state.issues[n];
    if (!i) return;
    dismissed.add(i.word + i.message);
    state.issues.splice(n, 1);
    if (!state.issues.length) open = false;
    place();
    push();
  });
  on('live-add-word', async (n) => {
    const word = state.issues[n]?.word;
    if (!word) return;
    await addWord(word);
    if (pending) check(pending);
  });
  on('live-block', () => {
    saveSettings({ liveBlocked: [...new Set([...(getSettings().liveBlocked ?? []), state.app])] });
    hide();
  });
  app.on('will-quit', () => { const c = proc; proc = null; c?.kill(); });

  const status = () => ({ running: !!proc, last, error: error.trim() });
  return { start, stop, status };
}
