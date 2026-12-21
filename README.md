# GrammaLinux

**Grammarly for Linux (unofficial).** An open source desktop app that brings the Grammarly web editor to Linux and adds an offline grammar check for text selected in any program.

> GrammaLinux is an independent community project. It is not made by, affiliated with or endorsed by Grammarly. "Grammarly" is a trademark of its owner.

![Quick check window with mistakes underlined and suggested fixes](docs/quick-check.png)

## Why it exists

Grammarly has desktop apps for Windows and macOS, but not for Linux. GrammaLinux gives Linux users a desktop window for their Grammarly account and a quick way to check text from other programs.

## What it does

- **Live suggestions.** Write in another app and a small badge in the corner of the screen shows how many mistakes were found. Click it to see fixes. The keyboard focus stays in your app.
- **Grammarly window.** Opens `app.grammarly.com`. You sign in on Grammarly's own page, and the session is kept between launches. GrammaLinux never reads or stores your password.
- **Quick check.** Select text in any program and press **Ctrl+Alt+G** to see all mistakes underlined, with a "Fix all" button.
- **Extras.** Personal dictionary, American, British, Canadian and Australian English, tray icon, start at login.

![Live suggestions next to a text field in another app](docs/live.png)

## Privacy

Live suggestions read the text field you are typing in through AT-SPI, the Linux accessibility interface. The text is checked on your computer with [Harper](https://github.com/Automattic/harper) and is not saved or sent anywhere. Password fields and terminal apps are skipped, but a terminal inside another app, such as VS Code, may be read. When an app does not accept direct edits, the chosen fix goes to your clipboard. While it runs, GrammaLinux asks the desktop to turn accessibility on for your session. You can turn live suggestions off completely, or for one app.

## Turning on live suggestions in Chrome and Electron apps

Chrome, Claude, Slack, Discord, VS Code and similar apps hide their text from accessibility tools by default. In the GrammaLinux menu choose **Turn on in Chrome and Electron apps…**, then quit those apps completely and open them again from the app menu.

This adds `--force-renderer-accessibility` to per-user copies of their launchers in `~/.local/share/applications`. Apps that generate their own launcher, such as Claude, get a small wrapper in `~/.local/bin` instead. System files are not changed. With the option on, other accessibility tools can read text in those apps too, and the apps may use a little more memory.

**Undo changes to those apps** removes everything that was added. If an app stops opening after an update, undo and turn it on again.

## No suggestions?

Choose **Why are there no suggestions?** in the GrammaLinux menu. It shows whether live suggestions are running, which text field was read last, and which apps still need a restart. Common causes:

- The app was not restarted completely. Many apps keep running in the tray after you close the window.
- The text is not in English.
- The app was opened by another program, or by autostart, instead of the app menu.

## Limits

- Live and quick checks use Harper, not Grammarly. They support English only and catch fewer mistakes. Text in other languages is skipped, although a few short phrases may still be flagged. In very long fields only the first 20,000 characters are checked live.
- Suggestions appear in a corner badge, not as underlines inside the other app.
- In apps that do not allow direct edits, choosing a fix selects the word and copies the correction. Press Ctrl+V to replace it.
- An app that was already open when GrammaLinux first started may need a restart before suggestions work in it.
- Apps that draw their own text, such as Google Docs, may not work.
- Google may refuse "Sign in with Google" inside embedded apps. If so, set a password with "Forgot password" on Grammarly's page and sign in with your email.

**Status: early version (0.4.0).** Tested on X11 with Electron and GTK apps. On Wayland the app runs through XWayland, and this needs more testing. Reports are welcome in Issues.

## Similar projects

- [gram](https://github.com/v3rse/gram): AI fixes and rewrites, aimed at Hyprland
- [grammalocal](https://github.com/jere344/grammalocal): French and English check of selected text on GNOME
- [GSpot](https://github.com/Xeven777/gspot): writing assistant for macOS, with a clipboard workflow on Linux

## Install

Download the latest version from [Releases](https://github.com/anatolii-losovskyi/grammalinux/releases). If there is none yet, build it as described below.

## Run from source

You need Node.js 22 or newer.

    git clone https://github.com/anatolii-losovskyi/grammalinux.git
    cd grammalinux
    npm install
    npm start

## Build and install

    npm run dist

The live suggestions need `python3-gi`, `gir1.2-atspi-2.0` and `at-spi2-core`. The `.deb` installs them for you.

This creates a `.deb` and an `.AppImage` (x86_64) in `dist/`.

Ubuntu, Debian, Mint:

    sudo apt install ./dist/grammalinux-0.4.0-amd64.deb

Other distributions:

    ./dist/grammalinux-0.4.0-x86_64.AppImage

## If the hotkey does nothing

This is common on Wayland. Add a custom shortcut in your desktop's keyboard settings with this command:

    grammalinux --check

For the AppImage, use its full path followed by `--check`.

## Good to know

- Closing the window keeps the app running for the hotkey. Quit with Ctrl+Q or from the tray icon.
- Settings are in `~/.config/GrammaLinux`.

See [CHANGELOG.md](CHANGELOG.md) for what changed and [CONTRIBUTING.md](CONTRIBUTING.md) if you want to help.

## License

[MIT](LICENSE). Harper is licensed under Apache 2.0, and Electron under MIT.
