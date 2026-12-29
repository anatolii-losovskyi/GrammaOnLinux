"""Lets Chrome and Electron apps tell where their words are.

Until about Electron 44 they do that only when they are started with a flag. The
flag goes into a copy of the app's launcher in ~/.local/share/applications.
Nothing outside the home folder changes, and undo() removes every copy.

Some apps, such as Claude, write their own launcher in the home folder and would
undo that. For them a small script with the name of the command goes in a
personal folder that comes earlier in PATH.
"""
import os
import re
import shlex

FLAG = "--force-renderer-accessibility"
MARK = "X-GrammaOnLinux-Added=true"
ANY_MARK = re.compile(r"^(?:# )?X-(?:GrammaOn|Gramma|Grama)Linux-Added=true$", re.M)  # also of old versions
HOME = os.path.expanduser("~")
USER_DIR = os.path.join(HOME, ".local/share/applications")
SYSTEM_DIRS = list(dict.fromkeys([
    *(os.path.join(d, "applications") for d in (os.environ.get("XDG_DATA_DIRS") or "").split(":") if d),
    "/usr/local/share/applications", "/usr/share/applications", "/var/lib/snapd/desktop/applications",
    "/var/lib/flatpak/exports/share/applications", os.path.join(HOME, ".local/share/flatpak/exports/share/applications")]))
# Snap and Flatpak hide their files, so these go by name.
PACKED = re.compile(r"chrom|brave|edge|vivaldi|opera|claude|slack|discord|obsidian|(^|[._])code|codium|cursor|signal|element|mattermost|teams|notion|spotify|whatsapp|zapzap|ferdium", re.I)


def read(file, limit=1_000_000):
    try:
        with open(file, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def command(text):
    """The words of the Exec line, without env and its variables."""
    line = re.search(r"^Exec=(.*)$", text, re.M)
    try:
        words = shlex.split(line.group(1)) if line else []
    except ValueError:
        return []
    if words and os.path.basename(words[0]) == "env":
        words = words[1:]
        while words and "=" in words[0]:
            words = words[1:]
    return words


def folders_of(path):
    return [f.rstrip("/") for f in path.split(":") if f.rstrip("/")]


def find_program(name, path):
    if "/" in name:
        return name if os.access(name, os.X_OK) else None
    for folder in folders_of(path):
        file = os.path.join(folder, name)
        if os.path.isfile(file) and os.access(file, os.X_OK) and not ANY_MARK.search(read(file, 300)):
            return file
    return None


def is_chromium(text, path):
    """Whether a launcher starts Chrome, Electron or a browser made of it."""
    words = command(text)
    if not words:
        return False
    if "/snap/" in words[0] or os.path.basename(words[0]) == "flatpak":
        return any(PACKED.search(os.path.basename(w)) for w in words if not w.startswith("-"))
    program = find_program(words[0], path)
    if not program:
        return False
    # A script of the package usually names the folder of the real program.
    folders = {os.path.dirname(os.path.realpath(program))}
    script = read(program, 4000)
    if script.startswith("#!"):
        folders |= {os.path.dirname(p) for p in re.findall(r"/(?:opt|usr/lib|usr/share)/[\w./+-]+", script)}
        folders |= set(re.findall(r"/(?:opt|usr/lib|usr/share)/[\w./+-]+", script))
    names = ("chrome_100_percent.pak", "resources/app.asar", "chrome-sandbox")
    return any(os.path.exists(os.path.join(f, n)) for f in folders | {os.path.dirname(f) for f in folders} for n in names if f.count("/") > 1)


def add_flag(text):
    lines = []
    for line in text.split("\n"):
        if line.startswith("DBusActivatable="):
            continue
        if line.startswith("Exec=") and FLAG not in line:
            at = re.search(r"\s(%|@@)", line)  # before file and URL placeholders
            line = f"{line[:at.start()]} {FLAG}{line[at.start():]}" if at else f"{line.rstrip()} {FLAG}"
        lines.append(line)
    return "\n".join(lines).replace("[Desktop Entry]", f"[Desktop Entry]\n{MARK}", 1)


def names_in(folder):
    try:
        return sorted(f for f in os.listdir(folder) if f.endswith(".desktop"))
    except OSError:
        return []


def title(text, file):
    name = re.search(r"^Name=(.*)$", text, re.M)
    return name.group(1) if name else file


def wrapper_for(text, path, home):
    """(script to write, real program) for an app that keeps its own launcher, or None."""
    words = command(text)
    if not words or "/" in words[0]:
        return None
    real = find_program(words[0], path)
    if not real:
        return None
    folders = folders_of(path)
    before = folders[:folders.index(os.path.dirname(real))]
    folder = next((f for f in before if f.startswith(home + "/")), None)
    if not folder:
        return None
    script = os.path.join(folder, words[0])
    if os.path.lexists(script) and not ANY_MARK.search(read(script, 300)):
        return None
    return script, real


def find(system_dirs=None, user_dir=USER_DIR, path=None, home=HOME):
    """Launchers to change, as dicts with name, file and content, and names of apps that cannot be changed."""
    path = os.environ.get("PATH", "") if path is None else path
    apps, cannot = {}, []
    for file in names_in(user_dir):
        text = read(os.path.join(user_dir, file))
        if not text or ANY_MARK.search(text) or FLAG in text or re.search(r"^(NoDisplay|Hidden)=true", text, re.M) or not is_chromium(text, path):
            continue
        if "--app=" in text or "--app-id=" in text:  # a web app of a browser, the browser itself needs the flag
            continue
        plan = wrapper_for(text, path, home)
        if plan:
            script, real = plan
            if not os.path.exists(script):
                content = f"#!/bin/sh\n# {MARK}\nexec {shlex.quote(real)} {FLAG} \"$@\"\n"
                apps[file] = {"name": title(text, file), "file": script, "content": content, "mode": 0o755}
        else:
            cannot.append(title(text, file))
    for folder in SYSTEM_DIRS if system_dirs is None else system_dirs:
        for file in names_in(folder):
            target = os.path.join(user_dir, file)
            if file in apps or os.path.lexists(target):
                continue
            text = read(os.path.join(folder, file))
            if re.search(r"^NoDisplay=true", text, re.M) or FLAG in text or not is_chromium(text, path):
                continue
            apps[file] = {"name": title(text, file), "file": target, "content": add_flag(text), "mode": 0o644}
    return list(apps.values()), sorted(set(cannot))


def turn_on(apps):
    for app in apps:
        os.makedirs(os.path.dirname(app["file"]), exist_ok=True)
        with open(app["file"], "w", encoding="utf-8") as f:
            f.write(app["content"])
        os.chmod(app["file"], app["mode"])


def ours(user_dir=USER_DIR, home=HOME, path=None):
    """Every file that was added."""
    path = os.environ.get("PATH", "") if path is None else path
    found = [os.path.join(user_dir, f) for f in names_in(user_dir)]
    for folder in {os.path.join(home, ".local/bin"), os.path.join(home, "bin"), *(f for f in folders_of(path) if f.startswith(home + "/"))}:
        if os.path.isdir(folder):
            found += [os.path.join(folder, f) for f in os.listdir(folder)]
    return [f for f in found if os.path.isfile(f) and ANY_MARK.search(read(f, 300))]


def undo(user_dir=USER_DIR, home=HOME, path=None):
    files = ours(user_dir, home, path)
    for file in files:
        os.remove(file)
    return len(files)


def refresh(system_dirs=None, user_dir=USER_DIR, home=HOME, path=None):
    """Follow updates of the apps, and drop copies of apps that were removed."""
    for file in ours(user_dir, home, path):
        if file.endswith(".desktop"):
            source = next((os.path.join(d, os.path.basename(file)) for d in (SYSTEM_DIRS if system_dirs is None else system_dirs)
                           if os.path.exists(os.path.join(d, os.path.basename(file)))), None)
            new = add_flag(read(source)) if source else None
            if new is None:
                os.remove(file)
            elif new != read(file):
                with open(file, "w", encoding="utf-8") as f:
                    f.write(new)
        else:
            line = re.search(r"^exec (.*)$", read(file, 1000), re.M)
            try:
                real = shlex.split(line.group(1))[0] if line else None
            except (ValueError, IndexError):
                continue
            if real and not os.path.exists(real):
                os.remove(file)
