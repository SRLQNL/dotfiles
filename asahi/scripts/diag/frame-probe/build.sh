#!/usr/bin/env bash
# Build frame-probe: generate Wayland protocol glue with wayland-scanner, compile with gcc.
# No root, no network. Output: build/frame-probe (build/ is gitignored).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out="$here/build"
proto=$(pkg-config --variable=pkgdatadir wayland-protocols)
mkdir -p "$out"

gen() { # gen <xml> <basename>
    wayland-scanner client-header "$1" "$out/$2-client-protocol.h"
    wayland-scanner private-code "$1" "$out/$2-protocol.c"
}
gen "$proto/stable/xdg-shell/xdg-shell.xml" xdg-shell
gen "$proto/stable/presentation-time/presentation-time.xml" presentation-time
gen "$proto/stable/viewporter/viewporter.xml" viewporter
gen "$proto/staging/fractional-scale/fractional-scale-v1.xml" fractional-scale-v1
gen "$proto/staging/ext-background-effect/ext-background-effect-v1.xml" ext-background-effect-v1

# shellcheck disable=SC2046
gcc -O2 -g -std=gnu11 -Wall -Wextra -Wno-unused-parameter -I"$out" \
    -o "$out/frame-probe" "$here/frame-probe.c" "$out"/*-protocol.c \
    $(pkg-config --cflags --libs wayland-client wayland-egl egl glesv2) -lm
echo "built $out/frame-probe"
