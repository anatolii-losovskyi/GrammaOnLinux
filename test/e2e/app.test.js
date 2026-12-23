// Runs the whole app: a mistake typed in another program is found, shown next
// to the word and fixed with a click.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { after, before, test } from 'node:test';
import electron from 'electron';
import { ROOT, openTarget, sleep, until, xdotool } from './helpers.mjs';

let app, target;
before(async () => {
  const command = process.env.GRAMMAONLINUX_APP ? [process.env.GRAMMAONLINUX_APP] : [electron, ROOT];
  app = spawn(command[0], [...command.slice(1), '--no-sandbox', '--hidden'], { stdio: 'inherit' });
  await sleep(4000);
  target = await openTarget();
});
after(() => { target?.close(); app?.kill(); });

const visible = (name) => {
  try { return xdotool('search', '--onlyvisible', '--name', name).split('\n')[0]; } catch { return ''; }
};
function geometry(id) {
  const out = xdotool('getwindowgeometry', '--shell', id);
  return Object.fromEntries(out.split('\n').map((l) => l.split('=')).map(([k, v]) => [k, Number(v)]));
}

test('a mistake gets a badge in its field, a card and a fix', async () => {
  await target.run('write("")');
  xdotool('type', '--delay', 20, 'We will meet tomorow at the office. ');
  const badge = await until('the badge', () => visible('^GrammaOnLinux suggestions$'), 15000);
  await until('the underline', () => visible('^GrammaOnLinux underlines$'));

  const g = geometry(badge);
  const [x, y, w, h] = await target.run('boxRect()');
  assert.ok(g.X >= x && g.Y >= y && g.X + g.WIDTH <= x + w && g.Y + g.HEIGHT <= y + h, `badge ${JSON.stringify(g)}, field ${[x, y, w, h]}`);

  const word = await target.run('where(13, 20)');
  xdotool('mousemove', word[0] + word[2] / 2 | 0, word[1] + word[3] / 2 | 0);
  await until('the card', () => geometry(badge).WIDTH > 200);
  await sleep(400);
  const card = geometry(badge);
  // The first fix is the first button under the sentence and the explanation.
  for (let dy = 60; dy < card.HEIGHT && (await target.run('box.textContent')).includes('tomorow'); dy += 14) {
    xdotool('mousemove', card.X + 40, card.Y + dy, 'click', 1);
    await sleep(500);
  }
  assert.match(await target.run('box.textContent'), /We will meet tomorrow at the office\./);
});
