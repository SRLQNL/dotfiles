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

# The password is typed in EN, and while locked niri runs no switch-layout bind (only spawn
# binds may be allowed when locked), so start the lock screen on the first layout (us).
niri msg action switch-layout 0 >/dev/null 2>&1 || true

args=()
((SLEEP)) && args=(--immediate-render --no-fade-in)
if ! systemd-run --user --quiet --collect --unit=hyprlock --description="Lock screen (hyprlock)" \
        -- /usr/bin/hyprlock "${args[@]}" 2>/dev/null; then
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
