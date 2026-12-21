# GramaLinux

**Grammarly for Linux (unofficial).** An open source desktop app that brings the Grammarly web editor to Linux and adds an offline grammar check for text selected in any program.

> GramaLinux is an independent community project. It is not made by, affiliated with or endorsed by Grammarly. "Grammarly" is a trademark of its owner.

![Quick check window with mistakes underlined and suggested fixes](docs/quick-check.png)

## Why it exists

Grammarly has desktop apps for Windows and macOS, but not for Linux. GramaLinux gives Linux users a desktop window for their Grammarly account and a quick way to check text from other programs.

## What it does

- **Grammarly window.** Opens `app.grammarly.com`. You sign in on Grammarly's own page, and the session is kept between launches. GramaLinux never reads or stores your password.
- **Quick check.** Select text in any program and press **Ctrl+Alt+G**. Mistakes are underlined, with suggested fixes and a "Fix all" button.
- **Private by design.** The quick check runs on your computer with [Harper](https://github.com/Automattic/harper). That text is sent nowhere unless you paste it into Grammarly yourself.
- **Extras.** Personal dictionary, American, British, Canadian and Australian English, tray icon, start at login.

## Limits

- The quick check uses Harper, not Grammarly. It supports English only and catches fewer mistakes.
- It checks text you select. It does not underline mistakes live inside other apps.
- Google may refuse "Sign in with Google" inside embedded apps. If so, set a password with "Forgot password" on Grammarly's page and sign in with your email.

**Status: early version (0.1.0).** The quick check is tested on X11. Grammarly sign-in, the global hotkey, the tray icon and Wayland still need testing. Reports are welcome in Issues.

## Run from source

You need Node.js 22 or newer.

    git clone https://github.com/anatolii-losovskyi/gramalinux.git
    cd gramalinux
    npm install
    npm start

## Build and install

    npm run dist

This creates a `.deb` and an `.AppImage` (x86_64) in `dist/`.

Ubuntu, Debian, Mint:

    sudo apt install ./dist/gramalinux-0.1.0-amd64.deb

Other distributions:

    ./dist/gramalinux-0.1.0-x86_64.AppImage

## If the hotkey does nothing

This is common on Wayland. Add a custom shortcut in your desktop's keyboard settings with this command:

    gramalinux --check

For the AppImage, use its full path followed by `--check`.

## Good to know

- Closing the window keeps the app running for the hotkey. Quit with Ctrl+Q or from the tray icon.
- Settings are in `~/.config/GramaLinux`.

## License

[MIT](LICENSE). Harper is licensed under Apache 2.0, and Electron under MIT.
