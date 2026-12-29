"""Talks to the native Harper helper without blocking the main loop."""
import json
import os
import subprocess
import threading

from gi.repository import GLib

HERE = os.path.dirname(os.path.abspath(__file__))


def program():
    for path in (os.environ.get("GRAMMAONLINUX_CHECKER"), os.path.join(HERE, "grammaonlinux-checker")):
        if path and os.path.exists(path):
            return path
    raise FileNotFoundError("grammaonlinux-checker is missing. Install the package again.")


class Checker:
    def __init__(self, log):
        self.log = log
        self.proc = None
        self.waiting = {}  # id -> callback
        self.next_id = 0
        self.error = ""
        self.crashes = 0

    def start(self):
        if self.proc:
            return
        try:
            self.proc = subprocess.Popen([program()], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        except OSError as err:
            self.error = str(err)
            self.log(f"checker: {err}")
            return
        threading.Thread(target=self.read, args=(self.proc,), daemon=True).start()

    def read(self, proc):
        for line in proc.stdout:
            GLib.idle_add(self.answer, json.loads(line))
        GLib.idle_add(self.ended, proc)

    def answer(self, answer):
        self.error, self.crashes = "", 0
        callback = self.waiting.pop(answer["id"], None)
        if callback:
            callback(None if answer.get("failed") else answer)
        return False

    def ended(self, proc):
        if proc is not self.proc:
            return False
        self.proc = None
        self.crashes += 1
        self.error = f"The checker stopped with code {proc.wait()}."
        self.log(self.error)
        waiting, self.waiting = self.waiting, {}
        for callback in waiting.values():
            callback(None)
        return False

    def check(self, text, dialect, callback):
        """Call back with the answer, or with None if the checker does not work."""
        if self.crashes < 5:
            self.start()
        if not self.proc:
            callback(None)
            return
        self.next_id += 1
        self.waiting[self.next_id] = callback
        try:
            self.proc.stdin.write(json.dumps({"id": self.next_id, "text": text, "dialect": dialect}) + "\n")
            self.proc.stdin.flush()
        except OSError:
            pass  # ended() answers

    def stop(self):
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.wait()
