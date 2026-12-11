#!/bin/bash
# Unit tests for toggle-large.sh detection logic.
# Run from any directory: bash test-toggle-large.sh
# No niri session needed — tests the branch-selection logic in isolation.

PASS=0
FAIL=0

check() {
    local desc="$1" expected="$2" actual="$3"
    if [[ "$actual" == "$expected" ]]; then
        echo "  PASS: $desc"
        (( PASS++ )) || true
    else
        echo "  FAIL: $desc"
        echo "        expected='$expected'  got='$actual'"
        (( FAIL++ )) || true
    fi
}

# The real branch logic: detect_branch() sourced from toggle-large.sh (nothing else runs).
# Args: IS_FLOATING OUTPUT_W OUTPUT_H TILE_W WIN_W WIN_H
SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/stow/niri/.config/niri/scripts/toggle-large.sh"
# shellcheck source=/dev/null
TOGGLE_LARGE_SOURCE_ONLY=1 source "$SCRIPT"
set +e +u +o pipefail

# Common output dimensions
OW=1920; OH=1080
# Tiling area: 1920 - 8*2(struts) - 12*2(gaps) = 1880; height varies with waybar
TW=1880; TH=1002

echo "=== toggle-large.sh logic tests ==="
echo ""

echo "-- Fullscreen detection --"
check "fullscreen: WIN==OUTPUT → unfullscreen" \
    "unfullscreen" "$(detect_branch false $OW $OH $OW $OW $OH)"
# REGRESSION #1: old code used tile_size == OUTPUT which fails because niri
# reports tile_size as tiling-area size (≈1880) even when fullscreen
check "regression#1: tile_size=tiling-area but WIN==OUTPUT → still unfullscreen" \
    "unfullscreen" "$(detect_branch false $OW $OH $TW $OW $OH)"

# Stage D/E fix: fractional scale reports the output 1 px narrower than the fullscreen window.
check "fullscreen at scale 1.75: output 1462x914, window 1463x914 → unfullscreen" \
    "unfullscreen" "$(detect_branch false 1462 914 1423 1463 914)"
check "maximized tile at scale 1.75 is not fullscreen → float" \
    "tiling_to_float" "$(detect_branch false 1462 914 1423 1423 834)"

echo ""
echo "-- Tiling ↔ float --"
check "maximized tiling (tile=tiling-area, win=tiling-area) → float" \
    "tiling_to_float" "$(detect_branch false $OW $OH $TW $TW $TH)"
check "narrow tiling window → expand to full" \
    "expand_to_full" "$(detect_branch false $OW $OH 800 800 600)"
check "floating window → back to tiling" \
    "float_to_tiling" "$(detect_branch true $OW $OH 0 0 0)"

echo ""
echo "-- Edge cases --"
check "threshold boundary: exactly 85% wide → float" \
    "tiling_to_float" "$(detect_branch false $OW $OH $(( OW * 85 / 100 )) $(( OW * 85 / 100 )) 600)"
check "threshold boundary: 84% wide → expand" \
    "expand_to_full" "$(detect_branch false $OW $OH $(( OW * 84 / 100 )) $(( OW * 84 / 100 )) 600)"
check "zero output height only → fullscreen guard fails → check tile threshold" \
    "tiling_to_float" "$(detect_branch false $OW 0 $TW $OW $OH)"

echo ""
if (( FAIL == 0 )); then
    echo "All $PASS tests passed."
else
    echo "$PASS passed, $FAIL FAILED."
    exit 1
fi
