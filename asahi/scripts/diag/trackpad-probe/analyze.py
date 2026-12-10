#!/usr/bin/env python3
"""Analyse a trackpad-probe CSV (Python stdlib only).

    analyze.py FILE.csv [--res UNITS_PER_MM] [--accel-speed S] [--profile adaptive|flat]
                        [--scale 1.75] [--markdown]
    analyze.py --model [--scale 1.75] [--markdown]     # print the model curves only

What it reports
  * event rate: intervals between relative-motion events inside a stroke (median, p5/p95,
    jitter, share of late/bunched events) and compositor->client latency;
  * the real gain curve of libinput + niri: accelerated vs unaccelerated deltas from
    zwp_relative_pointer_v1, binned by finger speed (mm/s), next to the libinput model for
    the configured accel-speed and a macOS reference curve;
  * scrolling: per-event value distribution, sequence length, start/stop, jumps, axis leakage;
  * gestures that reached the client (pinch/hold; niri consumes 3/4-finger swipes).

Units
  dx_unaccel from libinput is in raw touchpad units (x-axis resolution). The touchpad
  resolution (units/mm) is estimated from the plateau of the adaptive curve unless --res is
  given. Pointer deltas are niri logical pixels; "screen mm" uses the panel pitch below.
"""

import argparse
import csv
import glob
import math
import os
import re
import statistics
import sys

# MacBook Pro 13" M1 panel: 2560 px over 286 mm (niri reports physical_size 286x179).
PANEL_MM_PER_PX = 286.0 / 2560.0
# libinput 1.32 constants (src/filter-touchpad.c, filter-touchpad-flat.c).
TP_MAGIC_SLOWDOWN = 0.2968
BASELINE = 0.9
UNITS_PER_MM_1000DPI = 1000.0 / 25.4  # libinput normalises to 1000 dpi = 39.37 units/mm
# macOS: one "point" on the 13" default ("looks like 1440x900") is 2560/1440 physical px.
MAC_PHYS_PX_PER_POINT = 2560.0 / 1440.0

SPEED_BINS = [0, 2, 5, 7, 15, 30, 60, 100, 130, 200, 300, 450, 700, 1e9]


# ---------------------------------------------------------------- models

def li_speed_factor(s):
    return (s + 1.0) ** 2.38 * 0.95 + 0.05


def li_adaptive_factor(v_mm_s, threshold=130.0):
    """touchpad_accel_profile_linear() without the speed factor and magic slowdown."""
    if v_mm_s < 7.0:
        return min(BASELINE, 0.1 * v_mm_s + 0.3)
    if v_mm_s < threshold:
        return BASELINE
    v = min(v_mm_s, threshold * 4.0)
    return 0.0025 * (v / threshold) * (v - threshold) + BASELINE


def li_gain_px_per_mm(v_mm_s, speed=0.0, profile="adaptive"):
    """Steady-state pointer gain of libinput 1.32 for touchpads, logical px per finger mm."""
    if profile == "flat":
        return TP_MAGIC_SLOWDOWN * max(0.005, 1.0 + speed) * UNITS_PER_MM_1000DPI
    return li_adaptive_factor(v_mm_s) * li_speed_factor(speed) * TP_MAGIC_SLOWDOWN * UNITS_PER_MM_1000DPI


def li_scroll_px_per_mm(speed=0.0, profile="adaptive"):
    """2-finger scroll and niri's 3/4-finger gesture deltas (constant filter)."""
    if profile == "flat":
        return TP_MAGIC_SLOWDOWN * max(0.005, 1.0 + speed) * UNITS_PER_MM_1000DPI
    return BASELINE * TP_MAGIC_SLOWDOWN * UNITS_PER_MM_1000DPI


# HIDAccelCurves for Apple trackpads as reconstructed by community projects
# (index, GainLinear, GainParabolic, GainCubic, TangentSpeedLinear, TangentSpeedParabolicRoot).
MAC_CURVES = [
    (0.0, 1.00, 0.00, 0.00, 7.4, 21),
    (0.125, 0.99, 0.50, 0.08, 7.3, 20),
    (0.5, 0.98, 0.66, 0.10, 7.2, 19),
    (0.6875, 0.96, 0.83, 0.12, 7.1, 18),
    (0.875, 0.94, 1.00, 0.15, 7.0, 17),
    (1.0, 0.92, 1.15, 0.18, 7.0, 16),
    (1.5, 0.89, 1.30, 0.21, 7.0, 15),
    (2.0, 0.86, 1.45, 0.24, 7.0, 14),
    (2.5, 0.83, 1.66, 0.28, 7.0, 13),
    (3.0, 1.00, 1.88, 0.36, 7.0, 12),
]


def mac_params(tracking):
    lo = MAC_CURVES[0]
    for c in MAC_CURVES:
        if c[0] <= tracking:
            lo = c
    hi = next((c for c in MAC_CURVES if c[0] > lo[0]), lo)
    r = 0.0 if hi[0] == lo[0] else (tracking - lo[0]) / (hi[0] - lo[0])
    return [lo[i] + (hi[i] - lo[i]) * r for i in range(1, 6)]


def mac_f(x, p):
    lin, par, cub, t1, t2 = p

    def f1(v):
        return lin * v + (par * v) ** 2 + (cub * v) ** 3

    if x <= t1:
        return f1(x)
    m0 = lin + 2 * t1 * par ** 2 + 3 * t1 ** 2 * cub ** 3
    b0 = f1(t1) - m0 * t1
    if x <= t2:
        return m0 * x + b0
    y1 = m0 * t2 + b0
    m1 = 2 * y1 * m0
    b1 = y1 ** 2 - m1 * t2
    return math.sqrt(m1 * x + b1)


def mac_gain_px_per_mm(v_mm_s, tracking=0.6875, rate_hz=123.4, scale=1.75):
    """macOS steady-state gain converted to niri logical px per finger mm.

    T(v) = (96 r / 67) f(67 v / r) points/s, v in inch/s, r = event rate (IOHIDFamily,
    kCursorScale 96/67, FRAME_RATE 67). Points are converted to niri logical pixels via the
    physical pixel size of a macOS point on this panel.
    """
    v_mm_s = max(v_mm_s, 1e-6)
    v_in = v_mm_s / 25.4
    pts_s = (96.0 * rate_hz / 67.0) * mac_f(67.0 * v_in / rate_hz, mac_params(tracking))
    return pts_s / v_mm_s * MAC_PHYS_PX_PER_POINT / scale


def screen_mm(px_per_mm, scale):
    return px_per_mm * scale * PANEL_MM_PER_PX


# ---------------------------------------------------------------- helpers

def pct(values, q):
    if not values:
        return float("nan")
    s = sorted(values)
    k = (len(s) - 1) * q
    f = math.floor(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def fmt(x, nd=2):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "-"
    return f"{x:.{nd}f}"


def table(headers, rows, markdown):
    if markdown:
        out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
        out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
        return "\n".join(out)
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(h)
              for i, h in enumerate(headers)]
    line = "  ".join(str(h).rjust(w) for h, w in zip(headers, widths))
    out = [line, "  ".join("-" * w for w in widths)]
    out += ["  ".join(str(c).rjust(w) for c, w in zip(r, widths)) for r in rows]
    return "\n".join(out)


def read_niri_touchpad():
    """Best-effort read of accel-speed/accel-profile/scroll-factor from ~/.config/niri/*.kdl."""
    found = {}
    for path in sorted(glob.glob(os.path.expanduser("~/.config/niri/*.kdl"))):
        try:
            text = open(path, encoding="utf-8").read()
        except OSError:
            continue
        text = re.sub(r"//[^\n]*", "", text)
        m = re.search(r"\btouchpad\s*\{(.*?)\n\s*\}", text, re.S)
        if not m:
            continue
        body = m.group(1)
        for key in ("accel-speed", "accel-profile", "scroll-factor"):
            km = re.search(rf"^\s*{key}\s+([^\n;]+)", body, re.M)
            if km:
                found[key] = km.group(1).strip().strip('"')
    return found


# ---------------------------------------------------------------- model printout

def print_model(scale, markdown):
    speeds = [1, 3, 5, 7, 10, 20, 40, 70, 100, 130, 150, 200, 300, 400, 520, 700]
    li_speeds = [-0.5, -0.3, -0.2, 0.0, 0.2, 0.5]
    headers = ["finger mm/s"] + [f"li adapt {s:+.1f}" for s in li_speeds] + \
              ["li flat 0", "mac 0.6875", "mac 1.0"]
    rows = []
    for v in speeds:
        r = [v] + [fmt(li_gain_px_per_mm(v, s)) for s in li_speeds]
        r += [fmt(li_gain_px_per_mm(v, 0.0, "flat")),
              fmt(mac_gain_px_per_mm(v, 0.6875, scale=scale)),
              fmt(mac_gain_px_per_mm(v, 1.0, scale=scale))]
        rows.append(r)
    print(f"Pointer gain, niri logical px per mm of finger travel (output scale {scale}):")
    print(table(headers, rows, markdown))
    print()
    print(f"Same in screen mm per finger mm (1 logical px = {scale} phys px x "
          f"{PANEL_MM_PER_PX:.4f} mm):")
    rows2 = []
    for v in speeds:
        r = [v] + [fmt(screen_mm(li_gain_px_per_mm(v, s), scale)) for s in li_speeds]
        r += [fmt(screen_mm(li_gain_px_per_mm(v, 0.0, "flat"), scale)),
              fmt(screen_mm(mac_gain_px_per_mm(v, 0.6875, scale=scale), scale)),
              fmt(screen_mm(mac_gain_px_per_mm(v, 1.0, scale=scale), scale))]
        rows2.append(r)
    print(table(headers, rows2, markdown))
    print()
    print(f"2-finger scroll / niri gesture deltas: adaptive {li_scroll_px_per_mm():.2f} px/mm "
          f"(independent of accel-speed); flat {li_scroll_px_per_mm(0, 'flat'):.2f}*(1+s) px/mm")


# ---------------------------------------------------------------- CSV analysis

def load(path):
    meta, rows = [], []
    with open(path, newline="", encoding="utf-8") as fh:
        lines = []
        for line in fh:
            if line.startswith("#"):
                meta.append(line[1:].strip())
            else:
                lines.append(line)
    for r in csv.DictReader(lines):
        try:
            r["recv_us"] = int(r["recv_us"])
            r["t"] = int(r["t"])
        except (ValueError, TypeError):
            continue
        for k in "abcde":
            r[k] = float(r[k]) if r.get(k) not in (None, "") else None
        rows.append(r)
    return meta, rows


def analyse(path, args):
    meta, rows = load(path)
    md = args.markdown
    cfg = read_niri_touchpad()
    accel_speed = args.accel_speed
    if accel_speed is None:
        try:
            accel_speed = float(cfg.get("accel-speed", "0"))
        except ValueError:
            accel_speed = 0.0
    profile = args.profile or cfg.get("accel-profile", "adaptive")
    print(f"# trackpad-probe analysis: {path}")
    print(f"events: {len(rows)}; niri touchpad config read: {cfg or '{} (defaults)'}; "
          f"model assumes profile={profile} accel-speed={accel_speed}")
    print()

    rel = [r for r in rows if r["event"] == "rel"]
    # ---- strokes and intervals
    strokes, cur = [], []
    for r in rel:
        if cur and r["t"] - cur[-1]["t"] > 100_000:
            strokes.append(cur)
            cur = []
        cur.append(r)
    if cur:
        strokes.append(cur)

    samples = []  # (dt_us, du_units, dpx, latency_us)
    for s in strokes:
        for prev, r in zip(s, s[1:]):
            dt = r["t"] - prev["t"]
            if dt <= 0:
                continue
            du = math.hypot(r["c"], r["d"])
            dp = math.hypot(r["a"], r["b"])
            samples.append((dt, du, dp, r["recv_us"] - r["t"]))

    print("## Relative motion (one-finger pointer)")
    if not samples:
        print("no relative-motion samples (move one finger over the window)\n")
    else:
        dts = [s[0] / 1000.0 for s in samples]
        med = statistics.median(dts)
        late = sum(1 for d in dts if d > 1.5 * med) / len(dts)
        bunch = sum(1 for d in dts if d < 0.5 * med) / len(dts)
        print(f"strokes: {len(strokes)}, intervals: {len(dts)}")
        print(f"interval ms: median {fmt(med)} (≈{fmt(1000 / med, 1)} Hz), p5 {fmt(pct(dts, .05))}, "
              f"p95 {fmt(pct(dts, .95))}, p99 {fmt(pct(dts, .99))}, stdev {fmt(statistics.pstdev(dts))}")
        print(f"late (>1.5x median): {late * 100:.1f}%  bunched (<0.5x median): {bunch * 100:.1f}%")
        lat = [s[3] / 1000.0 for s in samples]
        print(f"compositor->client latency ms (recv - libinput time): median {fmt(pct(lat, .5))}, "
              f"p95 {fmt(pct(lat, .95))}, p99 {fmt(pct(lat, .99))}, max {fmt(max(lat))}")

        ratios = [s[2] / s[1] for s in samples if s[1] > 0]
        res = args.res
        if res is None and ratios:
            # Densest 1%-wide log bin of px-per-unit = the plateau (adaptive) or the constant (flat).
            bins = {}
            for x in ratios:
                b = round(math.log(x) / 0.01)
                bins[b] = bins.get(b, 0) + 1
            best = max(bins, key=lambda b: bins[b] + bins.get(b - 1, 0) + bins.get(b + 1, 0))
            centre = math.exp(best * 0.01)
            near = [x for x in ratios if abs(x / centre - 1) < 0.02]
            plateau = statistics.median(near)
            plateau_px_mm = li_gain_px_per_mm(50.0, accel_speed, profile)
            res = plateau_px_mm / plateau
            share = len(near) / len(ratios)
            print(f"estimated resolution: {res:.1f} units/mm (plateau ratio {plateau:.4f} px/unit, "
                  f"{share * 100:.0f}% of samples on it); override with --res")
            if not 40 <= res <= 250:
                print("  WARNING: implausible resolution, the model assumptions do not match "
                      "(different accel settings?) — pass --res / --accel-speed")
        print()
        rows_out = []
        for lo, hi in zip(SPEED_BINS, SPEED_BINS[1:]):
            g = [s[2] / s[1] * res for s in samples
                 if s[1] > 0 and lo <= s[1] / res / (s[0] / 1e6) < hi]
            if not g:
                continue
            mid = (lo + hi) / 2 if hi < 1e8 else lo * 1.2
            rows_out.append([f"{lo:g}-{hi:g}" if hi < 1e8 else f">{lo:g}", len(g),
                             fmt(statistics.median(g)), fmt(pct(g, .1)), fmt(pct(g, .9)),
                             fmt(li_gain_px_per_mm(mid, accel_speed, profile)),
                             fmt(mac_gain_px_per_mm(mid, args.mac_tracking, scale=args.scale)),
                             fmt(screen_mm(statistics.median(g), args.scale)),
                             ])
        print("Measured gain by finger speed (px = niri logical px):")
        print(table(["finger mm/s", "n", "px/mm med", "p10", "p90", "libinput model",
                     f"macOS {args.mac_tracking}", "screen mm/mm"], rows_out, md))
        print()
        # Speed noise: relative change of finger speed between consecutive events.
        noise = []
        for s in strokes:
            sp = []
            for prev, r in zip(s, s[1:]):
                dt = r["t"] - prev["t"]
                if dt > 0:
                    sp.append(math.hypot(r["c"], r["d"]) / res / (dt / 1e6))
            noise += [abs(b - a) / ((a + b) / 2) for a, b in zip(sp, sp[1:]) if a + b > 20]
        if noise:
            print(f"frame-to-frame finger-speed change (speeds >10 mm/s): median "
                  f"{statistics.median(noise) * 100:.0f}%, p90 {pct(noise, .9) * 100:.0f}%  "
                  f"(libinput's velocity uses only the last frame -> this noise reaches the gain "
                  f"above 130 mm/s)")
        jumps = [s for s in samples if s[1] / res > 7.0]
        if jumps:
            print(f"single-event finger steps > 7 mm: {len(jumps)} (possible jumps/merged frames)")
        tot_mm = sum(s[1] for s in samples) / res
        tot_px = sum(s[2] for s in samples)
        print(f"total finger travel {tot_mm:.0f} mm -> pointer {tot_px:.0f} px "
              f"({tot_px / tot_mm if tot_mm else 0:.2f} px/mm average)")
    print()

    # ---- scrolling
    print("## Scrolling (wl_pointer.axis)")
    seqs, cur, last_t, source = [], None, None, None
    for r in rows:
        ev = r["event"]
        if ev == "axis_source":
            source = int(r["a"])
        elif ev == "axis":
            if cur is None or (last_t is not None and r["t"] - last_t > 300):
                if cur:
                    seqs.append(cur)
                cur = {"src": source, "v": [], "h": [], "t0": r["t"], "t1": r["t"], "stop": False,
                       "times": []}
            (cur["v"] if int(r["a"]) == 0 else cur["h"]).append(r["b"])
            cur["t1"] = r["t"]
            cur["times"].append(r["t"])
            last_t = r["t"]
        elif ev == "axis_stop" and cur is not None:
            cur["stop"] = True
            seqs.append(cur)
            cur, last_t = None, None
    if cur:
        seqs.append(cur)
    if not seqs:
        print("no scroll events\n")
    else:
        names = {0: "wheel", 1: "finger", 2: "continuous", 3: "tilt", None: "?"}
        allv = [abs(x) for s in seqs for x in s["v"] + s["h"] if x]
        print(f"sequences: {len(seqs)} (sources: "
              + ", ".join(f"{names.get(k, k)}={sum(1 for s in seqs if s['src'] == k)}"
                          for k in sorted({s['src'] for s in seqs}, key=lambda x: (x is None, x)))
              + f"), ended with axis_stop: {sum(s['stop'] for s in seqs)}")
        print(f"|value| per event: median {fmt(statistics.median(allv))}, p95 {fmt(pct(allv, .95))}, "
              f"max {fmt(max(allv))}")
        rows_out = []
        for i, s in enumerate(seqs[:40]):
            vals = [abs(x) for x in s["v"] + s["h"] if x]
            if not vals:
                continue
            dur = max(s["t1"] - s["t0"], 1)
            vs, hs = sum(s["v"]), sum(s["h"])
            main, other = (abs(vs), abs(hs)) if abs(vs) >= abs(hs) else (abs(hs), abs(vs))
            medv = statistics.median(vals)
            rows_out.append([i + 1, names.get(s["src"], s["src"]), len(vals), dur,
                             fmt(vs, 1), fmt(hs, 1), fmt(vals[0]), fmt(medv), fmt(max(vals)),
                             sum(1 for x in vals if x > 4 * medv),
                             f"{other / main * 100:.0f}%" if main else "-",
                             fmt(main / dur * 1000, 0), "yes" if s["stop"] else "no"])
        print(table(["#", "src", "n", "ms", "sum v", "sum h", "first", "median", "max",
                     ">4x med", "cross-axis", "px/s", "stop"], rows_out, md))
        if len(seqs) > 40:
            print(f"(first 40 of {len(seqs)} sequences shown)")
    print()

    # ---- gestures
    print("## Gestures seen by the client")
    kinds = {}
    for r in rows:
        if r["event"].endswith("_begin"):
            k = (r["event"][:-6], int(r["a"]))
            kinds[k] = kinds.get(k, 0) + 1
    if not kinds:
        print("none (niri keeps 3- and 4-finger swipes for itself; pinch/hold reach clients)")
    else:
        for (k, f), n in sorted(kinds.items()):
            print(f"{k} with {f} fingers: {n}")
    clicks = sum(1 for r in rows if r["event"] == "button" and r["b"] == 1)
    print(f"button presses: {clicks}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="*")
    ap.add_argument("--model", action="store_true", help="print the model curves and exit")
    ap.add_argument("--res", type=float, help="touchpad resolution, units/mm (default: estimate)")
    ap.add_argument("--accel-speed", type=float, help="accel-speed in effect (default: niri config)")
    ap.add_argument("--profile", choices=["adaptive", "flat"], help="accel profile in effect")
    ap.add_argument("--scale", type=float, default=1.75, help="niri output scale (default 1.75)")
    ap.add_argument("--mac-tracking", type=float, default=0.6875,
                    help="macOS tracking-speed notch for the reference column (default 0.6875)")
    ap.add_argument("--markdown", action="store_true", help="markdown tables")
    args = ap.parse_args()
    if args.model:
        print_model(args.scale, args.markdown)
        return 0
    if not args.csv:
        ap.error("give a CSV file (or --model)")
    for path in args.csv:
        analyse(path, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
