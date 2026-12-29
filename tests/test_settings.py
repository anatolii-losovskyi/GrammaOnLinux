import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from settings import DEFAULTS, valid  # noqa: E402


class Values(unittest.TestCase):
    def test_defaults(self):
        for name, value in DEFAULTS.items():
            self.assertTrue(valid(name, value), name)

    def test_wrong_forms(self):
        for name, value in (("words", [1]), ("badge", {"app": "x"}), ("badge", {"app": [1]}), ("dialect", "Martian"), ("on", 1), ("other", None)):
            self.assertFalse(valid(name, value), name)
        self.assertTrue(valid("badge", {"app": [0, 0.5]}))


if __name__ == "__main__":
    unittest.main()
