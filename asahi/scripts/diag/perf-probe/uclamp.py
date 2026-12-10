#!/usr/bin/env python3
"""uclamp.py - show or set per-thread utilization clamps (sched_setattr), stdlib only.

For the stage G2 A/B experiment "keep niri's main thread off the E-cores".
Needs no root: the kernel lets a user set util clamps on threads of the same
user (the value is then bounded by the thread's cgroup and by
/proc/sys/kernel/sched_util_clamp_min). Nothing is persistent: the clamp
disappears when the thread exits (e.g. niri restart, re-login).

  uclamp.py show TID...            print uclamp lines from /proc/TID/sched
  uclamp.py set TID MIN [MAX]      MIN/MAX in 0..1024 (1024 = biggest core at max freq)
  uclamp.py reset TID              back to the system default (no clamp)

Examples (G2, only with the owner's consent):
  uclamp.py set $(pgrep -x niri) 512     # > E-core capacity 493 -> EAS prefers P-cores
  uclamp.py set $(pgrep -x niri) 300     # stays on E, but schedutil raises E frequency
  uclamp.py reset $(pgrep -x niri)       # rollback
Verify: 'effective uclamp.min' in /proc/<pid>/sched; perf-probe.py 'onE%' column.
"""
import ctypes
import os
import sys

NR_SCHED_SETATTR = {"aarch64": 274, "x86_64": 314}.get(os.uname().machine)
SCHED_FLAG_KEEP_POLICY = 0x08
SCHED_FLAG_KEEP_PARAMS = 0x10
SCHED_FLAG_UTIL_CLAMP_MIN = 0x20
SCHED_FLAG_UTIL_CLAMP_MAX = 0x40


class SchedAttr(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("sched_policy", ctypes.c_uint32),
                ("sched_flags", ctypes.c_uint64), ("sched_nice", ctypes.c_int32),
                ("sched_priority", ctypes.c_uint32), ("sched_runtime", ctypes.c_uint64),
                ("sched_deadline", ctypes.c_uint64), ("sched_period", ctypes.c_uint64),
                ("sched_util_min", ctypes.c_uint32), ("sched_util_max", ctypes.c_uint32)]


def show(tid):
    try:
        with open(f"/proc/{tid}/sched") as f:
            lines = [l.rstrip() for l in f if "uclamp" in l or l.startswith(("policy", "prio "))]
        comm = open(f"/proc/{tid}/comm").read().strip()
    except OSError as e:
        print(f"{tid}: {e}")
        return
    print(f"== {tid} ({comm})")
    for l in lines:
        print("  " + l)


def setattr_(tid, umin, umax):
    if NR_SCHED_SETATTR is None:
        sys.exit("unsupported architecture")
    a = SchedAttr()
    a.size = ctypes.sizeof(SchedAttr)
    a.sched_flags = SCHED_FLAG_KEEP_POLICY | SCHED_FLAG_KEEP_PARAMS | SCHED_FLAG_UTIL_CLAMP_MIN | SCHED_FLAG_UTIL_CLAMP_MAX
    a.sched_util_min = umin & 0xFFFFFFFF  # 0xFFFFFFFF (-1) = reset to default
    a.sched_util_max = umax & 0xFFFFFFFF
    libc = ctypes.CDLL(None, use_errno=True)
    r = libc.syscall(NR_SCHED_SETATTR, ctypes.c_int(tid), ctypes.byref(a), ctypes.c_uint(0))
    if r != 0:
        e = ctypes.get_errno()
        sys.exit(f"sched_setattr({tid}) failed: {os.strerror(e)}")


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("show", "set", "reset"):
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "show":
        for t in sys.argv[2:]:
            show(int(t))
    elif cmd == "set":
        tid, umin = int(sys.argv[2]), int(sys.argv[3])
        umax = int(sys.argv[4]) if len(sys.argv) > 4 else 1024
        if not (0 <= umin <= umax <= 1024):
            sys.exit("need 0 <= MIN <= MAX <= 1024")
        setattr_(tid, umin, umax)
        show(tid)
    else:
        tid = int(sys.argv[2])
        setattr_(tid, -1, -1)
        show(tid)


if __name__ == "__main__":
    main()
