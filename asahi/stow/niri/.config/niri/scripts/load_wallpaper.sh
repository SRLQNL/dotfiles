#!/bin/bash
# Restore the last wallpaper per output (run by awww-restore.service after awww-daemon).
# Falls back to the last global choice, then to the Nocturne default.
set -uo pipefail

STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/niri"
DEFAULT="$HOME/wallpapers/nocturne.png"

# Wait (max ~5 s) until awww-daemon answers instead of a fixed sleep.
for _ in $(seq 50); do awww query >/dev/null 2>&1 && break; sleep 0.1; done

loaded=0
for f in "$STATE_DIR"/wallpaper_*; do
    [[ -f "$f" ]] || continue
    OUTPUT="${f##*/wallpaper_}"
    IMG=$(head -n1 "$f")
    if [[ -f "$IMG" && -n "$OUTPUT" ]]; then
        awww img "$IMG" -o "$OUTPUT" --transition-type none && loaded=1
    fi
done

if (( loaded == 0 )); then
    IMG=$(head -n1 "$STATE_DIR/wallpaper" 2>/dev/null || true)
    [[ -f "${IMG:-}" ]] || IMG="$DEFAULT"
    [[ -f "$IMG" ]] && awww img "$IMG" --transition-type none
fi
exit 0
