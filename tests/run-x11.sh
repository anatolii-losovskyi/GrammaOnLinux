#!/bin/sh
# Tests the installed package on a private X11 screen. Needs: xvfb xauth openbox xdotool dbus.
set -eu
if [ -z "${GOL_TEST:-}" ]; then
  HOME=$(mktemp -d); XDG_RUNTIME_DIR=$(mktemp -d)
  export HOME XDG_RUNTIME_DIR GOL_TEST=1 XDG_SESSION_TYPE=x11
  unset WAYLAND_DISPLAY XDG_CONFIG_HOME XDG_STATE_HOME DBUS_SESSION_BUS_ADDRESS || true
  exec xvfb-run -a -s '-screen 0 1280x800x24' dbus-run-session -- "$0" "$@"
fi
openbox & wm=$!
sleep 1
code=0
python3 "$(dirname "$0")/e2e.py" || code=$?
kill $wm
exit $code
