#!/usr/bin/env python3
"""frame-sim.py - compositor-like 60 Hz task under background load, stdlib only.

Models what niri's main thread does: wake at every vblank (16.67 ms), do a few ms
of CPU work, sleep. Reports how late it starts (wakeup latency), how often the
work misses the next vblank, and where it ran (E- or P-cores). Touches nothing
outside its own processes: optional background workers (<= 3, bursty, nice 0)
and an optional util clamp on ITS OWN frame thread (same call as uclamp.py).

  frame-sim.py [--secs 20] [--work-ms 2] [--load 3] [--duty 30] [--uclamp-min 0]

Use it to A/B a scheduling change without touching the session, e.g. the
uclamp.min=512 idea from stage G1, then confirm on niri itself with perf-probe.py.
"""
import argparse
import ctypes
import os
import time

E_CPUS = {0, 1, 2, 3}


def set_uclamp_min(v):
    class A(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("policy", ctypes.c_uint32), ("flags", ctypes.c_uint64),
                    ("nice", ctypes.c_int32), ("prio", ctypes.c_uint32), ("rt", ctypes.c_uint64),
                    ("dl", ctypes.c_uint64), ("per", ctypes.c_uint64), ("umin", ctypes.c_uint32), ("umax", ctypes.c_uint32)]
    a = A(size=ctypes.sizeof(A), flags=0x08 | 0x10 | 0x20 | 0x40, umin=v, umax=1024)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.syscall(274, 0, ctypes.byref(a), 0) != 0:
        raise OSError(ctypes.get_errno(), "sched_setattr")


def worker(end, duty):
    with open("/proc/self/comm", "w") as f:
        f.write("frame-sim-load")
    period, x = 0.010, 0
    while time.monotonic() < end:
        b = time.monotonic() + period * duty / 100
        while time.monotonic() < b:
            for i in range(500):
                x += i * i
        time.sleep(period * (100 - duty) / 100)
    os._exit(0)


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q / 100 * (len(v) - 1))))] if v else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secs", type=float, default=20)
    ap.add_argument("--work-ms", type=float, default=2.0)
    ap.add_argument("--load", type=int, default=3)
    ap.add_argument("--duty", type=int, default=30)
    ap.add_argument("--uclamp-min", type=int, default=0)
    a = ap.parse_args()
    if a.load > 3 or a.secs > 30:
        raise SystemExit("limits: --load <= 3, --secs <= 30")
    t0 = time.monotonic() + 0.5
    end = t0 + a.secs
    kids = []
    for _ in range(a.load):
        pid = os.fork()
        if pid == 0:
            worker(end, a.duty)
        kids.append(pid)
    with open("/proc/self/comm", "w") as f:
        f.write("frame-sim")
    if a.uclamp_min:
        set_uclamp_min(a.uclamp_min)
    ss = lambda: [int(x) for x in open("/proc/thread-self/schedstat").read().split()]
    period = 1 / 60
    lat, miss, onE, n = [], 0, 0, 0
    s0 = ss()
    nxt = t0
    while True:
        nxt += period
        if nxt >= end:
            break
        d = nxt - time.monotonic()
        if d > 0:
            time.sleep(d)
        start = time.monotonic()
        lat.append((start - nxt) * 1000)
        b = start + a.work_ms / 1000
        x = 0
        while time.monotonic() < b:  # "render" a frame: fixed CPU time
            for i in range(200):
                x += i
        if time.monotonic() > nxt + period:
            miss += 1
        cpu = int(open("/proc/thread-self/stat").read().rsplit(")", 1)[1].split()[36])
        onE += cpu in E_CPUS
        n += 1
    s1 = ss()
    for k in kids:
        os.waitpid(k, 0)
    print(f"frame-sim: secs={a.secs} work={a.work_ms}ms load={a.load}x{a.duty}% uclamp_min={a.uclamp_min} frames={n}")
    print(f"  wake latency ms: p50={pct(lat, 50):.2f} p90={pct(lat, 90):.2f} p99={pct(lat, 99):.2f} max={max(lat):.2f}")
    print(f"  frames late (work ended after next vblank): {miss} ({100 * miss / n:.1f}%)")
    print(f"  ran on E-cores: {100 * onE / n:.0f}% of frames;  run-queue wait {(s1[1] - s0[1]) / 1e6:.0f} ms over {(s1[2] - s0[2])} slices")


if __name__ == "__main__":
    main()
