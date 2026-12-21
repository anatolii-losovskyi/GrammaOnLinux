# GrammaLinux

**Unofficial Grammarly for Linux.** A free, open source desktop app that opens the Grammarly web editor in its own window and shows grammar suggestions while you write in other programs.

[![CI](https://github.com/anatolii-losovskyi/grammalinux/actions/workflows/ci.yml/badge.svg)](https://github.com/anatolii-losovskyi/grammalinux/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> GrammaLinux is an independent community project. It is not made by, affiliated with or endorsed by Grammarly or its owner, Superhuman Platform Inc. "Grammarly" is their trademark.

![Live suggestions next to a text field in another app](docs/live.png)

## Why it exists

Grammarly has desktop apps for Windows and macOS, but not for Linux. GrammaLinux gives Linux users two things: a desktop window for their own Grammarly account, and a private, offline check for text in other programs.

## What it does

| Feature | Checked by | Where your text goes |
| --- | --- | --- |
| **Grammarly window**: the Grammarly web editor with your account | Grammarly | Grammarly, as on their website |
| **Live suggestions**: a badge with fixes while you write in other apps | Harper, offline | Stays on your computer |
| **Quick check**: select text and press **Ctrl+Alt+G** | Harper, offline | Stays on your computer |

You sign in on Grammarly's own page. GrammaLinux never reads or stores your password, and it does not use Grammarly's private APIs.

It also has a personal dictionary, American, British, Canadian and Australian English, a tray icon and start at login.

![Quick check window with mistakes underlined and suggested fixes](docs/quick-check.png)

## Install

**Ubuntu, Debian, Mint:** download the `.deb` from [Releases](https://github.com/anatolii-losovskyi/grammalinux/releases), then run this in the download folder:

    sudo apt install ./grammalinux-*-amd64.deb

**Other distributions:** download the `.AppImage`, make it executable and run it. Live suggestions also need the Python GObject bindings, the AT-SPI typelib and `at-spi2-core` from your distribution.

If there is no release yet, build it from source as described below.

## Turning on live suggestions in Chrome and Electron apps

Chrome, Claude, Slack, Discord, VS Code and similar apps hide their text from accessibility tools by default. In the GrammaLinux menu choose **Turn on in Chrome and Electron apps…**, then quit those apps completely and open them again from the app menu.

This adds `--force-renderer-accessibility` to per-user copies of their launchers in `~/.local/share/applications`. Apps that generate their own launcher, such as Claude, get a small wrapper in `~/.local/bin` instead. System files are not changed. With the option on, other accessibility tools can read text in those apps too, and the apps may use a little more memory.

**Undo changes to those apps** removes everything that was added. If an app stops opening after an update, undo and turn it on again.

## No suggestions?

Choose **Why are there no suggestions?** in the GrammaLinux menu. It shows whether live suggestions are running, which text field was read last, and which apps still need a restart. Common causes:

- The app was not restarted completely. Many apps keep running in the tray after you close the window.
- The text is not in English.
- The app was opened by another program, or by autostart, instead of the app menu.

## If the hotkey does nothing

This is common on Wayland. Add a custom shortcut in your desktop's keyboard settings with this command:

    grammalinux --check

For the AppImage, use its full path followed by `--check`.

## Privacy

Live suggestions read the text field you are typing in through AT-SPI, the Linux accessibility interface. The text is checked on your computer with [Harper](https://github.com/Automattic/harper) and is not saved or sent anywhere. Password fields and terminal apps are skipped, but a terminal inside another app, such as VS Code, may be read. When an app does not accept direct edits, the chosen fix goes to your clipboard. While it runs, GrammaLinux asks the desktop to turn accessibility on for your session. You can turn live suggestions off completely, or for one app.

## Limits

- Live and quick checks use Harper, not Grammarly. They support English only and catch fewer mistakes. Text in other languages is skipped, although a few short phrases may still be flagged. In very long fields only the first 20,000 characters are checked live.
- Suggestions appear in a corner badge, not as underlines inside the other app.
- In apps that do not allow direct edits, choosing a fix selects the word and copies the correction. Press Ctrl+V to replace it.
- An app that was already open when GrammaLinux first started may need a restart before suggestions work in it.
- Apps that draw their own text, such as Google Docs, may not work.
- Google may refuse "Sign in with Google" inside embedded apps. If so, set a password with "Forgot password" on Grammarly's page and sign in with your email.

**Status: early version (0.4.0).** Tested on X11 with Electron and GTK apps. On Wayland the app runs through XWayland, and this needs more testing. Reports are welcome in Issues.

## Good to know

- Closing the window keeps the app running for the hotkey. Quit with Ctrl+Q or from the tray icon.
- Settings are in `~/.config/GrammaLinux`.

See [CHANGELOG.md](CHANGELOG.md) for what changed and [CONTRIBUTING.md](CONTRIBUTING.md) if you want to help.

## Run from source

You need Node.js 22 or newer.

    git clone https://github.com/anatolii-losovskyi/grammalinux.git
    cd grammalinux
    npm install
    npm start

## Build the installers

    npm run dist

The live suggestions need `python3-gi`, `gir1.2-atspi-2.0` and `at-spi2-core`. The `.deb` installs them for you.

This creates a `.deb` and an `.AppImage` (x86_64) in `dist/`.

Ubuntu, Debian, Mint:

    sudo apt install ./dist/grammalinux-*-amd64.deb

Other distributions:

    ./dist/grammalinux-*-x86_64.AppImage

## Similar projects

- [gram](https://github.com/v3rse/gram): AI fixes and rewrites, aimed at Hyprland
- [grammalocal](https://github.com/jere344/grammalocal): French and English check of selected text on GNOME
- [GSpot](https://github.com/Xeven777/gspot): writing assistant for macOS, with a clipboard workflow on Linux

## How it was made

The idea, direction and real-world testing are by [Anatolii](https://github.com/anatolii-losovskyi). The code was written with Claude, Anthropic's AI assistant: Claude Opus wrote the app, and Claude Fable tested it independently and found several bugs that were then fixed. The offline grammar engine is [Harper](https://github.com/Automattic/harper) by Elijah Potter and Automattic. Neither Anthropic nor Automattic is behind this project.

## License

[MIT](LICENSE). Harper is licensed under Apache 2.0, and Electron under MIT.
