# Changelog

## 0.8.1

Fixes from two independent reviews of the code. On GNOME, log out and log in again after the update.

- Fixed: after the screen was locked, one click on a fix was handled several times.
- Fixed: in Chrome and Electron apps a mistake after an emoji could not be fixed.
- Fixed: on GNOME, a fix that an app refused was not copied, and the explanation was not shown.
- Fixed: "Undo" missed start scripts outside `~/.local/bin`, and "Turn on underlines…" failed with some `PATH` settings.
- Fixed: the program kept running after it was removed.
- The first start no longer turns on all GNOME extensions if you had turned them off. "Repair" still does.
- "Open Grammarly" uses your default browser, where you are signed in.
- Fixes for words in capitals are in capitals too.
- Text that the checker cannot handle no longer stops it for good.
- On X11, two quick fixes no longer lose the text that you had copied.

## 0.8.0

Rebuilt from scratch as a small native program for Debian and Ubuntu.

- No Electron in the background any more. The package is about 7 MB instead of 107 MB.
- On GNOME with Wayland the extension draws the underlines, the badge and the card. It is part of the package, so it can no longer be out of step with the app.
- The new window shows whether each part works, what to do if not, and has a field to try suggestions in. "Copy report" makes a report without your text.
- Fixed: apps made with Electron 43 or older showed no underlines. They get a badge at once, and underlines after "Turn on underlines…".
- Fixed: apps that were opened before GrammaOnLinux stayed without suggestions.
- "Open Grammarly" uses your own browser, so that signing in works as on the website.
- Removed: the built-in Grammarly window, the Ctrl+Alt+G shortcut and the AppImage.

## 0.7.1

- Better first suggestions: "iss" becomes "is" instead of "ISS", "waht" becomes "what", "isue" becomes "issue".
- Names inside a sentence are no longer marked as mistakes.
- The card is only as high as its content, and its buttons are not cut off.
- Underlines are no longer drawn over an open card.
- "Why are there no suggestions?" tells whether the GNOME extension is really running and why there are no underlines. A notification asks you to log in again when that is needed.

## 0.7.0

- Chrome and Electron apps show suggestions without changed launchers. The old launcher change is still there for apps that need it.
- Underlines move with the words while you type, and disappear at once from a word that you change.
- Long texts are underlined where you are writing. Before, only the first 60 mistakes were.
- The badge is smaller and sits at the text field instead of the corner of the window. If you dragged it before, choose "Reset badge position" to see the new place.
- A notification and "Why are there no suggestions?" name the apps that need a restart.
- Links to other sites open in your browser, not in the Grammarly window.
- The GNOME extension answers only GrammaOnLinux. Log out and log in again to update it.
- Fixes in texts longer than 20,000 characters no longer report a false error.
- End-to-end tests, and the packages are built and started in CI.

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
