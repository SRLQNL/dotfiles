#!/bin/bash
# Mod+Shift+W: pick a wallpaper from ~/wallpapers with fuzzel and apply it with awww.
# Same behaviour as the Void dotfiles; the choice now lives in ~/.local/state/niri/.
#   set_wallpaper.sh        what the key runs: goes through fuzzel-menu.sh (same key closes the
#                           picker, another menu key switches; one fuzzel at a time)
#   set_wallpaper.sh --run  the picker itself (called by fuzzel-menu.sh)
# MENU_DRY_RUN=1: print the change instead of making it (live tests).
set -euo pipefail

[[ "${1:-}" == "--run" ]] || exec "${0%/*}/fuzzel-menu.sh" wallpaper

WALLPAPER_DIR="${WALLPAPER_DIR:-$HOME/wallpapers}"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/niri"

command -v awww >/dev/null 2>&1 || { notify-send -u critical "Wallpaper" "awww not found"; exit 1; }
mkdir -p "$STATE_DIR"

wallpaper_list=$(find "$WALLPAPER_DIR" -maxdepth 1 -type f \
    \( -iname "*.jpg" -o -iname "*.jpeg" -o -iname "*.png" -o -iname "*.webp" \) \
    -printf '%f\n' 2>/dev/null | sort)

if [[ -z "$wallpaper_list" ]]; then
    notify-send -u critical "Wallpaper" "No wallpapers in $WALLPAPER_DIR"
    exit 1
fi

SELECTED=$(printf '%s\n' "$wallpaper_list" | fuzzel --dmenu --prompt="Wallpaper  " || true)
[[ -z "$SELECTED" ]] && exit 0
[[ -n "${MENU_DRY_RUN:-}" ]] && { echo "DRY-RUN: wallpaper $SELECTED"; exit 0; }

WALLPAPER_PATH="$WALLPAPER_DIR/$SELECTED"
OUTPUT=$(niri msg --json focused-output 2>/dev/null | jq -r '.name // empty' || true)

if [[ -n "$OUTPUT" ]]; then
    awww img "$WALLPAPER_PATH" -o "$OUTPUT" --transition-type fade
    printf '%s\n' "$WALLPAPER_PATH" > "$STATE_DIR/wallpaper_${OUTPUT}"
else
    awww img "$WALLPAPER_PATH" --transition-type fade
fi
printf '%s\n' "$WALLPAPER_PATH" > "$STATE_DIR/wallpaper"
ln -sfn "$WALLPAPER_PATH" "$STATE_DIR/current-wallpaper"   # shown by hyprlock
notify-send "Wallpaper" "[${OUTPUT:-all outputs}] $SELECTED"
