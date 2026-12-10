#!/usr/bin/env bash
# sched-ab.sh — A/B of niri's CPU scheduling hint under the load that hurts it (Stage G4).
#
#   sched-ab.sh OUTDIR [variants...]     default: base u512 base  (A B A, to see drift)
#
# A variant is `base` (uclamp.min 0, default slice), `uNNN` (uclamp.min NNN: 512 is above an
# E-core's capacity, so EAS moves niri to the P-cores), `sNNN` (EEVDF slice NNN µs: niri stays
# where it is but preempts sooner after a wakeup), or both joined by `+` (`u512+s500`).
# Applied to niri's MAIN THREAD only (no -a), with reset-on-fork set by `chrt -R` first, so
# nothing niri starts inherits it (uclampset's own -R is ignored by the kernel: KEEP_POLICY).
# Then for 20 s it runs
#   * perf-probe: niri's run-queue wait, cluster, frequency, with 4 bursty workers
#     (30 % duty: the JS/Node-like load that made niri wait on the E-cores), and
#   * frame-probe: a floating 1400x820 shm window, i.e. niri uploads and composites a large
#     damaged surface every frame (the foot-with-Claude-Code path), counting missed frames.
# Needs no root: an unprivileged user may raise uclamp.min and set a custom slice on its own
# threads. Puts niri's uclamp.min back to what it was before the run (512 with the Stage G
# niri.service.d/50-uclamp.conf drop-in) and the slice to the default; reset-on-fork stays set
# on the main thread (an unprivileged user cannot clear it; harmless, gone on niri restart).
# Shows a test window three times for ~20 s; do not touch the machine meanwhile.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:?usage: sched-ab.sh OUTDIR [variants...]}; shift
vals=("${@:-base u512 base}"); read -r -a vals <<< "${vals[*]}"
pid=$(systemctl --user show -p MainPID --value niri.service)
[[ "$pid" =~ ^[0-9]+$ && "$pid" != 0 && "$(cat "/proc/$pid/comm")" == niri ]] || { echo "niri MainPID not found" >&2; exit 1; }
mkdir -p "$out"
apply() { # apply <variant>
    local u=0 sl=0 part
    IFS=+ read -r -a parts <<< "$1"
    for part in "${parts[@]}"; do
        case "$part" in
            base) ;;
            u[0-9]*) u=${part#u} ;;
            s[0-9]*) sl=$(( ${part#s} * 1000 )) ;;
            *) echo "bad variant: $part" >&2; exit 2 ;;
        esac
    done
    chrt -o -R -T "$sl" -p 0 "$pid"
    uclampset -m "$u" -p "$pid"
}
orig_min=$(uclampset -p "$pid" | sed -n 's/.*min: \([0-9]*\).*/\1/p')
trap 'apply base 2>/dev/null; uclampset -m "${orig_min:-0}" -p "$pid" 2>/dev/null || true' EXIT

i=0
for v in "${vals[@]}"; do
    i=$((i + 1)); tag="$(printf '%02d' "$i")-$v"
    apply "$v"
    { uclampset -p "$pid"; chrt -p "$pid"; } > "$out/$tag.sched.txt"
    sleep 3
    python3 -I "$here/perf-probe/perf-probe.py" --out "$out/$tag.perf" --duration 22 --pin 7 \
        --label "$tag" --load 4 --load-start 1 --load-secs 20 --load-duty 30 > /dev/null 2>&1 &
    pp=$!
    sleep 1
    FRAME_PROBE_OUT="$out/$tag.frames" "$here/frame-probe/run.sh" "$tag" -d 20 -m shm -s 1400x820 -q \
        > "$out/$tag.frames.txt" 2>&1 || true
    wait "$pp" || true
    echo "done $tag"
done
