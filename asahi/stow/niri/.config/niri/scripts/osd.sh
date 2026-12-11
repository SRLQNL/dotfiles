#!/usr/bin/env bash
# osd.sh — do a volume / mic / brightness / keyboard-light change and show it (Stage G).
#
#   osd.sh volume up|down|mute      ±5 % (owner's choice: symmetric), capped at 100 %
#   osd.sh volume set 0..100        exact level and unmute (Touch Bar slider, Stage I)
#   osd.sh mic mute                 toggles the default source; the popup says on/off
#   osd.sh screen up|down           ±10 % on apple-panel-bl, floor 26/509 (~5 %)
#   osd.sh screen set 0..100        exact level, same floor (Touch Bar slider, Stage I)
#   osd.sh kbd up|down              ±10 % keyboard backlight
#
# The change runs first, the popup after it, so the popup never delays the action. One
# swaync popup with a progress bar replaces itself (x-canonical-private-synchronous); swaync
# keeps app "OSD" out of the notification history (swaync config.json). Shown under DND too, like
# the macOS HUD in Focus (SWAYNC_BYPASS_DND, swaync >= 0.12; QA-H-05).
# The screen backlight device is always pinned: 228600000.dsi.0 is the Touch Bar OLED and
# only tiny-dfr may write it.
set -u

notify() { # notify <icon> <title> [percent]   (no percent: no progress bar)
    local bar=() body=""
    [[ -n "${3:-}" ]] && { bar=(-h "int:value:$3"); body="$3 %"; }
    notify-send -a OSD -u low -t 1200 -i "$1" -h string:x-canonical-private-synchronous:osd \
        -h boolean:SWAYNC_BYPASS_DND:true \
        "${bar[@]}" "$2" "$body" 2>/dev/null || true
}

percent_of() { # -m output: name,class,current,percent%,max
    brightnessctl -m -d "$1" 2>/dev/null | cut -d, -f4 | tr -d %
}

usage() {
    echo "usage: osd.sh volume up|down|mute|set N | mic mute | screen up|down|set N | kbd up|down" >&2
    exit 2
}
level=""
if [[ "${2:-}" == set ]]; then   # set N: 0..100, plain digits only (the slider sends integers)
    if ! [[ "${3:-}" =~ ^[0-9]{1,3}$ ]] || ((10#$3 > 100)); then usage; fi
    level=$((10#$3))
fi

case "${1:-} ${2:-}" in
    "volume set")  # level first, then unmute: no burst at the old level of a muted sink
                   wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ "$level%"
                   wpctl set-mute @DEFAULT_AUDIO_SINK@ 0 ;;
    "screen set")  brightnessctl -q -d apple-panel-bl --min-value=26 set "$level%" ;;
    "volume up")   wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%+ ;;
    "volume down") wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%- ;;
    "volume mute") wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle ;;
    "mic mute")    wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle ;;
    "screen up")   brightnessctl -q -d apple-panel-bl --min-value=26 set 10%+ ;;
    "screen down") brightnessctl -q -d apple-panel-bl --min-value=26 set 10%- ;;
    "kbd up")      brightnessctl -q -d kbd_backlight set 10%+ ;;
    "kbd down")    brightnessctl -q -d kbd_backlight set 10%- ;;
    *) usage ;;
esac

case "$1" in
    volume)
        v=$(wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null) || exit 0
        p=$(awk '{printf "%d", $2 * 100 + 0.5}' <<< "$v")
        if [[ $v == *MUTED* ]]; then notify audio-volume-muted "Sound off" "$p"
        elif ((p >= 66)); then notify audio-volume-high "Volume" "$p"
        elif ((p >= 33)); then notify audio-volume-medium "Volume" "$p"
        else notify audio-volume-low "Volume" "$p"; fi
        ;;
    mic)
        v=$(wpctl get-volume @DEFAULT_AUDIO_SOURCE@ 2>/dev/null) || exit 0
        if [[ $v == *MUTED* ]]; then notify microphone-sensitivity-muted "Microphone off"
        else notify microphone-sensitivity-high "Microphone on"; fi
        ;;
    screen) notify display-brightness "Brightness" "$(percent_of apple-panel-bl)" ;;
    kbd)    notify keyboard-brightness-symbolic "Keyboard light" "$(percent_of kbd_backlight)" ;;
esac
