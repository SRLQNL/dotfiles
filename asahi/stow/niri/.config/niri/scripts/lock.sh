#!/bin/bash
# Lock the session with hyprlock — the single locking path (replaces swaylock from the Void dotfiles).
#   lock.sh          Mod+L, swayidle "lock" (idle timeout / loginctl lock-session), "after-resume"
#   lock.sh --sleep  swayidle "before-sleep": draw at once and make sure the locker is up before
#                    the machine suspends
# hyprlock runs as its own transient user unit (hyprlock.service), so swayidle -w never waits for
# it (its timers keep working while locked) and restarting swayidle cannot kill the lock screen.
set -u

SLEEP=0; [[ "${1:-}" == "--sleep" ]] && SLEEP=1

pidof -q hyprlock && exit 0

# Close every menu first: fuzzel would cancel itself anyway when hyprlock takes the keyboard, but the
# swaync panel would stay open and grab the keyboard again after unlock.
pkill -x -u "$UID" fuzzel 2>/dev/null
swaync-client -cp -sw >/dev/null 2>&1 &

# Start the lock screen on the first layout (us): the password is usually typed in EN. Fn/Globe still
# switches layouts on the lock screen (niri allows switch-layout while locked). The layout in use
# before locking comes back when hyprlock exits (ExecStopPost of the transient unit).
prev_layout=$(niri msg --json keyboard-layouts 2>/dev/null | jq -r '.current_idx // 0' 2>/dev/null || echo 0)
[[ "$prev_layout" =~ ^[0-9]+$ ]] || prev_layout=0
niri msg action switch-layout 0 >/dev/null 2>&1 || true
restore=()
((prev_layout > 0)) && restore=(-p "ExecStopPost=/usr/bin/niri msg action switch-layout $prev_layout")

args=()
((SLEEP)) && args=(--immediate-render --no-fade-in)
if ! systemd-run --user --quiet --collect --unit=hyprlock --description="Lock screen (hyprlock)" \
        "${restore[@]}" -- /usr/bin/hyprlock "${args[@]}" 2>/dev/null; then
    setsid -f /usr/bin/hyprlock "${args[@]}" >/dev/null 2>&1      # fallback: plain detached process
fi

# Confirm it is running (max 2 s); before sleep give it a moment to take every output.
for _ in $(seq 20); do pidof -q hyprlock && break; sleep 0.1; done
((SLEEP)) && sleep 0.5
if ! pidof -q hyprlock; then
    notify-send -u critical "Lock screen failed" "hyprlock did not start — see: journalctl --user -u hyprlock" 2>/dev/null
    exit 1
fi
exit 0
