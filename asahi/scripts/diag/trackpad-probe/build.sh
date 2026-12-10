#!/usr/bin/env bash
# Build trackpad-probe: generate Wayland protocol glue with wayland-scanner, compile with gcc.
# No root, no network. Output: build/trackpad-probe (build/ is gitignored).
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
gen "$proto/unstable/relative-pointer/relative-pointer-unstable-v1.xml" relative-pointer-unstable-v1
gen "$proto/unstable/pointer-gestures/pointer-gestures-unstable-v1.xml" pointer-gestures-unstable-v1
gen "$proto/staging/cursor-shape/cursor-shape-v1.xml" cursor-shape-v1
# cursor-shape-v1 references zwp_tablet_tool_v2, so its interface symbols must be linked in.
if [[ -f "$proto/stable/tablet/tablet-v2.xml" ]]; then
    gen "$proto/stable/tablet/tablet-v2.xml" tablet-v2
else
    gen "$proto/unstable/tablet/tablet-unstable-v2.xml" tablet-v2
fi

# shellcheck disable=SC2046
gcc -O2 -g -std=gnu11 -Wall -Wextra -Wno-unused-parameter -I"$out" \
    -o "$out/trackpad-probe" "$here/trackpad-probe.c" "$out"/*-protocol.c \
    $(pkg-config --cflags --libs wayland-client)
echo "built $out/trackpad-probe"
