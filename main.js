// GrammaOnLinux: unofficial Linux desktop client for the Grammarly web editor,
// plus a hotkey window that checks selected text offline with Harper.
import {
  app, BrowserWindow, Menu, Notification, Tray, clipboard, dialog, globalShortcut,
  ipcMain, nativeImage, session, shell,
} from 'electron';
import fs from 'node:fs';
import path from 'node:path';
import { LocalLinter, Dialect } from 'harper.js';
import { slimBinary } from 'harper.js/slimBinary';
import { LOGIN_HOSTS, hostIn, mayNavigate, parse } from './navigation.js';
import { improve } from './suggest.js';
import { createLive } from './live/live.js';
import * as gnome from './live/gnome.js';
import { FLAG, enableApps, findApps, hiddenApps, restoreApps, runningApps } from './live/launchers.js';

const HOME = 'https://app.grammarly.com/';
const HOTKEY = 'Control+Alt+G';
const DIR = import.meta.dirname;
const ICON = path.join(DIR, 'assets', 'icon.png');

let mainWin, checkWin, tray, linter, live;
let liveStatus = 'off';
let quitting = false;

// Lets Wayland desktops that support it (KDE, recent GNOME) offer the hotkey.
app.commandLine.appendSwitch('enable-features', 'GlobalShortcutsPortal');

// Wayland does not let an app place its own windows, which the suggestion badge
// needs, so restart once through XWayland when it is available.
// Electron fills in this switch itself, so check its value, not its presence.
const X11_FLAG = '--ozone-platform=x11';
const viaXWayland = process.env.DISPLAY && !process.argv.includes(X11_FLAG)
  && app.commandLine.getSwitchValue('ozone-platform') === 'wayland';

// The app was called GrammaLinux up to 0.5.0, and GramaLinux up to 0.2.0.
// Keep the settings and sign-in from the newest one found.
const OLD_NAMES = ['GrammaLinux', 'GramaLinux'];

function migrateOldName() {
  const config = app.getPath('appData');
  const to = path.join(config, 'GrammaOnLinux');
  if (fs.existsSync(path.join(to, 'Partitions'))) return;
  const from = OLD_NAMES.map((n) => path.join(config, n)).find((d) => fs.existsSync(d));
  if (!from || fs.lstatSync(path.join(from, 'SingletonLock'), { throwIfNoEntry: false })) return;
  try {
    fs.cpSync(from, to, { recursive: true, force: true });
    fs.rmSync(from, { recursive: true, force: true });
  } catch (err) {
    console.warn('Could not move the old settings:', err.message);
  }
}

/* ---------- helpers ---------- */

function openOutside(url) {
  if (['https:', 'http:', 'mailto:'].includes(parse(url)?.protocol)) shell.openExternal(url);
}

/* ---------- settings ---------- */

const settingsPath = () => path.join(app.getPath('userData'), 'settings.json');

function loadSettings() {
  try { return JSON.parse(fs.readFileSync(settingsPath(), 'utf8')); } catch { return {}; }
}

function saveSettings(patch) {
  fs.mkdirSync(app.getPath('userData'), { recursive: true });
  fs.writeFileSync(settingsPath(), JSON.stringify({ ...loadSettings(), ...patch }, null, 2));
}

/* ---------- Grammarly window ---------- */

const remotePrefs = { partition: 'persist:grammarly', sandbox: true, contextIsolation: true, nodeIntegration: false, spellcheck: false };

function guardRemote(win) {
  const wc = win.webContents;

  // Always show which site is loaded, so a sign-in page can be recognised.
  const title = () => {
    const host = parse(wc.getURL())?.hostname;
    win.setTitle(host ? `${host} – GrammaOnLinux` : 'GrammaOnLinux');
  };
  win.on('page-title-updated', (e) => { e.preventDefault(); title(); });
  wc.on('did-navigate', title);

  wc.on('will-navigate', (e) => {
    if (mayNavigate(wc.getURL(), e.url)) return;
    e.preventDefault();
    openOutside(e.url);
  });

  wc.setWindowOpenHandler(({ url }) => {
    if (url === 'about:blank' || hostIn(url, LOGIN_HOSTS)) {
      return {
        action: 'allow',
        overrideBrowserWindowOptions: { width: 560, height: 720, icon: ICON, autoHideMenuBar: true, webPreferences: remotePrefs },
      };
    }
    openOutside(url);
    return { action: 'deny' };
  });
  wc.on('did-create-window', guardRemote);

  wc.on('context-menu', (_e, p) => {
    const items = [];
    if (p.isEditable) items.push({ role: 'cut' });
    if (p.selectionText || p.isEditable) items.push({ role: 'copy' });
    if (p.isEditable) items.push({ role: 'paste' });
    items.push({ role: 'selectAll' });
    Menu.buildFromTemplate(items).popup({ window: win });
  });
}

function showMain() {
  if (!mainWin) {
    mainWin = new BrowserWindow({ width: 1240, height: 820, icon: ICON, title: 'GrammaOnLinux', webPreferences: remotePrefs });
    guardRemote(mainWin);
    mainWin.webContents.on('did-fail-load', (_e, code, desc, _url, isMainFrame) => {
      if (isMainFrame && code !== -3) {
        mainWin.loadFile(path.join(DIR, 'ui', 'offline.html'), { query: { reason: desc || String(code) } });
      }
    });
    mainWin.on('close', (e) => {
      if (!quitting) { e.preventDefault(); mainWin.hide(); }
    });
    mainWin.on('closed', () => { mainWin = null; });
    mainWin.loadURL(HOME);
  }
  if (mainWin.isMinimized()) mainWin.restore();
  mainWin.show();
  mainWin.focus();
}

async function signOut() {
  const { response } = await dialog.showMessageBox({
    type: 'question', buttons: ['Cancel', 'Sign out'], defaultId: 0, cancelId: 0,
    message: 'Sign out of Grammarly on this computer?',
    detail: 'This clears the saved session. Your Grammarly documents stay in your account.',
  });
  if (response !== 1) return;
  await session.fromPartition('persist:grammarly').clearStorageData();
  mainWin?.loadURL(HOME);
}

/* ---------- quick check window ---------- */

async function grabText() {
  // Selected text first (middle-click buffer), then the normal clipboard.
  const read = (board) => board.readText().catch(() => '');
  const selected = await read(clipboard.selection);
  return selected.trim() ? selected : read(clipboard);
}

function showCheck() {
  // Wayland only hands the selection to a focused window, so read after focus.
  const deliver = () => setTimeout(async () => {
    const text = await grabText();
    checkWin?.webContents.send('text', text);
  }, 150);

  if (checkWin) {
    checkWin.show();
    checkWin.focus();
    deliver();
    return;
  }
  checkWin = new BrowserWindow({
    width: 860, height: 560, minWidth: 560, minHeight: 360, icon: ICON,
    title: 'Quick check – GrammaOnLinux', autoHideMenuBar: true, show: false,
    webPreferences: { preload: path.join(DIR, 'preload.cjs'), sandbox: true, contextIsolation: true, spellcheck: false },
  });
  checkWin.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  checkWin.webContents.on('will-navigate', (e) => e.preventDefault());
  checkWin.on('closed', () => { checkWin = null; });
  checkWin.webContents.once('did-finish-load', () => {
    checkWin.show();
    checkWin.focus();
    deliver();
  });
  checkWin.loadFile(path.join(DIR, 'ui', 'check.html'));
}

function getLinter() {
  linter ??= (async () => {
    const l = new LocalLinter({ binary: slimBinary, dialect: Dialect[loadSettings().dialect] ?? Dialect.American });
    await l.setup();
    const words = loadSettings().words ?? [];
    if (words.length) await l.importWords(words);
    return l;
  })();
  return linter;
}

function fromCheck(e) {
  return !!checkWin && e.sender === checkWin.webContents;
}

function handle(name, fn) {
  ipcMain.handle(name, (e, arg) => {
    if (!fromCheck(e)) throw new Error('Not allowed');
    return fn(arg);
  });
}

async function lintText(text) {
  const l = await getLinter();
  const groups = await l.organizedLints(String(text), { language: 'plaintext' });
  // Offsets are UTF-16 units, the same as in a JavaScript string.
  const found = Object.entries(groups).flatMap(([rule, lints]) => lints.map((x) => {
    const { start, end } = x.span();
    return {
      rule, start, end,
      message: x.message(),
      kind: x.lint_kind_pretty(),
      fixes: x.suggestions().map((s) => ({ kind: s.kind(), text: s.get_replacement_text() })),
    };
  }));
  // Rules can overlap. Keep one suggestion for each place.
  return improve(String(text), found).sort((p, q) => p.start - q.start || q.end - p.end)
    .filter((x, i, all) => !all.slice(0, i).some((y) => y.end > x.start));
}

async function addWord(word) {
  saveSettings({ words: [...new Set([...(loadSettings().words ?? []), String(word)])] });
  await (await getLinter()).importWords([String(word)]);
}

function setupIpc() {
  handle('lint', lintText);
  handle('copy', (text) => clipboard.writeText(String(text)));
  handle('clipboard', () => clipboard.readText());
  handle('add-word', addWord);
  handle('open-grammarly', async (text) => {
    await clipboard.writeText(String(text));
    showMain();
  });
}

/* ---------- tray, menu, autostart ---------- */

const autostartPath = () => path.join(app.getPath('appData'), 'autostart', 'grammaonlinux.desktop');

function setAutostart(on) {
  if (!on) { fs.rmSync(autostartPath(), { force: true }); return; }
  const exe = process.env.APPIMAGE || process.execPath;
  const args = app.isPackaged ? '' : ` "${DIR}"`;
  fs.mkdirSync(path.dirname(autostartPath()), { recursive: true });
  fs.writeFileSync(autostartPath(),
    `[Desktop Entry]\nType=Application\nName=GrammaOnLinux\nExec="${exe}"${args} --hidden\nTerminal=false\n`);
}

// Apps that were open before accessibility was turned on stay invisible.
async function appsToRestart() {
  const { apps: visible } = await live.inspect() ?? {};
  return visible ? [...new Set(hiddenApps(runningApps(), visible).map((a) => a.name))] : [];
}

// Tell the user once, when GrammaOnLinux has just turned accessibility on.
let notice;
function onLiveReady({ wasOn }) {
  setTimeout(checkShell, 5000);
  if (wasOn || notice) return;
  setTimeout(async () => {
    const names = await appsToRestart();
    if (!names.length || !Notification.isSupported()) return;
    notice = new Notification({ title: 'Restart these apps to get suggestions', body: `${names.join(', ')}\nQuit them completely, also from the tray, and open them again.`, icon: ICON });
    notice.on('click', showStatus);
    notice.show();
  }, 3000);
}

async function setupApps() {
  const { apps, own } = findApps();
  const skipped = own.length
    ? `\n\nCannot be changed automatically: ${own.join(', ')}. Add ${FLAG} to the command in their launcher.` : '';
  if (!apps.length) {
    await dialog.showMessageBox({ message: 'No supported Chrome or Electron apps found.', detail: skipped.trim() });
    return;
  }
  const { response } = await dialog.showMessageBox({
    type: 'question', buttons: ['Not now', 'Turn on'], defaultId: 1, cancelId: 0,
    message: 'Force live suggestions in these apps?',
    detail: `${apps.map((a) => `• ${a.name}`).join('\n')}\n\nMost apps do not need this. Use it only for an app that shows no suggestions after a restart. GrammaOnLinux adds an accessibility option to how they start, for your user only. `
      + 'Other accessibility tools can then read text in these apps too, and they may use a little more memory. You can undo this from the GrammaOnLinux menu.' + skipped,
  });
  if (response !== 1) return;
  try {
    enableApps(apps);
  } catch (err) {
    await dialog.showMessageBox({ type: 'error', message: 'Could not change the launchers.', detail: err.message });
    return;
  }
  await dialog.showMessageBox({ message: 'Suggestions are turned on.', detail: 'Quit these apps completely, also from the tray, and open them again from the app menu.' });
}

async function setupUnderlines() {
  saveSettings({ askedUnderlines: true });
  const { response } = await dialog.showMessageBox({
    type: 'question', buttons: ['Not now', 'Install'], defaultId: 1, cancelId: 0,
    message: 'Underline mistakes inside other apps?',
    detail: 'On Wayland only GNOME itself knows where windows are, so this needs a small GNOME Shell extension that comes with GrammaOnLinux. '
      + 'It reads the position of the active window, draws the underlines, and can press only Ctrl+V and Delete to apply a fix that you choose. '
      + 'It answers only GrammaOnLinux, but a malicious program that already runs as your user could imitate it.\n\nIt starts after you log out and log in again.',
  });
  if (response !== 1) return;
  try {
    gnome.install();
    setupMenus();
    await dialog.showMessageBox({ message: 'Installed. Log out and log in again to see underlines.' });
  } catch (err) {
    await dialog.showMessageBox({ type: 'error', message: 'Could not install the extension.', detail: err.message });
  }
}

async function removeUnderlines() {
  try {
    gnome.uninstall();
    setupMenus();
    await dialog.showMessageBox({ message: 'The GNOME extension was removed.' });
  } catch (err) {
    await dialog.showMessageBox({ type: 'error', message: 'Could not remove the extension.', detail: err.message });
  }
}

const SHELL_PROBLEM = 'GNOME extension for underlines is installed but does not answer. Log out and log in again. If that does not help, check that extensions are turned on in the Extensions app.';

function underlineStatus(shell, why) {
  if (!gnome.isInstalled()) return '✗ GNOME extension for underlines is not installed.';
  if (shell !== 'ok') return `✗ ${SHELL_PROBLEM} (${shell ?? 'no answer'})`;
  return `✓ GNOME extension for underlines is running.${why ? `\n✗ No underlines in the last text field: ${why}.` : ''}`;
}

// Without this, a user cannot know why there are no underlines.
let shellNotice;
async function checkShell() {
  if (shellNotice || !gnome.isGnomeWayland() || !gnome.isInstalled() || !Notification.isSupported()) return;
  const { shell } = await live.inspect() ?? {};
  if (!shell || shell === 'ok' || shellNotice) return;
  shellNotice = new Notification({ title: 'Log out and log in again to see underlines', body: 'The GNOME extension of GrammaOnLinux is installed but not running yet.', icon: ICON });
  shellNotice.on('click', showStatus);
  shellNotice.show();
}

async function showStatus() {
  const s = live.status();
  const { apps: visible, shell } = await live.inspect() ?? {};
  const running = runningApps();
  const hidden = visible ? hiddenApps(running, visible) : [];
  const lines = [
    s.running ? '✓ Live suggestions are running.' : `✗ Live suggestions are not running.${s.error ? `\n${s.error}` : ''}`,
    s.last ? `✓ Last text field read: ${s.last.app || 'unknown app'}, ${Math.round((Date.now() - s.last.at) / 1000)} s ago.`
      : '✗ No text field has been read yet.',
    ...(gnome.isGnomeWayland() ? [underlineStatus(shell, s.why)] : []),
    ...(visible ? running.map((a) => (hidden.includes(a) ? `✗ ${a.name}: needs a restart.` : `✓ ${a.name}: ready.`)) : []),
  ];
  const names = [...new Set(hidden.map((a) => a.name))];
  const hint = names.length ? `Quit completely, also from the tray, and open again: ${names.join(', ')}.` : '';
  const detail = `${lines.join('\n')}\n\n${hint ? `${hint}\n\n` : ''}If an app that is ready still shows nothing, choose “Force in apps…” below.\nSuggestions are for English text only.\nGrammaOnLinux ${app.getVersion()}, ${process.env.XDG_SESSION_TYPE ?? 'unknown'} session.`;
  const { response } = await dialog.showMessageBox({ message: 'Live suggestions status', detail, buttons: ['Close', 'Copy', 'Force in apps…'], defaultId: 0, cancelId: 0 });
  if (response === 1) await clipboard.writeText(detail);
  if (response === 2) await setupApps();
}

async function undoApps() {
  const n = restoreApps();
  await dialog.showMessageBox({ message: n ? `Restored ${n} launcher${n === 1 ? '' : 's'}. Restart those apps.` : 'There is nothing to undo.' });
}

async function askOnce() {
  if (!loadSettings().askedUnderlines && gnome.isGnomeWayland() && !gnome.isInstalled()) await setupUnderlines();
}

function setLive(on) {
  saveSettings({ live: on });
  if (on) live.start(); else live.stop();
}

function setDialect(name) {
  saveSettings({ dialect: name });
  linter = undefined;
  setupMenus();
}

function appItems() {
  return [
    { label: 'Open Grammarly', click: showMain },
    { label: `Check selected text (${HOTKEY.replace('Control', 'Ctrl')})`, click: showCheck },
    { type: 'separator' },
    { label: liveStatus === 'failed' ? 'Live suggestions (not available, see README)' : 'Live suggestions', type: 'checkbox', checked: loadSettings().live !== false, click: (i) => setLive(i.checked) },
    { label: 'Force in Chrome and Electron apps…', click: setupApps },
    { label: 'Undo changes to those apps', click: undoApps },
    { label: 'Why are there no suggestions?', click: showStatus },
    ...(!gnome.isGnomeWayland() ? [] : gnome.isInstalled() ? [{ label: 'Remove underlines from GNOME', click: removeUnderlines }] : [{ label: 'Underline mistakes in GNOME…', click: setupUnderlines }]),
    { label: 'Reset badge position', click: () => saveSettings({ badge: {} }) },
    { label: 'Clear list of turned-off apps', click: () => { saveSettings({ liveBlocked: [] }); live.sendBlocked(); } },
    { type: 'separator' },
    {
      label: 'Offline check: English variant',
      submenu: ['American', 'British', 'Canadian', 'Australian'].map((d) => ({
        label: d, type: 'radio', checked: (loadSettings().dialect ?? 'American') === d, click: () => setDialect(d),
      })),
    },
    { label: 'Start at login', type: 'checkbox', checked: fs.existsSync(autostartPath()), click: (i) => { setAutostart(i.checked); setupMenus(); } },
    { label: 'Sign out of Grammarly…', click: signOut },
    { type: 'separator' },
    { label: 'Quit', accelerator: 'Ctrl+Q', click: () => app.quit() },
  ];
}

function setupMenus() {
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: 'GrammaOnLinux', submenu: appItems() },
    { role: 'editMenu' },
    {
      label: 'View',
      submenu: [
        { label: 'Grammarly home', click: () => { showMain(); mainWin.loadURL(HOME); } },
        { label: 'Back', accelerator: 'Alt+Left', click: () => mainWin?.webContents.navigationHistory.goBack() },
        { role: 'reload' }, { type: 'separator' },
        { role: 'zoomIn' }, { role: 'zoomOut' }, { role: 'resetZoom' }, { role: 'togglefullscreen' },
      ],
    },
  ]));
  if (!tray) {
    tray = new Tray(nativeImage.createFromPath(ICON).resize({ width: 22, height: 22 }));
    tray.setToolTip('GrammaOnLinux');
    tray.on('click', showMain);
  }
  tray.setContextMenu(Menu.buildFromTemplate(appItems()));
}

/* ---------- start ---------- */

function route(argv) {
  if (argv.includes('--check')) showCheck();
  else if (!argv.includes('--hidden')) showMain();
}

if (viaXWayland) {
  app.relaunch({ execPath: process.env.APPIMAGE || process.execPath, args: [...process.argv.slice(1), X11_FLAG] });
  app.exit(0);
} else if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  migrateOldName();
  app.on('second-instance', (_e, argv) => app.whenReady().then(() => route(argv)));
  app.on('before-quit', () => { quitting = true; });
  app.on('window-all-closed', () => {}); // stay available for the hotkey
  app.on('will-quit', () => globalShortcut.unregisterAll());

  app.whenReady().then(() => {
    const allowed = ['clipboard-read', 'clipboard-sanitized-write', 'fullscreen'];
    const ses = session.fromPartition('persist:grammarly');
    ses.setPermissionRequestHandler((_wc, perm, cb, d) => cb(allowed.includes(perm) && hostIn(d.requestingUrl, ['grammarly.com'])));
    ses.setPermissionCheckHandler((_wc, perm, origin) => allowed.includes(perm) && hostIn(origin, ['grammarly.com']));

    for (const name of OLD_NAMES) {
      const old = path.join(app.getPath('appData'), 'autostart', `${name.toLowerCase()}.desktop`);
      if (fs.existsSync(old)) { fs.rmSync(old); setAutostart(true); }
    }
    setupIpc();
    setupMenus();
    if (!globalShortcut.register(HOTKEY, showCheck)) {
      console.warn(`Could not register ${HOTKEY}. Bind "grammaonlinux --check" in your desktop's keyboard settings.`);
    }
    live = createLive({
      lint: lintText,
      isEnglish: async (text) => (await getLinter()).isLikelyEnglish(text),
      addWord, getSettings: loadSettings, saveSettings,
      onReady: onLiveReady,
      onStatus: (status) => { liveStatus = status; setupMenus(); },
    });
    if (loadSettings().live !== false) live.start();
    route(process.argv);
    try {
      if (gnome.migrate()) {
        setupMenus();
        dialog.showMessageBox({ message: 'GrammaLinux is now GrammaOnLinux.', detail: 'Its GNOME extension was updated too. Log out and log in again to see underlines.' });
      }
      gnome.refresh();
    } catch (err) { console.warn('Could not update the GNOME extension:', err.message); }
    // Ask once each, because these need the user's permission.
    if (!process.argv.includes('--hidden') && !process.argv.includes('--check') && loadSettings().live !== false) askOnce();
  });
}
