#!/usr/bin/env bash
# measure.sh - READ-ONLY performance + functional baseline for the niri desktop
#              on Asahi (MacBook Pro 13" M1). Produces directly comparable numbers.
#
# Usage:
#   measure.sh OUTDIR [--cpu-secs N] [--power-secs N] [--settle N] [--label TEXT]
#                     [--static-only | --sample-only]
#   measure.sh --compare OUTDIR_A OUTDIR_B      # side-by-side diff of summary.txt
#
# Defaults: --cpu-secs 120 --power-secs 180 --settle 10
#
# Safety: runs as an ordinary user, needs no root, never calls sudo, never
# starts/stops/enables units, never writes to /sys or /proc, never kills
# anything. It only reads /proc and /sys and runs query-only commands (each
# wrapped in `timeout`). It writes only inside OUTDIR. Commands that would
# D-Bus-activate an idle daemon (bluetoothctl, localectl) are skipped when
# the daemon is not already running. IPv4/IPv6/MAC addresses are redacted.
#
# For comparable numbers: same AC/battery state (battery preferred), same
# brightness, same set of open apps, no interaction during the sample window,
# and run it from a plain terminal (not from inside an AI agent) if possible.
# Observer overhead (this script, and Claude Code if present) is reported as
# its own groups and excluded in the *_excl_observer figures.

set -u
export LC_ALL=C

MYPID=$$
CPU_SECS=120
POWER_SECS=180
SETTLE=10
LABEL=""
DO_STATIC=1
DO_SAMPLE=1

die() { echo "measure.sh: $*" >&2; exit 2; }

# ---------------------------------------------------------------- compare mode
if [ "${1:-}" = "--compare" ]; then
  [ $# -eq 3 ] || die "usage: measure.sh --compare DIR_A DIR_B"
  A="$2/summary.txt"; B="$3/summary.txt"
  [ -r "$A" ] && [ -r "$B" ] || die "summary.txt missing in one of the dirs"
  awk -F= '
    FNR==NR { a[$1]=substr($0, index($0,"=")+1); if (!($1 in seen)) { seen[$1]=1; order[++n]=$1 }; next }
    { b[$1]=substr($0, index($0,"=")+1); if (!($1 in seen)) { seen[$1]=1; order[++n]=$1 } }
    END {
      printf "%-44s %18s %18s %12s\n", "key", "A", "B", "B-A"
      for (i=1;i<=n;i++) { k=order[i]; va=(k in a)?a[k]:"-"; vb=(k in b)?b[k]:"-"
        d=""; if (va ~ /^-?[0-9.]+$/ && vb ~ /^-?[0-9.]+$/) d=sprintf("%+.2f", vb-va)
        printf "%-44s %18s %18s %12s\n", k, va, vb, d }
    }' "$A" "$B"
  exit 0
fi

# ---------------------------------------------------------------- arguments
[ $# -ge 1 ] || die "usage: measure.sh OUTDIR [--cpu-secs N] [--power-secs N] [--settle N] [--label TEXT] [--static-only|--sample-only]"
OUT="$1"; shift
while [ $# -gt 0 ]; do
  case "$1" in
    --cpu-secs)    CPU_SECS="$2"; shift 2 ;;
    --power-secs)  POWER_SECS="$2"; shift 2 ;;
    --settle)      SETTLE="$2"; shift 2 ;;
    --label)       LABEL="$2"; shift 2 ;;
    --static-only) DO_SAMPLE=0; shift ;;
    --sample-only) DO_STATIC=0; shift ;;
    *) die "unknown argument: $1" ;;
  esac
done
[ "$(id -u)" -ne 0 ] || echo "measure.sh: note: running as root changes what is readable; results are not comparable to a user run" >&2
mkdir -p "$OUT/raw" || die "cannot create $OUT"
SUM="$OUT/summary.txt"
: > "$SUM"
kv() { printf '%s=%s\n' "$1" "$2" >> "$SUM"; }
ts() { date +%Y-%m-%dT%H:%M:%S%z; }
read -r UPTIME_S _ < /proc/uptime

redact() {  # IPv4, IPv6 (2+ groups), MAC addresses
  sed -E \
    -e 's/([0-9]{1,3}\.){3}[0-9]{1,3}/x.x.x.x/g' \
    -e 's/([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}/xx:xx:xx:xx:xx:xx/g' \
    -e 's/\b([0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{0,4}(\/[0-9]+)?/x:x::x/g' \
    -e 's/\b[0-9a-fA-F]{1,4}::([0-9a-fA-F]{1,4}:?)*(\/[0-9]+)?/x:x::x/g'
}

# run NAME CMD...: run a query command with timeout, save output with header
run() {
  local name="$1"; shift
  { echo "# $(ts)  \$ $*"; timeout 15 "$@" 2>&1; echo "# exit=$?"; } > "$OUT/raw/$name.txt"
}
# runr NAME CMD...: same, with redaction
runr() {
  local name="$1"; shift
  { echo "# $(ts)  \$ $* | redact"; timeout 15 "$@" 2>&1 | redact; echo "# exit=${PIPESTATUS[0]}"; } > "$OUT/raw/$name.txt"
}
rd() { local v; { read -r v < "$1"; } 2>/dev/null && printf '%s' "$v"; }   # fork-free sysfs read

# ---------------------------------------------------------------- locate sensors
BAT=/sys/class/power_supply/macsmc-battery
AC=/sys/class/power_supply/macsmc-ac
BL=/sys/class/backlight/apple-panel-bl
[ -d "$BL" ] || BL=$(ls -d /sys/class/backlight/* 2>/dev/null | grep -v dsi | head -1)
TBL=$(ls -d /sys/class/backlight/*dsi* 2>/dev/null | head -1)   # Touch Bar backlight
HW=""; HW_SYS=""; HW_RAIL=""; HW_HEAT=""; HW_AC=""
for h in /sys/class/hwmon/hwmon*; do
  [ "$(rd "$h/name")" = "macsmc_hwmon" ] || continue
  HW="$h"
  for l in "$h"/power*_label; do
    case "$(rd "$l")" in
      "Total System Power") HW_SYS="${l%_label}_input" ;;
      "3.8 V Rail Power")   HW_RAIL="${l%_label}_input" ;;
      "Heatpipe Power")     HW_HEAT="${l%_label}_input" ;;
      "AC Input Power")     HW_AC="${l%_label}_input" ;;
    esac
  done
done

# ---------------------------------------------------------------- conditions
COND="$OUT/conditions.txt"
{
  echo "timestamp=$(ts)"
  echo "label=$LABEL"
  echo "host_kernel=$(uname -r)"
  echo "uptime_s=$(cut -d' ' -f1 /proc/uptime)"
  echo "last_resume=$(journalctl -b -k --no-pager -o short-iso -g 'PM: suspend exit' -n1 -q 2>/dev/null | awk '{print $1}')"
  echo "ac_online=$(rd $AC/online)"
  echo "battery_status=$(rd $BAT/status)"
  echo "battery_capacity_pct=$(rd $BAT/capacity)"
  echo "backlight=$(basename "${BL:-none}")"
  echo "brightness_raw=$(rd "$BL/brightness")"
  echo "brightness_max=$(rd "$BL/max_brightness")"
  echo "brightness_actual=$(rd "$BL/actual_brightness")"
  echo "bl_power=$(rd "$BL/bl_power")"
  echo "touchbar_brightness=$( [ -n "$TBL" ] && rd "$TBL/brightness")/$( [ -n "$TBL" ] && rd "$TBL/max_brightness")"
  echo "cpufreq_boost=$(rd /sys/devices/system/cpu/cpufreq/boost)"
  for p in /sys/devices/system/cpu/cpufreq/policy*; do
    echo "$(basename $p)_governor=$(rd $p/scaling_governor) cpus=\"$(rd $p/affected_cpus)\" max_khz=$(rd $p/scaling_max_freq)"
  done
  echo "observer_claude_running=$(pgrep -x claude >/dev/null && echo yes || echo no)"
  echo "firefox_running=$(pgrep -x firefox >/dev/null && echo yes || echo no)"
  echo "niri_windows_by_app_id=$(timeout 5 niri msg -j windows 2>/dev/null | (command -v jq >/dev/null && jq -r '[.[].app_id] | group_by(.) | map("\(.[0])x\(length)") | join(",")' || echo n/a))"
  echo "measure_pid=$MYPID"
} > "$COND"
cat "$COND" >> "$SUM"
BR=$(rd "$BL/brightness"); BRM=$(rd "$BL/max_brightness")
[ -n "$BR" ] && [ -n "$BRM" ] && kv brightness_pct "$(awk -v a="$BR" -v b="$BRM" 'BEGIN{printf "%.1f", 100*a/b}')"

# ---------------------------------------------------------------- shared awk: process table + grouping
# Input files: ps table "pid uid user" and a /proc/*/stat dump.
GROUP_AWK='
function parse(line, pfx,   lp, rest, f) {
  lp = index(line, "("); match(line, /^.*\)/)
  P_pid  = substr(line, 1, lp-2) + 0
  P_comm = substr(line, lp+1, RLENGTH-lp-1)
  rest = substr(line, RLENGTH+2); split(rest, f, " ")
  P_state=f[1]; P_ppid=f[2]+0; P_flags=f[7]+0; P_ut=f[12]+0; P_st=f[13]+0
  P_thr=f[18]+0; P_start=f[20]; P_rss=f[22]*pagekb
}
function isk(pid) { return (int(flags[pid]/2097152)%2==1) }
function grp(pid,   c, a, n, u) {
  pid = pid + 0
  c = comm[pid]
  if (pid == 2 || isk(pid)) return "kernel-threads"
  a = pid; n = 0
  while (a > 1 && n < 64) {
    if (a == mypid) return "observer-measure"
    if (comm[a] == "claude") return "observer-claude"
    if (comm[a] == "firefox") return "browser"
    if (comm[a] == "happd" || comm[a] == "Happ") return "vpn"
    a = ppid[a]; n++
  }
  if (c == "Command Spawner") return "niri-spawn-leak"
  # session helpers started as systemd user units (stage D). float-center is python3 and keeps
  # a "niri msg event-stream" child, which must not count as the compositor.
  if (c == "niri" && comm[ppid[pid]] == "python3") return "session-daemons"
  if (c ~ /^(nm-applet|awww-daemon|awww|wl-paste|wl-clip-persist|cliphist|swaync-client|python3|hyprlock)$/) return "session-daemons"
  if (c ~ /^(niri|Xwayland|xwayland-satell)$/) return "compositor"
  if (c ~ /^(waybar|fuzzel|mako|swaync|dunst|fnott|swayidle|swaybg)$/) return "panel-launcher-notify"
  if (c ~ /^(xray|sing-box|v2ray|tun2socks|hysteria)$/) return "vpn"
  if (c ~ /^(pipewire|pipewire-pulse|wireplumber|speakersafetyd)$/) return "audio"
  if (c == "tiny-dfr") return "touchbar"
  if (c ~ /^(NetworkManager|wpa_supplicant|systemd-network|systemd-resolve|systemd-timesyn|sshd|sshd-session|dhcpcd|iwd)$/) return "network-daemons"
  if (c ~ /^(xdg-|at-spi|dbus-|Thunar|thunar|gvfs|polkit-|lxpolkit|hyprpolkit|soteria|gnome-keyring|kwallet|xfconfd|tumblerd|dconf-service)/) return "desktop-services"
  a = pid; n = 0
  while (a > 1 && n < 64) { if (comm[a] == "alacritty" || comm[a] ~ /^(foot|kitty|wezterm)/) return "terminal"; a = ppid[a]; n++ }
  if (c ~ /^(systemd|\(sd-pam\)|polkitd|upowerd|agetty|login|udevd|dbus-broker|rtkit|accounts-daemon|bluetoothd|chronyd|cron)/) return "system-daemons"
  u = uid[pid]
  if (u == "" ) return "other"
  return (u == 0) ? "other-root" : "other-user"
}
'

PAGEKB=$(( $(getconf PAGESIZE) / 1024 ))
CLK=$(getconf CLK_TCK)
NCPU=$(nproc --all)

snap_proc() {  # $1 = suffix
  ps -eo pid=,uid=,user:20= > "$OUT/raw/ps-uid.$1"
  cat /proc/[0-9]*/stat 2>/dev/null > "$OUT/raw/procstat.$1"
}

# ============================================================== STATIC SECTION
if [ "$DO_STATIC" -eq 1 ]; then
  echo "[$(ts)] static collection..." >&2
  snap_proc static
  run ps-forest ps -eo pid,ppid,user,stat,etimes,rss,pcpu,comm,args --forest
  run pstree-user pstree -a -p -U "$(id -un)"

  # ---------------- memory
  run free free -m
  run meminfo cat /proc/meminfo
  run pressure sh -c 'for f in /proc/pressure/*; do echo "== $f"; cat $f; done'
  run vmstat-counters sh -c "grep -E '^(pswpin|pswpout|pgmajfault|pgfault|oom_kill|workingset_refault_anon|workingset_refault_file|thp_fault_alloc)' /proc/vmstat"
  grep -sH -E '^(Rss|Pss|Pss_Anon|Pss_File|Pss_Shmem|Private_Clean|Private_Dirty|Swap|SwapPss):' /proc/[0-9]*/smaps_rollup > "$OUT/raw/smaps_rollup.static" 2>/dev/null
  grep -sH -E '^(VmRSS|VmSwap):' /proc/[0-9]*/status > "$OUT/raw/status-rss.static" 2>/dev/null

  awk -v pagekb="$PAGEKB" -v mypid="$MYPID" "$GROUP_AWK"'
    FILENAME ~ /ps-uid/ { uid[$1+0]=$2; user[$1+0]=$3; next }
    FILENAME ~ /procstat/ { parse($0); comm[P_pid]=P_comm; ppid[P_pid]=P_ppid; flags[P_pid]=P_flags; state[P_pid]=P_state; seen[P_pid]=1; next }
    FILENAME ~ /smaps_rollup/ { split($1, a, "/"); p=a[3]+0; k=a[4]; sub(/^smaps_rollup:/, "", k); sub(/:$/, "", k); v[p, k]=$2; hasp[p]=1; next }
    FILENAME ~ /status-rss/ { split($1, a, "/"); p=a[3]+0; k=a[4]; sub(/^status:/, "", k); sub(/:$/, "", k); st[p, k]=$2; next }
    END {
      for (p in seen) {
        if (p == 2 || isk(p) || state[p] == "Z") continue
        g = grp(p)
        if (p in hasp) { pss=v[p,"Pss"]+0; uss=v[p,"Private_Clean"]+v[p,"Private_Dirty"]; rss=v[p,"Rss"]+0; sw=v[p,"Swap"]+0; src="pss" }
        else { pss=st[p,"VmRSS"]+0; uss=-1; rss=st[p,"VmRSS"]+0; sw=st[p,"VmSwap"]+0; src="rss*" }
        printf "%-8d %-8d %-16s %-24s %10d %10d %10d %10d %s%s\n", p, ppid[p], user[p], g, pss, uss, rss, sw, comm[p], (src=="rss*" ? "  [no PSS access: RSS shown]" : "") | "sort -k5,5nr > \"'"$OUT"'/mem-per-process.txt\""
        gp[g]+=pss; gn[g]++; gu[g]+=(uss>0?uss:0); if (src=="rss*") gr[g]=1
        tot+=pss
      }
      close("sort -k5,5nr > \"'"$OUT"'/mem-per-process.txt\"")
      out = "'"$OUT"'/mem-per-group.txt"
      printf "%-24s %6s %10s %10s  %s\n", "GROUP", "PROCS", "PSS_MB", "USS_MB", "note" > out; close(out)
      for (g in gp) printf "%-24s %6d %10.1f %10.1f  %s\n", g, gn[g], gp[g]/1024, gu[g]/1024, (g in gr ? "includes RSS fallback for unreadable (root) procs" : "") | "sort -k3,3nr >> \"" out "\""
      close("sort -k3,3nr >> \"" out "\"")
      printf "%-24s %6s %10.1f\n", "TOTAL(PSS+rss*)", "", tot/1024 >> out
      for (g in gp) { k=g; gsub(/[^a-zA-Z0-9]/, "_", k); printf "mem_group_%s_mb=%.1f\n", k, gp[g]/1024 >> "'"$SUM"'" }
    }' "$OUT/raw/ps-uid.static" "$OUT/raw/procstat.static" "$OUT/raw/smaps_rollup.static" "$OUT/raw/status-rss.static" 2>/dev/null
  sed -i '1i PID      PPID     USER             GROUP                        PSS_kB     USS_kB     RSS_kB    SWAP_kB COMM' "$OUT/mem-per-process.txt" 2>/dev/null

  awk '/^MemTotal/{t=$2} /^MemAvailable/{a=$2} /^MemFree/{f=$2} /^Cached:/{c=$2} /^Shmem:/{sh=$2} /^SwapTotal/{st=$2} /^SwapFree/{sf=$2} /^AnonPages/{an=$2} /^Slab:/{sl=$2}
       END{printf "mem_total_mb=%d\nmem_available_mb=%d\nmem_used_mb=%d\nmem_free_mb=%d\nmem_cached_mb=%d\nmem_shmem_mb=%d\nmem_anon_mb=%d\nmem_slab_mb=%d\nswap_total_mb=%d\nswap_used_mb=%d\n", t/1024, a/1024, (t-a)/1024, f/1024, c/1024, sh/1024, an/1024, sl/1024, st/1024, (st-sf)/1024}' /proc/meminfo >> "$SUM"

  # ---------------- processes
  awk -v pagekb="$PAGEKB" -v mypid="$MYPID" "$GROUP_AWK"'
    FILENAME ~ /ps-uid/ { uid[$1+0]=$2; next }
    { parse($0); comm[P_pid]=P_comm; ppid[P_pid]=P_ppid; flags[P_pid]=P_flags; state[P_pid]=P_state; thr[P_pid]=P_thr; seen[P_pid]=1 }
    END {
      for (p in seen) { n++; T+=thr[p]
        if (p==2 || isk(p)) k++; else { u++; if (uid[p]==0) ur++; else uu++; ut+=thr[p] }
        if (state[p]=="Z") { z++; zp[comm[ppid[p]] "(" ppid[p] ")"]++ }
        if (comm[p]=="Command Spawner") { if (state[p]=="Z") csz++; else csl++ }
      }
      printf "procs_total=%d\nprocs_kernel_threads=%d\nprocs_userspace=%d\nprocs_userspace_root=%d\nprocs_userspace_nonroot=%d\nthreads_total=%d\nthreads_userspace=%d\nzombies=%d\nniri_spawn_leak_live=%d\nniri_spawn_leak_zombie=%d\n", n, k, u, ur, uu, T, ut, z+0, csl+0, csz+0 >> "'"$SUM"'"
      for (x in zp) printf "zombie parent: %s x%d\n", x, zp[x] > "'"$OUT"'/zombies.txt"
    }' "$OUT/raw/ps-uid.static" "$OUT/raw/procstat.static"
  ps -eo pid,ppid,stat,lstart,comm | awk 'NR==1 || $3 ~ /Z/' >> "$OUT/zombies.txt"

  # niri spawn-leak forensics (niri bug: deadlocked "Command Spawner" threads)
  NIRI=$(pgrep -x niri | head -1)
  if [ -n "$NIRI" ]; then
    {
      echo "# $(ts) niri pid=$NIRI"
      echo "niri_threads=$(ls /proc/$NIRI/task | wc -l)"
      echo "niri_fds=$(ls /proc/$NIRI/fd 2>/dev/null | wc -l)"
      echo "niri_pipe_fds=$(ls -l /proc/$NIRI/fd 2>/dev/null | grep -c pipe:)"
      echo "-- niri threads by name + wchan:"
      for t in /proc/$NIRI/task/*; do printf '%s|%s\n' "$(rd $t/comm)" "$(rd $t/wchan)"; done | sort | uniq -c | sort -rn
      echo "-- live Command Spawner children (pid wchan fds):"
      for p in $(ps -eo pid=,stat=,comm= | awk '$2 !~ /Z/ && /Command Spawner/ {print $1}'); do
        echo "$p $(rd /proc/$p/wchan) fds=$(ls /proc/$p/fd 2>/dev/null | wc -l) start=$(ps -o lstart= -p $p)"
      done
    } > "$OUT/raw/niri-spawn-leak.txt"
    grep -E '^niri_(threads|fds|pipe_fds)=' "$OUT/raw/niri-spawn-leak.txt" >> "$SUM"
    kv niri_threads_command_spawner "$(for t in /proc/$NIRI/task/*; do rd $t/comm; echo; done | grep -c 'Command Spawner')"
  fi

  # ---------------- GPU
  {
    echo "# $(ts)"
    for d in /sys/class/drm/card* /sys/class/drm/renderD*; do
      printf '%s driver=%s status=%s\n' "$(basename $d)" "$(basename "$(readlink -f $d/device/driver 2>/dev/null)")" "$(rd $d/status)"
    done
    echo "devfreq: $(ls /sys/class/devfreq 2>/dev/null | tr '\n' ' ')"
    echo "debugfs dri readable: $(ls /sys/kernel/debug/dri >/dev/null 2>&1 && echo yes || echo no)"
    if [ -n "$NIRI" ]; then
      echo "niri GPU libs mapped:"; grep -oE '/[^ ]*(gallium|asahi|dri|gbm|EGL|GLES)[^ ]*' /proc/$NIRI/maps 2>/dev/null | sort -u | sed 's/^/  /'
      echo "niri DRM fds:"; ls -l /proc/$NIRI/fd 2>/dev/null | awk '/\/dev\/dri/ {print "  " $9 " -> " $11}'
    fi
    echo "processes holding renderD* (own processes only):"
    for p in /proc/[0-9]*; do
      ls -l $p/fd 2>/dev/null | grep -q '/dev/dri/renderD' && echo "  $(basename $p) $(rd $p/comm)"
    done
    echo "DRM fdinfo keys exposed by driver (niri render fd):"
    if [ -n "$NIRI" ]; then
      fd=$(ls -l /proc/$NIRI/fd 2>/dev/null | awk '/renderD/ {print $9; exit}')
      [ -n "$fd" ] && sed 's/^/  /' /proc/$NIRI/fdinfo/$fd
    fi
  } > "$OUT/gpu.txt" 2>&1
  kv gpu_render_clients "$(grep -c '^  [0-9]' <(sed -n '/holding renderD/,/fdinfo keys/p' "$OUT/gpu.txt"))"

  # ---------------- power (static)
  {
    echo "# $(ts)"
    for f in status capacity capacity_level power_now current_now voltage_now energy_now energy_full energy_full_design charge_now charge_full charge_full_design cycle_count health temp charge_control_start_threshold charge_control_end_threshold time_to_empty_now; do
      printf '%s=%s\n' "$f" "$(rd $BAT/$f)"
    done
    echo "ac_online=$(rd $AC/online)"
  } > "$OUT/raw/battery-static.txt"
  run sensors sensors
  awk -F= '/^energy_full=/{ef=$2} /^energy_full_design=/{efd=$2} /^charge_full=/{cf=$2} /^charge_full_design=/{cfd=$2} /^cycle_count=/{cc=$2}
       END{ if(efd>0) printf "battery_health_energy_pct=%.1f\n", 100*ef/efd; if(cfd>0) printf "battery_health_charge_pct=%.1f\n", 100*cf/cfd; printf "battery_cycle_count=%s\nbattery_energy_full_wh=%.2f\n", cc, ef/1e6 }' "$OUT/raw/battery-static.txt" >> "$SUM"

  # ---------------- boot / session
  run systemd-analyze systemd-analyze
  run systemd-analyze-blame sh -c 'systemd-analyze blame --no-pager | head -30'
  run systemd-analyze-critical-chain systemd-analyze critical-chain --no-pager
  run systemd-analyze-user systemd-analyze --user
  run systemd-analyze-user-blame sh -c 'systemd-analyze --user blame --no-pager | head -30'
  run systemd-analyze-user-critical-chain systemd-analyze --user critical-chain --no-pager
  awk '/Startup finished/ {
         for (i=1;i<=NF;i++) { if ($i ~ /\((firmware|loader|kernel|initrd|userspace)\)/) { n=$i; gsub(/[()]/, "", n); v=$(i-1); if ($(i-2) ~ /min$/) v=$(i-2) v; print "boot_" n "_s=" tosec(v) }
                               if ($i=="=") { v=$(i+1); if (v ~ /min$/) v=v $(i+2); print "boot_total_s=" tosec(v) } } }
       function tosec(s,   t, m) { t=0; if (match(s, /[0-9.]+min/)) { t+=substr(s, RSTART, RLENGTH-3)*60; s=substr(s, RSTART+RLENGTH) }
                                   if (match(s, /[0-9.]+ms/)) t+=substr(s, RSTART, RLENGTH-2)/1000; else if (match(s, /[0-9.]+s/)) t+=substr(s, RSTART, RLENGTH-1); return t }' \
       "$OUT/raw/systemd-analyze.txt" >> "$SUM"
  {
    echo "# $(ts) session milestones from the user journal (this boot)"
    journalctl --user -b -o short-monotonic --no-pager 2>/dev/null | grep -m1 -E 'systemd\[[0-9]+\]: ' | sed 's/^/first user-manager line: /'
    journalctl -b -o short-monotonic --no-pager _COMM=login 2>/dev/null | tail -3
    journalctl --user -b -o short-monotonic --no-pager 2>/dev/null | grep -E 'Reached target (basic|default|graphical-session-pre|graphical-session)\.target|Started niri\.service|niri: starting version|listening on Wayland socket|Started app-niri-waybar|Startup finished' | head -20
  } > "$OUT/raw/session-milestones.txt"

  # ---------------- errors
  run failed-system systemctl --failed --no-pager --plain
  run failed-user systemctl --user --failed --no-pager --plain
  kv failed_units_system "$(systemctl --failed --no-legend --plain 2>/dev/null | grep -c .)"
  kv failed_units_user "$(systemctl --user --failed --no-legend --plain 2>/dev/null | grep -c .)"
  journalctl --user -b -p warning --no-pager -o short-iso 2>&1 | redact > "$OUT/raw/journal-user-warnings.txt"
  kv user_journal_warning_msgs "$(grep -cE '^[0-9]{4}-' "$OUT/raw/journal-user-warnings.txt")"
  # summary of repeated warnings: strip timestamps/pids/numbers
  grep -E '^[0-9]{4}-' "$OUT/raw/journal-user-warnings.txt" | sed -E 's/^[^ ]+ [^ ]+ //; s/\[[0-9]+\]//g; s/[0-9]+/N/g' | cut -c1-200 | sort | uniq -c | sort -rn | head -40 > "$OUT/journal-user-warnings-summary.txt"
  { journalctl -b -p warning --no-pager -o short-iso 2>&1 | redact | tail -300; } > "$OUT/raw/journal-system-warnings.txt"
  if grep -q -iE 'insufficient permissions|No journal files were (found|opened)' "$OUT/raw/journal-system-warnings.txt" || ! journalctl -b -n1 --no-pager -q _PID=1 2>/dev/null | grep -q .; then kv system_journal_readable no; else kv system_journal_readable yes; fi
  run coredumps coredumpctl list --no-pager --no-legend
  kv coredumps_listed_all_boots "$(grep -vcE '^#|^$|No coredumps' "$OUT/raw/coredumps.txt")"
  BOOTSTART=$(date -d "@$(( $(date +%s) - ${UPTIME_S%.*} ))" '+%Y-%m-%d %H:%M:%S' 2>/dev/null)
  kv coredumps_this_boot "$(coredumpctl list --no-pager --no-legend --since "$BOOTSTART" 2>/dev/null | grep -c .)"

  # ---------------- latency-related settings
  run niri-outputs niri msg outputs
  run niri-version niri msg version
  run niri-keyboard-layouts niri msg keyboard-layouts
  {
    echo "# $(ts)"
    uname -a
    echo "preempt (debugfs): $(cat /sys/kernel/debug/sched/preempt 2>&1)"
    echo "kernel cmdline preempt=: $(grep -o 'preempt=[a-z]*' /proc/cmdline || echo 'not set')"
    echo "cpufreq boost=$(rd /sys/devices/system/cpu/cpufreq/boost)"
    echo "cpuidle driver=$(rd /sys/devices/system/cpu/cpuidle/current_driver) governor=$(rd /sys/devices/system/cpu/cpuidle/current_governor_ro)"
    for p in /sys/devices/system/cpu/cpufreq/policy*; do
      echo "$(basename $p): cpus=$(rd $p/affected_cpus) driver=$(rd $p/scaling_driver) gov=$(rd $p/scaling_governor) cur=$(rd $p/scaling_cur_freq) min=$(rd $p/scaling_min_freq) max=$(rd $p/scaling_max_freq) hw_min=$(rd $p/cpuinfo_min_freq) hw_max=$(rd $p/cpuinfo_max_freq)"
      echo "  available freqs: $(cat $p/scaling_available_frequencies 2>/dev/null)"
    done
    for b in /sys/block/*; do echo "io_scheduler $(basename $b): $(rd $b/queue/scheduler) rotational=$(rd $b/queue/rotational) read_ahead_kb=$(rd $b/queue/read_ahead_kb)"; done
    echo "-- mounts"; for m in / /home /boot; do findmnt -no TARGET,SOURCE,FSTYPE,OPTIONS --target "$m" 2>&1; done | sort -u
    echo "-- swap"; swapon --show 2>&1; echo "-- zram"; zramctl 2>&1
    echo "-- sysctl (read from /proc/sys)"
    for k in vm/swappiness vm/vfs_cache_pressure vm/dirty_ratio vm/dirty_background_ratio vm/dirty_writeback_centisecs vm/page-cluster vm/watermark_scale_factor vm/min_free_kbytes kernel/sched_autogroup_enabled kernel/nmi_watchdog kernel/watchdog kernel/timer_migration; do
      printf '%s=%s\n' "$k" "$(rd /proc/sys/$k)"
    done
    echo "thp enabled: $(rd /sys/kernel/mm/transparent_hugepage/enabled)"
    echo "page size: $(getconf PAGESIZE)"
    echo "-- zswap"; for f in /sys/module/zswap/parameters/*; do printf '%s=%s\n' "$(basename $f)" "$(rd $f)"; done 2>/dev/null
    echo "-- MGLRU"; rd /sys/kernel/mm/lru_gen/enabled; echo
    echo "-- cmdline"; sed -E 's/(root|resume|cryptdevice)=[^ ]+/\1=<redacted>/g' /proc/cmdline
  } > "$OUT/latency-settings.txt" 2>&1
  kv swappiness "$(rd /proc/sys/vm/swappiness)"
  kv swap_devices "$(swapon --noheadings --show=NAME 2>/dev/null | tr '\n' ' ')"
  awk '/^ *[a-zA-Z0-9-]+\/[0-9]+x[0-9]+|Current mode/ {print}' "$OUT/raw/niri-outputs.txt" | head -3 | sed 's/^/# /' >> "$SUM"
  kv niri_current_mode "$(grep -m1 'Current mode' "$OUT/raw/niri-outputs.txt" | sed 's/^ *Current mode: //')"
  kv niri_vrr "$(grep -m1 -i 'Variable refresh' "$OUT/raw/niri-outputs.txt" | sed 's/^ *//')"
  kv niri_scale "$(grep -m1 'Scale' "$OUT/raw/niri-outputs.txt" | sed 's/^ *Scale: //')"

  # ---------------- services
  run services-system systemctl list-units --type=service --state=running --no-pager --plain --no-legend
  run services-user systemctl --user list-units --type=service --state=running --no-pager --plain --no-legend
  run timers-system systemctl list-timers --all --no-pager
  run unitfiles-enabled-system systemctl list-unit-files --state=enabled --no-pager --no-legend
  run unitfiles-enabled-user systemctl --user list-unit-files --state=enabled --no-pager --no-legend
  run sockets-listening ss -tulpn
  kv services_running_system "$(grep -c '\.service' "$OUT/raw/services-system.txt")"
  kv services_running_user "$(grep -c '\.service' "$OUT/raw/services-user.txt")"

  # ---------------- functional checks (non-interactive)
  F="$OUT/functional.txt"
  chk() { printf '%-34s %s\n' "$1" "$2" >> "$F"; }
  : > "$F"; echo "# $(ts)" >> "$F"
  chk "niri running"              "$(pgrep -x niri >/dev/null && echo "yes ($(timeout 5 niri msg version 2>/dev/null | tr '\n' ' '))" || echo NO)"
  chk "niri keyboard layouts"     "$(timeout 5 niri msg keyboard-layouts 2>/dev/null | tr '\n' ' ' | tr -s ' ')"
  chk "waybar running"            "$(pgrep -x waybar >/dev/null && echo yes || echo NO)"
  NOTIF=$(timeout 5 busctl --user status org.freedesktop.Notifications 2>/dev/null | awk -F= '/^Comm=/{print $2}')
  chk "notification daemon (D-Bus)" "${NOTIF:-NONE owns org.freedesktop.Notifications}"
  chk "mako installed/running"    "$(command -v mako >/dev/null && echo installed || echo not-installed)/$(pgrep -x mako >/dev/null && echo running || echo not-running)"
  chk "xwayland-satellite running" "$(pgrep -x xwayland-satell >/dev/null || pgrep -f '^xwayland-satellite' >/dev/null && echo yes || echo NO)"
  chk "DISPLAY in user manager env" "$(systemctl --user show-environment 2>/dev/null | grep -E '^DISPLAY=' || echo unset)"
  chk "WAYLAND_DISPLAY in env"    "$(systemctl --user show-environment 2>/dev/null | grep -E '^WAYLAND_DISPLAY=' || echo unset)"
  chk "XDG_CURRENT_DESKTOP"       "$(systemctl --user show-environment 2>/dev/null | grep -E '^XDG_CURRENT_DESKTOP=' || echo unset)"
  chk "wl-copy / wl-paste"        "$(command -v wl-copy >/dev/null && echo present || echo MISSING)/$(command -v wl-paste >/dev/null && echo present || echo MISSING)"
  chk "clipboard manager"         "$(pgrep -a -f 'cliphist|clipman|wl-clip-persist|copyq' >/dev/null && echo running || echo none)"
  chk "XDG portals on bus"        "$(timeout 5 busctl --user list --no-legend 2>/dev/null | awk '$1 ~ /portal/ && $2 != "-" {print $1}' | sort -u | tr '\n' ' ')"
  chk "portal backends running"   "$(pgrep -a xdg-desktop-por 2>/dev/null | awk '{print $2}' | xargs -r -n1 basename | tr '\n' ' ')"
  chk "polkit agent running"      "$(pgrep -a -f 'polkit-gnome-authentication-agent|polkit-kde-authentication|lxpolkit|hyprpolkitagent|polkit-mate|soteria|mate-polkit|polkit-agent' >/dev/null && echo yes || echo NONE)"
  chk "polkitd (system)"          "$(pgrep -x polkitd >/dev/null && echo running || echo not-running)"
  chk "pipewire / wireplumber"    "$(pgrep -x pipewire >/dev/null && echo yes || echo NO)/$(pgrep -x wireplumber >/dev/null && echo yes || echo NO)"
  run wpctl-status wpctl status
  chk "default audio sink"        "$(timeout 5 wpctl inspect @DEFAULT_AUDIO_SINK@ 2>/dev/null | grep -m1 'node.description' | cut -d'"' -f2)"
  chk "default audio source"      "$(timeout 5 wpctl inspect @DEFAULT_AUDIO_SOURCE@ 2>/dev/null | grep -m1 'node.description' | cut -d'"' -f2)"
  chk "sink volume"               "$(timeout 5 wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null)"
  runr nmcli-general nmcli general
  runr nmcli-devices nmcli -f DEVICE,TYPE,STATE,CONNECTION device
  runr networkctl networkctl list --no-pager
  runr ip-route sh -c 'ip route show table main; echo "-- rules"; ip rule show; echo "-- default route lookup for a public addr"; ip route get 1.1.1.1'
  runr ip-link ip -br link
  runr resolvectl resolvectl status --no-pager
  chk "NetworkManager state"      "$(timeout 5 nmcli -t -f STATE,CONNECTIVITY general 2>/dev/null)"
  chk "default route via dev"     "$(ip route get 1.1.1.1 2>/dev/null | grep -o 'dev [^ ]*' | head -1)"
  chk "TUN/WireGuard interfaces"  "$(ip -o link show 2>/dev/null | awk -F': ' '{print $2}' | grep -E '^(tun|tap|wg|utun|xray|happ|sing)' | tr '\n' ' ')$(ip -d -o link show type tun 2>/dev/null | awk -F': ' '{print $2}' | tr '\n' ' ')"
  chk "DNS servers (count/iface)" "$(resolvectl dns 2>/dev/null | awk -F': ' 'NF>1 && $2 != "" {n=split($2,a," "); printf "%s=%d; ", $1, n}')"
  chk "Happ GUI / happd / xray"   "$(pgrep -x Happ >/dev/null && echo yes || echo no)/$(pgrep -x happd >/dev/null && echo yes || echo no)/$(pgrep -x xray >/dev/null && echo yes || echo no)"
  chk "sshd"                      "$(pgrep -x sshd >/dev/null && echo running || echo not-running)"
  run rfkill rfkill list
  if systemctl is-active -q bluetooth.service; then
    runr bluetoothctl-show bluetoothctl show
    chk "bluetooth"               "bluetoothd running; $(grep -E 'Powered:' "$OUT/raw/bluetoothctl-show.txt" | head -1 | tr -d '\t')"
  else
    chk "bluetooth"               "bluetooth.service $(systemctl is-active bluetooth.service 2>/dev/null) ($(systemctl list-unit-files bluetooth.service --no-legend 2>/dev/null | awk '{print $2}' | head -1 || echo not-installed)); bluetoothctl skipped (would wait for/activate bluetoothd)"
  fi
  if systemctl is-active -q systemd-localed.service; then run localectl localectl; else
    { echo "# localectl skipped: systemd-localed not running (would be bus-activated). Files read instead:"; echo "-- /etc/locale.conf"; cat /etc/locale.conf; echo "-- /etc/vconsole.conf"; cat /etc/vconsole.conf; echo "-- /etc/X11/xorg.conf.d/00-keyboard.conf"; cat /etc/X11/xorg.conf.d/00-keyboard.conf 2>&1; } > "$OUT/raw/localectl.txt" 2>&1; fi
  run locale env -u LC_ALL locale
  run locale-user-manager sh -c "systemctl --user show-environment | grep -E '^(LANG|LC_[A-Z]+|LANGUAGE)='"
  chk "LANG"                      "$(grep -h '^LANG=' /etc/locale.conf 2>/dev/null)"
  fc-list : family 2>/dev/null | tr ',' '\n' | sort -u > "$OUT/raw/font-families.txt"
  chk "font families (unique)"    "$(wc -l < "$OUT/raw/font-families.txt")"
  chk "font: has Noto/DejaVu/emoji/Nerd" "$(grep -ciE '^noto' "$OUT/raw/font-families.txt")/$(grep -ciE 'dejavu' "$OUT/raw/font-families.txt")/$(grep -ciE 'emoji' "$OUT/raw/font-families.txt")/$(grep -ciE 'nerd' "$OUT/raw/font-families.txt")"
  chk "default browser (http)"    "$(timeout 5 xdg-mime query default x-scheme-handler/http 2>/dev/null)"
  chk "default for text/html"     "$(timeout 5 xdg-mime query default text/html 2>/dev/null)"
  chk "default file manager"      "$(timeout 5 xdg-mime query default inode/directory 2>/dev/null)"
  XT=$(head -1 ~/.config/xdg-terminals.list 2>/dev/null); chk "default terminal (xdg-terminal-exec)" "${XT:-unset}"
  # bindings in niri config that point to binaries that do not exist
  CFG=~/.config/niri/config.kdl
  if [ -r "$CFG" ]; then
    miss=""
    for b in $(grep -vE '^\s*//' "$CFG" | grep -oE '\bspawn(-at-startup)? "[^"]+"' | sed -E 's/.*"([^"]+)"/\1/' | sort -u); do
      command -v "$b" >/dev/null 2>&1 || miss="$miss $b"
    done
    shmiss=""
    for b in $(grep -vE '^\s*//' "$CFG" | grep -oE '\bspawn-sh(-at-startup)? "[^"]+"' | sed -E 's/.*"([^"]+)"/\1/; s/\bexec //g' | grep -oE '(^|\|\||&&|;|\|) *[a-zA-Z0-9_.-]+' | grep -oE '[a-zA-Z0-9_.-]+$' | grep -vE '^(exec)$' | sort -u); do
      command -v "$b" >/dev/null 2>&1 || shmiss="$shmiss $b"
    done
    chk "niri spawn targets MISSING" "${miss:- none}"
    chk "niri spawn-sh targets MISSING" "${shmiss:- none}"
    kv niri_spawn_missing_bins "$(echo $miss)"
  fi
  # notify-send smoke test is interactive (would pop a notification); not done.
  sed 's/^/# /' "$F" >> "$SUM"
  echo "[$(ts)] static collection done" >&2
fi

# ============================================================== SAMPLE SECTION
if [ "$DO_SAMPLE" -eq 1 ]; then
  echo "[$(ts)] settling ${SETTLE}s, then sampling CPU ${CPU_SECS}s / power ${POWER_SECS}s; do not touch the machine" >&2
  sleep "$SETTLE"

  # fork-free (bash builtins only) so snapshots do not perturb fork/wakeup counts
  cpuidle_dump() { local c s u t; for c in /sys/devices/system/cpu/cpu[0-9]*; do for s in $c/cpuidle/state*; do read -r u < $s/usage; read -r t < $s/time; echo "${c##*/} ${s##*/} $u $t"; done; done; }
  tis_dump() { local p l; for p in /sys/devices/system/cpu/cpufreq/policy*; do while read -r l; do echo "${p##*/} $l"; done < $p/stats/time_in_state; done 2>/dev/null; }
  snap_all() {  # $1 = 0|1
    date +%s.%N > "$OUT/raw/t.$1"
    cat /proc/stat > "$OUT/raw/stat.$1"
    snap_proc "$1"
    grep -sH '' /proc/[0-9]*/task/[0-9]*/stat > "$OUT/raw/taskstat.$1" 2>/dev/null
    grep -sH ctxt_switches /proc/[0-9]*/task/[0-9]*/status > "$OUT/raw/ctxt.$1" 2>/dev/null
    cat /proc/interrupts > "$OUT/raw/interrupts.$1"
    cat /proc/softirqs > "$OUT/raw/softirqs.$1"
    cat /proc/net/dev > "$OUT/raw/netdev.$1"
    cat /proc/diskstats > "$OUT/raw/diskstats.$1"
    cpuidle_dump > "$OUT/raw/cpuidle.$1"
    tis_dump > "$OUT/raw/time_in_state.$1"
    local e; read -r e < $BAT/energy_now; echo "$e" > "$OUT/raw/energy.$1"
    grep -E '^some' /proc/pressure/cpu > "$OUT/raw/psi_cpu.$1" 2>/dev/null
  }

  # power sampler (background, fork-light): every 5 s
  power_sampler() {
    local n=$(( POWER_SECS / 5 )) i=0 now bp bc bv cap st ac sp rl hp ap br
    rv() { read -r "$1" < "$2" 2>/dev/null || printf -v "$1" '%s' ''; }
    echo "epoch,batt_power_uw,batt_current_ua,batt_voltage_uv,capacity,status,ac_online,sys_power_uw,rail38_uw,heatpipe_uw,brightness,ac_input_uw" > "$OUT/raw/power.csv"
    while [ $i -le $n ]; do
      printf -v now '%(%s)T' -1
      rv bp $BAT/power_now; rv bc $BAT/current_now; rv bv $BAT/voltage_now; rv cap $BAT/capacity; rv st $BAT/status; rv ac $AC/online
      sp=""; rl=""; hp=""; ap=""; [ -n "$HW_SYS" ] && rv sp $HW_SYS; [ -n "$HW_RAIL" ] && rv rl $HW_RAIL; [ -n "$HW_HEAT" ] && rv hp $HW_HEAT; [ -n "$HW_AC" ] && rv ap $HW_AC
      rv br "$BL/brightness"
      echo "$now,$bp,$bc,$bv,$cap,$st,$ac,$sp,$rl,$hp,$br,$ap" >> "$OUT/raw/power.csv"
      i=$((i+1)); [ $i -le $n ] && sleep 5
    done
  }

  power_sampler & PS_PID=$!
  vmstat -n 5 $(( CPU_SECS / 5 )) > "$OUT/raw/vmstat.txt" 2>&1 & VM_PID=$!
  snap_all 0
  sleep "$CPU_SECS"
  snap_all 1
  wait "$VM_PID" 2>/dev/null
  echo "[$(ts)] CPU window done; waiting for power sampler" >&2
  wait "$PS_PID" 2>/dev/null
  read -r E2 < $BAT/energy_now; echo "$E2" > "$OUT/raw/energy.2"; date +%s.%N > "$OUT/raw/t.2"

  T0=$(cat "$OUT/raw/t.0"); T1=$(cat "$OUT/raw/t.1")
  DT=$(awk -v a="$T0" -v b="$T1" 'BEGIN{printf "%.3f", b-a}')
  kv cpu_window_s "$DT"

  # ---- overall CPU from /proc/stat
  awk -v dt="$DT" -v ncpu="$NCPU" '
    FNR==1 { f++ }
    /^cpu / { for (i=2;i<=11;i++) c[f,i]=$i }
    /^cpu[0-9]/ { id=$1; for (i=2;i<=11;i++) pc[f,id,i]=$i; ids[id]=1 }
    /^ctxt/ { ctxt[f]=$2 } /^intr/ { intr[f]=$2 } /^processes/ { forks[f]=$2 }
    END {
      tot=0; for (i=2;i<=11;i++) { d[i]=c[2,i]-c[1,i]; if (i<=9) tot+=d[i] }   # guest cols already in user
      busy=tot-d[5]-d[6]
      printf "cpu_busy_pct_all=%.2f\ncpu_user_pct=%.2f\ncpu_system_pct=%.2f\ncpu_irq_softirq_pct=%.2f\ncpu_iowait_pct=%.2f\n", 100*busy/tot, 100*(d[2]+d[3])/tot, 100*d[4]/tot, 100*(d[7]+d[8])/tot, 100*d[6]/tot
      printf "cpu_busy_core_equiv=%.3f\n", ncpu*busy/tot
      printf "ctxt_switches_per_s=%.0f\ninterrupts_per_s=%.0f\nclones_per_s_procs_and_threads=%.2f\n", (ctxt[2]-ctxt[1])/dt, (intr[2]-intr[1])/dt, (forks[2]-forks[1])/dt
      for (id in ids) { t=0; for (i=2;i<=9;i++) t+=pc[2,id,i]-pc[1,id,i]; b=t-(pc[2,id,5]-pc[1,id,5])-(pc[2,id,6]-pc[1,id,6]); printf "%s busy=%.1f%%\n", id, (t>0?100*b/t:0) > "/dev/stderr" }
    }' "$OUT/raw/stat.0" "$OUT/raw/stat.1" >> "$SUM" 2> "$OUT/raw/per-cpu-busy.txt"
  sort -o "$OUT/raw/per-cpu-busy.txt" "$OUT/raw/per-cpu-busy.txt"

  # ---- per-process CPU deltas + groups
  awk -v pagekb="$PAGEKB" -v mypid="$MYPID" -v dt="$DT" -v clk="$CLK" -v ncpu="$NCPU" -v sum="$SUM" -v out="$OUT" "$GROUP_AWK"'
    FILENAME ~ /ps-uid\.1/ { uid[$1+0]=$2; next }
    FILENAME ~ /ps-uid\.0/ { next }
    FILENAME ~ /procstat\.0/ { parse($0); s0[P_pid]=P_start; t0[P_pid]=P_ut+P_st; next }
    FILENAME ~ /procstat\.1/ { parse($0); comm[P_pid]=P_comm; ppid[P_pid]=P_ppid; flags[P_pid]=P_flags; t1[P_pid]=P_ut+P_st; s1[P_pid]=P_start; seen[P_pid]=1; next }
    FILENAME ~ /stat\.0/ && /^cpu / { b0=$2+$3+$4+$7+$8+$9; next }
    FILENAME ~ /stat\.1/ && /^cpu / { b1=$2+$3+$4+$7+$8+$9; next }
    END {
      for (p in seen) {
        d = (p in t0 && s0[p]==s1[p]) ? t1[p]-t0[p] : t1[p]
        if (d <= 0) continue
        g = grp(p); pct = 100*d/clk/dt
        gc[g]+=pct; attributed+=d
        printf "%8.2f %-8d %-8d %-24s %s\n", pct, p, ppid[p], g, comm[p] | "sort -k1,1nr | head -40 > \"" out "/cpu-top-processes.txt\""
      }
      close("sort -k1,1nr | head -40 > \"" out "/cpu-top-processes.txt\"")
      printf "%-24s %10s\n", "GROUP", "CPU_%core" > out "/cpu-per-group.txt"; close(out "/cpu-per-group.txt")
      for (g in gc) { printf "%-24s %10.2f\n", g, gc[g] | "sort -k2,2nr >> \"" out "/cpu-per-group.txt\""; k=g; gsub(/[^a-zA-Z0-9]/, "_", k); printf "cpu_group_%s_pctcore=%.2f\n", k, gc[g] >> sum; if (g ~ /^observer/) obs+=gc[g] }
      close("sort -k2,2nr >> \"" out "/cpu-per-group.txt\"")
      busy = 100*(b1-b0)/clk/dt
      printf "%-24s %10.2f\n%-24s %10.2f\n", "UNATTRIBUTED(irq/short-lived)", busy - 100*attributed/clk/dt, "TOTAL busy (%core)", busy >> out "/cpu-per-group.txt"
      printf "cpu_busy_pctcore_total=%.2f\ncpu_observer_pctcore=%.2f\ncpu_busy_pctcore_excl_observer=%.2f\ncpu_unattributed_pctcore=%.2f\n", busy, obs, busy-obs, busy - 100*attributed/clk/dt >> sum
    }' "$OUT/raw/ps-uid.0" "$OUT/raw/ps-uid.1" "$OUT/raw/procstat.0" "$OUT/raw/procstat.1" "$OUT/raw/stat.0" "$OUT/raw/stat.1"
  sed -i '1i %CORE    PID      PPID     GROUP                    COMM' "$OUT/cpu-top-processes.txt"

  # ---- per-thread CPU (top 30)
  awk -v dt="$DT" -v clk="$CLK" '
    { split($0, a, ":"); path=a[1]; line=substr($0, length(path)+2); split(path, q, "/"); tg=q[3]; tid=q[5]
      lp=index(line, "("); match(line, /^.*\)/); cm=substr(line, lp+1, RLENGTH-lp-1); split(substr(line, RLENGTH+2), f, " ")
      t=f[12]+f[13]; key=tid "/" f[20] }
    FILENAME ~ /\.0$/ { t0[key]=t; next }
    { d = (key in t0) ? t-t0[key] : t; if (d>0) printf "%8.2f %-8s %-8s %s\n", 100*d/clk/dt, tg, tid, cm }' \
    "$OUT/raw/taskstat.0" "$OUT/raw/taskstat.1" | sort -k1,1nr | head -30 | sed '1i %CORE    TGID     TID      THREAD' > "$OUT/cpu-top-threads.txt"

  # ---- context switches (wakeup proxy) per process
  awk -v dt="$DT" -v pagekb="$PAGEKB" -v mypid="$MYPID" -v out="$OUT" "$GROUP_AWK"'
    FILENAME ~ /procstat\.1/ { parse($0); comm[P_pid]=P_comm; ppid[P_pid]=P_ppid; flags[P_pid]=P_flags; next }
    FILENAME ~ /ps-uid\.1/ { uid[$1+0]=$2; next }
    { split($1, q, "/"); tg=q[3]+0; tid=q[5]; kind=($1 ~ /nonvoluntary/)?"nv":"v"; key=tid SUBSEP kind }
    FILENAME ~ /ctxt\.0/ { c0[key]=$2; next }
    FILENAME ~ /ctxt\.1/ { d = (key in c0) ? $2-c0[key] : $2; if (d<0) d=$2; if (kind=="v") v[tg]+=d; else nv[tg]+=d; tgs[tg]=1 }
    END {
      for (p in tgs) { tv+=v[p]; printf "%9.1f %9.1f %-8d %-24s %s\n", v[p]/dt, nv[p]/dt, p, grp(p), comm[p] | "sort -k1,1nr | head -40 > \"" out "/wakeups-top-processes.txt\"" }
      close("sort -k1,1nr | head -40 > \"" out "/wakeups-top-processes.txt\"")
      for (p in tgs) { g=grp(p); gv[g]+=v[p] }
      for (g in gv) printf "%-24s %9.1f\n", g, gv[g]/dt | "sort -k2,2nr > \"" out "/wakeups-per-group.txt\""
    }' "$OUT/raw/procstat.1" "$OUT/raw/ps-uid.1" "$OUT/raw/ctxt.0" "$OUT/raw/ctxt.1"
  sed -i '1i VOL/s     INVOL/s   PID      GROUP                    COMM' "$OUT/wakeups-top-processes.txt"
  sed -i '1i GROUP                    VOL_CTXSW/s' "$OUT/wakeups-per-group.txt"

  # ---- interrupts, softirqs
  awk -v dt="$DT" -v ncpu="$NCPU" '
    FNR==1 { f++; next }
    { id=$1; s=0; for (i=2;i<=ncpu+1;i++) s+=$i; desc=""; for (i=ncpu+2;i<=NF;i++) desc=desc " " $i; v[f,id]=s; d[id]=desc }
    END { for (id in d) if ((2,id) in v) { x=(v[2,id]-v[1,id])/dt; if (x>0) printf "%10.1f %-8s %s\n", x, id, d[id] } }' \
    "$OUT/raw/interrupts.0" "$OUT/raw/interrupts.1" | sort -k1,1nr | head -25 | sed '1i IRQ/s      IRQ      DESCRIPTION' > "$OUT/interrupts-top.txt"
  awk -v dt="$DT" 'FNR==1 { f++; next } { s=0; for (i=2;i<=NF;i++) s+=$i; v[f,$1]=s; k[$1]=1 }
    END { for (x in k) printf "%-10s %10.1f/s\n", x, (v[2,x]-v[1,x])/dt }' "$OUT/raw/softirqs.0" "$OUT/raw/softirqs.1" | sort > "$OUT/softirqs.txt"
  awk '{v=$2; gsub(/\/s/,"",v)} $1=="TIMER:" {print "softirq_timer_per_s=" v} $1=="HRTIMER:" {print "softirq_hrtimer_per_s=" v} $1=="NET_RX:" {print "softirq_net_rx_per_s=" v} $1=="SCHED:" {print "softirq_sched_per_s=" v}' "$OUT/softirqs.txt" >> "$SUM"

  # ---- cpuidle (idle entries/s = wakeups per CPU) and residency
  awk -v dt="$DT" '
    FILENAME ~ /\.0$/ { u0[$1,$2]=$3; t0[$1,$2]=$4; next }
    { du=$3-u0[$1,$2]; dtm=($4-t0[$1,$2])/1e6; cpu[$1]+=du; res[$1,$2]=dtm; st[$2]=1; cpus[$1]=1; tot+=du }
    END {
      printf "%-6s %12s", "CPU", "entries/s"; for (s in st) printf " %14s", s "_resid%"; printf "\n"
      for (c in cpus) { printf "%-6s %12.1f", c, cpu[c]/dt; for (s in st) printf " %14.1f", 100*res[c,s]/dt; printf "\n" }
      printf "cpuidle_entries_per_s_total=%.0f\n", tot/dt > "/dev/stderr"
    }' "$OUT/raw/cpuidle.0" "$OUT/raw/cpuidle.1" 2>>"$SUM" | sort > "$OUT/cpuidle.txt"

  # ---- cpufreq residency during window
  awk 'FILENAME ~ /\.0$/ { t0[$1,$2]=$3; next } { d=$3-t0[$1,$2]; tt[$1]+=d; w[$1]+=d*$2; r[$1,$2]=d; f[$1 SUBSEP $2]=1; pol[$1]=1; if (!($1 in mn) || $2<mn[$1]) mn[$1]=$2 }
       END { for (p in pol) { printf "%s avg_mhz=%.0f time_at_min_pct=%.1f\n", p, (tt[p]>0?w[p]/tt[p]/1000:0), (tt[p]>0?100*r[p,mn[p]]/tt[p]:0)
               for (k in f) { split(k, a, SUBSEP); if (a[1]==p && r[p,a[2]]>0) printf "   %s %5d MHz %6.1f%%\n", p, a[2]/1000, 100*r[p,a[2]]/tt[p] } } }' \
       "$OUT/raw/time_in_state.0" "$OUT/raw/time_in_state.1" > "$OUT/cpufreq-residency.txt"
  awk '/avg_mhz/ { split($2,a,"="); split($3,b,"="); printf "cpufreq_%s_avg_mhz=%s\ncpufreq_%s_time_at_min_pct=%s\n", $1, a[2], $1, b[2] }' "$OUT/cpufreq-residency.txt" >> "$SUM"

  # ---- network + disk during window
  awk -v dt="$DT" 'FNR<=2 { next } FILENAME ~ /\.0$/ { gsub(/:/, " "); rx0[$1]=$2; tx0[$1]=$10; next } { gsub(/:/, " "); printf "%-14s rx=%9.1f KB/s tx=%9.1f KB/s\n", $1, ($2-rx0[$1])/1024/dt, ($10-tx0[$1])/1024/dt }' \
    "$OUT/raw/netdev.0" "$OUT/raw/netdev.1" > "$OUT/net-during-window.txt"
  awk -v dt="$DT" 'FILENAME ~ /\.0$/ { r0[$3]=$6; w0[$3]=$10; io0[$3]=$4+$8; next } $3 ~ /^(nvme[0-9]+n[0-9]+|zram[0-9]+|sd[a-z]+)$/ { printf "%-10s read=%8.1f KB/s write=%8.1f KB/s iops=%6.2f\n", $3, ($6-r0[$3])/2/dt, ($10-w0[$3])/2/dt, ($4+$8-io0[$3])/dt }' \
    "$OUT/raw/diskstats.0" "$OUT/raw/diskstats.1" > "$OUT/disk-during-window.txt"

  # ---- power summary
  E0=$(cat "$OUT/raw/energy.0"); E2=$(cat "$OUT/raw/energy.2"); T2=$(cat "$OUT/raw/t.2")
  awk -F, -v e0="$E0" -v e2="$E2" -v t0="$T0" -v t2="$T2" '
    NR==1 { next }
    { n++; bp[n]=-$2/1e6; sp[n]=$8/1e6; rl[n]=$9/1e6; hp[n]=$10/1e6; st=$6; ac=$7; br=$11; sb+=bp[n]; ss+=sp[n]; sr+=rl[n]; sh+=hp[n]; sa+=$12/1e6
      if (n==1 || bp[n]<mnb) mnb=bp[n]; if (n==1 || bp[n]>mxb) mxb=bp[n]; if (n==1 || sp[n]<mns) mns=sp[n]; if (n==1 || sp[n]>mxs) mxs=sp[n] }
    END {
      if (n==0) exit
      asort(bp); asort(sp)
      printf "power_samples=%d\npower_window_s=%.0f\npower_ac_online_end=%s\npower_battery_status_end=%s\npower_brightness_end=%s\n", n, t2-t0, ac, st, br
      printf "power_batt_mean_w=%.3f\npower_batt_median_w=%.3f\npower_batt_min_w=%.3f\npower_batt_max_w=%.3f\n", sb/n, bp[int((n+1)/2)], mnb, mxb
      printf "power_smc_system_mean_w=%.3f\npower_smc_system_median_w=%.3f\npower_smc_system_min_w=%.3f\npower_smc_system_max_w=%.3f\n", ss/n, sp[int((n+1)/2)], mns, mxs
      printf "power_smc_rail38_mean_w=%.3f\npower_smc_heatpipe_mean_w=%.3f\npower_smc_ac_input_mean_w=%.3f\n", sr/n, sh/n, sa/n
      if (e0!="" && e2!="" && t2>t0) printf "power_energy_delta_w=%.3f\npower_energy_delta_mwh=%.1f\n", (e0-e2)/1e6*3600/(t2-t0), (e0-e2)/1000
    }' "$OUT/raw/power.csv" >> "$SUM"
  awk -F'=' '/^power_ac_online_end=/ && $2=="1" {print "power_NOTE=ON AC: power_batt_* / power_energy_delta_* reflect charging and are NOT comparable to on-battery runs; power_smc_system_* (SMC Total System Power) is the source-independent figure"}' "$SUM" > "$OUT/raw/.pnote"; cat "$OUT/raw/.pnote" >> "$SUM"

  # ---- PSI over window
  awk -v dt="$DT" 'FILENAME ~ /\.0$/ { for (i=1;i<=NF;i++) if ($i ~ /^total=/) { split($i,a,"="); s0=a[2] }; next } { for (i=1;i<=NF;i++) if ($i ~ /^total=/) { split($i,a,"="); s1=a[2] } } END { printf "psi_cpu_some_pct=%.2f\n", (s1-s0)/1e4/dt }' "$OUT/raw/psi_cpu.0" "$OUT/raw/psi_cpu.1" >> "$SUM"

  # ---- zombie/spawn-leak count at end of window (growth check)
  kv niri_spawn_leak_live_end "$(ps -eo stat=,comm= | awk '$1 !~ /Z/ && /Command Spawner/' | wc -l)"
  kv zombies_end "$(ps -eo stat= | grep -c Z)"

  # ---- measurement overhead (this script's own CPU incl. children)
  times > "$OUT/raw/measure-own-times.txt"
  kv measure_own_cpu_note "see raw/measure-own-times.txt (shell user/sys, children user/sys over whole run)"
  echo "[$(ts)] sampling done" >&2
fi

kv finished "$(ts)"
echo "Results in $OUT (summary: $SUM)" >&2
