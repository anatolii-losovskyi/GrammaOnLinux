// Makes Harper's suggestions better: common words come first, and a typo is not
// mistaken for an abbreviation ("iss" is "is", not "ISS").
import fs from 'node:fs';
import path from 'node:path';

// Three lines, from the most common words to the less common ones.
const TIERS = fs.readFileSync(path.join(import.meta.dirname, 'words', 'common.txt'), 'utf8').trim().split('\n');
const TIER = new Map(TIERS.flatMap((line, i) => line.split(' ').map((w) => [w, i])));
const ABBREVIATIONS = new Set(('ai api app asap atm bbc ceo cia cpu css csv dna dns doj eu faq fbi gdp gdpr gif gps gpu hr html http https iaea ibm id ide '
  + 'ip iphone irs isp json jpeg jpg kpi lan led llm mit nasa nato nba ngo nfl nhs npm nvidia nyc ok os pc pdf php pin png pr qa ram roi rss sdk seo sla sms sql ssd ssh ssl '
  + 'tcp tv udp ui uk un url us usa usb ux vat vip vpn wan wifi xml yaml').split(' '));
const SHORT = { im: "I'm", ive: "I've" };
const ALPHABET = 'abcdefghijklmnopqrstuvwxyz\'';

// Cost of turning the typo into the word with one edit: swapped and doubled
// letters are the most likely slips.
function oneEdit(typo) {
  const found = new Map();
  const add = (word, cost) => {
    if (word === typo || !TIER.has(word)) return;
    const total = cost + (word[0] === typo[0] ? 0 : 0.5);
    if (!(found.get(word) <= total)) found.set(word, total);
  };
  for (let i = 0; i <= typo.length; i++) {
    const a = typo.slice(0, i);
    const b = typo.slice(i);
    if (b.length > 1) add(a + b[1] + b[0] + b.slice(2), 0.4);
    if (b) add(a + b.slice(1), b[0] === a.at(-1) || b[0] === b[1] ? 0.5 : 0.9);
    for (const c of ALPHABET) {
      add(a + c + b, c === a.at(-1) || c === b[0] ? 0.5 : 0.7);
      if (b) add(a + c + b.slice(1), 1);
    }
  }
  return found;
}

const likeCase = (word, typo) => (/^\p{Lu}/u.test(typo) ? word[0].toUpperCase() + word.slice(1) : word);

// Best corrections as [word, cost], the best one first.
function rank(typo, given) {
  const low = typo.toLowerCase();
  const near = oneEdit(low);
  const costs = new Map([...near].map(([w, cost]) => [likeCase(w, typo), cost + TIER.get(w) * 0.25]));
  given.forEach((w, i) => {
    if (w.includes("'") && w.replace("'", '').toLowerCase() === low) { costs.set(w, 0.1); return; } // dont
    if (costs.has(w)) return;
    const tier = TIER.get(w.toLowerCase());
    costs.set(w, 1.4 + i * 0.1 + (tier ?? 3) * 0.25);
  });
  return [...costs].sort((a, b) => a[1] - b[1]);
}

const replace = (words) => words.slice(0, 3).map((text) => ({ kind: 0, text }));
const startsSentence = (text, at) => /(^|[.!?\n]["'”’)]*\s*["'“‘(]*)$/.test(text.slice(0, at).trimStart());

export function improve(text, issues) {
  const out = [];
  for (const issue of issues) {
    const word = text.slice(issue.start, issue.end);
    const low = word.toLowerCase();
    if (issue.rule === 'SpellCheck' && !/\s/.test(word)) {
      if (Object.hasOwn(SHORT, low)) { out.push({ ...issue, message: 'The apostrophe is missing.', fixes: replace([SHORT[low]]) }); continue; }
      const best = rank(word, issue.fixes.filter((f) => f.kind === 0).map((f) => f.text));
      // A capital inside a sentence with no close match is most likely a name.
      if (/^\p{Lu}\p{Ll}/u.test(word) && !startsSentence(text, issue.start) && !(best[0]?.[1] < 1)) continue;
      out.push({ ...issue, message: 'This word may be misspelled.', fixes: replace(best.map(([w]) => w)) });
    } else if (issue.rule === 'OrthographicConsistency' && /all-caps/.test(issue.message) && word === low && !ABBREVIATIONS.has(low)) {
      const best = [...rank(word, [])].filter(([, cost]) => cost < 1.3).map(([w]) => w);
      if (best.length) out.push({ ...issue, kind: 'Spelling', message: 'This word may be misspelled.', fixes: replace([...best.slice(0, 2), ...issue.fixes.map((f) => f.text)]) });
      else out.push(issue);
    } else out.push(issue);
  }
  return out;
}
