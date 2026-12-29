#!/bin/sh
# Builds dist/grammaonlinux_VERSION_ARCH.deb. Needs Rust, dpkg-dev and gzip.
# GRAMMAONLINUX_CHECKER can name a checker that is built already.
set -eu
cd "$(dirname "$0")"
version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' src/settings.py)
arch=$(dpkg --print-architecture)
checker=${GRAMMAONLINUX_CHECKER:-}
if [ -z "$checker" ]; then
  (cd checker && cargo build --release --locked)
  checker=checker/target/release/grammaonlinux-checker
fi
root=$(mktemp -d)
chmod 755 "$root"
trap 'rm -r "$root"' EXIT
lib=$root/usr/lib/grammaonlinux
ext=$root/usr/share/gnome-shell/extensions/grammaonlinux-shell@anatolii-losovskyi.github.io
doc=$root/usr/share/doc/grammaonlinux
install -d "$lib/words" "$ext" "$doc" "$root/DEBIAN"
install -m 644 src/*.py "$lib/"
install -m 644 src/words/common.txt "$lib/words/"
install -m 755 "$checker" "$lib/grammaonlinux-checker"
install -m 644 extension/* "$ext/"
install -Dm 755 data/grammaonlinux.sh "$root/usr/bin/grammaonlinux"
install -Dm 644 data/grammaonlinux.desktop "$root/usr/share/applications/grammaonlinux.desktop"
install -Dm 644 data/autostart.desktop "$root/etc/xdg/autostart/grammaonlinux.desktop"
install -Dm 644 data/environment.conf "$root/usr/lib/environment.d/60-grammaonlinux.conf"
install -Dm 644 data/xsession.sh "$root/etc/X11/Xsession.d/80grammaonlinux"
install -Dm 644 assets/icon.png "$root/usr/share/icons/hicolor/512x512/apps/grammaonlinux.png"
install -Dm 644 assets/icon.svg "$root/usr/share/icons/hicolor/scalable/apps/grammaonlinux.svg"
gzip -9nc CHANGELOG.md > "$doc/changelog.gz"
{ cat LICENSE; printf '\n\nThe grammar checker uses Harper (harper-core), Apache License 2.0,\nhttps://github.com/Automattic/harper. See /usr/share/common-licenses/Apache-2.0.\n\nwords/common.txt comes from SCOWL:\n\n'; cat src/words/COPYRIGHT; } > "$doc/copyright"
chmod 644 "$doc"/*
install -m 755 data/preinst "$root/DEBIAN/preinst"
printf '/etc/xdg/autostart/grammaonlinux.desktop\n/etc/X11/Xsession.d/80grammaonlinux\n' > "$root/DEBIAN/conffiles"
cat > "$root/DEBIAN/control" <<CONTROL
Package: grammaonlinux
Version: $version
Architecture: $arch
Maintainer: Anatolii Losovskyi <anatolii-losovskyi@users.noreply.github.com>
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-atspi-2.0, at-spi2-core, libc6 (>= 2.34), libx11-6, libxtst6
Conflicts: grammalinux, gramalinux
Replaces: grammalinux, gramalinux
Section: text
Priority: optional
Homepage: https://github.com/anatolii-losovskyi/grammaonlinux
Description: writing suggestions in the apps you use
 Underlines mistakes in English text while you write in other programs and
 offers fixes. The text is checked on this computer with Harper.
 .
 An independent project. It is not made or endorsed by Grammarly.
CONTROL
mkdir -p dist
dpkg-deb --root-owner-group -Zxz --build "$root" "dist/grammaonlinux_${version}_${arch}.deb"
