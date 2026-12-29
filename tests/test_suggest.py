import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "src"))
import suggest  # noqa: E402

CHECKER = os.environ.get("GRAMMAONLINUX_CHECKER") or os.path.join(ROOT, "checker/target/release/grammaonlinux-checker")


class Suggestions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen([CHECKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    @classmethod
    def tearDownClass(cls):
        cls.proc.communicate()

    def check(self, text, **options):
        self.proc.stdin.write(json.dumps({"id": 1, "text": text}) + "\n")
        self.proc.stdin.flush()
        issues = suggest.to_show(text, json.loads(self.proc.stdout.readline()), **options)
        return None if issues is None else {text[i["start"]:i["end"]]: [t for _, t in i["fixes"]] for i in issues}

    def test_first_suggestion(self):
        cases = {
            "Hi my name iss Anatolii.": ("iss", "is"), "He knows waht to do.": ("waht", "what"), "Help me with this isue now.": ("isue", "issue"),
            "We meet tomorow at noon.": ("tomorow", "tomorrow"), "Did you recieve it?": ("recieve", "receive"), "Becuase I said so.": ("Becuase", "Because"),
            "I think im late.": ("im", "I'm"), "He dont know.": ("dont", "don't"), "I work remotly now.": ("remotly", "remotely"),
            "Thier house is big.": ("Thier", "Their"), "I beleive you.": ("beleive", "believe"), "It is definately true.": ("definately", "definitely"),
            "Wich one is it?": ("Wich", "Which"), "This is a seperate topic.": ("seperate", "separate"), "I wnat to go.": ("wnat", "want"),
            "😀 She go home.": ("go", "goes"), "I has a plan.": ("has", "have"),
        }
        for text, (word, best) in cases.items():
            with self.subTest(text):
                self.assertEqual((self.check(text) or {}).get(word, [None])[0], best)

    def test_capitals(self):
        self.assertEqual(self.check("WE WILL MEET TOMOROW AT NOON.")["TOMOROW"][0], "TOMORROW")

    def test_abbreviations(self):
        self.assertEqual(self.check("He works for nasa in the usa."), {"nasa": ["NASA"], "usa": ["USA"]})

    def test_names(self):
        self.assertEqual(self.check("My friend Anatolii lives in Vlore with Priyanka."), {})

    def test_own_words(self):
        self.assertEqual(self.check("I like grammaonlinux very much.", own_words=["GrammaOnLinux"]), {})

    def test_word_being_typed(self):
        self.assertEqual(self.check("We will meet tomorow"), {})
        self.assertIn("tomorow", self.check("We will meet tomorow "))

    def test_other_languages(self):
        for text in ("Привіт, як справи сьогодні?", "Dobrý den, jak se dnes máte vy?", "Përshëndetje, si jeni sot miku im?"):
            self.assertIsNone(self.check(text), text)


if __name__ == "__main__":
    unittest.main()
