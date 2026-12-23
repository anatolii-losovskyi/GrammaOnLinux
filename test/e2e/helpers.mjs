import { execFileSync, spawn } from 'node:child_process';
import path from 'node:path';
import readline from 'node:readline';
import electron from 'electron';

export const ROOT = path.join(import.meta.dirname, '..', '..');
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const xdotool = (...args) => execFileSync('xdotool', args.map(String), { encoding: 'utf8' }).trim();
export const near = (a, b, by = 4) => a.length === b.length && a.every((v, i) => Math.abs(v - b[i]) <= by);

export async function until(what, fn, ms = 8000) {
  const end = Date.now() + ms;
  for (;;) {
    const value = await fn();
    if (value) return value;
    if (Date.now() > end) throw new Error(`Timed out: ${what}`);
    await sleep(25);
  }
}

export async function openTarget() {
  const child = spawn(electron, ['--no-sandbox', path.join(import.meta.dirname, 'target')], { stdio: ['pipe', 'pipe', 'ignore'] });
  const waiting = [];
  const next = () => new Promise((resolve) => waiting.push(resolve));
  readline.createInterface({ input: child.stdout }).on('line', (l) => {
    if (l.startsWith('RESULT ')) waiting.shift()?.(JSON.parse(l.slice(7)));
  });
  await next();
  const id = await until('the target window', () => {
    try { return xdotool('search', '--onlyvisible', '--name', '^e2e target$').split('\n')[0]; } catch { return ''; }
  });
  xdotool('windowactivate', '--sync', id);
  return {
    pid: child.pid,
    run(code) { const answer = next(); child.stdin.write(`${code}\n`); return answer; },
    close() { child.kill(); },
  };
}

export async function openMonitor() {
  const child = spawn(process.env.GRAMMAONLINUX_PYTHON || '/usr/bin/python3', [path.join(ROOT, 'live', 'monitor.py')], { stdio: ['pipe', 'pipe', 'inherit'] });
  const messages = [];
  readline.createInterface({ input: child.stdout }).on('line', (l) => messages.push(JSON.parse(l)));
  const monitor = {
    messages,
    last: (type) => messages.findLast((m) => m.type === type),
    send(msg) { child.stdin.write(`${JSON.stringify(msg)}\n`); },
    close() { child.kill(); },
    // Act as the checker: mark every place where one of the words is.
    async mark(text, ...words) {
      const msg = await until(`the text "${text.slice(-30)}"`, () => {
        const m = monitor.last('text');
        return m?.segments.join('').includes(text) && m.gen !== monitor.last('place')?.gen && m;
      });
      const items = msg.segments.flatMap((s, i) => words.flatMap((w) => [...s.matchAll(new RegExp(w, 'g'))].map((m) => [i, m.index, m.index + w.length])));
      items.sort((a, b) => a[1] - b[1]);
      monitor.send({ type: 'watch', gen: msg.gen, items });
      await until('the first place message', () => monitor.last('place')?.gen === msg.gen);
      return { gen: msg.gen, items };
    },
  };
  await until('the monitor', () => monitor.last('ready'));
  return monitor;
}
