#!/usr/bin/env bash
# media.sh — one rule for every media key (keyboard, Touch Bar, headset): which MPRIS player do
# play/pause, next, previous, stop and seek act on? (Stage H.)
#
#   media.sh play-pause|play|pause|stop|next|previous
#   media.sh seek +10|-10          seek the target by N seconds
#   media.sh which                 print the target and the reason, do nothing
#   media.sh now                   print the target as instance US status US title US artist
#                                  (US = \x1f), do nothing; the Touch Bar agent shows it (Stage I)
#
# Target, in this order:
#   1. A player that is Playing. Several: a non-browser first (music beats a video), then the most
#      recently active one.
#   2. Nothing playing: the player this script paused last, if it is still there and Paused —
#      the key resumes what the key paused (e.g. a YouTube video paused with ⏯).
#   3. Otherwise the most recent Paused player that has a title, non-browsers first; then Stopped ones.
# So a browser is chosen only when it is the only one playing, when the key paused it, or when nothing
# else is there: Firefox stays controllable although waybar/swaync hide it. Players without a title
# (empty MPRIS shells) are never chosen.
#
# Why not plain `playerctl`: with playerctld running it acts on the player that last changed ANY
# property, so a paused tab updating its volume or metadata steals the keys from playing music
# (playerctl 2.4.1 playerctl-daemon.c). PlaybackStatus is ignored there; here it decides.
# mpv shows up only with the mpv-mpris plugin; without it mpv is simply not a candidate.
#
# Test hooks: MEDIA_ONLY=a,b limits the candidates to these exact player instances; MEDIA_STATE
# overrides the memory file.
set -u

STATE="${MEDIA_STATE:-${XDG_RUNTIME_DIR:-/tmp}/media-last-paused}"
BROWSER_RE='^(firefox|librewolf|zen|chromium|chrome|google-chrome|brave|vivaldi|opera|microsoft-edge|epiphany|org\.gnome\.Epiphany)(\.|$)'

cmd="${1:-}"; arg="${2:-}"
case "$cmd" in
    play-pause|play|pause|stop|next|previous|which|now) ;;
    seek) [[ "$arg" =~ ^[+-][0-9]+$ ]] || { echo "usage: media.sh seek +N|-N" >&2; exit 2; } ;;
    *) echo "usage: media.sh play-pause|play|pause|stop|next|previous|seek ±N|which|now" >&2; exit 2 ;;
esac
command -v playerctl >/dev/null || exit 1

# One D-Bus round: every player except playerctld, in playerctld's activity order. `metadata` (not
# `status`) because only it has the title in its format context; it skips players with CanPlay=false.
# Fields are split by US (\x1f), not a tab: a tab is IFS whitespace, so an empty title would shift
# the artist into its place.
US=$'\x1f'
rows=()
while IFS= read -r row; do
    if [[ -n "${MEDIA_ONLY:-}" ]]; then [[ ",$MEDIA_ONLY," == *",${row%%"$US"*},"* ]] || continue; fi
    rows+=("$row")
done < <(playerctl -a -i playerctld metadata \
             -f "{{playerInstance}}$US{{status}}$US{{xesam:title}}$US{{xesam:artist}}" 2>/dev/null)
((${#rows[@]})) || exit 1

pick() { # pick <status> <browser 0|1> -> first matching instance that has a title
    local row inst st title
    for row in "${rows[@]}"; do
        IFS="$US" read -r inst st title _ <<< "$row"
        [[ "$st" == "$1" && -n "$title" ]] || continue
        if [[ "$inst" =~ $BROWSER_RE ]]; then [[ "$2" == 1 ]] || continue
        else [[ "$2" == 0 ]] || continue; fi
        printf '%s\n' "$inst"; return 0
    done
    return 1
}
status_of() {
    local row inst st title
    for row in "${rows[@]}"; do
        IFS="$US" read -r inst st title _ <<< "$row"
        [[ "$inst" == "$1" ]] && { printf '%s\n' "$st"; return 0; }
    done
    return 1
}

if target=$(pick Playing 0); then why="playing (non-browser first)"
elif target=$(pick Playing 1); then why="only a browser is playing"
elif [[ -r "$STATE" ]] && last=$(<"$STATE") && [[ "$(status_of "$last")" == Paused ]]; then
    target=$last; why="paused last by this key"
elif target=$(pick Paused 0); then why="most recent paused non-browser"
elif target=$(pick Paused 1); then why="most recent paused browser"
elif target=$(pick Stopped 0) || target=$(pick Stopped 1); then why="stopped player"
else exit 1; fi

if [[ "$cmd" == which ]]; then printf '%s\t%s\n' "$target" "$why"; exit 0; fi
if [[ "$cmd" == now ]]; then
    for row in "${rows[@]}"; do
        [[ "${row%%"$US"*}" == "$target" ]] && { printf '%s\n' "$row"; exit 0; }
    done
    exit 1
fi

was=$(status_of "$target")
# The exact bus name, not `playerctl -p`: "-p mpv" would also match a newer "mpv.instance123".
call() { busctl --user call -- "org.mpris.MediaPlayer2.$target" /org/mpris/MediaPlayer2 \
             org.mpris.MediaPlayer2.Player "$@"; }
case "$cmd" in
    play-pause) call PlayPause ;;
    play)       call Play ;;
    pause)      call Pause ;;
    stop)       call Stop ;;
    next)       call Next ;;
    previous)   call Previous ;;
    seek)       call Seek x "$(( ${arg#+} * 1000000 ))" ;;   # MPRIS Seek takes microseconds
esac
rc=$?
# Remember what the key paused, so the next press resumes exactly that.
if ((rc == 0)) && [[ "$was" == Playing && ( "$cmd" == play-pause || "$cmd" == pause ) ]]; then
    printf '%s\n' "$target" > "$STATE"
elif ((rc == 0)) && [[ "$cmd" == play || "$cmd" == play-pause ]]; then
    rm -f "$STATE"
fi
exit "$rc"
