const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const n = document.createElement(tag);
  if (className) n.className = className;
  if (text !== undefined) n.textContent = text;
  return n;
}

function button(className, label, onclick) {
  const b = el('button', className, label);
  b.onclick = onclick;
  return b;
}

function label(fix) {
  if (fix.kind === 1) return 'Remove';
  return fix.kind === 2 ? `Add “${fix.text}”` : fix.text;
}

// A press that moves drags the badge. One that does not move is a click.
let from;
let moved = false;
const badge = $('badge');
badge.onpointerdown = (e) => {
  if (e.button !== 0) return;
  from = { x: e.screenX, y: e.screenY };
  moved = false;
  badge.setPointerCapture(e.pointerId);
};
badge.onpointermove = (e) => {
  if (!from) return;
  if (!moved && Math.hypot(e.screenX - from.x, e.screenY - from.y) < 5) return;
  if (!moved) window.live.drag('start', from.x, from.y);
  moved = true;
  window.live.drag('move', e.screenX, e.screenY);
};
badge.onpointerup = (e) => {
  if (moved) window.live.drag('end', e.screenX, e.screenY);
  from = null;
};
badge.onclick = () => { if (!moved) window.live.toggle(); moved = false; };
document.documentElement.onpointerenter = () => window.live.hold(true);
document.documentElement.onpointerleave = () => window.live.hold(false);
$('close').onclick = () => window.live.toggle();
$('pause').onclick = () => window.live.pause();
$('block').onclick = () => window.live.block();

window.live.onState((s) => {
  const n = s.issues.length;
  $('badge').hidden = s.open;
  $('card').hidden = !s.open;
  $('badge').textContent = n || '✓';
  $('badge').className = n ? '' : 'ok';
  $('badge').setAttribute('aria-label', n ? `Show ${n} suggestions` : 'No issues found');
  $('title').textContent = n === 1 ? '1 suggestion' : `${n} suggestions`;
  $('note').textContent = s.note;
  $('note').hidden = !s.note;
  $('block').title = `No suggestions in ${s.app || 'this app'}`;
  document.body.classList.toggle('single', s.word !== null);
  $('issues').replaceChildren(...s.issues.map((issue, i) => {
    if (s.word !== null && s.word !== i) return '';
    const li = el('li');
    const context = el('p', 'context');
    context.append(issue.before, el('b', '', issue.word), issue.after);
    const row = el('div', 'fixes');
    issue.fixes.slice(0, 3).forEach((fix, f) => row.append(button('fix', label(fix), () => window.live.fix(i, f))));
    if (/spelling|typo/i.test(issue.kind) && !/\s/.test(issue.word)) row.append(button('quiet', 'Add to dictionary', () => window.live.addWord(i)));
    row.append(button('quiet', 'Ignore', () => window.live.ignore(i)));
    li.append(context, el('p', '', issue.message), row);
    return li;
  }));
  // Ask for a window as high as its content, or scroll the list if it is long.
  if (s.open) {
    const rest = [...$('card').children].filter((n) => n !== $('issues')).reduce((sum, n) => sum + n.offsetHeight, 0);
    const list = [...$('issues').children].reduce((sum, n) => sum + n.offsetHeight, 0);
    window.live.size(rest + list + 2);
  }
});
