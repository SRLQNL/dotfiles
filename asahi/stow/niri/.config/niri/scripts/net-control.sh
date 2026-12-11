#!/bin/bash
# Mod+Shift+N: network menu. Successor of the Void net-control.sh (runit naive-proxy):
# the VPN is now Happ (happd.service, TUN interface happ-xray). Happ's own settings are
# never touched here; the menu only shows state and opens the right tools.
#   net-control.sh        what the key runs: goes through fuzzel-menu.sh (same key closes the menu,
#                         another menu key switches; one fuzzel at a time)
#   net-control.sh --run  the menu itself (called by fuzzel-menu.sh)
# MENU_DRY_RUN=1: print the action instead of running it (live tests).
set -euo pipefail

[[ "${1:-}" == "--run" ]] || exec "${0%/*}/fuzzel-menu.sh" network

run() { if [[ -n "${MENU_DRY_RUN:-}" ]]; then echo "DRY-RUN: $*"; else "$@"; fi; }
# Answers to a menu pick show even under Do Not Disturb: the user just asked for them (swaync >= 0.12
# hint; QA-H-05).
BYPASS=(-h boolean:SWAYNC_BYPASS_DND:true)
notify() { notify-send "${BYPASS[@]}" -a "Network" "Network" "$1"; }

if ip link show happ-xray >/dev/null 2>&1; then VPN="ON"; else VPN="OFF"; fi
DAEMON=$(systemctl is-active happd.service 2>/dev/null || true)

selected=$(printf '%s\n' \
    "VPN [$VPN]   open Happ" \
    "VPN          status" \
    "Check public IP" \
    "Connections  edit" \
    | fuzzel --dmenu --prompt="Network  " --lines=4 --width=30) || exit 0
[[ -z "$selected" ]] && exit 0

case "$selected" in
    *"open Happ")
        if command -v gtk-launch >/dev/null 2>&1; then run gtk-launch Happ >/dev/null 2>&1 & disown
        else QT_QPA_PLATFORM=wayland run setsid -f /opt/happ/bin/Happ >/dev/null 2>&1; fi ;;
    *"status")
        notify "VPN tunnel: $VPN · happd: ${DAEMON:-unknown}" ;;
    "Check public IP"*)
        # Say at once that something is happening; the answer replaces this popup (up to 5 s).
        id=$(notify-send -p "${BYPASS[@]}" -a "Network" "Network" "Checking public IP…" 2>/dev/null || true)
        if [[ -n "${MENU_DRY_RUN:-}" ]]; then sleep 1; ip="DRY-RUN (not queried)"
        else ip=$(curl -fsS --max-time 5 https://api.ipify.org 2>/dev/null || echo "no answer"); fi
        notify-send ${id:+-r "$id"} "${BYPASS[@]}" -a "Network" "Network" "Public IP: $ip (VPN $VPN)" ;;
    *"edit")
        run setsid -f nm-connection-editor >/dev/null 2>&1 ;;
esac
