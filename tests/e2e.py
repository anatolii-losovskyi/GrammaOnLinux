"""End-to-end test of the installed package. Run it with tests/run-x11.sh or tests/run-gnome.sh.

Opens a small Electron app that knows nothing about accessibility, writes in it,
and expects underlines, a badge in the field, a card at the word and a fix.
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ELECTRON = os.environ.get("ELECTRON") or os.path.join(HERE, "node_modules/electron/dist/electron")
GNOME = os.environ.get("XDG_SESSION_TYPE") == "wayland"
FLAG = os.environ.get("FLAG") != "0"  # old Electron tells where words are only with the flag
SERVICE = [os.environ.get("TEST_PYTHON", "/usr/bin/python3"), "-I", "/usr/lib/grammaonlinux/service.py"]
UUID = "grammaonlinux-shell@anatolii-losovskyi.github.io"
failed = []


def run(*args):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True).stdout.strip()


def until(what, check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError(f"timed out: {what}")


def step(name):
    def wrap(test):
        try:
            test()
            print(f"ok   {name}", flush=True)
        except Exception as err:
            failed.append(name)
            print(f"FAIL {name}: {err}", flush=True)
    return wrap


class Target:
    def __init__(self):
        args = [ELECTRON, "--no-sandbox", *(["--ozone-platform=wayland"] if GNOME else []), *(["--force-renderer-accessibility"] if FLAG else []), os.path.join(HERE, "target")]
        self.proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.answers = []
        threading.Thread(target=self.read, daemon=True).start()
        until("the target app", lambda: self.answers, 20)
        self.answers.clear()

    def read(self):
        for line in self.proc.stdout:
            if line.startswith("RESULT "):
                self.answers.append(json.loads(line[7:]))

    def js(self, code):
        self.proc.stdin.write(code + "\n")
        self.proc.stdin.flush()
        until("an answer of the page", lambda: self.answers, 5)
        return self.answers.pop(0)


def shell(code):
    """Run JavaScript in GNOME Shell. Needs --unsafe-mode."""
    out = run("gdbus", "call", "--session", "-d", "org.gnome.Shell", "-o", "/org/gnome/Shell", "-m", "org.gnome.Shell.Eval", f"JSON.stringify((() => {{ {code} }})() ?? null)")
    if not out.startswith("(true, "):
        raise AssertionError(f"shell: {out}")
    return json.loads(json.loads(ast.literal_eval(out[7:-1])))


EXT = f"const e = Main.extensionManager.lookup('{UUID}').stateObj;"
CLUTTER = "const {Clutter, GLib} = imports.gi;"


class GnomeScreen:
    def __init__(self):
        shell(CLUTTER + "const s = Clutter.get_default_backend().get_default_seat(); globalThis._k = s.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);"
              "globalThis._p = s.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE); globalThis._k.notify_key(GLib.get_monotonic_time(), 42, 1); globalThis._k.notify_key(GLib.get_monotonic_time(), 42, 0);")

    def origin(self):
        """The page counts the shadow around the window as a part of its frame."""
        x, y = shell("const w = global.display.focus_window, b = w.get_buffer_rect(), f = w.get_frame_rect(); return [b.x, f.y + f.height - b.height];")
        return x, y

    def word(self, rect):
        x, y = self.origin()
        return [rect[0] + x, rect[1] + y, *rect[2:]]

    def lines(self):
        return shell(EXT + "return e._lines.get_children().filter((l) => l.visible).map((l) => [l.x, l.y, l.width]);")

    def badge(self):
        return shell(EXT + "return e._badge.visible ? [e._badge.x, e._badge.y, e._badge.width, e._badge.height, e._badge.label] : null;")

    def card(self):
        return shell(EXT + "return e._card ? e._cardBox : null;")

    def first_fix(self):
        return shell(EXT + "const find = (a) => a.style_class === 'gol-fix' ? a : a.get_children().map(find).find(Boolean); const b = find(e._card);"
                     "const [x, y] = b.get_transformed_position(); return [x + b.width / 2, y + b.height / 2, b.label];")

    def move(self, x, y):
        shell(CLUTTER + f"globalThis._p.notify_absolute_motion(GLib.get_monotonic_time(), {x}, {y});")

    def click(self):
        shell(CLUTTER + "globalThis._p.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.PRESSED);")
        time.sleep(0.08)
        shell(CLUTTER + "globalThis._p.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.RELEASED);")

    def key(self, code, _name):
        shell(CLUTTER + f"for (const s of [1, 0]) globalThis._k.notify_key(GLib.get_monotonic_time(), {code}, s);")

    def photo(self, name):
        run("gdbus", "call", "--session", "-d", "org.gnome.Shell.Screenshot", "-o", "/org/gnome/Shell/Screenshot", "-m", "org.gnome.Shell.Screenshot.Screenshot", "false", "false", name)


class X11Screen:
    @staticmethod
    def window(title):
        found = run("xdotool", "search", "--onlyvisible", "--name", f"^{title}$").split()
        if not found:
            return None
        values = dict(line.split("=") for line in run("xdotool", "getwindowgeometry", "--shell", found[0]).splitlines() if "=" in line)
        return [int(values[k]) for k in ("X", "Y", "WIDTH", "HEIGHT")]

    def word(self, rect):
        return rect

    def lines(self):
        """Pieces of underline as [x, y, width], found by their colour on the screen."""
        data = subprocess.run(["import", "-window", "root", "-depth", "8", "rgb:-"], capture_output=True).stdout
        found, red, at = [], bytes((0xE0, 0x1B, 0x24)), 0
        while (at := data.find(red * 8, at)) >= 0:
            if at % 3:
                at += 1
                continue
            end = at
            while data[end:end + 3] == red:
                end += 3
            x, y = at // 3 % 1280, at // 3 // 1280
            if not any(f[0] == x and f[1] == y - 1 for f in found):
                found.append([x, y, (end - at) // 3])
            at = end
        return found

    def badge(self):
        return self.window("GrammaOnLinux badge")

    def card(self):
        return self.window("GrammaOnLinux card")

    def first_fix(self):
        x, y, _w, _h = self.card()
        return x + 34, y + 72

    def move(self, x, y):
        run("xdotool", "mousemove", round(x), round(y))

    def click(self):
        run("xdotool", "click", 1)

    def key(self, _code, name):
        run("xdotool", "key", name)

    def photo(self, name):
        if shutil.which("import"):
            run("import", "-window", "root", name)


def main():
    photos = os.environ.get("PHOTOS")
    service = subprocess.Popen(SERVICE)
    time.sleep(3)
    target = Target()
    time.sleep(1.5)
    screen = GnomeScreen() if GNOME else X11Screen()

    def photo(name):
        if photos:
            screen.photo(os.path.join(photos, name + ".png"))

    def write(text):
        target.js("write('')")
        time.sleep(0.7)
        target.js(f"write({json.dumps(text)})")

    @step("a mistake gets an underline and a badge in the field")
    def _():
        write("Hi my name iss Anatolii. We will meet tomorow at the office. ")
        badge = until("the badge", screen.badge, 15)
        if not FLAG:
            time.sleep(2.5)
            assert not screen.lines()
            return
        until("the underlines", screen.lines)
        time.sleep(0.6)
        photo("badge")
        field = screen.word(target.js("boxRect()"))
        badge = screen.badge()
        assert field[0] <= badge[0] and field[1] <= badge[1] and badge[0] + badge[2] <= field[0] + field[2] and badge[1] + badge[3] <= field[1] + field[3], (badge, field)
        lines = screen.lines()
        assert len(lines) == 2, lines
        for line, at in zip(lines, ("where(11, 14)", "where(38, 45)")):
            word = screen.word(target.js(at))
            assert abs(line[0] - word[0]) <= 4 and abs(line[1] - word[1] - word[3]) <= 4 and abs(line[2] - word[2]) <= 4, (line, word)

    if not FLAG:
        report = run("grammaonlinux", "--doctor")
        print("ok   the report says what to do" if "Turn on underlines" in report else f"FAIL {report}")
        target.proc.kill()
        service.terminate()
        sys.exit("Turn on underlines" not in report or bool(failed))

    @step("pointing at the word opens a card, and a click fixes it")
    def _():
        word = screen.word(target.js("where(11, 14)"))
        screen.move(word[0] + word[2] / 2, word[1] + word[3] / 2)
        until("the card", screen.card, 3)
        time.sleep(0.4)
        photo("card")
        at = screen.first_fix()
        screen.move(*at[:2])
        time.sleep(0.2)
        screen.click()
        until("the fixed text", lambda: "my name is Anatolii" in target.js("box.textContent"), 5)
        until("the card to close", lambda: not screen.card(), 3)

    @step("the text field keeps the keyboard focus")
    def _():
        assert target.js("document.activeElement.id + document.hasFocus()") == "boxtrue"

    @step("a click on the badge opens the list")
    def _():
        write("He dont know waht to do. She go home tomorow and I has a paln for teh meeting. ")
        until("the badge", screen.badge)
        time.sleep(1)
        b = screen.badge()
        screen.move(b[0] + 15, b[1] + 15)
        time.sleep(0.3)
        screen.click()
        until("the list", lambda: (screen.card() or [0] * 4)[3] > 150, 3)
        time.sleep(0.3)
        photo("list")

    @step("a fix works after an emoji, and the caret stays")
    def _():
        write("\U0001F600\U0001F600 We will meet tomorow at the office.")
        until("the underline", screen.lines)
        time.sleep(1)
        word = screen.word(target.js("where(18, 25)"))  # the page counts an emoji as two
        screen.move(word[0] + word[2] / 2, word[1] + word[3] / 2)
        until("the card", screen.card, 3)
        time.sleep(0.4)
        screen.move(*screen.first_fix()[:2])
        time.sleep(0.2)
        screen.click()
        until("the fixed text", lambda: "meet tomorrow at" in target.js("box.textContent"), 5)
        time.sleep(0.5)
        caret = target.js("[getSelection().anchorOffset, box.textContent.length]")
        assert caret[0] == caret[1], caret

    @step("correct text gets a tick, other languages nothing")
    def _():
        write("This sentence is correct. ")
        until("the badge", screen.badge)
        time.sleep(1)
        assert not screen.lines()
        write("Привіт, як справи сьогодні? ")
        time.sleep(1.5)
        assert not screen.badge()

    if GNOME:
        @step("suggestions come back after the screen was locked")
        def _():
            for call in ("disableExtension", "enableExtension"):  # what GNOME does at the lock screen
                shell(f"Main.extensionManager.{call}('{UUID}');")
                time.sleep(6)  # the service looks every 5 seconds
            write("We will meet tomorow at the office. ")
            until("the underline", screen.lines, 12)

        @step("a note for the user is shown, also when a card was open")
        def _():
            shell(EXT + "e._open = 0; e._setIssues({...e._data, rev: -1, open: true, note: 'A note'}); globalThis._note = e._data.note; e._hide(); e._data = null;")
            assert shell("return globalThis._note;") == "A note"
            write("We will meet tomorow at the office. ")
            until("the underline", screen.lines)

        @step("one click after that is still one fix")
        def _():
            shell(EXT + "globalThis._n = 0; const send = e._pressKey; e._pressKey = function (...a) { globalThis._n++; return send.apply(this, a); };")
            word = screen.word(target.js("where(13, 20)"))
            screen.move(word[0] + word[2] / 2, word[1] + word[3] / 2)
            until("the card", screen.card, 3)
            time.sleep(0.4)
            screen.move(*screen.first_fix()[:2])
            time.sleep(0.2)
            screen.click()
            until("the fixed text", lambda: "meet tomorrow at" in target.js("box.textContent"), 5)
            time.sleep(1.5)
            presses = shell("return globalThis._n;")
            shell(EXT + "delete e._pressKey;")
            assert presses <= 1, f"the fix was applied {presses} times"

    @step("a password is not read")
    def _():
        target.js("document.getElementById('secret').focus()")
        time.sleep(1)
        assert not screen.badge()

    @step("the report finds no problem")
    def _():
        write("We will meet tomorow at the office. ")
        time.sleep(1.5)
        report = run("grammaonlinux", "--doctor")
        print(report)
        assert report.startswith("GrammaOnLinux ") and "FAIL" not in report, "see the report"
        assert "tomorow" not in report

    @step("the window of the app underlines its own field")
    def _():
        target.proc.kill()
        app = subprocess.Popen(["grammaonlinux"])
        time.sleep(4)
        if GNOME:
            shell("global.get_window_actors().map((a) => a.meta_window).find((w) => w.title === 'GrammaOnLinux').activate(global.get_current_time());")
        for _ in range(12):  # go to the field with the keyboard, then write
            if screen.badge():
                break
            screen.key(15, "Tab")
            time.sleep(0.6)
        photo("window")
        print(run("grammaonlinux", "--doctor")) if not screen.badge() else None
        until("the badge", screen.badge)
        for _ in range(8):  # it must stay while the window asks the service for news
            time.sleep(0.5)
            assert screen.badge() and screen.lines(), "the underline went away"
        photo("window")
        app.kill()

    target.proc.kill()
    service.terminate()
    service.wait(5)
    sys.exit(1 if failed else 0)


main()
