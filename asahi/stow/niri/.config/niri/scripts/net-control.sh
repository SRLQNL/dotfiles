#!/bin/bash
# Mod+Shift+N: network menu. Successor of the Void net-control.sh (runit naive-proxy):
# the VPN is now Happ (happd.service, TUN interface happ-xray). Happ's own settings are
# never touched here; the menu only shows state and opens the right tools.
set -euo pipefail

if pgrep -x -u "$UID" fuzzel > /dev/null; then pkill -x -u "$UID" fuzzel; exit 0; fi

notify() { notify-send -a "Network" "Network" "$1"; }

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
        if command -v gtk-launch >/dev/null 2>&1; then gtk-launch Happ >/dev/null 2>&1 & disown
        else QT_QPA_PLATFORM=wayland setsid -f /opt/happ/bin/Happ >/dev/null 2>&1; fi ;;
    *"status")
        notify "VPN tunnel: $VPN · happd: ${DAEMON:-unknown}" ;;
    "Check public IP"*)
        ip=$(curl -fsS --max-time 8 https://api.ipify.org 2>/dev/null || echo "no answer")
        notify "Public IP: $ip (VPN $VPN)" ;;
    *"edit")
        setsid -f nm-connection-editor >/dev/null 2>&1 ;;
esac
