# Contributing

Bug reports, fixes and tests on other desktops are welcome.

    npm install
    npm start
    npm test

- `main.js`: windows, menus, settings
- `ui/`: quick check window
- `live/monitor.py`: reads and edits the focused text field through AT-SPI
- `live/live.js`: checks the text and controls the badge
- `live/gnome-extension/`: draws underlines and pastes fixes on GNOME with Wayland
- `live/gnome.js`: installs that extension
- `live/launchers.js`: turns on accessibility in Chrome and Electron apps

Please keep the project private by default: typed text must stay on the user's computer, and must not be logged. Do not add Grammarly's code, logo or private APIs.

Commits made with Claude's help end with this line:

    Co-Authored-By: Claude <noreply@anthropic.com>

To publish a version, update `package.json` and `CHANGELOG.md`, run the **Release** workflow under Actions, then check and publish the draft.

This project is written together with Claude. If AI helped with your commit, please say so with a `Co-authored-by` line.
