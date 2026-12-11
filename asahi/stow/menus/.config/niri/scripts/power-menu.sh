#!/bin/sh
# Power menu for the waybar power icon: Shutdown / Reboot / Logout / Suspend.
# Generated from asahi/theme/templates/menus/.config/niri/scripts/power-menu.sh.tmpl by
# scripts/render-theme (the font is a theme token); colours come from fuzzel.ini.
#
#   power-menu.sh        what the icon runs: goes through fuzzel-menu.sh, so a second click closes
#                        the menu and a click while another menu is open switches to this one
#   power-menu.sh --run  the menu itself (called by fuzzel-menu.sh)
#
# No Lock entry on purpose (owner, 5145be8): locking is Mod+L / loginctl lock-session.
# Order Shutdown/Reboot/Logout/Suspend is the owner's. Shutdown, Reboot and Logout ask once more
# (owner, Stage H): "Cancel" is the first row and preselected, so a stray or doubled Enter cancels;
# the question closes itself after 15 s. Logout then skips niri's own Enter-to-confirm dialog.
# The confirm step MUST keep the menu's width, pads, line-height and font: then a second click on
# "Shutdown"/"Reboot" (double-click) lands on the question line or on Cancel (measured, docs/stage-h
# raw report 04). "Logout" sits lower, and its double-click CAN land on the "Log out" row (fuzzel acts
# on release at the last position the pointer moved to; QA-H-01). So confirm() also ignores a pick
# made less than 0.5 s after the question appeared: that is the tail of a double-click, not an answer.
# MENU_DRY_RUN=1: print the action instead of running it (live tests).
set -eu

if [ "${1:-}" != "--run" ]; then
    exec "${0%/*}/fuzzel-menu.sh" power
fi

run() {
    if [ -n "${MENU_DRY_RUN:-}" ]; then
        echo "DRY-RUN: $*"
    else
        "$@"
    fi
}

# Still the open menu? (another menu key may have replaced us between the two steps)
still_mine() {
    [ "$(cat "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/fuzzel-menu.mode" 2>/dev/null || true)" = power ]
}

# (--override rather than --font: fuzzel 1.15 aborts with "free(): invalid pointer"
#  on --font under --check-config, so --font cannot be validated; --override can.)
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

# confirm QUESTION VERB: true only if VERB was picked. Escape, right click, focus loss (lock,
# screenshot UI), another menu key, a typed string that matches nothing, 15 s, or a pick within
# 0.5 s of the question opening (double-click on the main menu) = no.
confirm() {
    still_mine || return 1
    t0=$(date +%s%N)
    answer=$(printf 'Cancel\n%s\n' "$2" \
        | timeout 15 fuzzel --dmenu \
            --prompt="$1  " \
            --no-icons \
            --no-sort \
            --only-match \
            --select-index=0 \
            --lines=2 \
            --width=24 \
            --horizontal-pad=30 \
            --vertical-pad=16 \
            --inner-pad=0 \
            --line-height=40 \
            --override='main.font=Geist:size=15') || return 1
    [ "$answer" = "$2" ] || return 1
    [ $((($(date +%s%N) - t0) / 1000000)) -ge 500 ]
}

case $selection in
    Shutdown) confirm "Shut down?" "Shut down" && run systemctl poweroff ;;
    Reboot) confirm "Restart?" "Restart" && run systemctl reboot ;;
    Logout) confirm "Log out?" "Log out" && run niri msg action quit --skip-confirmation ;;
    Suspend) run systemctl suspend ;;
esac
exit 0
