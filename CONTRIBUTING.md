# Contributing

Bug reports, fixes and tests on other desktops are welcome.

    npm install
    npm start
    npm test
    npm run test:e2e

The last command types in a real app on a private X11 screen. It needs `xvfb openbox xdotool dbus at-spi2-core python3-gi gir1.2-atspi-2.0`.

- `main.js`: windows, menus, settings
- `navigation.js`: which sites may open in the Grammarly window
- `suggest.js`: picks the best corrections, with the list of common words in `words/`
- `ui/`: quick check window
- `live/monitor.py`: reads and edits the focused text field through AT-SPI
- `live/live.js`: checks the text and controls the badge
- `live/gnome-extension/`: draws underlines and pastes fixes on GNOME with Wayland
- `live/gnome.js`: installs that extension
- `live/launchers.js`: finds Chrome and Electron apps, and forces accessibility in them on request

Please keep the project private by default: typed text must stay on the user's computer, and must not be logged. Do not add Grammarly's code, logo or private APIs.

Commits made with Claude's help end with this line:

    Co-Authored-By: Claude <noreply@anthropic.com>

To publish a version, update `package.json` and `CHANGELOG.md`, run the **Release** workflow under Actions, then check and publish the draft.
