#!/usr/bin/env python3
"""perf-probe.py - read-only scheduling-latency / contention probe (stage G1).

Measures what measure.sh does not: how long interactive threads (niri, foot,
Firefox, Claude Code) wait in the CPU run queue, on which cluster they run, at
which frequency, plus PSI, reclaim/zram, disk latency and per-thread wakeups.

Read-only: reads /proc and /sys only. Writes only into --out. Needs no root.
The only things it ever does to the system:
  * --pin CPU   pins THIS probe process (not its load workers) to one CPU,
                to keep its own sampling off the E-cores it is measuring;
  * --load N    forks N (<= 4) busy-loop workers of its own for <= 30 s
                (memory ~10 MB each), nice 0, named "probe-load"; they exit
                by themselves at their deadline.
Nothing else is touched (no sysctl, cpufreq, units, signals to other pids).

Usage:
  perf-probe.py --out DIR [--duration 90] [--tick-ms 20] [--pin 7] [--label TXT]
                [--load N --load-start S --load-secs S --load-duty PCT]

Output: DIR/report.txt (human), DIR/summary.json (numbers), DIR/ticks-<name>.csv.
"""
import argparse
import json
import os
import resource
import sys
import time

CLK = os.sysconf("SC_CLK_TCK")
NCPU = os.cpu_count() or 8
E_CPUS = {0, 1, 2, 3}  # M1: cpu0-3 Icestorm (policy0), cpu4-7 Firestorm (policy4)


# ----------------------------------------------------------------- tiny readers
def rd(path, default=None):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return default


def rd_first(path, default=""):
    s = rd(path)
    return s.split("\n", 1)[0].strip() if s is not None else default


def parse_stat(s):
    """/proc/.../stat -> dict (handles spaces/parens in comm)."""
    lp, rp = s.index("("), s.rindex(")")
    comm = s[lp + 1:rp]
    r = s[rp + 2:].split()
    return {
        "comm": comm, "state": r[0], "ppid": int(r[1]),
        "majflt": int(r[9]), "utime": int(r[11]), "stime": int(r[12]),
        "prio": int(r[15]), "nice": int(r[16]), "start": int(r[19]),
        "psr": int(r[36]), "rtprio": int(r[37]), "policy": int(r[38]),
    }


def parse_schedstat(s):
    a = s.split()
    return int(a[0]), int(a[1]), int(a[2])  # run_ns, wait_ns, timeslices


def ctxt(status):
    v = nv = 0
    for line in status.splitlines():
        if line.startswith("voluntary_ctxt_switches"):
            v = int(line.split()[1])
        elif line.startswith("nonvoluntary_ctxt_switches"):
            nv = int(line.split()[1])
    return v, nv


def pids():
    return [int(p) for p in os.listdir("/proc") if p.isdigit()]


# ----------------------------------------------------------------- snapshots
def snap_threads():
    """All threads: key (pid, tid, start) -> counters."""
    out, procs = {}, {}
    for pid in pids():
        base = f"/proc/{pid}"
        cg = rd_first(f"{base}/cgroup")
        unit = cg.rsplit("/", 1)[-1] if cg else ""
        io = rd(f"{base}/io")
        wb = rb = None
        if io:
            for line in io.splitlines():
                if line.startswith("write_bytes:"):
                    wb = int(line.split()[1])
                elif line.startswith("read_bytes:"):
                    rb = int(line.split()[1])
        st = rd(f"{base}/stat")
        if not st:
            continue
        try:
            pst = parse_stat(st)
        except (ValueError, IndexError):
            continue
        is_kthread = pst["ppid"] == 2 or pid == 2
        procs[pid] = {"comm": pst["comm"], "unit": unit, "wb": wb, "rb": rb,
                      "start": pst["start"], "kthread": is_kthread,
                      "cmd": (rd(f"{base}/cmdline") or "").split("\0")[0][-60:]}
        try:
            tids = os.listdir(f"{base}/task")
        except OSError:
            continue
        for t in tids:
            tb = f"{base}/task/{t}"
            s = rd(f"{tb}/stat")
            ss = rd(f"{tb}/schedstat")
            if not s or not ss:
                continue
            try:
                d = parse_stat(s)
                run, wait, sl = parse_schedstat(ss)
            except (ValueError, IndexError):
                continue
            v, nv = ctxt(rd(f"{tb}/status") or "")
            d.update(run=run, wait=wait, slices=sl, vol=v, invol=nv, pid=pid, tid=int(t))
            out[(pid, int(t), d["start"])] = d
    return out, procs


def snap_system():
    s = {"t": time.monotonic(), "wall": time.time()}
    s["stat"] = rd("/proc/stat")
    s["schedstat"] = rd("/proc/schedstat")
    s["vmstat"] = dict((l.split()[0], int(l.split()[1])) for l in rd("/proc/vmstat").splitlines())
    s["meminfo"] = rd("/proc/meminfo")
    s["diskstats"] = rd("/proc/diskstats")
    s["interrupts"] = rd("/proc/interrupts")
    s["softirqs"] = rd("/proc/softirqs")
    s["zram_mm"] = rd_first("/sys/block/zram0/mm_stat")
    s["zram_io"] = rd_first("/sys/block/zram0/io_stat")
    s["psi"] = {k: rd(f"/proc/pressure/{k}") for k in ("cpu", "memory", "io", "irq")}
    s["cg"] = {}
    for name, path in CGROUPS.items():
        s["cg"][name] = {"cpu.pressure": rd(f"{path}/cpu.pressure"),
                         "memory.pressure": rd(f"{path}/memory.pressure"),
                         "cpu.stat": rd(f"{path}/cpu.stat")}
    s["tis"] = {}
    s["idle"] = {}
    for pol in ("policy0", "policy4"):
        s["tis"][pol] = rd(f"/sys/devices/system/cpu/cpufreq/{pol}/stats/time_in_state")
    for c in range(NCPU):
        for st in range(4):
            b = f"/sys/devices/system/cpu/cpu{c}/cpuidle/state{st}"
            u = rd_first(f"{b}/usage", None)
            if u is None:
                break
            s["idle"][(c, st)] = (int(u), int(rd_first(f"{b}/time")), int(rd_first(f"{b}/above", "0") or 0),
                                  int(rd_first(f"{b}/below", "0") or 0), rd_first(f"{b}/name"))
    return s


UID = os.getuid()
_UB = f"/sys/fs/cgroup/user.slice/user-{UID}.slice/user@{UID}.service"
CGROUPS = {
    "user@": _UB, "session.slice": f"{_UB}/session.slice",
    "niri.service": f"{_UB}/session.slice/niri.service", "app.slice": f"{_UB}/app.slice",
    "system.slice": "/sys/fs/cgroup/system.slice",
}


def psi_total(text, kind):
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith(kind):
            for f in line.split():
                if f.startswith("total="):
                    return int(f[6:])
    return None


def psi_avg(text, kind, key="avg10"):
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith(kind):
            for f in line.split():
                if f.startswith(key + "="):
                    return float(f.split("=")[1])
    return None


def cpu_lines(stat):
    r = {}
    for l in stat.splitlines():
        if l.startswith("cpu"):
            a = l.split()
            r[a[0]] = [int(x) for x in a[1:]]
        elif l.startswith(("ctxt", "processes")):
            r[l.split()[0]] = int(l.split()[1])
    return r


def sched_cpu(text):
    r = {}
    for l in text.splitlines():
        if l.startswith("cpu"):
            a = l.split()
            r[a[0]] = (int(a[7]), int(a[8]), int(a[9]))  # run ns, wait ns, slices
    return r


def tis(text):
    r = {}
    for l in (text or "").splitlines():
        f, t = l.split()
        r[int(f)] = int(t)  # 10 ms units
    return r


def disk(text):
    r = {}
    for l in text.splitlines():
        a = l.split()
        if len(a) >= 14 and (a[2].startswith("nvme") and "p" not in a[2] or a[2].startswith("zram")):
            r[a[2]] = [int(x) for x in a[3:]]
    return r


def irq_rows(text):
    rows = {}
    for l in text.splitlines()[1:]:
        a = l.split()
        if not a:
            continue
        name = a[0].rstrip(":")
        nums = []
        for x in a[1:NCPU + 1]:
            if x.isdigit():
                nums.append(int(x))
        desc = " ".join(a[1 + len(nums):])
        rows[name] = (sum(nums), desc)
    return rows


# ----------------------------------------------------------------- watch list
def find_watch(threads, procs, extra):
    """Pick interactive / control threads to sample at high rate."""
    w = {}
    for (pid, tid, start), d in threads.items():
        p = procs.get(pid, {})
        pc, tc, cmd = p.get("comm", ""), d["comm"], p.get("cmd", "")
        name = None
        if pc == "niri" and tid == pid and "niri" in cmd and p.get("unit") == "niri.service":
            name = "niri-main"
        elif pc == "foot" and tid == pid:
            name = f"foot-{pid}"
        elif pc == "firefox" and tid == pid and cmd.endswith("firefox"):
            name = "firefox-main"
        elif pc == "firefox" and tc in ("Renderer", "Compositor", "WRRenderBackend"):
            name = f"firefox-{tc}-{tid}"
        elif pc == "Isolated Web Co" and tid == pid:
            name = f"firefox-content-{pid}"
        elif pc == "claude" and tid == pid:
            name = f"claude-{pid}"
        elif pc == "waybar" and tid == pid:
            name = "waybar-main"
        elif pc == "pipewire" and tc == "data-loop.0":
            name = "pipewire-dataloop(RT-control)"
        elif pc == "xray" and tid == pid:
            name = "xray-main"
        elif tc in extra:
            name = f"{tc}-{tid}"
        if name:
            w[name] = (pid, tid)
    return w


# ----------------------------------------------------------------- load workers
def spawn_load(n, start_at, secs, duty):
    kids = []
    for _ in range(n):
        pid = os.fork()
        if pid == 0:  # child
            try:
                os.sched_setaffinity(0, range(NCPU))
                with open("/proc/self/comm", "w") as f:
                    f.write("probe-load")
            except OSError:
                pass
            while time.monotonic() < start_at:
                time.sleep(0.05)
            end = start_at + secs
            period = 0.010
            x = 0
            while True:
                now = time.monotonic()
                if now >= end:
                    break
                if duty >= 100:
                    for i in range(20000):
                        x += i * i
                else:
                    busy_until = now + period * duty / 100.0
                    while time.monotonic() < busy_until:
                        for i in range(500):
                            x += i * i
                    time.sleep(period * (100 - duty) / 100.0)
            os._exit(0)
        kids.append(pid)
    return kids


# ----------------------------------------------------------------- stats helpers
def pct(vals, q):
    if not vals:
        return 0.0
    v = sorted(vals)
    k = min(len(v) - 1, max(0, int(round(q / 100.0 * (len(v) - 1)))))
    return v[k]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--duration", type=float, default=90.0)
    ap.add_argument("--tick-ms", type=float, default=20.0)
    ap.add_argument("--pin", type=int, default=None, help="pin the probe itself to this CPU")
    ap.add_argument("--label", default="")
    ap.add_argument("--watch", default="", help="extra thread comms to sample, comma separated")
    ap.add_argument("--load", type=int, default=0, help="busy workers (max 4)")
    ap.add_argument("--load-start", type=float, default=0.0, help="seconds after window start")
    ap.add_argument("--load-secs", type=float, default=0.0, help="max 30")
    ap.add_argument("--load-duty", type=int, default=100, help="busy %% of each 10 ms period")
    a = ap.parse_args()
    if a.load > 4 or a.load_secs > 30 or a.duration > 600:
        sys.exit("limits: --load <= 4, --load-secs <= 30, --duration <= 600")
    os.makedirs(a.out, exist_ok=True)
    if a.pin is not None:
        os.sched_setaffinity(0, {a.pin})
    tick = a.tick_ms / 1000.0
    extra = {x for x in a.watch.split(",") if x}

    th0, pr0 = snap_threads()
    watch = find_watch(th0, pr0, extra)
    sys0 = snap_system()
    t0 = sys0["t"]
    kids = spawn_load(a.load, t0 + a.load_start, a.load_secs, a.load_duty) if a.load else []

    # per tick series
    names = sorted(watch)
    prev = {}
    series = {n: [] for n in names}
    freq_series, psi_series, niri_cg_series, run_series = [], [], [], []
    files = {n: (f"/proc/{p}/task/{t}/schedstat", f"/proc/{p}/task/{t}/stat") for n, (p, t) in watch.items()}
    pol_f = {p: f"/sys/devices/system/cpu/cpufreq/{p}/scaling_cur_freq" for p in ("policy0", "policy4")}
    niri_cg = CGROUPS["niri.service"] + "/cpu.pressure"
    prev_psi = psi_total(rd("/proc/pressure/cpu"), "some")
    prev_ncg = (psi_total(rd(niri_cg), "some"), psi_total(rd(niri_cg), "full"))
    prev_t = time.monotonic()
    next_t = prev_t + tick
    end_t = t0 + a.duration
    while True:
        now = time.monotonic()
        if now >= end_t:
            break
        if next_t > now:
            time.sleep(next_t - now)
        next_t += tick
        tnow = time.monotonic()
        dt = tnow - prev_t
        prev_t = tnow
        rel = tnow - t0
        for n in names:
            ssp, stp = files[n]
            ss, st = rd(ssp), rd(stp)
            if not ss or not st:
                continue
            run, wait, sl = parse_schedstat(ss)
            try:
                d = parse_stat(st)
            except (ValueError, IndexError):
                continue
            if n in prev:
                pr, pw, ps = prev[n]
                series[n].append((round(rel, 3), run - pr, wait - pw, sl - ps, d["psr"], d["state"]))
            prev[n] = (run, wait, sl)
        f0, f4 = rd_first(pol_f["policy0"], "0"), rd_first(pol_f["policy4"], "0")
        freq_series.append((round(rel, 3), int(f0 or 0) // 1000, int(f4 or 0) // 1000))
        pt = psi_total(rd("/proc/pressure/cpu"), "some")
        if pt is not None and prev_psi is not None:
            psi_series.append((round(rel, 3), 100 * (pt - prev_psi) / (dt * 1e6)))
        prev_psi = pt
        ncg = rd(niri_cg)
        cs, cf = psi_total(ncg, "some"), psi_total(ncg, "full")
        if cs is not None and prev_ncg[0] is not None:
            niri_cg_series.append((round(rel, 3), 100 * (cs - prev_ncg[0]) / (dt * 1e6), 100 * (cf - prev_ncg[1]) / (dt * 1e6)))
        prev_ncg = (cs, cf)
        la = rd_first("/proc/loadavg").split()
        if len(la) >= 4:
            run_series.append((round(rel, 3), int(la[3].split("/")[0])))

    sys1 = snap_system()
    th1, pr1 = snap_threads()
    for k in kids:
        try:
            os.waitpid(k, 0)
        except ChildProcessError:
            pass
    DT = sys1["t"] - sys0["t"]
    own = resource.getrusage(resource.RUSAGE_SELF)
    ownc = resource.getrusage(resource.RUSAGE_CHILDREN)

    S = {"label": a.label, "start_wall": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(sys0["wall"])),
         "window_s": round(DT, 3), "tick_ms": a.tick_ms, "pin": a.pin,
         "load": {"n": a.load, "start": a.load_start, "secs": a.load_secs, "duty": a.load_duty},
         "probe_cpu_pct_core": round(100 * (own.ru_utime + own.ru_stime) / DT, 2),
         "load_workers_cpu_s": round(ownc.ru_utime + ownc.ru_stime, 2)}
    L = []
    P = L.append
    P(f"perf-probe  label={a.label!r}  start={S['start_wall']}  window={DT:.1f}s  tick={a.tick_ms}ms  pin={a.pin}")
    P(f"load: {a.load} workers, start +{a.load_start}s for {a.load_secs}s, duty {a.load_duty}%   "
      f"probe own CPU {S['probe_cpu_pct_core']}% core, load workers {S['load_workers_cpu_s']} CPU-s")
    ac = rd_first("/sys/class/power_supply/macsmc-ac/online", "?")
    bst = rd_first("/sys/class/power_supply/macsmc-battery/status", "?")
    cap = rd_first("/sys/class/power_supply/macsmc-battery/capacity", "?")
    S["power"] = {"ac_online": ac, "battery_status": bst, "capacity": cap}
    P(f"power: ac_online={ac} battery={bst} {cap}%")

    # ---- per-CPU: busy, run-queue wait, idle, freq
    c0, c1 = cpu_lines(sys0["stat"]), cpu_lines(sys1["stat"])
    s0, s1 = sched_cpu(sys0["schedstat"]), sched_cpu(sys1["schedstat"])
    P("\n== Per CPU (window)")
    P(f"{'cpu':5} {'busy%':>6} {'run_s':>7} {'rqwait_s':>8} {'wait/run':>8} {'avgwait_us':>10} {'idle_ent/s':>10} {'PD_resid%':>9} {'PD_too_short%':>13}")
    S["cpus"] = {}
    for c in range(NCPU):
        k = f"cpu{c}"
        d = [y - x for x, y in zip(c0[k], c1[k])]
        tot = sum(d[:8])
        busy = 100.0 * (tot - d[3] - d[4]) / tot if tot else 0
        r = [y - x for x, y in zip(s0[k], s1[k])]
        ent = sum(sys1["idle"][(c, st)][0] - sys0["idle"][(c, st)][0] for st in range(4) if (c, st) in sys1["idle"])
        pd = (c, 1)
        pd_res = (sys1["idle"][pd][1] - sys0["idle"][pd][1]) / 1e6 / DT * 100 if pd in sys1["idle"] else 0
        pd_use = sys1["idle"][pd][0] - sys0["idle"][pd][0] if pd in sys1["idle"] else 0
        pd_above = sys1["idle"][pd][2] - sys0["idle"][pd][2] if pd in sys1["idle"] else 0
        row = {"busy_pct": round(busy, 1), "run_s": round(r[0] / 1e9, 2), "rqwait_s": round(r[1] / 1e9, 2),
               "wait_over_run": round(r[1] / r[0], 3) if r[0] else 0,
               "avg_wait_us": round(r[1] / r[2] / 1e3, 1) if r[2] else 0,
               "idle_entries_s": round(ent / DT, 1), "pd_resid_pct": round(pd_res, 1),
               "pd_too_short_pct": round(100 * pd_above / pd_use, 1) if pd_use else 0}
        S["cpus"][k] = row
        P(f"{k:5} {row['busy_pct']:6.1f} {row['run_s']:7.2f} {row['rqwait_s']:8.2f} {row['wait_over_run']:8.3f} "
          f"{row['avg_wait_us']:10.1f} {row['idle_entries_s']:10.1f} {row['pd_resid_pct']:9.1f} {row['pd_too_short_pct']:13.1f}")
    for cl, rng in (("E(cpu0-3)", range(0, 4)), ("P(cpu4-7)", range(4, 8))):
        run = sum(S["cpus"][f"cpu{c}"]["run_s"] for c in rng)
        wait = sum(S["cpus"][f"cpu{c}"]["rqwait_s"] for c in rng)
        S[f"cluster_{cl[0]}"] = {"run_s": round(run, 2), "rqwait_s": round(wait, 2), "wait_over_run": round(wait / run, 3) if run else 0}
        P(f"cluster {cl}: run {run:.2f}s  rq-wait {wait:.2f}s  wait/run {wait / run if run else 0:.3f}")
    S["ctxt_per_s"] = round((c1["ctxt"] - c0["ctxt"]) / DT)
    S["forks_per_s"] = round((c1["processes"] - c0["processes"]) / DT, 2)
    P(f"context switches {S['ctxt_per_s']}/s, forks+clones {S['forks_per_s']}/s")

    P("\n== cpufreq residency in window (time_in_state)")
    S["freq"] = {}
    for pol in ("policy0", "policy4"):
        a0, a1 = tis(sys0["tis"][pol]), tis(sys1["tis"][pol])
        dd = {f: a1[f] - a0.get(f, 0) for f in a1}
        tt = sum(dd.values()) or 1
        avg = sum(f * v for f, v in dd.items()) / tt / 1000
        top = max(dd) if dd else 0
        S["freq"][pol] = {"avg_mhz": round(avg), "pct_at_min": round(100 * dd.get(min(dd), 0) / tt, 1),
                          "pct_at_max": round(100 * dd.get(top, 0) / tt, 1),
                          "hist": {str(f // 1000): round(100 * v / tt, 1) for f, v in sorted(dd.items()) if v}}
        P(f"{pol}: avg {avg:.0f} MHz  " + "  ".join(f"{k}:{v}%" for k, v in S['freq'][pol]['hist'].items()))

    # ---- PSI
    P("\n== PSI over window (% of wall time stalled)")
    S["psi"] = {}
    for k in ("cpu", "memory", "io", "irq"):
        for kind in ("some", "full"):
            x0, x1 = psi_total(sys0["psi"][k], kind), psi_total(sys1["psi"][k], kind)
            if x0 is None or x1 is None:
                continue
            S["psi"][f"{k}_{kind}"] = round((x1 - x0) / (DT * 1e4), 3)
    P("  " + "  ".join(f"{k}={v}%" for k, v in S["psi"].items()))
    S["cg"] = {}
    for name in CGROUPS:
        g0, g1 = sys0["cg"][name], sys1["cg"][name]
        row = {}
        for res in ("cpu.pressure", "memory.pressure"):
            for kind in ("some", "full"):
                x0, x1 = psi_total(g0[res], kind), psi_total(g1[res], kind)
                if x0 is not None and x1 is not None:
                    row[f"{res.split('.')[0]}_{kind}_pct"] = round((x1 - x0) / (DT * 1e4), 3)
        u0 = u1 = None
        for l in (g0["cpu.stat"] or "").splitlines():
            if l.startswith("usage_usec"):
                u0 = int(l.split()[1])
        for l in (g1["cpu.stat"] or "").splitlines():
            if l.startswith("usage_usec"):
                u1 = int(l.split()[1])
        if u0 is not None and u1 is not None:
            row["cpu_pct_core"] = round((u1 - u0) / DT / 1e4, 2)
        S["cg"][name] = row
        P(f"  cgroup {name:14} " + "  ".join(f"{k}={v}" for k, v in row.items()))

    # ---- memory / reclaim / zram
    P("\n== Memory, reclaim, zram (deltas over window)")
    keys = ["pgscan_kswapd", "pgscan_direct", "pgsteal_kswapd", "pgsteal_direct", "allocstall_normal",
            "allocstall_movable", "pswpin", "pswpout", "pgmajfault", "pgfault", "workingset_refault_anon",
            "workingset_refault_file", "compact_stall", "compact_migrate_scanned", "compact_isolated",
            "compact_daemon_wake", "kswapd_low_wmark_hit_quickly", "pageoutrun", "oom_kill"]
    S["vmstat_delta"] = {k: sys1["vmstat"].get(k, 0) - sys0["vmstat"].get(k, 0) for k in keys}
    P("  " + "  ".join(f"{k}={v}" for k, v in S["vmstat_delta"].items() if v))
    mi = dict((l.split(":")[0], int(l.split()[1])) for l in sys1["meminfo"].splitlines() if l.split()[1].isdigit())
    S["meminfo_end_mb"] = {k: round(mi.get(k, 0) / 1024) for k in ("MemTotal", "MemFree", "MemAvailable", "Cached", "AnonPages",
                                                                       "Shmem", "Unevictable", "SwapTotal", "SwapFree", "Committed_AS")}
    P("  end: " + "  ".join(f"{k}={v}MB" for k, v in S["meminfo_end_mb"].items()))
    z0, z1 = sys0["zram_mm"].split(), sys1["zram_mm"].split()
    if z1:
        S["zram_end"] = {"orig_mb": round(int(z1[0]) / 2**20, 1), "compr_mb": round(int(z1[1]) / 2**20, 1),
                         "used_mb": round(int(z1[2]) / 2**20, 1)}
        P(f"  zram end: orig {S['zram_end']['orig_mb']} MB, compressed {S['zram_end']['compr_mb']} MB, mem used {S['zram_end']['used_mb']} MB")

    # ---- disk
    P("\n== Disk (deltas)")
    d0, d1 = disk(sys0["diskstats"]), disk(sys1["diskstats"])
    S["disk"] = {}
    for dev in d1:
        if dev not in d0:
            continue
        x = [b - a for a, b in zip(d0[dev], d1[dev])]
        rds, rdms, wrs, wrms = x[0], x[3], x[4], x[7]
        row = {"r_iops": round(rds / DT, 2), "w_iops": round(wrs / DT, 2), "r_kbs": round(x[2] / 2 / DT, 1),
               "w_kbs": round(x[6] / 2 / DT, 1), "r_avg_ms": round(rdms / rds, 2) if rds else 0,
               "w_avg_ms": round(wrms / wrs, 2) if wrs else 0, "busy_pct": round(x[9] / DT / 10, 2)}
        if len(x) > 14:
            row["flush_per_s"] = round(x[15] / DT, 2) if len(x) > 15 else 0
        S["disk"][dev] = row
        P(f"  {dev}: " + "  ".join(f"{k}={v}" for k, v in row.items()))

    # ---- interrupts / IPIs
    i0, i1 = irq_rows(sys0["interrupts"]), irq_rows(sys1["interrupts"])
    irq = sorted(((i1[k][0] - i0.get(k, (0, ""))[0]) / DT, k, i1[k][1]) for k in i1)
    irq.reverse()
    S["irq_top"] = [(k, round(v, 1), d[:40]) for v, k, d in irq[:12]]
    P("\n== Interrupts/s (top)")
    P("  " + "; ".join(f"{k} {v}/s ({d})" for k, v, d in S["irq_top"]))

    # ---- per-thread and per-process
    rows = []
    for key, d1t in th1.items():
        d0t = th0.get(key)
        base = d0t or {"utime": 0, "stime": 0, "run": 0, "wait": 0, "slices": 0, "vol": 0, "invol": 0, "majflt": 0}
        cpu = (d1t["utime"] + d1t["stime"] - base["utime"] - base["stime"]) / CLK
        rows.append({"pid": key[0], "tid": key[1], "comm": d1t["comm"], "proc": pr1.get(key[0], {}).get("comm", "?"),
                     "unit": pr1.get(key[0], {}).get("unit", ""), "new": d0t is None,
                     "cpu_pct": 100 * cpu / DT, "run_ms": (d1t["run"] - base["run"]) / 1e6,
                     "wait_ms": (d1t["wait"] - base["wait"]) / 1e6, "slices": d1t["slices"] - base["slices"],
                     "vol_s": (d1t["vol"] - base["vol"]) / DT, "invol_s": (d1t["invol"] - base["invol"]) / DT,
                     "majflt": d1t["majflt"] - base["majflt"], "psr": d1t["psr"], "policy": d1t["policy"],
                     "nice": d1t["nice"], "rtprio": d1t["rtprio"]})
    pol = {0: "TS", 1: "FF", 2: "RR", 3: "B", 5: "IDL", 6: "DL"}

    def trow(r):
        aw = r["wait_ms"] * 1000 / r["slices"] if r["slices"] else 0
        return (f"{r['cpu_pct']:6.2f} {r['run_ms']:8.1f} {r['wait_ms']:8.1f} {aw:8.0f} {r['vol_s']:7.1f} {r['invol_s']:7.1f} "
                f"{r['psr']:3} {pol.get(r['policy'], r['policy']):>3} {r['nice']:3} {r['pid']:7} {r['tid']:7} {r['proc'][:15]:15} {r['comm'][:16]:16} {r['unit'][:28]}")
    hdr = f"{'%core':>6} {'run_ms':>8} {'rqwait':>8} {'us/slc':>8} {'vol/s':>7} {'inv/s':>7} {'cpu':>3} {'cls':>3} {'ni':>3} {'pid':>7} {'tid':>7} {'process':15} {'thread':16} unit"
    P("\n== Top threads by CPU")
    P(hdr)
    for r in sorted(rows, key=lambda r: -r["cpu_pct"])[:30]:
        P(trow(r))
    P("\n== Top threads by run-queue wait (time runnable but not running)")
    P(hdr)
    for r in sorted(rows, key=lambda r: -r["wait_ms"])[:25]:
        P(trow(r))
    P("\n== Top threads by wakeups (voluntary ctx switches/s)")
    P(hdr)
    for r in sorted(rows, key=lambda r: -r["vol_s"])[:25]:
        P(trow(r))

    agg = {}
    for r in rows:
        k = r["pid"]
        g = agg.setdefault(k, {"pid": k, "proc": r["proc"], "unit": r["unit"], "cpu_pct": 0, "wait_ms": 0, "run_ms": 0,
                               "slices": 0, "vol_s": 0, "invol_s": 0, "majflt": 0, "threads": 0})
        for f in ("cpu_pct", "wait_ms", "run_ms", "slices", "vol_s", "invol_s", "majflt"):
            g[f] += r[f]
        g["threads"] += 1
    for pid, g in agg.items():
        p0, p1 = pr0.get(pid), pr1.get(pid)
        g["write_kbs"] = round((p1["wb"] - (p0["wb"] if p0 and p0["start"] == p1["start"] and p0["wb"] is not None else 0)) / 1024 / DT, 1) \
            if p1 and p1["wb"] is not None else None
    P("\n== Top processes by CPU (all threads)")
    P(f"{'%core':>6} {'rqwait_ms':>9} {'wait/run':>8} {'vol/s':>7} {'inv/s':>7} {'majflt':>6} {'wKB/s':>7} {'thr':>4} {'pid':>7} {'process':16} unit")
    procs_sorted = sorted(agg.values(), key=lambda g: -g["cpu_pct"])
    for g in procs_sorted[:25]:
        wr = g["wait_ms"] / g["run_ms"] if g["run_ms"] else 0
        P(f"{g['cpu_pct']:6.2f} {g['wait_ms']:9.1f} {wr:8.2f} {g['vol_s']:7.1f} {g['invol_s']:7.1f} {g['majflt']:6} "
          f"{g['write_kbs'] if g['write_kbs'] is not None else '-':>7} {g['threads']:4} {g['pid']:7} {g['proc'][:16]:16} {g['unit'][:34]}")
    S["top_procs"] = [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in g.items()} for g in procs_sorted[:25]]
    tot_cpu = sum(g["cpu_pct"] for g in agg.values())
    S["attributed_cpu_pct_core"] = round(tot_cpu, 1)
    mf = sorted(agg.values(), key=lambda g: -g["majflt"])[:5]
    S["top_majflt"] = [(g["proc"], g["pid"], g["majflt"]) for g in mf if g["majflt"]]
    P(f"major faults top: {S['top_majflt']}")
    wr = sorted((g for g in agg.values() if g["write_kbs"]), key=lambda g: -g["write_kbs"])[:6]
    S["top_writers_kbs"] = [(g["proc"], g["pid"], g["write_kbs"]) for g in wr]
    P(f"disk writers (own processes only, /proc/pid/io): {S['top_writers_kbs']}")

    # ---- high-rate watched threads
    P(f"\n== Watched threads sampled every {a.tick_ms} ms (Δ per tick). 'stall' = run-queue wait inside one tick")
    P(f"{'name':34} {'run%':>6} {'wait%':>6} {'us/slc':>7} {'p50':>6} {'p99':>6} {'max':>6} {'>=2ms':>6} {'>=4ms':>6} {'>=8ms':>6} {'onE%':>5} {'E_MHz':>6} {'P_MHz':>6}")
    S["watch"] = {}
    fr = {round(t, 3): (e, p) for t, e, p in freq_series}
    for n in names:
        ser = series[n]
        if not ser:
            continue
        waits = [w / 1e6 for _, _, w, _, _, _ in ser]
        runs = sum(r for _, r, _, _, _, _ in ser)
        wsum = sum(w for _, _, w, _, _, _ in ser)
        sl = sum(s for _, _, _, s, _, _ in ser)
        active = [x for x in ser if x[1] > 0]
        onE = 100 * sum(1 for x in active if x[4] in E_CPUS) / len(active) if active else 0
        fE = [fr.get(x[0], (0, 0))[0] for x in active if x[4] in E_CPUS]
        fP = [fr.get(x[0], (0, 0))[1] for x in active if x[4] not in E_CPUS]
        span = ser[-1][0] - ser[0][0] + a.tick_ms / 1000 if len(ser) > 1 else 1
        row = {"run_pct": round(100 * runs / 1e9 / span, 2), "wait_pct": round(100 * wsum / 1e9 / span, 2),
               "us_per_slice": round(wsum / sl / 1e3, 1) if sl else 0,
               "tick_wait_ms_p50": round(pct(waits, 50), 2), "tick_wait_ms_p99": round(pct(waits, 99), 2),
               "tick_wait_ms_max": round(max(waits), 2),
               "ticks_wait_ge2ms": sum(1 for w in waits if w >= 2), "ticks_wait_ge4ms": sum(1 for w in waits if w >= 4),
               "ticks_wait_ge8ms": sum(1 for w in waits if w >= 8), "ticks": len(waits),
               "active_ticks_on_E_pct": round(onE, 1),
               "E_mhz_when_active": round(sum(fE) / len(fE)) if fE else 0,
               "P_mhz_when_active": round(sum(fP) / len(fP)) if fP else 0}
        S["watch"][n] = row
        P(f"{n[:34]:34} {row['run_pct']:6.2f} {row['wait_pct']:6.2f} {row['us_per_slice']:7.1f} {row['tick_wait_ms_p50']:6.2f} "
          f"{row['tick_wait_ms_p99']:6.2f} {row['tick_wait_ms_max']:6.2f} {row['ticks_wait_ge2ms']:6} {row['ticks_wait_ge4ms']:6} "
          f"{row['ticks_wait_ge8ms']:6} {row['active_ticks_on_E_pct']:5.0f} {row['E_mhz_when_active']:6} {row['P_mhz_when_active']:6}")
        with open(os.path.join(a.out, f"ticks-{n.replace('/', '_')}.csv"), "w") as f:
            f.write("t_s,run_ns,wait_ns,slices,cpu,state\n")
            for x in ser:
                f.write(",".join(str(v) for v in x) + "\n")
    # phase split for load runs
    if a.load and "niri-main" in series:
        ser = series["niri-main"]
        ph = {"before": (0, a.load_start), "load": (a.load_start + 1, a.load_start + a.load_secs),
              "after": (a.load_start + a.load_secs + 1, DT)}
        S["niri_phases"] = {}
        P("\nniri-main by phase:")
        for k, (lo, hi) in ph.items():
            sub = [x for x in ser if lo <= x[0] < hi]
            if not sub:
                continue
            w = [x[2] / 1e6 for x in sub]
            sl = sum(x[3] for x in sub)
            span = (sub[-1][0] - sub[0][0]) or 1
            act = [x for x in sub if x[1] > 0]
            r = {"ticks": len(sub), "wait_pct": round(100 * sum(x[2] for x in sub) / 1e9 / span, 2),
                 "us_per_slice": round(sum(x[2] for x in sub) / sl / 1e3, 1) if sl else 0,
                 "p99_ms": round(pct(w, 99), 2), "max_ms": round(max(w), 2),
                 "ge4ms": sum(1 for v in w if v >= 4), "onE_pct": round(100 * sum(1 for x in act if x[4] in E_CPUS) / len(act), 1) if act else 0}
            S["niri_phases"][k] = r
            P(f"  {k:7} " + "  ".join(f"{kk}={vv}" for kk, vv in r.items()))
    if psi_series:
        v = [x[1] for x in psi_series]
        S["psi_cpu_some_per_tick"] = {"p50": round(pct(v, 50), 1), "p99": round(pct(v, 99), 1), "max": round(max(v), 1),
                                      "ticks_ge50pct": sum(1 for x in v if x >= 50)}
        P(f"\nsystem PSI cpu.some per tick (% of tick): {S['psi_cpu_some_per_tick']}")
    if niri_cg_series:
        v = [x[2] for x in niri_cg_series]
        S["niri_cg_full_per_tick"] = {"p50": round(pct(v, 50), 1), "p99": round(pct(v, 99), 1), "max": round(max(v), 1),
                                      "ticks_ge10pct": sum(1 for x in v if x >= 10), "ticks_ge25pct": sum(1 for x in v if x >= 25)}
        P(f"niri.service cpu.pressure FULL per tick (% of tick niri fully stalled): {S['niri_cg_full_per_tick']}")
    if run_series:
        v = [x[1] for x in run_series]
        S["runnable_tasks"] = {"mean": round(sum(v) / len(v), 2), "p99": pct(v, 99), "max": max(v)}
        P(f"runnable tasks (/proc/loadavg, incl. probe): {S['runnable_tasks']}")
    if freq_series:
        e = [x[1] for x in freq_series]
        p = [x[2] for x in freq_series]
        S["cur_freq_sampled"] = {"E_mean": round(sum(e) / len(e)), "P_mean": round(sum(p) / len(p))}
    P(f"\nwatched: {', '.join(f'{n}={watch[n][1]}' for n in names)}")
    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(S, f, indent=1, default=str)
    with open(os.path.join(a.out, "report.txt"), "w") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
