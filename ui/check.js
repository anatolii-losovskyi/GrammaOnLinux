const $ = (id) => document.getElementById(id);
const box = $('text');
let issues = [];
let run = 0;
let timer;

function applyFix(text, issue, fix) {
  if (fix.kind === 1) return text.slice(0, issue.start) + text.slice(issue.end); // remove
  if (fix.kind === 2) return text.slice(0, issue.end) + fix.text + text.slice(issue.end); // insert after
  return text.slice(0, issue.start) + fix.text + text.slice(issue.end); // replace
}

function el(tag, className, text) {
  const n = document.createElement(tag);
  if (className) n.className = className;
  if (text !== undefined) n.textContent = text;
  return n;
}

function setText(text) {
  box.value = text;
  return check();
}

function drawMarks() {
  const marks = $('marks');
  const t = box.value;
  let pos = 0;
  marks.replaceChildren();
  for (const i of issues) {
    if (i.start < pos) continue;
    marks.append(t.slice(pos, i.start), el('mark', '', t.slice(i.start, i.end)));
    pos = i.end;
  }
  marks.append(t.slice(pos) + '\n');
  marks.scrollTop = box.scrollTop;
}

function drawIssues() {
  const list = $('issues');
  list.replaceChildren();
  for (const issue of issues) {
    const word = box.value.slice(issue.start, issue.end);
    const li = el('li');
    const where = el('button', 'where', word.trim() || '(space)');
    where.title = 'Show in text';
    where.onclick = () => { box.focus(); box.setSelectionRange(issue.start, issue.end); };
    li.append(where, el('p', '', issue.message));
    const row = el('div', 'fixes');
    for (const fix of issue.fixes.slice(0, 4)) {
      const b = el('button', 'fix', fix.kind === 1 ? 'Remove' : fix.kind === 2 ? `Add “${fix.text}”` : fix.text);
      b.onclick = () => setText(applyFix(box.value, issue, fix));
      row.append(b);
    }
    if (/spelling|typo/i.test(issue.kind) && !/\s/.test(word)) {
      const b = el('button', 'quiet', 'Add to dictionary');
      b.onclick = async () => { await window.grammaonlinux.addWord(word); check(); };
      row.append(b);
    }
    li.append(row);
    list.append(li);
  }
}

async function check() {
  clearTimeout(timer);
  const id = ++run;
  const text = box.value;
  try {
    const found = text.trim() ? await window.grammaonlinux.lint(text) : [];
    if (id !== run) return;
    issues = found.sort((a, b) => a.start - b.start);
    $('status').textContent = !text.trim() ? 'No text yet'
      : issues.length === 0 ? 'No issues found'
      : issues.length === 1 ? '1 issue' : `${issues.length} issues`;
  } catch (err) {
    if (id !== run) return;
    issues = [];
    $('status').textContent = `Check failed: ${err.message}`;
  }
  $('fixall').disabled = !issues.some((i) => i.fixes.length);
  drawMarks();
  drawIssues();
}

box.addEventListener('input', () => {
  // Old offsets no longer match, so clear them until the new check lands.
  run++;
  issues = [];
  drawMarks();
  drawIssues();
  $('status').textContent = 'Checking…';
  clearTimeout(timer);
  timer = setTimeout(check, 300);
});
box.addEventListener('scroll', () => { $('marks').scrollTop = box.scrollTop; });

$('fixall').onclick = () => {
  // Work from the end so earlier offsets stay valid; skip overlaps.
  let text = box.value;
  let limit = Infinity;
  for (const i of [...issues].reverse()) {
    if (!i.fixes.length || i.end > limit) continue;
    // An unknown capitalised word is often a name, so leave it to the user.
    if (/spelling/i.test(i.kind) && /^\p{Lu}/u.test(text.slice(i.start, i.end))) continue;
    text = applyFix(text, i, i.fixes[0]);
    limit = i.start;
  }
  setText(text);
};
$('copy').onclick = async () => {
  await window.grammaonlinux.copy(box.value);
  $('copy').textContent = 'Copied';
  setTimeout(() => { $('copy').textContent = 'Copy text'; }, 1200);
};
$('paste').onclick = async () => setText(await window.grammaonlinux.clipboard());
$('grammarly').onclick = () => window.grammaonlinux.openGrammarly(box.value);
window.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.close(); });

window.grammaonlinux.onText(setText);
