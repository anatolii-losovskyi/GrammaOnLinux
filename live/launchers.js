// Chrome and Electron apps hide their text from accessibility tools unless they
// start with a flag. This adds the flag through per-user copies of their
// launchers in ~/.local/share/applications. System files are not changed.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const FLAG = '--force-renderer-accessibility';
const MARK = 'X-GramaLinux-Added=true';
const APPS = /(^|[^a-z])(claude|google-chrome|chromium|brave|microsoft-edge|vivaldi|opera|slack|discord|obsidian|code|codium|cursor|teams|signal|notion|element|mattermost|postman|chatgpt)([^a-z]|$)/i;

const home = os.homedir();
const USER_DIR = path.join(home, '.local/share/applications');
const SYSTEM_DIRS = [
  '/usr/share/applications', '/usr/local/share/applications', '/var/lib/snapd/desktop/applications',
  '/var/lib/flatpak/exports/share/applications', path.join(home, '.local/share/flatpak/exports/share/applications'),
];

function list(dir) {
  try { return fs.readdirSync(dir).filter((f) => f.endsWith('.desktop')); } catch { return []; }
}

export function addFlag(text) {
  return text.split('\n').filter((l) => !l.startsWith('DBusActivatable=')).map((line) => {
    if (!line.startsWith('Exec=') || line.includes(FLAG)) return line;
    const at = line.search(/\s(%|@@)/); // before file and URL placeholders
    return at < 0 ? `${line.trimEnd()} ${FLAG}` : `${line.slice(0, at)} ${FLAG}${line.slice(at)}`;
  }).join('\n').replace('[Desktop Entry]', `[Desktop Entry]\n${MARK}`);
}

export function findApps(dirs = SYSTEM_DIRS, userDir = USER_DIR) {
  const found = new Map();
  for (const dir of dirs) {
    for (const file of list(dir)) {
      if (!APPS.test(file) || found.has(file)) continue;
      const text = fs.readFileSync(path.join(dir, file), 'utf8');
      if (/^NoDisplay=true/m.test(text) || !/^Exec=/m.test(text)) continue;
      const target = path.join(userDir, file);
      // Leave launchers that the user customised alone.
      if (fs.existsSync(target) && !fs.readFileSync(target, 'utf8').includes(MARK)) continue;
      found.set(file, { target, text, name: text.match(/^Name=(.*)$/m)?.[1] ?? file });
    }
  }
  return [...found.values()];
}

export function enableApps(apps) {
  for (const a of apps) {
    fs.mkdirSync(path.dirname(a.target), { recursive: true });
    fs.writeFileSync(a.target, addFlag(a.text));
  }
}

export function restoreApps(userDir = USER_DIR) {
  const ours = list(userDir).map((f) => path.join(userDir, f)).filter((f) => fs.readFileSync(f, 'utf8').includes(MARK));
  ours.forEach((f) => fs.rmSync(f));
  return ours.length;
}
