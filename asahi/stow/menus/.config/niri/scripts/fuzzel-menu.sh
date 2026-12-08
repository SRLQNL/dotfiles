#!/bin/sh
# One fuzzel wrapper for the launcher (Mod+D) and the clipboard history (Mod+V).
#   fuzzel-menu.sh [launcher|clipboard]
#
# Toggle semantics: the same hotkey again closes the menu, the other hotkey switches
# mode. A lock dir serialises key presses; a state file remembers the open mode.
# Any other fuzzel (power menu, wallpaper picker, ...) is closed and replaced.
#
# Clipboard: cliphist list + image thumbnails decoded once (gawk) into
# ~/.cache/cliphist/thumbnails-v2 (256 px, made by clip-thumb). Alt+1 (custom-1, exit 10) deletes the entry;
# Alt+0 (fuzzel's default custom-10, exit 19) wipes the history after a confirm.
# Needs: fuzzel, cliphist, gawk, wl-clipboard (notify-send optional).
set -eu

mode=${1:-launcher}
case $mode in
    launcher | clipboard) ;;
    *)
        printf 'usage: %s [launcher|clipboard]\n' "${0##*/}" >&2
        exit 2
        ;;
esac

uid=$(id -u)
runtime_dir=${XDG_RUNTIME_DIR:-/run/user/$uid}
state_file=$runtime_dir/fuzzel-menu.mode
lock_dir=$runtime_dir/fuzzel-menu.lock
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
    thumber=${0%/*}/clip-thumb
    mkdir -p "$thumbnail_dir"
    rm -rf "${thumbnail_dir%-v2}" 2>/dev/null

    cliphist_list=$(cliphist list 2>/dev/null) || cliphist_list=
    if [ -z "$cliphist_list" ]; then
        return 0
    fi

    # gawk: skip browser <meta> junk; for image entries decode the image once into the
    # cache and append fuzzel's "\0icon\x1f<path>" so the row shows a thumbnail.
    # The cache path reaches awk and sh only through the environment (never spliced
    # into program text), so unusual characters in $HOME cannot break the commands.
    thumbnail_awk='
/^[0-9]+\s<meta http-equiv=/ { next }
match($0, /^([0-9]+)\s(\[\[\s)?binary.*(jpg|jpeg|png|bmp)/, grp) {
    file = grp[1] ".png"          # clip-thumb always writes PNG (fuzzel icons: PNG/SVG only)
    system("[ -f \"$FUZZEL_MENU_THUMBS/" file "\" ] || printf \"%s\\t\" " grp[1] " | cliphist decode | \"$FUZZEL_MENU_THUMBER\" \"$FUZZEL_MENU_THUMBS/" file "\"")
    print $0 "\0icon\x1f" ENVIRON["FUZZEL_MENU_THUMBS"] "/" file
    next
}
{ print }'

    set +e
    item=$(printf '%s\n' "$cliphist_list" \
        | FUZZEL_MENU_THUMBS=$thumbnail_dir FUZZEL_MENU_THUMBER=$thumber gawk "$thumbnail_awk" \
        | fuzzel --dmenu \
            --prompt " " \
            --placeholder "Clipboard..." \
            --with-nth=2 \
            --accept-nth=1 \
            --no-sort)
    exit_code=$?
    set -e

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
    # Same hotkey again: the menu is now closed.
    rm -f "$state_file"
    exit 0
fi

printf '%s\n' "$mode" > "$state_file"
launched=1
unlock

case $mode in
    launcher) /usr/bin/fuzzel || true ;;
    clipboard) clipboard_menu ;;
esac
