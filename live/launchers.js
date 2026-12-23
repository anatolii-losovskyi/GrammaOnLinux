// Chrome and Electron apps hide their text from accessibility tools unless they
// start with a flag. This adds the flag through per-user copies of their
// launchers in ~/.local/share/applications. System files are not changed.
//
// Some apps, such as Claude, write their own launcher there and would undo that
// change. If such a launcher starts a plain command, a small wrapper with the
// same name goes in a personal folder that comes earlier in PATH.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export const FLAG = '--force-renderer-accessibility';
const MARK = 'X-GrammaOnLinux-Added=true';
const ANY_MARK = /^(?:# )?X-(?:GrammaOn|Gramma|Grama)Linux-Added=true$/m; // includes the app's old names
// Exact launcher names, so that unrelated apps never get the flag. Snap adds
// the snap's name in front, as in "slack_slack.desktop".
const APPS = new RegExp(`^(?:[a-z0-9-]+_)?(?:${[
  '(?:[a-z0-9-]+[.-])*claude(?:-[a-z]+)*', 'google-chrome(?:-beta|-unstable)?', 'com\\.google\\.chrome',
  'chromium(?:-browser)?', 'org\\.chromium\\.chromium', 'brave(?:-browser)?', 'com\\.brave\\.browser',
  'microsoft-edge(?:-beta|-dev)?', 'com\\.microsoft\\.edge', 'vivaldi(?:-stable)?', 'opera',
  'slack', 'com\\.slack\\.slack', 'discord', 'com\\.discordapp\\.discord',
  'obsidian', 'md\\.obsidian\\.obsidian', 'code', 'com\\.visualstudio\\.code', 'codium', 'com\\.vscodium\\.codium', 'cursor',
  'signal-desktop', 'org\\.signal\\.signal', 'element-desktop', 'im\\.riot\\.riot', 'mattermost-desktop', 'teams-for-linux',
].join('|')})\\.desktop$`, 'i');

const home = os.homedir();
const USER_DIR = path.join(home, '.local/share/applications');
const SYSTEM_DIRS = [
  ...(process.env.XDG_DATA_DIRS ?? '').split(':').filter(Boolean).map((d) => path.join(d, 'applications')),
  '/usr/share/applications', '/usr/local/share/applications', '/var/lib/snapd/desktop/applications',
  '/var/lib/flatpak/exports/share/applications', path.join(home, '.local/share/flatpak/exports/share/applications'),
];

function list(dir) {
  try { return fs.readdirSync(dir).filter((f) => f.endsWith('.desktop')); } catch { return []; }
}

// Returns '' for a broken link or a file without access. A limit keeps large
// program files from being read whole.
function read(file, limit = 1e6) {
  let fd;
  try {
    fd = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NONBLOCK);
    if (!fs.fstatSync(fd).isFile()) return '';
    const buffer = Buffer.alloc(limit);
    return buffer.toString('utf8', 0, fs.readSync(fd, buffer, 0, limit, 0));
  } catch { return ''; } finally { if (fd !== undefined) fs.closeSync(fd); }
}

export function addFlag(text) {
  return text.split('\n').filter((l) => !l.startsWith('DBusActivatable=')).map((line) => {
    if (!line.startsWith('Exec=') || line.includes(FLAG)) return line;
    const at = line.search(/\s(%|@@)/); // before file and URL placeholders
    return at < 0 ? `${line.trimEnd()} ${FLAG}` : `${line.slice(0, at)} ${FLAG}${line.slice(at)}`;
  }).join('\n').replace('[Desktop Entry]', `[Desktop Entry]\n${MARK}`);
}

const nameOf = (text, file) => text.match(/^Name=(.*)$/m)?.[1] ?? file;

function isProgram(file) {
  try { fs.accessSync(file, fs.constants.X_OK); return fs.statSync(file).isFile(); } catch { return false; }
}

// Decide where a wrapper for a launcher's command can go, or return null.
export function planWrapper(text, pathVar = process.env.PATH ?? '', homeDir = home) {
  const command = text.match(/^Exec=([\w.+-]+)(?:\s|$)/m)?.[1];
  if (!command) return null;
  const dirs = pathVar.split(':').filter(Boolean);
  const real = dirs.map((d) => path.join(d, command)).find((f) => isProgram(f) && !ANY_MARK.test(read(f, 300)));
  if (!real) return null;
  const dir = dirs.slice(0, dirs.indexOf(path.dirname(real))).find((d) => d.startsWith(`${homeDir}/`));
  if (!dir) return null;
  const wrapper = path.join(dir, command);
  if (fs.lstatSync(wrapper, { throwIfNoEntry: false }) && !ANY_MARK.test(read(wrapper, 300))) return null;
  return { wrapper, real };
}

// Returns the apps to change, and the names of those that cannot be changed.
export function findApps({ dirs = SYSTEM_DIRS, userDir = USER_DIR, pathVar, homeDir } = {}) {
  const apps = new Map();
  const own = [];
  for (const file of list(userDir).filter((f) => APPS.test(f))) {
    const text = read(path.join(userDir, file));
    if (!text || ANY_MARK.test(text) || text.includes(FLAG)) continue;
    const plan = planWrapper(text, pathVar, homeDir);
    if (plan) apps.set(file, { ...plan, name: nameOf(text, file) });
    else own.push(nameOf(text, file));
  }
  for (const dir of dirs) {
    for (const file of list(dir)) {
      if (!APPS.test(file) || apps.has(file)) continue;
      const text = read(path.join(dir, file));
      if (/^NoDisplay=true/m.test(text) || !/^Exec=/m.test(text)) continue;
      const target = path.join(userDir, file);
      if (fs.lstatSync(target, { throwIfNoEntry: false }) && !ANY_MARK.test(read(target))) continue;
      apps.set(file, { target, text, name: nameOf(text, file) });
    }
  }
  return { apps: [...apps.values()], own };
}

export function enableApps(apps) {
  for (const a of apps) {
    const file = a.wrapper ?? a.target;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    if (a.wrapper) {
      const quoted = `'${a.real.replaceAll("'", "'\\''")}'`;
      fs.writeFileSync(file, `#!/bin/sh\n# ${MARK}\nexec ${quoted} ${FLAG} "$@"\n`, { mode: 0o755 });
      fs.chmodSync(file, 0o755);
    } else {
      fs.writeFileSync(file, addFlag(a.text));
    }
  }
}

export function restoreApps({ userDir = USER_DIR, homeDir = home } = {}) {
  const wrappers = ['.local/bin', 'bin'].map((d) => path.join(homeDir, d)).flatMap((d) => {
    try { return fs.readdirSync(d).map((f) => path.join(d, f)); } catch { return []; }
  });
  const ours = [...list(userDir).map((f) => path.join(userDir, f)), ...wrappers].filter((f) => ANY_MARK.test(read(f, 300)));
  ours.forEach((f) => fs.rmSync(f));
  return ours.length;
}

// Chrome and Electron apps that are running now.
export function runningApps() {
  const info = (pid) => {
    try {
      const stat = fs.readFileSync(`/proc/${pid}/stat`, 'utf8');
      return {
        args: fs.readFileSync(`/proc/${pid}/cmdline`, 'utf8').replaceAll('\0', ' '),
        parent: stat.slice(stat.lastIndexOf(')') + 2).split(' ')[1],
      };
    } catch { return null; }
  };
  const found = new Map();
  for (const pid of fs.readdirSync('/proc').filter((p) => /^\d+$/.test(p))) {
    let id = pid;
    let p = info(id);
    if (!p?.args.includes('--type=renderer')) continue;
    while (p && p.args.includes('--type=')) { id = p.parent; p = info(id); }
    if (!p || id === '1' || id === String(process.pid) || found.has(id)) continue;
    found.set(id, { pid: Number(id), name: path.basename(p.args.split(' ')[0]), sandboxed: fs.existsSync(`/proc/${id}/root/.flatpak-info`) });
  }
  return [...found.values()];
}

// Those that accessibility tools cannot see, so they need a restart. The list
// holds [name, process id]. Flatpak apps hide their process id, so go by name.
export function hiddenApps(running, visible) {
  const pids = new Set(visible.map(([, pid]) => pid));
  const names = visible.map(([name]) => name.toLowerCase()).filter(Boolean);
  return running.filter((a) => !pids.has(a.pid) && !(a.sandboxed && names.some((n) => n.includes(a.name.toLowerCase()) || a.name.toLowerCase().includes(n))));
}
