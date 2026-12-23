# Changelog

## 0.6.0

- Renamed from GrammaLinux to GrammaOnLinux. The new package replaces the old one, and settings, sign-in, start at login and the GNOME extension are moved automatically. Quit GrammaLinux before you upgrade.
- The command is now `grammaonlinux`. If you set your own shortcut for `grammalinux --check`, change it.
- On GNOME with Wayland, log out and log in again once to see underlines.

## 0.5.0

- Mistakes are underlined inside other apps. Point at a word to see a card with fixes.
- The badge sits in the corner of the app's window, can be dragged, and remembers its place for each app.
- Fixes are applied with one click in Electron apps too. Your clipboard is kept.
- A GNOME Shell extension for underlines on Wayland, installed only with your permission.
- Live suggestions work in LibreOffice Writer.
- No more duplicate suggestions in text with bold words or links.
- Pause for one hour in one app.
- The `.deb` now declares two libraries that were missing on minimal systems.

## 0.4.0

- Live suggestions can now be turned on in Claude and other apps that generate their own launcher.
- GrammaLinux asks once, on first start, whether to turn on suggestions in Chrome and Electron apps.
- New menu item "Why are there no suggestions?" shows what is missing and which apps need a restart.
- Automated tests and an issue template.

## 0.3.0

- Renamed from GramaLinux to GrammaLinux. Settings are moved automatically.
- The suggestion badge works on Wayland through XWayland.
- English text with many typos is no longer skipped as another language.
- Fixes keep the cursor position, and use the clipboard only when an app does not allow direct edits.

## 0.2.0

- Live suggestions through AT-SPI, and a new icon.

## 0.1.0

- Grammarly window and offline quick check.
