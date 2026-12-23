#!/bin/sh
# End-to-end tests on a private X11 screen and session bus. Needs: xvfb, openbox,
# xdotool, dbus, at-spi2-core, python3-gi, gir1.2-atspi-2.0.
set -eu
cd "$(dirname "$0")/../.."
if [ -z "${GRAMMAONLINUX_E2E:-}" ]; then
  HOME=$(mktemp -d); XDG_RUNTIME_DIR=$(mktemp -d)
  export HOME XDG_RUNTIME_DIR GRAMMAONLINUX_E2E=1 XDG_SESSION_TYPE=x11
  unset WAYLAND_DISPLAY XDG_CONFIG_HOME XDG_DATA_HOME AT_SPI_BUS_ADDRESS DBUS_SESSION_BUS_ADDRESS || true
  exec xvfb-run -a -s '-screen 0 1280x800x24' dbus-run-session -- "$0" "$@"
fi
openbox & wm=$!
trap 'kill $wm 2>/dev/null || true' EXIT
sleep 1
node --test --test-concurrency=1 --test-timeout=120000 "${@:-test/e2e/*.test.js}"
