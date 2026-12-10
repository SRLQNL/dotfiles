#!/usr/bin/env python3
"""Analyse a `libinput record` YAML of the Apple SPI Trackpad (Python stdlib only).

    record-analyze.py REC.yml [--debug-log DEBUG.txt] [--touches] [--jumps N]

`libinput record` needs root (the owner runs it); this script does not. It replays the evdev
stream through a small re-implementation of the parts of libinput 1.32 that matter here
(evdev-mt-touchpad.c / evdev.h) and reports:

  * kernel frame timing: report rate, jitter, "bunched" (< 2 ms) and late frames — the kernel
    timestamp is taken when the SPI packet is processed, there is no MSC_TIMESTAMP;
  * per-frame finger steps in mm, a sensor-noise estimate (second differences of slow motion)
    and windows where the finger was (nearly) still;
  * tp_detect_jumps(): a frame is discarded when the per-touch step, normalised to 12 ms,
    exceeds 20 mm or grows by more than 7 mm from the previous frame;
  * tp_detect_wobbling(): when and why libinput switches the hysteresis on (x pattern
    {left, not-left, left} within 40 ms frames, one finger), plus the stale-centre nudge;
  * tp_motion_hysteresis()/evdev_hysteresis(): how much finger motion the elliptical dead zone
    (margin = resolution/4 = 24 units ~ 0.25 mm) eats, per speed bin, for one-finger pointer
    motion and for the two-finger scroll centroid; compared with "off" and with a 1-unit margin
    (what a plugin that sets fuzz=1 gives);
  * touch size against AttrTouchSizeRange=150:130 / AttrPalmSizeThreshold=1600 and the firmware
    palm flag (MT_TOOL_PALM), per touch;
  * with --debug-log: the deltas libinput really emitted (`libinput debug-events --verbose` of the
    same session) against the recorded finger path — validates the replay.

Model limits: no gesture state machine (scroll start threshold, direction lock), no thumb/palm
logic beyond MT_TOOL_PALM, no dwt. Times are seconds from the first recorded frame.
"""

import argparse
import importlib.util
import math
import os
import re
import statistics
import sys

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
ABS_MT_SLOT, ABS_MT_TOUCH_MAJOR, ABS_MT_TOUCH_MINOR = 47, 48, 49
ABS_MT_POSITION_X, ABS_MT_POSITION_Y, ABS_MT_TOOL_TYPE, ABS_MT_TRACKING_ID = 53, 54, 55, 57
MT_TOOL_PALM = 2
SIZE_HIGH, SIZE_LOW = 150, 130  # quirk AttrTouchSizeRange=150:130
PALM_SIZE = 1600  # quirk AttrPalmSizeThreshold
EVENT_RE = re.compile(r"\[\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\s*\]")
ABSINFO_RE = re.compile(r"^\s+(\d+):\s*\[\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\s*\]")
SPEED_BINS = [(0, 2), (2, 5), (5, 10), (10, 20), (20, 50), (50, 130), (130, 1e9)]


def pct(v, q):
    if not v:
        return float("nan")
    s = sorted(v)
    k = (len(s) - 1) * q
    f = math.floor(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def parse(path):
    absinfo = {}  # code -> (min, max, fuzz, flat, res)
    frames = []  # (time_us, [(type, code, value), ...])
    cur = []
    in_absinfo = in_events = False
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s == "events:":
                in_events = True
                continue
            if s.startswith("absinfo:"):
                in_absinfo = True
                continue
            if in_absinfo:
                m = ABSINFO_RE.match(line)
                if m:
                    absinfo[int(m.group(1))] = tuple(int(m.group(i)) for i in range(2, 7))
                    continue
                in_absinfo = False
            m = EVENT_RE.search(line)
            if not in_events or not m:
                continue
            sec, usec, typ, code, val = (int(x) for x in m.groups())
            if typ == EV_SYN and code == 0:
                frames.append((sec * 1_000_000 + usec, cur))
                cur = []
            else:
                cur.append((typ, code, val))
    return absinfo, frames


def evdev_hysteresis(inx, iny, cx, cy, a, b):
    """evdev.h evdev_hysteresis() of libinput 1.32, including the C double->int truncation."""
    dx, dy = inx - cx, iny - cy
    if not a or not b:
        return inx, iny
    nfd = math.sqrt(dx * dx / (a * a) + dy * dy / (b * b))
    if nfd < 1.0:
        return cx, cy
    md = math.sqrt(dx * dx + dy * dy) / nfd
    if dx:
        g = dy / dx
        lag_x = md / math.sqrt(g * g + 1)
        lag_y = math.sqrt(max(0.0, (md + lag_x) * (md - lag_x)))
    else:
        lag_x, lag_y = 0.0, md
    rx = inx - lag_x if dx >= 0 else inx + lag_x
    ry = iny - lag_y if dy >= 0 else iny + lag_y
    return int(rx), int(ry)


class TouchStats:
    """Statistics of one kernel touch (tracking id)."""

    def __init__(self, tid, t, x, y):
        self.id, self.t0, self.t1, self.x0, self.y0 = tid, t, t, x, y
        self.frames = self.palm_frames = self.max_major = 0
        self.path = self.out_path = 0.0
        self.nf_seen = set()


class Slot:
    """One kernel slot / libinput tp_touch. The hysteresis centre (cx, cy) is zero-filled like
    libinput's and survives across touches in the same slot, as in 1.32."""

    def __init__(self):
        self.id = -1
        self.x = self.y = self.major = self.minor = self.tool = 0
        self.cx = self.cy = 0
        self.st = None
        self.new_touch(0)

    def new_touch(self, t):
        self.down, self.hist, self.reset_next, self.xmh = False, 0, False, 0
        self.last_mm, self.wob_steps = 0.0, []
        self.px, self.py, self.pox, self.poy = self.x, self.y, self.x, self.y
        self.jx, self.jy, self.jt = self.x, self.y, t


# One touch in one frame: raw and libinput positions, deltas, whether libinput emits a delta.
FT_FIELDS = ("id", "x", "y", "ox", "oy", "rdx", "rdy", "odx", "ody", "hd", "down", "tool")


class FT(tuple):
    __slots__ = ()

    def __new__(cls, *a):
        return tuple.__new__(cls, a)


for _i, _n in enumerate(FT_FIELDS):
    setattr(FT, _n, property(lambda self, _i=_i: self[_i]))


def replay(frames, rx, ry, margin, mode):
    """Replay libinput's per-touch pipeline. mode: 'off' | 'on' (hysteresis on from the start,
    like a long-running compositor) | 'auto' (off until tp_detect_wobbling switches it on)."""
    slots = {}
    cur = 0
    nf_down = old_nf = 0
    enabled = mode == "on"
    wobble = None
    last_motion_t = 0
    recs, touches, jumps = [], {}, []
    for t, evs in frames:
        dirty, motion, began = set(), False, set()
        for typ, code, val in evs:
            if typ != EV_ABS:
                continue
            if code == ABS_MT_SLOT:
                cur = val
                continue
            s = slots.get(cur)
            if s is None:
                s = slots[cur] = Slot()
            dirty.add(cur)
            if code == ABS_MT_TRACKING_ID:
                if val >= 0:
                    began.add(cur)
                elif s.down:
                    s.down = False
                    nf_down -= 1
                s.id = val
            elif code == ABS_MT_POSITION_X:
                s.x, motion = val, True
            elif code == ABS_MT_POSITION_Y:
                s.y, motion = val, True
            elif code == ABS_MT_TOUCH_MAJOR:
                s.major = val
            elif code == ABS_MT_TOUCH_MINOR:
                s.minor = val
            elif code == ABS_MT_TOOL_TYPE:
                s.tool = val
        # tp_new_touch: hovering, history reset
        for k in began:
            s = slots[k]
            s.new_touch(t)
            s.st = touches[s.id] = TouchStats(s.id, t, s.x, s.y)
        # tp_unhover_size
        for k in dirty:
            s = slots[k]
            if s.id < 0:
                continue
            if not s.down:
                if (s.major > SIZE_HIGH and s.minor > SIZE_LOW) or (s.major > SIZE_LOW and s.minor > SIZE_HIGH):
                    s.down, s.hist, s.xmh = True, 0, 0
                    nf_down += 1
                    last_motion_t = t
            elif s.major < SIZE_LOW or s.minor < SIZE_LOW:
                s.down = False
                nf_down -= 1
        want_reset = nf_down != old_nf
        frame = {"t": t, "nf": nf_down, "touches": []}
        for k, s in slots.items():
            if s.id < 0 or s.st is None:
                continue
            st = s.st
            st.frames += 1
            st.max_major = max(st.max_major, s.major)
            st.nf_seen.add(nf_down)
            st.t1 = t
            if s.tool == MT_TOOL_PALM:
                st.palm_frames += 1
            if want_reset:
                s.hist, s.reset_next = 0, True
            elif s.reset_next:
                s.hist, s.reset_next = 0, False
            if k not in dirty:
                s.hist += 1
                frame["touches"].append(FT(s.id, s.x, s.y, s.pox, s.poy, 0, 0, 0, 0, s.hist > 1, s.down, s.tool))
                continue
            rawx, rawy = s.x, s.y
            # tp_detect_jumps (12 ms reference, 20 mm absolute / 7 mm relative)
            if s.hist > 0:
                dt = t - s.jt
                if 0 < dt <= 30_000:
                    mm = math.hypot((rawx - s.jx) / rx, (rawy - s.jy) / ry)
                    abs_mm = mm * 12_000 / dt
                    if abs_mm > 20 or abs_mm - s.last_mm > 7:
                        why = ("bunched timestamp" if dt < 2000 else
                               "big displacement (slot swap?)" if mm > 5 else "speed step")
                        jumps.append((t, s.id, dt / 1000, mm, abs_mm, abs_mm - s.last_mm, nf_down, why))
                        s.hist = 0
                    s.last_mm = abs_mm
            ox, oy = rawx, rawy
            # tp_detect_wobbling (1.32: runs only while the hysteresis is off)
            if (not enabled and mode == "auto" and nf_down == 1 and old_nf == 1 and s.down
                    and s.hist > 0):
                dx, dy = s.pox - rawx, s.poy - rawy
                dtime = t - last_motion_t
                if not motion:
                    s.xmh = 0
                else:
                    last_motion_t = t
                    if (dx == 0 and dy != 0) or dtime > 40_000:
                        s.xmh = 0
                    else:
                        s.wob_steps = (s.wob_steps + [(t, -dx, -dy, dtime)])[-3:]
                        s.xmh >>= 1
                        if dx > 0:
                            s.xmh |= 4
                            if s.xmh == 5:
                                enabled = True
                                wobble = {"t": t, "id": s.id, "age_ms": (t - st.t0) / 1000,
                                          "steps": list(s.wob_steps)}
            # tp_motion_hysteresis: the centre is only updated while enabled (stale otherwise)
            if enabled and margin:
                if s.hist > 0:
                    ox, oy = evdev_hysteresis(rawx, rawy, s.cx, s.cy, margin[0], margin[1])
                s.cx, s.cy = ox, oy
            s.hist += 1
            has_delta = s.hist > 1
            rdx, rdy = rawx - s.px, rawy - s.py
            odx, ody = ox - s.pox, oy - s.poy
            if has_delta:
                st.path += math.hypot(rdx / rx, rdy / ry)
                st.out_path += math.hypot(odx / rx, ody / ry)
            frame["touches"].append(FT(s.id, rawx, rawy, ox, oy, rdx, rdy, odx, ody, has_delta, s.down, s.tool))
            s.px, s.py, s.pox, s.poy = rawx, rawy, ox, oy
            s.jx, s.jy, s.jt = rawx, rawy, t
        old_nf = nf_down
        recs.append(frame)
    return recs, touches, jumps, wobble


def bin_of(v):
    for lo, hi in SPEED_BINS:
        if lo <= v < hi:
            return (lo, hi)
    return SPEED_BINS[-1]


def bin_name(b):
    lo, hi = b
    return f">{lo:g}" if hi >= 1e9 else f"{lo:g}-{hi:g}"


def motion_stats(recs, rx, ry, nfingers):
    """Per speed bin: [frames, finger path, libinput path, swallowed frames, lag sum, lag n]."""
    out = {b: [0, 0.0, 0.0, 0, 0.0, 0] for b in SPEED_BINS}
    prev_t = None
    for fr in recs:
        t = fr["t"]
        dt = (t - prev_t) / 1e6 if prev_t is not None else None
        prev_t = t
        downs = [x for x in fr["touches"] if x.down and x.hd]
        if fr["nf"] != nfingers or len(downs) != nfingers or not dt:
            continue
        if any(x.tool == MT_TOOL_PALM for x in downs):
            continue
        rdx = sum(x.rdx for x in downs) / nfingers
        rdy = sum(x.rdy for x in downs) / nfingers
        odx = sum(x.odx for x in downs) / nfingers
        ody = sum(x.ody for x in downs) / nfingers
        raw_mm = math.hypot(rdx / rx, rdy / ry)
        out_mm = math.hypot(odx / rx, ody / ry)
        b = bin_of(raw_mm / dt)
        o = out[b]
        o[0] += 1
        o[1] += raw_mm
        o[2] += out_mm
        if raw_mm > 0 and out_mm == 0:
            o[3] += 1
        o[4] += sum(math.hypot((x.x - x.ox) / rx, (x.y - x.oy) / ry) for x in downs) / nfingers
        o[5] += 1
    return out


def print_motion_table(title, base, scen, names):
    print(f"\n{title}")
    print("| finger speed mm/s | frames | finger path mm | " +
          " | ".join(f"{n}: path mm (lost %) / swallowed frames / lag mm" for n in names) + " |")
    print("|---|---|---|" + "---|" * len(names))
    for b in SPEED_BINS:
        n, raw = base[b][0], base[b][1]
        if not n:
            continue
        cells = []
        for sc in scen:
            o = sc[b]
            lost = (1 - o[2] / o[1]) * 100 if o[1] else 0.0
            lag = o[4] / o[5] if o[5] else 0.0
            cells.append(f"{o[2]:.1f} ({lost:+.0f}%) / {o[3]} / {lag:.3f}")
        print(f"| {bin_name(b)} | {n} | {raw:.1f} | " + " | ".join(cells) + " |")
    tot_raw = sum(base[b][1] for b in SPEED_BINS)
    tots = [sum(sc[b][2] for b in SPEED_BINS) for sc in scen]
    print(f"| all | {sum(base[b][0] for b in SPEED_BINS)} | {tot_raw:.1f} | " +
          " | ".join(f"{x:.1f} ({(1 - x / tot_raw) * 100 if tot_raw else 0:+.0f}%)" for x in tots) + " |")


def load_models():
    """analyze.py (same directory) holds the libinput/macOS curve models."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("tp_models", os.path.join(here, "analyze.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PROFILES = [  # name, accel profile, accel-speed, resolution scale (plugin RES_SCALE)
    ("0-baseline adaptive 0", "adaptive", 0.0, 1),
    ("1-mac adaptive -0.2", "adaptive", -0.2, 1),
    ("2-precise adaptive -0.3", "adaptive", -0.3, 1),
    ("2b-flat flat -0.5", "flat", -0.5, 1),
    ("3-fast adaptive -0.1", "adaptive", -0.1, 1),
    ("B plugin res/2 + adaptive -0.48", "adaptive", -0.48, 2),
]


def profile_travel(recs, rx, ry, models, scale):
    """Cursor travel (logical px) for the recorded one-finger motion per profile and per speed band,
    using the deltas libinput passes on in `recs` and the finger speed of each frame."""
    bands = [(0, 30), (30, 130), (130, 1e9)]
    out = {name: [0.0] * 3 for name, *_ in PROFILES}
    out["macOS 0.6875"] = [0.0] * 3
    out["macOS 1.0"] = [0.0] * 3
    finger = [0.0] * 3
    prev_t = None
    for fr in recs:
        t = fr["t"]
        dt = (t - prev_t) / 1e6 if prev_t is not None else None
        prev_t = t
        downs = [x for x in fr["touches"] if x.down and x.hd and x.tool != MT_TOOL_PALM]
        if fr["nf"] != 1 or len(downs) != 1 or not dt:
            continue
        x = downs[0]
        raw_mm = math.hypot(x.rdx / rx, x.rdy / ry)
        out_mm = math.hypot(x.odx / rx, x.ody / ry)
        v = raw_mm / dt
        bi = next(i for i, (lo, hi) in enumerate(bands) if lo <= v < hi)
        finger[bi] += raw_mm
        for name, prof, spd, k in PROFILES:
            out[name][bi] += out_mm * k * models.li_gain_px_per_mm(v * k, spd, prof)
        out["macOS 0.6875"][bi] += raw_mm * models.mac_gain_px_per_mm(v, 0.6875, scale=scale)
        out["macOS 1.0"][bi] += raw_mm * models.mac_gain_px_per_mm(v, 1.0, scale=scale)
    return bands, finger, out


def parse_debug_log(path):
    mot = re.compile(r"POINTER_MOTION\s+(?:\d+\s+)?\+([\d.]+)s\s+(-?[\d.]+)/\s*(-?[\d.]+)\s+"
                     r"\(\s*([+-]?[\d.]+)/\s*([+-]?[\d.]+)\)")
    scr = re.compile(r"POINTER_SCROLL_FINGER\s+(?:\d+\s+)?\+([\d.]+)s\s+vert\s+(-?[\d.]+)/\S+\s+"
                     r"horiz\s+(-?[\d.]+)/")
    ev_t = re.compile(r"\+([\d.]+)s")
    motions, scrolls, hyst_t, palm, pending_hyst = [], [], None, 0, False
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if "hysteresis enabled" in line:
                pending_hyst = True
                continue
            if "palm detected (tool-palm)" in line and "TOUCH_BEGIN" in line:
                palm += 1
            m = mot.search(line)
            if m:
                motions.append(tuple(float(x) for x in m.groups()))
            m2 = scr.search(line)
            if m2:
                scrolls.append(tuple(float(x) for x in m2.groups()))
            if pending_hyst:
                m3 = ev_t.search(line)
                if m3:
                    hyst_t, pending_hyst = float(m3.group(1)), False
    return motions, scrolls, hyst_t, palm


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("record")
    ap.add_argument("--debug-log", help="`libinput debug-events --verbose` output of the same session")
    ap.add_argument("--touches", action="store_true", help="list every touch")
    ap.add_argument("--profiles", action="store_true",
                    help="cursor travel of the recorded one-finger motion per profile vs. macOS (needs analyze.py)")
    ap.add_argument("--scale", type=float, default=1.75, help="output scale for the macOS model (default 1.75)")
    ap.add_argument("--jumps", type=int, default=25, help="list at most N detected jumps")
    args = ap.parse_args()

    absinfo, frames = parse(args.record)
    if not frames:
        print("no frames", file=sys.stderr)
        return 1
    ax, ay = absinfo.get(ABS_MT_POSITION_X), absinfo.get(ABS_MT_POSITION_Y)
    rx = (ax[4] if ax else 0) or 98
    ry = (ay[4] if ay else 0) or 97
    xmin, ymin = (ax[0] if ax else 0), (ay[0] if ay else 0)
    margin = (rx // 4, ry // 4)
    t0 = frames[0][0]
    print(f"# {args.record}: {len(frames)} frames, {(frames[-1][0] - t0) / 1e6:.1f} s, "
          f"resolution x={rx} y={ry} units/mm, hysteresis margin {margin[0]}x{margin[1]} units "
          f"= {margin[0] / rx:.3f}x{margin[1] / ry:.3f} mm")

    rec_off, touches, jumps, _ = replay(frames, rx, ry, None, "off")
    rec_auto, _, _, wobble = replay(frames, rx, ry, margin, "auto")
    rec_on, _, _, _ = replay(frames, rx, ry, margin, "on")
    rec_f1, _, _, _ = replay(frames, rx, ry, (1, 1), "on")

    # ---------------------------------------------------------------- timing
    print("\n## Frame timing (consecutive frames with at least one touch)")
    intervals, prev_t, prev_any = [], None, False
    for fr in rec_off:
        anyt = bool(fr["touches"])
        if anyt and prev_any:
            intervals.append((fr["t"] - prev_t) / 1000)
        prev_t, prev_any = fr["t"], anyt
    if intervals:
        med = statistics.median(intervals)
        print(f"intervals: {len(intervals)}, median {med:.2f} ms (~{1000 / med:.1f} Hz), p1 {pct(intervals, .01):.2f}, "
              f"p5 {pct(intervals, .05):.2f}, p95 {pct(intervals, .95):.2f}, p99 {pct(intervals, .99):.2f}, "
              f"max {max(intervals):.2f}; stdev {statistics.pstdev(intervals):.3f} ms")
        print(f"bunched (<2 ms): {sum(1 for x in intervals if x < 2)}, "
              f"late (>1.5x median): {sum(1 for x in intervals if x > 1.5 * med)}")

    # ---------------------------------------------------------------- steps / noise
    print("\n## Per-frame finger steps (one finger down, raw kernel data)")
    steps_slow, steps_fast, d2 = [], [], []
    track = {}
    for fr in rec_off:
        for x in fr["touches"]:
            if fr["nf"] == 1 and x.down and x.hd and x.tool != MT_TOOL_PALM:
                track.setdefault(x.id, []).append((fr["t"], x.x, x.y))
    for tid, pts in track.items():
        for i in range(1, len(pts)):
            dt = (pts[i][0] - pts[i - 1][0]) / 1e6
            if dt > 0.012:
                continue  # not consecutive frames (finger-count change, size end/begin)
            mm = math.hypot((pts[i][1] - pts[i - 1][1]) / rx, (pts[i][2] - pts[i - 1][2]) / ry)
            (steps_slow if mm / dt < 30 else steps_fast).append(mm)
            if i >= 2 and mm / dt < 20 and (pts[i][0] - pts[i - 2][0]) < 20_000:
                d2.append(pts[i][1] - 2 * pts[i - 1][1] + pts[i - 2][1])
                d2.append(pts[i][2] - 2 * pts[i - 1][2] + pts[i - 2][2])
    for name, v in (("speed < 30 mm/s", steps_slow), ("speed >= 30 mm/s", steps_fast)):
        if v:
            print(f"{name}: {len(v)} frames, step mm p10 {pct(v, .1):.3f}, median {statistics.median(v):.3f}, "
                  f"p90 {pct(v, .9):.3f}, max {max(v):.3f}; steps < margin ({margin[0] / rx:.2f} mm): "
                  f"{sum(1 for x in v if x < margin[0] / rx) / len(v) * 100:.0f}%")
    if d2:
        mad = statistics.median([abs(x - statistics.median(d2)) for x in d2])
        sigma = 1.4826 * mad / math.sqrt(6)
        print(f"sensor noise (upper bound, robust sigma of 2nd differences at < 20 mm/s): "
              f"{sigma:.2f} units = {sigma / rx * 1000:.0f} um; |2nd diff| <= 1 unit in "
              f"{sum(1 for x in d2 if abs(x) <= 1) / len(d2) * 100:.0f}% of samples")
    # still windows
    still = []
    allpts = {}
    for fr in rec_off:
        for x in fr["touches"]:
            allpts.setdefault(x.id, []).append((fr["t"], x.x, x.y))
    for tid, pts in allpts.items():
        i, n = 0, len(pts)
        while i < n:
            j = i
            while j + 1 < n and math.hypot((pts[j + 1][1] - pts[i][1]) / rx, (pts[j + 1][2] - pts[i][2]) / ry) <= 0.5:
                j += 1
            if (pts[j][0] - pts[i][0]) >= 400_000:
                xs = [p[1] for p in pts[i:j + 1]]
                ys = [p[2] for p in pts[i:j + 1]]
                still.append((pts[i][0], pts[j][0], tid, max(xs) - min(xs), max(ys) - min(ys)))
                i = j + 1
            else:
                i += 1
    print(f"windows >= 0.4 s with the finger inside a 0.5 mm circle: {len(still)}")
    for a, b, tid, px, py in still:
        print(f"  id={tid} {(a - t0) / 1e6:.2f}-{(b - t0) / 1e6:.2f} s: p2p {px / rx:.2f} x {py / ry:.2f} mm")
    if not any((b - a) >= 2_000_000 for a, b, *_ in still):
        print("  no >= 2 s hold in this recording: a still-finger jitter measurement needs a new take")

    # ---------------------------------------------------------------- jumps
    print("\n## libinput tp_detect_jumps() replay")
    print(f"jumps: {len(jumps)}")
    kinds = {}
    for j in jumps:
        kinds[j[-1]] = kinds.get(j[-1], 0) + 1
    for k, n in kinds.items():
        print(f"  {k}: {n}")
    for j in jumps[: args.jumps]:
        print(f"  t={(j[0] - t0) / 1e6:.3f}s id={j[1]} dt={j[2]:.2f}ms step={j[3]:.2f}mm "
              f"abs12={j[4]:.1f}mm rel={j[5]:.1f}mm fingers={j[6]} -> {j[7]}")

    # ---------------------------------------------------------------- wobble
    print("\n## Hysteresis switch-on (tp_detect_wobbling replay, libinput 1.32)")
    if wobble:
        print(f"wobbling detected at t={(wobble['t'] - t0) / 1e6:.3f}s, touch id {wobble['id']}, "
              f"{wobble['age_ms']:.0f} ms after the kernel touch-down")
        for (tt, dx, dy, dtime) in wobble["steps"]:
            print(f"  t={(tt - t0) / 1e6:.3f}s finger step x={dx:+d} y={dy:+d} units "
                  f"({dx / rx * 1000:+.0f}/{dy / ry * 1000:+.0f} um), {dtime / 1000:.1f} ms after previous motion")
        print("  -> an x reversal of a few units (tens of micrometres) within three frames is enough; from")
        print("     here on every touch passes through a 0.25 mm dead zone until the device is re-added")
        print("     (niri restart / re-login). 1.32 also starts from a stale centre (0,0) on that frame:")
        fr = next((f for f in rec_auto if f["t"] == wobble["t"]), None)
        if fr:
            for x in fr["touches"]:
                if x.id == wobble["id"]:
                    print(f"     finger moved {x.rdx:+d}/{x.rdy:+d} units, libinput emitted {x.odx:+d}/{x.ody:+d} "
                          f"(nudge {abs(x.odx - x.rdx) / rx:.2f}/{abs(x.ody - x.rdy) / ry:.2f} mm toward the "
                          f"zero-filled centre)")
    else:
        print("no wobbling pattern: hysteresis stays off (kernel fuzz is 0)")

    # ---------------------------------------------------------------- hysteresis cost
    names = ["1.32 now (margin 24 from start)", "plugin fuzz=1 (margin 1)"]
    base1 = motion_stats(rec_off, rx, ry, 1)
    print_motion_table("## What the hysteresis eats: one-finger pointer motion (device mm, before acceleration)",
                       base1, [motion_stats(rec_on, rx, ry, 1), motion_stats(rec_f1, rx, ry, 1)], names)
    print("lag = distance between finger and libinput's point while moving; lag/speed = extra delay "
          "(e.g. 0.25 mm at 5 mm/s = 50 ms). A direction reversal costs up to 2 x margin = 0.5 mm.")
    base2 = motion_stats(rec_off, rx, ry, 2)
    print_motion_table("## Two-finger scroll: mean finger motion (centroid) before libinput's scroll logic",
                       base2, [motion_stats(rec_on, rx, ry, 2), motion_stats(rec_f1, rx, ry, 2)], names)

    # per slow touch
    print("\n## Per touch (one finger, mean speed < 60 mm/s): finger path vs. what libinput passes on")
    on_touch = {}
    for fr in rec_on:
        for x in fr["touches"]:
            if x.hd and x.down and fr["nf"] == 1:
                a = on_touch.setdefault(x.id, [0.0, 0.0])
                a[0] += math.hypot(x.rdx / rx, x.rdy / ry)
                a[1] += math.hypot(x.odx / rx, x.ody / ry)
    for tid, s in sorted(touches.items(), key=lambda kv: kv[1].t0):
        dur = max((s.t1 - s.t0) / 1e6, 1e-3)
        a = on_touch.get(tid)
        if not a or a[0] == 0 or s.nf_seen - {0, 1}:
            continue
        if a[0] / dur >= 60:
            continue
        print(f"  id={tid} t={(s.t0 - t0) / 1e6:.2f}s {dur:.2f}s: finger {a[0]:.1f} mm, "
              f"with hysteresis {a[1]:.1f} mm ({(1 - a[1] / a[0]) * 100:.0f}% lost)")

    # ---------------------------------------------------------------- size / palm
    print("\n## Touch size and palm flags (quirk AttrTouchSizeRange=150:130, AttrPalmSizeThreshold=1600)")
    tl = sorted(touches.values(), key=lambda s: s.t0)
    pal = [s for s in tl if s.palm_frames or s.max_major > PALM_SIZE]
    print(f"touches: {len(tl)}; with MT_TOOL_PALM: {sum(1 for s in tl if s.palm_frames)}; "
          f"with major > {PALM_SIZE}: {sum(1 for s in tl if s.max_major > PALM_SIZE)}")
    for s in pal:
        dur = (s.t1 - s.t0) / 1e6
        print(f"  id={s.id} t={(s.t0 - t0) / 1e6:.2f}s dur={dur:.2f}s at x={(s.x0 - xmin) / rx:.1f} mm from the left "
              f"edge, y={(s.y0 - ymin) / ry:.1f} mm; max major {s.max_major}; palm frames {s.palm_frames}/{s.frames}; "
              f"path {s.path:.1f} mm; fingers down meanwhile {sorted(s.nf_seen)}")
    majors = [s.max_major for s in tl if not s.palm_frames]
    if majors:
        print(f"finger touches: max major median {statistics.median(majors):.0f}, max {max(majors)}")

    if args.touches:
        print("\n## All touches")
        for s in tl:
            dur = (s.t1 - s.t0) / 1e6
            print(f"  id={s.id} t={(s.t0 - t0) / 1e6:7.3f}s dur={dur:6.3f}s fingers={sorted(s.nf_seen)} "
                  f"path={s.path:6.1f}mm v={s.path / max(dur, 1e-3):6.1f}mm/s max_major={s.max_major} "
                  f"palm={s.palm_frames}")

    if args.profiles:
        models = load_models()
        print("\n## Recorded one-finger motion replayed through the profiles (logical px; hysteresis as in "
              "1.32 now / with the fuzz=1 plugin)")
        for label, recs in (("1.32 now", rec_on), ("fuzz=1 plugin", rec_f1)):
            bands, finger, out = profile_travel(recs, rx, ry, models, args.scale)
            mac = out["macOS 0.6875"]
            print(f"\n{label}: finger path " + ", ".join(
                f"{f:.0f} mm at {lo:g}-{hi:g} mm/s".replace("-1e+09", "+") for f, (lo, hi) in zip(finger, bands)))
            print("| profile | " + " | ".join(
                f"{lo:g}-{hi:g} mm/s: px (x macOS 0.6875)".replace("-1e+09", "+") for lo, hi in bands) + " |")
            print("|---|" + "---|" * len(bands))
            for name, vals in out.items():
                print(f"| {name} | " + " | ".join(
                    f"{v:.0f} ({v / m:.2f}x)" if m else "-" for v, m in zip(vals, mac)) + " |")

    # ---------------------------------------------------------------- debug log validation
    if args.debug_log:
        motions, scrolls, hyst_t, palm = parse_debug_log(args.debug_log)
        print(f"\n## libinput debug-events of the same session ({args.debug_log})")
        print(f"POINTER_MOTION {len(motions)}, POINTER_SCROLL_FINGER {len(scrolls)}, tool-palm touch begins {palm}, "
              f"'hysteresis enabled' before the event at +{hyst_t}s" if hyst_t else "no 'hysteresis enabled' line")
        if hyst_t and wobble:
            print(f"replay puts the switch-on at {(wobble['t'] - t0) / 1e6:.3f}s -> time bases agree "
                  f"(offset {(wobble['t'] - t0) / 1e6 - hyst_t:+.3f}s)")
        # one-finger motion until the first two-finger frame
        first2 = next(((fr["t"] - t0) / 1e6 for fr in rec_off if fr["nf"] >= 2), 1e9)
        um = sum(math.hypot(m[3], m[4]) for m in motions if m[0] < first2) / rx
        n_m = sum(1 for m in motions if m[0] < first2)
        lo = min((m[0] for m in motions), default=0)

        def path(recs, nf):
            p = q = 0.0
            for fr in recs:
                ts = (fr["t"] - t0) / 1e6
                if ts < lo or ts >= first2 or fr["nf"] != nf:
                    continue
                for x in fr["touches"]:
                    if x.hd and x.down and x.tool != MT_TOOL_PALM:
                        p += math.hypot(x.rdx / rx, x.rdy / ry)
                        q += math.hypot(x.odx / rx, x.ody / ry)
            return p, q
        fp, auto_p = path(rec_auto, 1)
        print(f"one-finger phase ({lo:.1f}-{first2:.1f}s): finger path {fp:.1f} mm; libinput's unaccelerated "
              f"motion {um:.1f} mm in {n_m} events ({(1 - um / fp) * 100 if fp else 0:.0f}% less); replay "
              f"with hysteresis {auto_p:.1f} mm ({(1 - auto_p / fp) * 100 if fp else 0:.0f}% less)")
        sv = sum(abs(s[1]) + abs(s[2]) for s in scrolls)
        p2 = 0.0
        for fr in rec_off:
            downs = [x for x in fr["touches"] if x.down and x.hd]
            if fr["nf"] == 2 and len(downs) == 2:
                p2 += math.hypot(sum(x.rdx for x in downs) / 2 / rx, sum(x.rdy for x in downs) / 2 / ry)
        if p2:
            print(f"two-finger phase: centroid path {p2:.1f} mm; scroll emitted {sv:.0f} units -> "
                  f"{sv / p2:.2f} units per finger mm (model without hysteresis: 10.52; niri multiplies by "
                  f"scroll-factor)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
