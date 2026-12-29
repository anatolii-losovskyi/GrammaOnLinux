"""Picks what to show from Harper's findings, and puts the best fix first.

Common words come first, and a typo is not mistaken for an abbreviation: "iss"
is "is", not "ISS".
"""
import os
import re

# Three lines, from the most common words to the less common ones.
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "words", "common.txt"), encoding="utf-8") as _f:
    TIER = {word: tier for tier, line in enumerate(_f) for word in line.split()}
ABBREVIATIONS = set(
    "ai api app asap atm bbc ceo cia cpu css csv dna dns doj eu faq fbi gdp gdpr gif gps gpu hr html http https iaea ibm id ide "
    "ip iphone irs isp json jpeg jpg kpi lan led llm mit nasa nato nba ngo nfl nhs npm nvidia nyc ok os pc pdf php pin png pr qa ram roi rss sdk seo sla "
    "sms sql ssd ssh ssl tcp tv udp ui uk un url us usa usb ux vat vip vpn wan wifi xml yaml".split())
SHORT = {"im": "I'm", "ive": "I've"}
MISSPELLED = "This word may be misspelled."


def one_edit(typo):
    """Words that are one slip away, with a cost. Swapped and doubled letters are the most likely."""
    found = {}

    def add(word, cost):
        if word != typo and word in TIER:
            cost += 0 if word[0] == typo[0] else 0.5
            found[word] = min(cost, found.get(word, 9))

    for i in range(len(typo) + 1):
        a, b = typo[:i], typo[i:]
        if len(b) > 1:
            add(a + b[1] + b[0] + b[2:], 0.4)
        if b:
            add(a + b[1:], 0.5 if b[0] in (a[-1:], b[1:2]) else 0.9)
        for c in "abcdefghijklmnopqrstuvwxyz'":
            add(a + c + b, 0.5 if c in (a[-1:], b[:1]) else 0.7)
            if b:
                add(a + c + b[1:], 1)
    return found


def rank(typo, given=()):
    """Corrections as (word, cost), the best one first."""
    low = typo.lower()
    capitals = len(typo) > 1 and typo.isupper()
    costs = {}
    for word, cost in one_edit(low).items():
        costs[word[0].upper() + word[1:] if typo[0].isupper() else word] = cost + TIER[word] * 0.25
    for i, word in enumerate(given):
        if "'" in word and word.replace("'", "").lower() == low:  # dont
            costs[word] = 0.1
        elif word not in costs:
            costs[word] = 1.4 + i * 0.1 + TIER.get(word.lower(), 3) * 0.25
    return sorted(((word.upper() if capitals else word, cost) for word, cost in costs.items()), key=lambda q: q[1])


def starts_sentence(text, at):
    return bool(re.search(r"(^|[.!?\n][\"'”’)]*\s*[\"'“‘(]*)$", text[:at].lstrip()))


def replace(words):
    return [["replace", word] for word in list(words)[:3]]


def improve(text, issues, own_words=()):
    """Return the issues worth showing, sorted, without overlaps."""
    own = {word.lower() for word in own_words}
    out = []
    for issue in issues:
        word = text[issue["start"]:issue["end"]]
        low = word.lower()
        if low in own:
            continue
        if issue["rule"] == "SpellCheck" and not re.search(r"\s", word):
            if low in SHORT:
                issue = {**issue, "message": "The apostrophe is missing.", "fixes": replace([SHORT[low]])}
            else:
                best = rank(word, [t for kind, t in issue["fixes"] if kind == "replace"])
                # A capital inside a sentence with no close match is most likely a name.
                if word[0].isupper() and word[1:2].islower() and not starts_sentence(text, issue["start"]) and not (best and best[0][1] < 1):
                    continue
                issue = {**issue, "message": MISSPELLED, "fixes": replace(w for w, _ in best)}
        elif issue["rule"] == "OrthographicConsistency" and "all-caps" in issue["message"] and word == low and low not in ABBREVIATIONS:
            best = [w for w, cost in rank(word) if cost < 1.3]
            if best:
                issue = {**issue, "kind": "Spelling", "message": MISSPELLED, "fixes": replace(best[:2] + [t for _, t in issue["fixes"]])}
        out.append(issue)
    out.sort(key=lambda i: (i["start"], -i["end"], i["rule"] == "SpellCheck"))
    kept = []
    for issue in out:
        if not kept or issue["start"] >= kept[-1]["end"]:
            kept.append(issue)
    return kept


def is_latin(char):
    return char.isalpha() and (char < "ɐ" or "Ḁ" <= char <= "ỿ")


def is_english(text, answer):
    """Harper knows only English. Text with many typos must still pass."""
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(map(is_latin, letters)) / len(letters) < 0.7:
        return False
    words = len(re.findall(r"[^\W\d_][\w'’]*", text))
    unknown = sum(i["rule"] == "SpellCheck" for i in answer["issues"])
    return answer["english"] or words < 3 or unknown / words < 0.5


def to_show(text, answer, own_words=(), typing=True):
    """Issues for live suggestions, or None if the text is not English."""
    if not is_english(text, answer):
        return None
    out = []
    for issue in improve(text, answer["issues"], own_words):
        word = text[issue["start"]:issue["end"]]
        if "\ufffc" in word or any(c.isalpha() and not is_latin(c) for c in word):
            continue
        # Do not flag the word that is still being typed.
        if typing and issue["end"] == len(text) and issue["kind"] in ("Spelling", "Typo"):
            continue
        out.append(issue)
    return out
