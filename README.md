# GrammaOnLinux

**Unofficial Grammarly for Linux.** A free, open source desktop app that opens the Grammarly web editor in its own window and shows grammar suggestions while you write in other programs.

[![CI](https://github.com/anatolii-losovskyi/grammaonlinux/actions/workflows/ci.yml/badge.svg)](https://github.com/anatolii-losovskyi/grammaonlinux/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> GrammaOnLinux is an independent community project. It is not made by, affiliated with or endorsed by Grammarly or its owner, Superhuman Platform Inc. "Grammarly" is their trademark.

![Live suggestions next to a text field in another app](docs/live.png)

## Why it exists

Grammarly has desktop apps for Windows and macOS, but not for Linux. GrammaOnLinux gives Linux users two things: a desktop window for their own Grammarly account, and a private, offline check for text in other programs.

## What it does

| Feature | Checked by | Where your text goes |
| --- | --- | --- |
| **Grammarly window**: the Grammarly web editor with your account | Grammarly | Grammarly, as on their website |
| **Live suggestions**: underlined mistakes, a card with fixes and a movable badge in other apps | Harper, offline | Stays on your computer |
| **Quick check**: select text and press **Ctrl+Alt+G** | Harper, offline | Stays on your computer |

You sign in on Grammarly's own page. GrammaOnLinux never reads or stores your password, and it does not use Grammarly's private APIs.

It also has a personal dictionary, American, British, Canadian and Australian English, a tray icon and start at login.

![Quick check window with mistakes underlined and suggested fixes](docs/quick-check.png)

## Install

**Ubuntu, Debian, Mint:** download the `.deb` from [Releases](https://github.com/anatolii-losovskyi/grammaonlinux/releases), then run this in the download folder:

    sudo apt install ./grammaonlinux-*-amd64.deb

**Other distributions:** download the `.AppImage`, make it executable and run it. Live suggestions also need the Python GObject bindings, the AT-SPI typelib and `at-spi2-core` from your distribution.

If there is no release yet, build it from source as described below.

## Live suggestions

- Mistakes are underlined in the app you are writing in. Point at a word to see the fix, and click it to apply it.
- The badge at the corner of the text field shows how many mistakes were found. Click it for the full list, or drag it anywhere. Its place is remembered for each app, until you choose **Reset badge position**.
- **Pause 1 hour** and **Turn off** in the list work for the current app.

**GNOME on Wayland** (the default on Ubuntu) needs a small GNOME Shell extension for the underlines and for applying fixes with one click. GrammaOnLinux offers to install it on first start, and it begins to work after you log out and in. Without it you still get the badge.

| Desktop | Badge | Underlines | One-click fixes |
| --- | --- | --- | --- |
| GNOME on Wayland, with the extension | Yes | Yes | Yes |
| Any desktop on X11 | Yes | Yes | Yes |
| Other Wayland desktops, such as KDE Plasma | Yes, in the screen corner | No | In apps that allow direct edits. Others need Ctrl+V |

## Chrome and Electron apps

Chrome, Claude, Slack, Discord, VS Code and similar apps hide their text until an accessibility tool asks for it. GrammaOnLinux asks when you switch to their window, so there is nothing to set up. Other accessibility tools can then read text in those apps too, and the apps may use a little more memory. Apps that you turned off are not asked.

Apps that were already open when GrammaOnLinux first turned accessibility on have to be restarted once. You get a notification with their names.

If an app still shows nothing, choose **Force in Chrome and Electron apps…** in the GrammaOnLinux menu. This adds `--force-renderer-accessibility` to per-user copies of their launchers in `~/.local/share/applications`. Apps that generate their own launcher, such as Claude, get a small wrapper in `~/.local/bin` instead. System files are not changed. **Undo changes to those apps** removes everything that was added. If an app stops opening after an update, undo and add it again.

## No suggestions?

Choose **Why are there no suggestions?** in the GrammaOnLinux menu. It shows whether live suggestions are running, which text field was read last, and which apps still need a restart. Common causes:

- The app was not restarted completely. Many apps keep running in the tray after you close the window.
- The text is not in English.

## If the hotkey does nothing

This is common on Wayland. Add a custom shortcut in your desktop's keyboard settings with this command:

    grammaonlinux --check

For the AppImage, use its full path followed by `--check`.

## Privacy

Live suggestions read the text field you are typing in through AT-SPI, the Linux accessibility interface. The text is checked on your computer with [Harper](https://github.com/Automattic/harper) and is not saved or sent anywhere. Password fields and terminal apps are skipped, but a terminal inside another app, such as VS Code, may be read. When an app does not accept direct edits, the fix is pasted through the clipboard, and your copied text is put back afterwards. Copied images are not put back. While it runs, GrammaOnLinux asks the desktop to turn accessibility on for your session. You can turn live suggestions off completely, or for one app.

The optional GNOME extension tells GrammaOnLinux the position and process number of the active window, draws the underlines, and can press only Ctrl+V and Delete. It answers only GrammaOnLinux. That stops other programs from using it by accident or with little effort, but a malicious program that already runs as your user could still imitate GrammaOnLinux.

## Limits

- Live and quick checks use Harper, not Grammarly. They support English only and catch fewer mistakes. Text in other languages is skipped, although a few short phrases may still be flagged. In very long fields only the first 20,000 characters are checked live.
- Underlines need the app to report where its text is. Some do not, such as GTK 4 apps on X11. They show only the badge.
- Terminals are not supported, so there are no suggestions for Claude Code or other tools inside a terminal. A terminal mixes your text with program output, and secrets could be read by mistake.
- VS Code's editor shows its text only when its own setting `editor.accessibilitySupport` is `on`.
- Ready-made packages are for 64-bit Intel and AMD computers only.
- An app that was already open when GrammaOnLinux first started may need a restart before suggestions work in it.
- Apps that draw their own text, such as Google Docs, may not work.
- Links to other sites open in your browser. A company sign-in that moves between several sites may not work in the Grammarly window.
- Google may refuse "Sign in with Google" inside embedded apps. If so, set a password with "Forgot password" on Grammarly's page and sign in with your email.

**Status: early version (0.7.1).** Tested on GNOME 46 and 50 with Wayland and on X11, with Electron, GTK and LibreOffice apps, in virtual sessions. Fractional scaling, several monitors, KDE and Qt apps need more testing. Reports are welcome in Issues.

## Good to know

- Closing the window keeps the app running for the hotkey. Quit with Ctrl+Q or from the tray icon.
- Settings are in `~/.config/GrammaOnLinux`.

See [CHANGELOG.md](CHANGELOG.md) for what changed and [CONTRIBUTING.md](CONTRIBUTING.md) if you want to help.

## Run from source

You need Node.js 22 or newer.

    git clone https://github.com/anatolii-losovskyi/grammaonlinux.git
    cd grammaonlinux
    npm install
    npm start

## Build the installers

    npm run dist

The live suggestions need `python3-gi`, `gir1.2-atspi-2.0` and `at-spi2-core`. The `.deb` installs them for you.

This creates a `.deb` and an `.AppImage` (x86_64) in `dist/`.

Ubuntu, Debian, Mint:

    sudo apt install ./dist/grammaonlinux-*-amd64.deb

Other distributions:

    ./dist/grammaonlinux-*-x86_64.AppImage

## Similar projects

- [gram](https://github.com/v3rse/gram): AI fixes and rewrites, aimed at Hyprland
- [grammalocal](https://github.com/jere344/grammalocal): French and English check of selected text on GNOME
- [GSpot](https://github.com/Xeven777/gspot): writing assistant for macOS, with a clipboard workflow on Linux

## How it was made

GrammaOnLinux is by [Anatolii](https://github.com/anatolii-losovskyi), co-authored with Claude, Anthropic's AI assistant. The idea, direction and real-world testing are Anatolii's. Claude Opus wrote the app, and Claude Fable tested it independently twice and found bugs that were then fixed. The offline grammar engine is [Harper](https://github.com/Automattic/harper) by Elijah Potter and Automattic. Neither Anthropic nor Automattic is behind this project.

## License

[MIT](LICENSE). Harper is licensed under Apache 2.0, and Electron under MIT. The word list in `words/` comes from [SCOWL](http://wordlist.aspell.net/), see `words/COPYRIGHT`.
