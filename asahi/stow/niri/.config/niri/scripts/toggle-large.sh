#!/bin/bash
# Mod+F — the owner's sizing model: maximized tile <-> centred 75 % float; leaving fullscreen always
# lands in a maximized tile. Branch logic is the owner's (tests: asahi/scripts/tests/test-toggle-large.sh
# source detect_branch from here).
#
# Stage H: the niri actions of each branch go over ONE IPC connection in one burst (niri_batch), so
# they all land before the next frame and the window makes one smooth move. Before, every step was its
# own `niri msg` process with sleeps in between: 4-5 separate animation retargets over ~170 ms.
# The 75 % float is placed with move-floating-window 12.5 %/12.5 % (= centred at its final size, works
# before the app has resized), so float-center-daemon has nothing left to correct.
set -euo pipefail

# detect_branch IS_FLOATING OUTPUT_W OUTPUT_H TILE_W WIN_W WIN_H
#   -> unfullscreen | float_to_tiling | tiling_to_float | expand_to_full
detect_branch() {
    local is_floating=$1 out_w=$2 out_h=$3 tile_w=$4 win_w=$5 win_h=$6
    # Fullscreen = window_size == output size. tile_size is unreliable for this: when fullscreen niri
    # may still report tile_size as the tiling-area size. Allow 1 px: with fractional scale (1.75 on
    # the MacBook) the output is 1462.86 logical px, reported truncated (1462), the window 1463.
    local dw=$((win_w - out_w)) dh=$((win_h - out_h))
    if [[ "$is_floating" != "true" ]] && ((out_w > 0 && out_h > 0)) \
        && ((dw >= -1 && dw <= 1 && dh >= -1 && dh <= 1)); then
        echo unfullscreen
    elif [[ "$is_floating" == "true" ]]; then
        echo float_to_tiling
    elif ((tile_w >= out_w * 85 / 100)); then
        echo tiling_to_float
    else
        echo expand_to_full
    fi
}

# niri_batch ACTION_JSON...: send niri IPC actions in order over one connection (each JSON is the
# body of {"Action": ...}, e.g. '{"CenterColumn":{}}'). Fails on the first error niri reports.
niri_batch() {
    python3 -I -c '
import json, os, socket, sys
s = socket.socket(socket.AF_UNIX); s.connect(os.environ["NIRI_SOCKET"]); f = s.makefile("rwb")
for a in sys.argv[1:]:
    f.write(b"{\"Action\":" + a.encode() + b"}\n"); f.flush()
    r = json.loads(f.readline())
    if "Err" in r:
        sys.exit("toggle-large: niri: " + str(r["Err"]))
' "$@"
}

[[ "${TOGGLE_LARGE_SOURCE_ONLY:-}" == 1 ]] && return 0 2>/dev/null

WINDOW_INFO=$(niri msg --json focused-window 2>/dev/null)
WINDOW_ID=$(jq -r '.id // empty' <<<"$WINDOW_INFO")
if [[ -z "$WINDOW_ID" ]]; then exit 1; fi
OUTPUT_INFO=$(niri msg --json focused-output 2>/dev/null || true)
read -r OUTPUT_W OUTPUT_H < <(jq -r '"\(.logical.width // 1920) \(.logical.height // 1080)"' <<<"$OUTPUT_INFO")
read -r IS_FLOATING TILE_W WIN_W WIN_H PREV_POS < <(jq -r '[.is_floating, (.layout.tile_size[0] // 0 | round),
    (.layout.window_size[0] // 0), (.layout.window_size[1] // 0),
    (.layout.pos_in_scrolling_layout[0] // 0)] | map(tostring) | join(" ")' <<<"$WINDOW_INFO")
STATE_FILE="${XDG_RUNTIME_DIR:-/tmp}/niri_float_col_${WINDOW_ID}"

MAXIMIZE=('{"SetColumnWidth":{"change":{"SetProportion":100.0}}}' '{"ResetWindowHeight":{"id":null}}')

case $(detect_branch "$IS_FLOATING" "$OUTPUT_W" "$OUTPUT_H" "$TILE_W" "$WIN_W" "$WIN_H") in
    unfullscreen)
        niri_batch '{"FullscreenWindow":{"id":null}}'
        # niri restores the pre-fullscreen state: a window that was floating before fullscreen comes
        # back floating. Always land in maximized tiling. (The IPC reply above is sent after niri
        # processed the action, so this query already sees the new state: no sleep needed.)
        if [[ $(niri msg --json focused-window | jq -r '.is_floating') == "true" ]]; then
            niri_batch '{"MoveWindowToTiling":{"id":null}}' "${MAXIMIZE[@]}" '{"CenterColumn":{}}'
        else
            niri_batch "${MAXIMIZE[@]}" '{"CenterColumn":{}}'
        fi
        ;;
    float_to_tiling)
        PREV_COL=$(cat "$STATE_FILE" 2>/dev/null || true)
        rm -f "$STATE_FILE"
        actions=('{"MoveWindowToTiling":{"id":null}}' "${MAXIMIZE[@]}")
        # Back into the column it came from (1-based index, as stored by tiling_to_float).
        [[ "$PREV_COL" =~ ^[1-9][0-9]*$ ]] && actions+=("{\"MoveColumnToIndex\":{\"index\":$PREV_COL}}")
        niri_batch "${actions[@]}" '{"CenterColumn":{}}'
        ;;
    tiling_to_float)
        printf '%s' "$PREV_POS" >"$STATE_FILE"
        niri_batch '{"MoveWindowToFloating":{"id":null}}' \
            '{"SetColumnWidth":{"change":{"SetProportion":75.0}}}' \
            '{"SetWindowHeight":{"id":null,"change":{"SetProportion":75.0}}}' \
            '{"MoveFloatingWindow":{"id":null,"x":{"SetProportion":12.5},"y":{"SetProportion":12.5}}}'
        ;;
    expand_to_full)
        niri_batch '{"SetColumnWidth":{"change":{"SetProportion":100.0}}}'
        ;;
esac
