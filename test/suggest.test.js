import assert from 'node:assert/strict';
import test from 'node:test';
import { Dialect, LocalLinter } from 'harper.js';
import { slimBinary } from 'harper.js/slimBinary';
import { improve } from '../suggest.js';

const linter = new LocalLinter({ binary: slimBinary, dialect: Dialect.American });
async function check(text) {
  const groups = await linter.organizedLints(text, { language: 'plaintext' });
  const found = Object.entries(groups).flatMap(([rule, lints]) => lints.map((x) => ({
    rule, start: x.span().start, end: x.span().end, message: x.message(), kind: x.lint_kind_pretty(),
    fixes: x.suggestions().map((s) => ({ kind: s.kind(), text: s.get_replacement_text() })),
  })));
  return Object.fromEntries(improve(text, found).map((i) => [text.slice(i.start, i.end), i.fixes.map((f) => f.text)]));
}

test('the first suggestion is the likely word', async () => {
  const cases = {
    'Hi my name iss Anatolii.': ['iss', 'is'], 'He knows waht to do.': ['waht', 'what'], 'Help me with this isue now.': ['isue', 'issue'],
    'We meet tomorow at noon.': ['tomorow', 'tomorrow'], 'Did you recieve it?': ['recieve', 'receive'], 'Becuase I said so.': ['Becuase', 'Because'],
    'I think im late.': ['im', "I'm"], 'He dont know.': ['dont', "don't"], 'I work remotly now.': ['remotly', 'remotely'],
    'Thier house is big.': ['Thier', 'Their'], 'I beleive you.': ['beleive', 'believe'], 'It is definately true.': ['definately', 'definitely'],
    'Wich one is it?': ['Wich', 'Which'], 'This is a seperate topic.': ['seperate', 'separate'], 'I wnat to go.': ['wnat', 'want'],
  };
  const wrong = [];
  for (const [text, [word, best]] of Object.entries(cases)) {
    const fixes = (await check(text))[word];
    if (fixes?.[0] !== best) wrong.push(`${word}: ${fixes}`);
  }
  assert.deepEqual(wrong, []);
});

test('real abbreviations still get capitals', async () => {
  assert.deepEqual((await check('He works for nasa in the usa.')), { nasa: ['NASA'], usa: ['USA'] });
});

test('names inside a sentence are left alone', async () => {
  assert.deepEqual(await check('My friend Anatolii lives in Vlore with Priyanka.'), {});
});
