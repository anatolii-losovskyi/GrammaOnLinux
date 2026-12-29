# Contributing

Bug reports, fixes and tests on other desktops are welcome.

- `src/service.py`: the background service, which ties everything together
- `src/reader.py`: follows and edits the focused text field through AT-SPI
- `checker/`: a small Rust program that checks text with Harper
- `src/suggest.py`: picks what to show, and puts the best fix first
- `extension/`: draws suggestions in GNOME Shell. All decisions stay in the service, because GNOME loads a new version of an extension only at login. If the messages between them change, raise `PROTOCOL` in both.
- `src/shell_view.py`: passes suggestions to the extension
- `src/x11_view.py`: draws suggestions on X11
- `src/checker.py`: runs the program in `checker/`
- `src/system.py`: finds out what this computer needs, and what is missing
- `src/settings.py`: settings, log and version
- `src/app.py`: the window
- `src/launchers.py`: "Turn on underlines…"

## Build and test

    ./build.sh
    python3 -m unittest discover tests
    sudo apt install ./dist/grammaonlinux_*.deb
    cd tests && npm install electron@43 && node node_modules/electron/install.js && cd ..
    tests/run-x11.sh
    tests/run-gnome.sh

The last two test the installed package in private sessions. Their first lines list what they need. Electron 43 is used on purpose: newer versions behave better.

Build releases on the oldest supported system, so that the checker runs everywhere. It needs glibc 2.34.

Please keep the project private by default: typed text must stay on the user's computer, and must not be logged. Do not add Grammarly's code, logo or private APIs.

Commits made with Claude's help end with this line:

    Co-Authored-By: Claude <noreply@anthropic.com>

To publish a version, update `VERSION` in `src/settings.py`, `extension/metadata.json`, `checker/Cargo.toml` and `CHANGELOG.md`, run `cargo check` in `checker/` to update `Cargo.lock`, then run the **Release** workflow under Actions, and check and publish the draft.
