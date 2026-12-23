// Installs the small GNOME Shell extension that underlines need on Wayland.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const SOURCE = path.join(import.meta.dirname, 'gnome-extension');
const { uuid } = JSON.parse(fs.readFileSync(path.join(SOURCE, 'metadata.json'), 'utf8'));
const TARGET = path.join(os.homedir(), '.local/share/gnome-shell/extensions', uuid);
const OLD_UUID = 'grammalinux@anatolii-losovskyi.github.io'; // up to 0.5.0
const OLD_TARGET = path.join(path.dirname(TARGET), OLD_UUID);
const FILES = ['metadata.json', 'extension.js'];

export const isGnomeWayland = () => process.env.XDG_SESSION_TYPE === 'wayland' && /gnome/i.test(process.env.XDG_CURRENT_DESKTOP ?? '');
export const isInstalled = () => fs.existsSync(path.join(TARGET, 'metadata.json'));

function setEnabled(on) {
  const get = execFileSync('gsettings', ['get', 'org.gnome.shell', 'enabled-extensions'], { encoding: 'utf8' });
  const ids = new Set([...get.matchAll(/'([^']+)'/g)].map((m) => m[1]));
  ids.delete(OLD_UUID);
  if (on) ids.add(uuid); else ids.delete(uuid);
  execFileSync('gsettings', ['set', 'org.gnome.shell', 'enabled-extensions', `[${[...ids].map((i) => `'${i}'`).join(', ')}]`]);
}

function copy() {
  fs.mkdirSync(TARGET, { recursive: true });
  for (const f of FILES) fs.writeFileSync(path.join(TARGET, f), fs.readFileSync(path.join(SOURCE, f)));
}

export function install() { copy(); setEnabled(true); }
export function uninstall() { setEnabled(false); fs.rmSync(TARGET, { recursive: true, force: true }); }

// Replace the extension installed under the app's old name. Returns true if it did.
export function migrate() {
  if (!fs.existsSync(OLD_TARGET)) return false;
  install();
  fs.rmSync(OLD_TARGET, { recursive: true, force: true });
  return true;
}

// Keep an installed copy in step with the app.
export function refresh() {
  if (isInstalled() && FILES.some((f) => !fs.existsSync(path.join(TARGET, f)) || !fs.readFileSync(path.join(TARGET, f)).equals(fs.readFileSync(path.join(SOURCE, f))))) copy();
}
