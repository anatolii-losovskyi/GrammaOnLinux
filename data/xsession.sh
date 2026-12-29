# The same as /usr/lib/environment.d/60-grammaonlinux.conf, for desktops that
# are not started by systemd. This file stays after "apt remove".
if [ -e /usr/lib/grammaonlinux/service.py ]; then
  export ACCESSIBILITY_ENABLED=1
  export QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1
fi
