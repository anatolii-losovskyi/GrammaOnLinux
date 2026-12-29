# GrammaOnLinux

**Writing suggestions in the apps you use, for Debian and Ubuntu.** A free, open source program that underlines mistakes in English text while you write in other programs, much like the Grammarly apps for Windows and macOS.

[![CI](https://github.com/anatolii-losovskyi/grammaonlinux/actions/workflows/ci.yml/badge.svg)](https://github.com/anatolii-losovskyi/grammaonlinux/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> GrammaOnLinux is an independent community project. It is not made by, affiliated with or endorsed by Grammarly or its owner, Superhuman Platform Inc. "Grammarly" is their trademark.

![A card with fixes next to an underlined word](docs/card.png)

## What it does

- Underlines mistakes in the text field that you are writing in. Point at a word to see the fixes, and click one to apply it.
- Shows a badge with the number of mistakes. Click it for the list, or drag it anywhere.
- Checks everything on your computer with [Harper](https://github.com/Automattic/harper). Your text is not saved or sent anywhere.
- **Open Grammarly** opens your Grammarly account in your browser, for a fuller check there.

The suggestions come from Harper, not from Grammarly. They support English only and find fewer mistakes than Grammarly does.

## Install

Download the `.deb` from [Releases](https://github.com/anatolii-losovskyi/grammaonlinux/releases), then run this in the download folder. If there is no release yet, [build it yourself](#build-it-yourself).

    sudo apt install ./grammaonlinux_*_amd64.deb

Log out and log in again. GrammaOnLinux starts by itself. Open it from the app menu to see whether everything works.

If a Chrome or Electron app, such as Claude, Slack or VS Code, shows the badge but no underlines, choose **Turn on underlines…** in the window and restart that app completely.

| System | Suggestions |
| --- | --- |
| GNOME 45 or newer on Wayland: Ubuntu 24.04 and newer, Debian 13 | Underlines, badge and card |
| Any desktop on X11: Mint, Xfce, and "on Xorg" sessions of Ubuntu 22.04 and Debian 12 | Underlines, badge and card |
| Other desktops on Wayland, such as KDE Plasma, and GNOME 44 or older, such as the default session of Ubuntu 22.04 and Debian 12 | Badge in the corner of the screen |

**Status: early version (0.8.1), not yet confirmed on a real computer.** Tested in virtual sessions on Ubuntu 22.04 (X11), 24.04 (GNOME 46) and 26.04 (GNOME 50 and X11). Debian, Mint, several monitors and fractional scaling still need testing on real computers. The package is for 64-bit Intel and AMD computers.

## If something does not work

Open GrammaOnLinux. The Status page checks every step and says what to do.

![The window with a list of checks and a field to try suggestions](docs/window.png)

**Copy report** copies a text for a [bug report](https://github.com/anatolii-losovskyi/grammaonlinux/issues). It holds names of apps, but never what you wrote. In a terminal, `grammaonlinux --doctor` prints the same.

## Privacy

GrammaOnLinux reads the text field that you are writing in through AT-SPI, the accessibility interface of Linux. Password fields and terminals are not read, but a terminal inside another app, such as VS Code, may be.

- When an app does not accept direct edits, the fix is pasted through the clipboard, and your copied text is put back afterwards. Copied images are not put back.
- The package turns accessibility on for every user of the computer, so other accessibility tools can read text in your apps too.
- The GNOME extension tells the service where the active window is, and can press only Ctrl+V and Delete. It answers only the installed service. That stops other programs from using it by accident, but a malicious program that already runs as your user could imitate the service.
- **Turn on underlines…** adds `--force-renderer-accessibility` to copies of launchers in your home folder. For apps that write their own launcher, such as Claude, it adds a small start script to a folder of your `PATH`, which also works in a terminal. **Undo** in Settings removes both.

You can turn suggestions off for an hour, for one app, or completely.

## Limits

- Text in other languages is skipped, although a few short phrases may still be flagged.
- In very long fields only the first 20,000 characters are checked.
- Terminals are not supported, so there are no suggestions for Claude Code. A terminal mixes your text with program output, and secrets could be read by mistake.
- Apps that draw their own text, such as Google Docs, may not work. VS Code shows its text only when its setting `editor.accessibilitySupport` is `on`.

## Remove

    sudo apt purge grammaonlinux

Choose **Undo “Turn on underlines…”** in Settings first if you used it. The program stops within 20 seconds. Your settings stay in `~/.config/grammaonlinux`, and a log without your text in `~/.local/state/grammaonlinux`.

## Build it yourself

You need Rust and `dpkg-dev`. See [CONTRIBUTING.md](CONTRIBUTING.md).

    ./build.sh

## How it was made

GrammaOnLinux is by [Anatolii](https://github.com/anatolii-losovskyi), co-authored with Claude, Anthropic's AI assistant. The idea, direction and real-world testing are Anatolii's. Claude Opus wrote the app, and Claude Fable reviewed it independently. The grammar engine is [Harper](https://github.com/Automattic/harper) by Elijah Potter and Automattic. Neither Anthropic nor Automattic is behind this project.

## License

[MIT](LICENSE). Harper is licensed under Apache 2.0. The word list in `src/words/` comes from [SCOWL](http://wordlist.aspell.net/), see `src/words/COPYRIGHT`.
