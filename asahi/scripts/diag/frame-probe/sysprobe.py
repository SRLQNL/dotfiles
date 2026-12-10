#!/usr/bin/env python3
"""System-side companion to frame-probe (stdlib only, no root).

    sysprobe.py [--duration S] [--out FILE.csv] [--label TEXT]

Samples once per second (and niri's CPU placement 50x per second):
  * niri CPU time (utime+stime) and its main thread's schedstat: run time, run-queue
    wait time (time runnable but not running = scheduling latency), number of slices,
    voluntary/involuntary context switches;
  * which CPU niri's main thread sits on (E-cores 0-3 / P-cores 4-7 on M1);
  * GPU and DCP mailbox interrupts (206408000.mbox = AGX firmware, 231c08000.mbox = DCP);
    DCP messages per second track presented frames (~3 per swap, see the report);
  * SMC power sensors (Total System Power, Heatpipe Power) and cpufreq of both clusters;
  * CPU pressure (PSI) of the whole system and of niri.service.
Prints a summary at the end; the CSV has the per-second rows.
"""
import argparse
import glob
import os
import subprocess
import sys
import time

GPU_IRQ = "206408000.mbox-recv"
DCP_IRQ = "231c08000.mbox-recv"


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def niri_pid():
    try:
        out = subprocess.run(["pgrep", "-x", "niri"], capture_output=True, text=True).stdout.split()
        return int(out[0]) if out else None
    except (OSError, ValueError):
        return None


def irqs():
    res = {}
    for line in read("/proc/interrupts").splitlines():
        for name in (GPU_IRQ, DCP_IRQ):
            if line.rstrip().endswith(name):
                parts = line.split()
                res[name] = sum(int(x) for x in parts[1:] if x.isdigit())
    return res


def stat_fields(path):
    s = read(path)
    if not s:
        return None
    return s[s.rfind(")") + 2:].split()  # fields from #3 (state) on


def hwmon_power():
    res = {}
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        if read(os.path.join(d, "name")).strip() != "macsmc_hwmon":
            continue
        for lab in glob.glob(os.path.join(d, "power*_label")):
            name = read(lab).strip()
            val = read(lab.replace("_label", "_input")).strip()
            if val:
                res[name] = int(val) / 1e6
    return res


def psi_total(path):
    for line in read(path).splitlines():
        if line.startswith("some"):
            return int(line.split("total=")[1])
    return 0


def sample(pid):
    s = {"t": time.monotonic()}
    st = stat_fields(f"/proc/{pid}/stat")
    if st:
        s["niri_cpu_ticks"] = int(st[11]) + int(st[12])
    ss = read(f"/proc/{pid}/task/{pid}/schedstat").split()
    if len(ss) == 3:
        s["main_run_ns"], s["main_wait_ns"], s["main_slices"] = map(int, ss)
    for line in read(f"/proc/{pid}/task/{pid}/status").splitlines():
        if line.startswith("voluntary_ctxt_switches"):
            s["main_vcsw"] = int(line.split()[1])
        elif line.startswith("nonvoluntary_ctxt_switches"):
            s["main_ivcsw"] = int(line.split()[1])
    ir = irqs()
    s["gpu_irq"] = ir.get(GPU_IRQ, 0)
    s["dcp_irq"] = ir.get(DCP_IRQ, 0)
    pw = hwmon_power()
    s["sys_power_w"] = pw.get("Total System Power", float("nan"))
    s["heatpipe_w"] = pw.get("Heatpipe Power", float("nan"))
    s["freq_e_mhz"] = int(read("/sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq", "0") or 0) // 1000
    s["freq_p_mhz"] = int(read("/sys/devices/system/cpu/cpufreq/policy4/scaling_cur_freq", "0") or 0) // 1000
    s["psi_cpu_us"] = psi_total("/proc/pressure/cpu")
    cg = read(f"/proc/{pid}/cgroup").strip().split("::")[-1]
    s["psi_niri_us"] = psi_total(f"/sys/fs/cgroup{cg}/cpu.pressure") if cg else 0
    return s


DELTA_KEYS = ["niri_cpu_ticks", "main_run_ns", "main_wait_ns", "main_slices", "main_vcsw",
              "main_ivcsw", "gpu_irq", "dcp_irq", "psi_cpu_us", "psi_niri_us"]
LEVEL_KEYS = ["sys_power_w", "heatpipe_w", "freq_e_mhz", "freq_p_mhz"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--duration", type=float, default=10.0)
    ap.add_argument("--out", default="sysprobe.csv")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    pid = niri_pid()
    if not pid:
        sys.exit("sysprobe: niri is not running")
    clk = os.sysconf("SC_CLK_TCK")
    cpu_hist = [0] * os.cpu_count()
    rows = []
    prev = sample(pid)
    t_start = prev["t"]
    t_end = t_start + a.duration
    next_tick = prev["t"] + 1.0
    while time.monotonic() < t_end:
        st = stat_fields(f"/proc/{pid}/task/{pid}/stat")
        if st:
            cpu_hist[int(st[36])] += 1  # field 39 "processor"
        now = time.monotonic()
        if now >= next_tick:
            cur = sample(pid)
            dt = cur["t"] - prev["t"]
            row = {"t": round(cur["t"] - t_start, 3)}
            for k in DELTA_KEYS:
                row[k + "_per_s"] = (cur.get(k, 0) - prev.get(k, 0)) / dt
            for k in LEVEL_KEYS:
                row[k] = cur.get(k)
            rows.append(row)
            prev = cur
            next_tick += 1.0
        time.sleep(0.02)

    keys = ["t"] + [k + "_per_s" for k in DELTA_KEYS] + LEVEL_KEYS
    with open(a.out, "w") as f:
        f.write(f"# sysprobe label={a.label} niri_pid={pid} clk_tck={clk}\n")
        f.write(",".join(keys) + "\n")
        for r in rows:
            f.write(",".join(f"{r[k]:.4f}" if isinstance(r[k], float) else str(r[k]) for k in keys) + "\n")
    if not rows:
        print("sysprobe: no samples")
        return

    def avg(k):
        v = [r[k] for r in rows if r[k] is not None]
        return sum(v) / len(v) if v else float("nan")

    def mx(k):
        return max(r[k] for r in rows)

    slices = avg("main_slices_per_s")
    total_cpu_samples = sum(cpu_hist) or 1
    e_share = 100.0 * sum(cpu_hist[:4]) / total_cpu_samples
    print(f"sysprobe {a.label} ({len(rows)} s, niri pid {pid}) -> {a.out}")
    print(f"  niri CPU: {100 * avg('niri_cpu_ticks_per_s') / clk:.1f} % of a core (max {100 * mx('niri_cpu_ticks_per_s') / clk:.0f} %)")
    print(f"  niri main thread: run {avg('main_run_ns_per_s') / 1e6:.1f} ms/s, run-queue wait "
          f"{avg('main_wait_ns_per_s') / 1e6:.2f} ms/s (max {mx('main_wait_ns_per_s') / 1e6:.2f}), "
          f"{slices:.0f} slices/s, avg wait/slice {avg('main_wait_ns_per_s') / 1e3 / max(slices, 1e-9):.0f} us, "
          f"involuntary switches {avg('main_ivcsw_per_s'):.0f}/s of {avg('main_vcsw_per_s') + avg('main_ivcsw_per_s'):.0f}/s")
    print(f"  niri main thread on E-cores {e_share:.0f} % of samples (cpu histogram {cpu_hist})")
    print(f"  GPU mbox irq {avg('gpu_irq_per_s'):.0f}/s, DCP mbox irq {avg('dcp_irq_per_s'):.0f}/s")
    print(f"  CPU PSI some: system {avg('psi_cpu_us_per_s') / 1e4:.2f} %, niri.service {avg('psi_niri_us_per_s') / 1e4:.2f} %")
    print(f"  power: system {avg('sys_power_w'):.2f} W, heatpipe {avg('heatpipe_w'):.2f} W; "
          f"freq E {avg('freq_e_mhz'):.0f} MHz, P {avg('freq_p_mhz'):.0f} MHz (instantaneous samples)")


if __name__ == "__main__":
    main()
