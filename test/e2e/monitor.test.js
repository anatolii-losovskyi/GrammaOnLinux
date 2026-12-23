// Reads, follows and edits text in a real Electron app through monitor.py.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { near, openMonitor, openTarget, sleep, until, xdotool } from './helpers.mjs';

let monitor, target;
before(async () => {
  monitor = await openMonitor();
  monitor.send({ type: 'blocked', apps: [] });
  target = await openTarget();
});
after(() => { target?.close(); monitor?.close(); });

test('an app without the accessibility flag is read', async () => {
  await target.run('write("")');
  xdotool('type', '--delay', 20, 'I has a tomorow plan');
  await until('typed text', () => monitor.last('text')?.segments.join('').includes('I has a tomorow plan'));
});

test('underlines and the field are where the text is', async () => {
  await target.run('write("I has a tomorow plan for you ")');
  await monitor.mark('plan for you', 'tomorow');
  await until('an underline', () => monitor.last('place').rects.length, 400);
  const { rects, field } = monitor.last('place');
  assert.ok(near(rects[0].slice(1), await target.run('where(8, 15)')), JSON.stringify(rects));
  assert.ok(near(field, await target.run('boxRect()'), 6), JSON.stringify(field));
});

test('underlines follow the words while the user types', async () => {
  await target.run('write("One tomorow and two paragraf here ")');
  const { gen } = await monitor.mark('paragraf here', 'tomorow', 'paragraf');
  await target.run('caret(3)');
  for (const k of ['space', 'v', 'e', 'r', 'y']) { xdotool('key', k); await sleep(90); }
  await sleep(120);
  const place = monitor.last('place');
  assert.equal(place.gen, gen);
  assert.equal(place.rects.length, 2);
  assert.ok(near(place.rects[0].slice(1), await target.run('where(9, 16)')), JSON.stringify(place.rects));
  assert.ok(near(place.rects[1].slice(1), await target.run('where(25, 33)')), JSON.stringify(place.rects));
});

test('a word that is being changed loses its underline', async () => {
  await target.run('write("One tomorow and two paragraf here ")');
  await monitor.mark('paragraf here', 'tomorow', 'paragraf');
  await target.run('caret(7)');
  xdotool('key', 'x');
  await until('one underline', () => monitor.last('place').rects.length === 1, 400);
  assert.equal(monitor.last('place').rects[0][0], 1);
});

test('the end of a long text is underlined', async () => {
  const text = 'This is the tomorow line of a long text. '.repeat(200);
  await target.run(`write(${JSON.stringify(`${text}END `)})`);
  await monitor.mark('END', 'tomorow');
  const { rects } = monitor.last('place');
  assert.ok(rects.length > 3, `only ${rects.length} underlines`);
  assert.ok(rects.some((r) => r[0] === 199), JSON.stringify(rects));
  await target.run('box.scrollTop = 0');
  await until('underlines at the start', () => monitor.last('place').rects.some((r) => r[0] === 0), 1500);
});

test('a fix is applied to the word even after the text moved', async () => {
  await target.run('write("One tomorow here ")');
  const { gen } = await monitor.mark('One tomorow here', 'tomorow');
  await target.run('caret(0)');
  xdotool('key', 'a');
  await sleep(120);
  monitor.send({ type: 'fix', id: 1, gen, index: 0, text: 'tomorrow' });
  const { result } = await until('an answer', () => monitor.messages.find((m) => m.type === 'fixed' && m.id === 1));
  if (result === 'selected') monitor.send({ type: 'press', id: 2, key: 'delete' });
  await until('the changed text', async () => !(await target.run('box.textContent')).includes('tomorow'));
});

test('passwords are not read', async () => {
  await target.run('document.getElementById("secret").focus()');
  xdotool('type', 'hunter2secret');
  await sleep(900);
  assert.ok(!JSON.stringify(monitor.messages).includes('hunter2'));
  assert.equal(monitor.messages.at(-1).type, 'clear');
});

test('open apps are listed with their process', async () => {
  monitor.send({ type: 'apps', id: 9 });
  const { apps } = await until('the list', () => monitor.last('apps'));
  assert.ok(apps.some(([, pid]) => pid === target.pid), JSON.stringify(apps));
});
