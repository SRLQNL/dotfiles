#!/bin/sh
# Power menu for the waybar power icon: Shutdown / Reboot / Logout / Suspend.
# Generated from asahi/theme/templates/menus/.config/niri/scripts/power-menu.sh.tmpl by
# scripts/render-theme (the font is a theme token); colours come from fuzzel.ini.
#
# No Lock entry on purpose (owner, 5145be8): locking is Mod+L / loginctl lock-session.
# Clicking the icon again while any fuzzel menu is open closes it instead.
set -eu

uid=$(id -u)
if pgrep -x -u "$uid" fuzzel >/dev/null 2>&1; then
    pkill -x -u "$uid" fuzzel >/dev/null 2>&1 || true
    exit 0
fi

selection=$(printf 'Shutdown\nReboot\nLogout\nSuspend\n' \
    | fuzzel --dmenu \
        --hide-prompt \
        --no-icons \
        --no-sort \
        --lines=4 \
        --width=24 \
        --horizontal-pad=30 \
        --vertical-pad=16 \
        --inner-pad=0 \
        --line-height=40 \
        --override='main.font=Geist:size=15') || exit 0
# (--override rather than --font: fuzzel 1.15 aborts with "free(): invalid pointer"
#  on --font under --check-config, so --font cannot be validated; --override can.)

case $selection in
    Shutdown) exec systemctl poweroff ;;
    Reboot) exec systemctl reboot ;;
    Logout) exec niri msg action quit ;;   # niri asks for confirmation, as before
    Suspend) exec systemctl suspend ;;
esac
