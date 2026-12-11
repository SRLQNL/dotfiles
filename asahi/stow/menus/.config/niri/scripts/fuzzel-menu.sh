#!/bin/sh
# One wrapper for every fuzzel menu, so they behave as one family:
#   fuzzel-menu.sh launcher    Mod+D (and the Touch Bar Search key)
#   fuzzel-menu.sh clipboard   Mod+V
#   fuzzel-menu.sh power       waybar power icon (power-menu.sh)
#   fuzzel-menu.sh network     Mod+Shift+N       (net-control.sh)
#   fuzzel-menu.sh wallpaper   Mod+Shift+W       (set_wallpaper.sh)
#
# Toggle semantics (PREFERENCES §1): the key/click that opened a menu closes it; another menu's
# key/click closes the open menu and opens its own. A lock dir serialises presses, a state file
# remembers which menu is open. Only one fuzzel exists at a time, and the swaync panel is closed
# first. power/network/wallpaper keep their bodies in their own scripts (called with --run).
#
# MENU_DRY_RUN=1 in the environment makes the bodies print their actions instead of running them
# (used by the live tests; nothing sets it in normal use).
#
# Clipboard: cliphist list + image thumbnails (256 px PNGs in ~/.cache/cliphist/thumbnails-v2, made
# by clip-thumb). Rows whose thumbnail is not cached yet are shown without it and the thumbnail is
# made in the background, so the menu never waits for Python. Alt+1 (custom-1, exit 10) deletes the
# entry; Alt+0 (fuzzel's default custom-10, exit 19) wipes the history after a confirm.
# Needs: fuzzel, cliphist, gawk, wl-clipboard (notify-send, swaync-client optional).
set -eu

mode=${1:-launcher}
case $mode in
    launcher | clipboard | power | network | wallpaper) ;;
    *)
        printf 'usage: %s [launcher|clipboard|power|network|wallpaper]\n' "${0##*/}" >&2
        exit 2
        ;;
esac

uid=$(id -u)
runtime_dir=${XDG_RUNTIME_DIR:-/run/user/$uid}
state_file=$runtime_dir/fuzzel-menu.mode
lock_dir=$runtime_dir/fuzzel-menu.lock
scripts=${0%/*}
locked=0
launched=0

# Only this user's processes named exactly "fuzzel" (never fuzzel-menu.sh, editors, ...).
fuzzel_running() { pgrep -x -u "$uid" fuzzel >/dev/null 2>&1; }
fuzzel_kill() { pkill -x -u "$uid" fuzzel >/dev/null 2>&1 || true; }

notify() { notify-send "fuzzel-menu" "$1" 2>/dev/null || true; }

# lock [tries]: take the lock dir, retrying every 30 ms.
lock() {
    tries=${1:-50}
    while ! mkdir "$lock_dir" 2>/dev/null; do
        tries=$((tries - 1))
        if [ "$tries" -le 0 ]; then
            return 1
        fi
        sleep 0.03
    done
    locked=1
}

unlock() {
    if [ "$locked" -eq 1 ]; then
        rmdir "$lock_dir" 2>/dev/null || true
        locked=0
    fi
}

# On exit forget our mode, unless another press already switched it. The check runs
# under the lock so it cannot race with an invocation that is writing the new mode.
cleanup() {
    if [ "$launched" -eq 1 ] && { [ "$locked" -eq 1 ] || lock 30; }; then
        if [ "$(cat "$state_file" 2>/dev/null || true)" = "$mode" ]; then
            rm -f "$state_file"
        fi
    fi
    unlock
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

clipboard_menu() {
    missing=
    command -v cliphist >/dev/null 2>&1 || missing="$missing cliphist"
    command -v gawk >/dev/null 2>&1 || missing="$missing gawk"
    command -v wl-copy >/dev/null 2>&1 || missing="$missing wl-clipboard"
    if [ -n "$missing" ]; then
        notify "Clipboard menu needs:$missing. Install with: sudo pacman -S$missing"
        return 0
    fi

    # v2: thumbnails are downscaled to 256 px by clip-thumb (v1 cached full-size images).
    thumbnail_dir=${XDG_CACHE_HOME:-$HOME/.cache}/cliphist/thumbnails-v2
    thumber=$scripts/clip-thumb
    mkdir -p "$thumbnail_dir"
    rm -rf "${thumbnail_dir%-v2}" 2>/dev/null

    cliphist_list=$(cliphist list 2>/dev/null) || cliphist_list=
    if [ -z "$cliphist_list" ]; then
        # Empty history: say so in the menu's own place (same key or Escape closes it).
        fuzzel --dmenu --prompt-only=" " --placeholder="Clipboard history is empty" >/dev/null 2>&1 || true
        return 0
    fi

    # gawk: skip browser <meta> junk; image rows get fuzzel's "\0icon\x1f<path>" when the thumbnail
    # is cached (checked inside gawk, no process per row). Missing thumbnails are listed for the
    # background job below. Paths reach awk only through the environment.
    rows=$runtime_dir/fuzzel-menu.rows.$$
    todo=$runtime_dir/fuzzel-menu.thumbs.$$
    thumbnail_awk='
/^[0-9]+\s<meta http-equiv=/ { next }
match($0, /^([0-9]+)\s(\[\[\s)?binary.*(jpg|jpeg|png|bmp)/, grp) {
    file = ENVIRON["FUZZEL_MENU_THUMBS"] "/" grp[1] ".png"   # clip-thumb always writes PNG
    if ((getline dummy < file) >= 0) { close(file); print $0 "\0icon\x1f" file }
    else { print grp[1] > ENVIRON["FUZZEL_MENU_TODO"]; print }
    next
}
{ print }'
    : > "$todo"
    printf '%s\n' "$cliphist_list" \
        | FUZZEL_MENU_THUMBS=$thumbnail_dir FUZZEL_MENU_TODO=$todo gawk "$thumbnail_awk" > "$rows"

    # Make the missing thumbnails while the menu is open (low priority; next open shows them).
    if [ -s "$todo" ]; then
        (
            trap - EXIT HUP INT TERM
            tab=$(printf '\t')
            while read -r id; do
                [ -f "$thumbnail_dir/$id.png" ] && continue
                printf '%s%s\n' "$id" "$tab" | cliphist decode 2>/dev/null \
                    | nice -n 10 "$thumber" "$thumbnail_dir/$id.png" 2>/dev/null || true
            done < "$todo"
            rm -f "$todo"
        ) >/dev/null 2>&1 &
    else
        rm -f "$todo"
    fi

    set +e
    item=$(fuzzel --dmenu \
            --prompt " " \
            --placeholder "Clipboard..." \
            --with-nth=2 \
            --accept-nth=1 \
            --no-sort < "$rows")
    exit_code=$?
    set -e
    rm -f "$rows"

    if [ "$exit_code" -eq 19 ]; then
        # Alt+0: wipe the whole history.
        confirmation=$(printf 'No\nYes, clear history\n' \
            | fuzzel --dmenu --prompt "Clear? " --lines=2 || true)
        if [ "$confirmation" = "Yes, clear history" ]; then
            cliphist wipe || true
            wl-copy --clear || true
            rm -rf "$thumbnail_dir"
            notify-send "Clipboard history cleared" 2>/dev/null || true
        fi
    elif [ "$exit_code" -eq 10 ]; then
        # Alt+1: delete the selected entry (--accept-nth=1 returns its id).
        if [ -n "$item" ]; then
            item_id=$(printf '%s' "$item" | cut -f1)
            printf '%s' "$item_id" | cliphist delete || true
            find "$thumbnail_dir" -name "${item_id}.*" -delete 2>/dev/null || true
        fi
    elif [ "$exit_code" -eq 0 ] && [ -n "$item" ]; then
        printf '%s' "$item" | cliphist decode | wl-copy
    fi

    # Drop cached thumbnails whose entry is gone (in the background, against the list
    # shown above; anything that is not "<id>.<ext>" is stale too).
    (
        trap - EXIT HUP INT TERM
        tab=$(printf '\t')
        for f in "$thumbnail_dir"/*; do
            [ -f "$f" ] || continue
            name=${f##*/}
            item_id=${name%%.*}
            case $item_id in
                '' | *[!0-9]*) rm -f "$f" ;;
                *) printf '%s\n' "$cliphist_list" | grep -q "^${item_id}${tab}" || rm -f "$f" ;;
            esac
        done
    ) >/dev/null 2>&1 &
}

if ! lock 50; then
    # Another press is mid-switch, or a crash left the lock behind: close whatever
    # fuzzel is open, clear the lock so the next press works, and stop.
    fuzzel_kill
    rmdir "$lock_dir" 2>/dev/null || true
    exit 0
fi

old_mode=
if fuzzel_running; then
    old_mode=$(cat "$state_file" 2>/dev/null || true)
    fuzzel_kill

    j=0
    while fuzzel_running && [ "$j" -lt 30 ]; do
        j=$((j + 1))
        sleep 0.03
    done
fi

if [ "$old_mode" = "$mode" ]; then
    # Same key/click again: the menu is now closed.
    rm -f "$state_file"
    exit 0
fi

printf '%s\n' "$mode" > "$state_file"
launched=1
unlock

# One menu at a time: the notification panel closes when a menu opens (no-op if it is closed).
swaync-client -cp -sw >/dev/null 2>&1 &

case $mode in
    launcher) /usr/bin/fuzzel || true ;;
    clipboard) clipboard_menu ;;
    power) "$scripts/power-menu.sh" --run || true ;;
    network) "$scripts/net-control.sh" --run || true ;;
    wallpaper) "$scripts/set_wallpaper.sh" --run || true ;;
esac
