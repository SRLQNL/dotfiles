#!/bin/bash
# Lock the session with hyprlock (replaces swaylock from the Void dotfiles).
#   lock.sh          Mod+L and swayidle's "lock" event: start hyprlock unless it already runs
#   lock.sh --sleep  swayidle "before-sleep": start hyprlock detached and give it a moment to
#                    take the screen, so the desktop never flashes on resume
set -u

pidof -q hyprlock && exit 0

# The password is typed in EN; while locked niri runs no switch-layout bind (only spawn
# binds are allowed when locked), so start the lock screen on the first layout (us).
niri msg action switch-layout 0 >/dev/null 2>&1 || true

if [[ "${1:-}" == "--sleep" ]]; then
    setsid -f hyprlock >/dev/null 2>&1
    sleep 0.8
    exit 0
fi

exec hyprlock
