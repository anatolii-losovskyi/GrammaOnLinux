#!/bin/bash
# Tests the installed package in GNOME Shell on Wayland, without a real screen.
# Needs: gnome-shell xwayland dbus python3-dbusmock. Run it as root in a container.
set -u
if [ -z "${GOL_TEST:-}" ]; then
  mkdir -p /run/dbus /tmp/.X11-unix; chmod 1777 /tmp/.X11-unix
  gdbus call --system -d org.freedesktop.DBus -o / -m org.freedesktop.DBus.GetId > /dev/null 2>&1 || { rm -f /run/dbus/pid; dbus-daemon --system --fork; }
  python3 -m dbusmock --system --template logind > /dev/null 2>&1 & mock=$!
  sleep 1
  export GOL_TEST=1 HOME=$(mktemp -d) XDG_RUNTIME_DIR=$(mktemp -d) XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=ubuntu:GNOME
  unset DISPLAY XDG_CONFIG_HOME XDG_STATE_HOME DBUS_SESSION_BUS_ADDRESS
  dbus-run-session -- "$0" "$@"; code=$?
  kill $mock
  exit $code
fi
gsettings set org.gnome.shell welcome-dialog-last-shown-version 999
gsettings set org.gnome.desktop.interface enable-hot-corners false
log=${SHELL_LOG:-$HOME/shell.log}
gnome-shell --headless --wayland --virtual-monitor "${MONITOR:-1280x800}" --unsafe-mode > "$log" 2>&1 & shell=$!
sleep 7
export WAYLAND_DISPLAY=wayland-0 DISPLAY=$(grep -oE 'public X11 display :[0-9]+' "$log" | grep -oE ':[0-9]+')
export XAUTHORITY=$(ls "$XDG_RUNTIME_DIR"/.mutter-Xwaylandauth* 2>/dev/null)
gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.Eval 'Main.overview.hide()' > /dev/null
[ -n "${SCALE:-}" ] && gsettings set org.gnome.desktop.interface text-scaling-factor "$SCALE"
python3 "$(dirname "$0")/e2e.py"; code=$?
kill $shell
grep -A6 'JS ERROR' "$log" | grep -B1 -A5 -i gramma && code=1
exit $code
