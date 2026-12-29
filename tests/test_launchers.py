import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import launchers  # noqa: E402
from launchers import FLAG  # noqa: E402


class Launchers(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        self.home = f"{self.root}/home"
        self.user = f"{self.home}/.local/share/applications"
        self.options = {"system_dirs": [f"{self.root}/apps"], "user_dir": self.user}
        self.path = f"{self.home}/.local/bin:{self.root}/bin"
        os.makedirs(f"{self.home}/.local/bin")
        self.put("lib/claude/chrome_100_percent.pak")
        self.put("lib/claude/claude", '#!/bin/sh\necho "$@"\n', 0o755)
        os.makedirs(f"{self.root}/bin")
        os.symlink(f"{self.root}/lib/claude/claude", f"{self.root}/bin/claude-desktop")
        self.put("other/gedit", "#!/bin/sh\n", 0o755)

    def tearDown(self):
        self.temp.cleanup()

    def put(self, name, text="", mode=0o644):
        file = f"{self.root}/{name}"
        os.makedirs(os.path.dirname(file), exist_ok=True)
        with open(file, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(file, mode)
        return file

    def find(self):
        return launchers.find(path=self.path, home=self.home, **self.options)

    def test_copies_system_launchers(self):
        self.put("apps/claude.desktop", "[Desktop Entry]\nName=Claude\nExec=env A=b claude-desktop %U\n[Desktop Action new]\nExec=claude-desktop --new\n")
        self.put("apps/gedit.desktop", f"[Desktop Entry]\nName=Text\nExec={self.root}/other/gedit %U\n")
        apps, cannot = self.find()
        self.assertEqual([a["name"] for a in apps], ["Claude"])
        launchers.turn_on(apps)
        text = launchers.read(f"{self.user}/claude.desktop")
        self.assertIn(f"Exec=env A=b claude-desktop {FLAG} %U\n", text)
        self.assertIn(f"Exec=claude-desktop --new {FLAG}\n", text)
        self.assertEqual(self.find(), ([], []))
        self.put("apps/claude.desktop", "[Desktop Entry]\nName=Claude 2\nExec=claude-desktop %U\n")
        launchers.refresh(home=self.home, **self.options)
        self.assertIn("Claude 2", launchers.read(f"{self.user}/claude.desktop"))
        self.assertEqual(launchers.undo(self.user, self.home), 1)
        self.assertEqual(os.listdir(self.user), [])

    def test_app_with_its_own_launcher(self):
        own = self.put("home/.local/share/applications/claude.desktop", "[Desktop Entry]\nName=Claude\nExec=claude-desktop %U\n")
        apps, _ = self.find()
        launchers.turn_on(apps)
        out = subprocess.run([f"{self.home}/.local/bin/claude-desktop", "a b"], capture_output=True, text=True).stdout
        self.assertEqual(out, f"{FLAG} a b\n")
        self.assertEqual(self.find(), ([], []))
        os.remove(f"{self.root}/bin/claude-desktop")
        launchers.refresh(home=self.home, **self.options)
        self.assertFalse(os.path.exists(f"{self.home}/.local/bin/claude-desktop"))
        self.assertTrue(os.path.exists(own))

    def test_script_in_another_folder_of_path(self):
        self.put("home/.local/share/applications/claude.desktop", "[Desktop Entry]\nName=Claude\nExec=claude-desktop %U\n")
        os.makedirs(f"{self.home}/.cargo/bin")
        self.path = f"{self.home}/.cargo/bin/:{self.root}/bin/"
        apps, _ = self.find()
        launchers.turn_on(apps)
        self.assertTrue(os.path.exists(f"{self.home}/.cargo/bin/claude-desktop"))
        launchers.refresh(home=self.home, path=self.path, **self.options)
        self.assertEqual(launchers.undo(self.user, self.home, self.path), 1)

    def test_program_in_a_folder_with_a_space(self):
        real = self.put("My App/claude", "#!/bin/sh\n", 0o755)
        script = self.put("home/.local/bin/claude", f"#!/bin/sh\n# {launchers.MARK}\nexec '{real}' {FLAG} \"$@\"\n", 0o755)
        launchers.refresh(home=self.home, **self.options)
        self.assertTrue(os.path.exists(script))
        os.remove(real)
        launchers.refresh(home=self.home, **self.options)
        self.assertFalse(os.path.exists(script))

    def test_never_touches_other_files(self):
        self.put("home/.local/share/applications/claude.desktop", f"[Desktop Entry]\nName=Claude\nExec={self.root}/lib/claude/claude\n")
        mine = self.put("home/.local/bin/mine", "#!/bin/sh\n", 0o755)
        self.assertEqual(self.find(), ([], ["Claude"]))
        self.assertEqual(launchers.undo(self.user, self.home), 0)
        self.assertTrue(os.path.exists(mine))


if __name__ == "__main__":
    unittest.main()
