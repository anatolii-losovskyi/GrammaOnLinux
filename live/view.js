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

$('badge').onclick = () => window.live.toggle();
$('close').onclick = () => window.live.toggle();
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
  $('block').textContent = `Turn off in ${s.app || 'this app'}`;
  $('issues').replaceChildren(...s.issues.map((issue, i) => {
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
});
