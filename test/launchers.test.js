import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { FLAG, addFlag, enableApps, findApps, hiddenApps, restoreApps } from '../live/launchers.js';

function sandbox() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'grammaonlinux-'));
  const put = (file, text, mode) => {
    const full = path.join(root, file);
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, text, { mode });
    return full;
  };
  const homeDir = path.join(root, 'home');
  const userDir = path.join(homeDir, '.local/share/applications');
  const bin = path.join(homeDir, '.local/bin');
  fs.mkdirSync(bin, { recursive: true });
  return { root, put, bin, options: { dirs: [path.join(root, 'sys')], userDir, homeDir, pathVar: `${bin}:${path.join(root, 'usr')}` } };
}

test('adds the flag before file and URL placeholders', () => {
  assert.match(addFlag('[Desktop Entry]\nExec=env A=/x slack %U'), new RegExp(`slack ${FLAG} %U`));
  assert.match(addFlag('[Desktop Entry]\nExec=flatpak run x @@u %U @@'), new RegExp(`x ${FLAG} @@u`));
});

test('copies system launchers and removes the copies again', () => {
  const { put, options } = sandbox();
  put('sys/google-chrome.desktop', '[Desktop Entry]\nName=Google Chrome\nExec=/usr/bin/google-chrome-stable %U\n');
  put('sys/qr-code-generator.desktop', '[Desktop Entry]\nName=QR\nExec=qr\n');
  const { apps } = findApps(options);
  assert.deepEqual(apps.map((a) => a.name), ['Google Chrome']);
  enableApps(apps);
  assert.equal(restoreApps(options), 1);
  assert.deepEqual(fs.readdirSync(options.userDir), []);
});

test('wraps an app that generates its own launcher', () => {
  const { put, bin, options } = sandbox();
  put('usr/claude-desktop', '#!/bin/sh\necho "$@"\n', 0o755);
  put('sys/com.anthropic.Claude.desktop', '[Desktop Entry]\nName=Claude\nExec=claude-desktop %U\n');
  const own = put('home/.local/share/applications/com.anthropic.Claude.desktop', '[Desktop Entry]\nName=Claude\nExec=claude-desktop %U\nX-Claude-Generated=true\n');
  const before = fs.readFileSync(own, 'utf8');
  enableApps(findApps(options).apps);
  enableApps(findApps(options).apps); // running it twice must not wrap the wrapper
  assert.equal(execFileSync(path.join(bin, 'claude-desktop'), ['claude://a b'], { encoding: 'utf8' }).trim(), `${FLAG} claude://a b`);
  assert.equal(fs.readFileSync(own, 'utf8'), before);
  assert.equal(restoreApps(options), 1);
  assert.deepEqual(fs.readdirSync(bin), []);
});

test('reports launchers that it cannot change', () => {
  const { put, options } = sandbox();
  put('home/.local/share/applications/cursor.desktop', '[Desktop Entry]\nName=Cursor\nExec=/opt/cursor.AppImage %U\n');
  assert.deepEqual(findApps(options), { apps: [], own: ['Cursor'] });
});

test('restores launchers changed under the old app names', () => {
  const { put, options } = sandbox();
  for (const n of ['Grama', 'Gramma', 'GrammaOn']) put(`home/.local/share/applications/${n}.desktop`, `[Desktop Entry]\nX-${n}Linux-Added=true\nExec=x\n`);
  put('home/.local/share/applications/other.desktop', '[Desktop Entry]\nExec=x\n');
  assert.equal(restoreApps(options), 3);
});

test('names only the apps that accessibility tools cannot see', () => {
  const running = [{ pid: 10, name: 'slack' }, { pid: 20, name: 'claude-desktop' }, { pid: 30, name: 'discord', sandboxed: true }];
  assert.deepEqual(hiddenApps(running, [['Slack', 10], ['Discord', 99]]).map((a) => a.name), ['claude-desktop']);
  assert.equal(hiddenApps(running, []).length, 3);
});
