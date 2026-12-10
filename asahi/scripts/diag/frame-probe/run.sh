#!/usr/bin/env bash
# One measured scenario: sysprobe (system side) + frame-probe (client side) + analysis.
#   run.sh LABEL [frame-probe options...]
# Results: $FRAME_PROBE_OUT (default ~/.local/state/asahi-diag/frame-probe)/<timestamp>-LABEL/
#   probe.csv, sys.csv, report.txt, conditions.txt
# Duration comes from -d/--duration in the options (default 10 s). Read-only: changes nothing
# in the session except opening and closing its own window.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
[[ $# -ge 1 ]] || { echo "usage: $0 LABEL [frame-probe options]"; exit 2; }
label=$1; shift
[[ -x "$here/build/frame-probe" ]] || "$here/build.sh"

dur=10
args=("$@")
for ((i = 0; i < ${#args[@]}; i++)); do
    case "${args[i]}" in
        -d|--duration) dur=${args[i+1]} ;;
        --duration=*) dur=${args[i]#*=} ;;
    esac
done

base=${FRAME_PROBE_OUT:-${XDG_STATE_HOME:-$HOME/.local/state}/asahi-diag/frame-probe}
out="$base/$(date +%Y%m%dT%H%M%S)-$label"
mkdir -p "$out"

{
    echo "label=$label"
    echo "date=$(date -Is)"
    echo "args=$*"
    echo "ac_online=$(cat /sys/class/power_supply/macsmc-ac/online 2>/dev/null || echo ?)"
    echo "battery=$(cat /sys/class/power_supply/macsmc-battery/status 2>/dev/null || echo ?) $(cat /sys/class/power_supply/macsmc-battery/capacity 2>/dev/null || echo ?)%"
    echo "brightness=$(cat /sys/class/backlight/apple-panel-bl/brightness 2>/dev/null || echo ?)"
    echo "loadavg=$(cat /proc/loadavg)"
    echo "niri_scale=$(niri msg -j outputs 2>/dev/null | python3 -c 'import json,sys; print(",".join(f"{k}:{v["logical"]["scale"]}" for k,v in json.load(sys.stdin).items()))' 2>/dev/null || echo ?)"
    echo "focused=$(niri msg -j focused-window 2>/dev/null | python3 -c 'import json,sys; w=json.load(sys.stdin); print(w.get("app_id") if w else None)' 2>/dev/null || echo ?)"
    echo "top_cpu:"; ps -eo pcpu,comm --sort=-pcpu | sed -n '2,8p'
} > "$out/conditions.txt"

python3 -I "$here/sysprobe.py" --duration "$dur" --out "$out/sys.csv" --label "$label" > "$out/sys.txt" &
sp=$!
"$here/build/frame-probe" -q -o "$out/probe.csv" -t "frame-probe $label" "$@"
wait "$sp" || true
{ python3 -I "$here/analyze.py" "$out/probe.csv"; echo; cat "$out/sys.txt"; } | tee "$out/report.txt"
echo "results: $out"
