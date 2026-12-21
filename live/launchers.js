// Chrome and Electron apps hide their text from accessibility tools unless they
// start with a flag. This adds the flag through per-user copies of their
// launchers in ~/.local/share/applications. System files are not changed.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export const FLAG = '--force-renderer-accessibility';
const MARK = 'X-GrammaLinux-Added=true';
const ANY_MARK = /^X-Gramm?aLinux-Added=true$/m; // includes the app's old name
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

function read(file) {
  try { return fs.readFileSync(file, 'utf8'); } catch { return ''; } // broken link or no access
}

export function addFlag(text) {
  return text.split('\n').filter((l) => !l.startsWith('DBusActivatable=')).map((line) => {
    if (!line.startsWith('Exec=') || line.includes(FLAG)) return line;
    const at = line.search(/\s(%|@@)/); // before file and URL placeholders
    return at < 0 ? `${line.trimEnd()} ${FLAG}` : `${line.slice(0, at)} ${FLAG}${line.slice(at)}`;
  }).join('\n').replace('[Desktop Entry]', `[Desktop Entry]\n${MARK}`);
}

const nameOf = (text, file) => text.match(/^Name=(.*)$/m)?.[1] ?? file;

// Returns the launchers to change, and the names of those the user customised.
export function findApps(dirs = SYSTEM_DIRS, userDir = USER_DIR) {
  const apps = new Map();
  const own = new Map();
  for (const file of list(userDir).filter((f) => APPS.test(f))) {
    const text = read(path.join(userDir, file));
    if (text && !ANY_MARK.test(text) && !text.includes(FLAG)) own.set(file, nameOf(text, file));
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
  return { apps: [...apps.values()], own: [...own.values()] };
}

export function enableApps(apps) {
  for (const a of apps) {
    fs.mkdirSync(path.dirname(a.target), { recursive: true });
    fs.writeFileSync(a.target, addFlag(a.text));
  }
}

export function restoreApps(userDir = USER_DIR) {
  const ours = list(userDir).map((f) => path.join(userDir, f)).filter((f) => ANY_MARK.test(read(f)));
  ours.forEach((f) => fs.rmSync(f));
  return ours.length;
}
