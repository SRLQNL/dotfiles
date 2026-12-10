#!/usr/bin/env python3
"""Frame-pacing statistics for frame-probe CSV files (stdlib only).

    analyze.py run.csv                 one report
    analyze.py a.csv b.csv ...         one report each, then a side-by-side table
    analyze.py --json run.csv          machine-readable

Intervals are measured between consecutive *presented* frames (wp_presentation time).
A "miss" is an interval longer than 1.5 x refresh; "lost vblanks" counts how many refresh
cycles were skipped in total. Latency is commit -> presented (client side of input-to-photon:
it includes the compositor's wait for the next vblank, its own render and the DCP flip).
Warmup frames (first --warmup seconds) are excluded.
"""
import csv
import json
import math
import statistics
import sys


def pct(values, p):
    if not values:
        return float("nan")
    s = sorted(values)
    k = (len(s) - 1) * p / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (k - lo)


def describe(values):
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "stdev": statistics.pstdev(values) if len(values) > 1 else 0.0,
        "p95": pct(values, 95),
        "p99": pct(values, 99),
        "max": max(values),
        "min": min(values),
    }


def load(path):
    meta, rows = {}, []
    with open(path, newline="") as f:
        lines = []
        for line in f:
            if line.startswith("#"):
                if "=" in line:
                    k, v = line[1:].strip().split("=", 1)
                    meta[k.strip()] = v.strip()
            else:
                lines.append(line)
    for r in csv.DictReader(lines):
        for k, v in r.items():
            if k != "status":
                r[k] = int(v)
        rows.append(r)
    return meta, rows


def analyze(path):
    meta, rows = load(path)
    rows = [r for r in rows if not r["warmup"]]
    pres = [r for r in rows if r["status"] == "presented"]
    disc = [r for r in rows if r["status"] == "discarded"]
    pend = [r for r in rows if r["status"] in ("pending", "nofeedback")]
    out = {"file": path, "meta": meta, "frames": len(rows), "presented": len(pres),
           "discarded": len(disc), "no_feedback": len(pend)}
    if len(pres) < 3:
        out["error"] = "too few presented frames"
        return out

    refresh_vals = [r["refresh_ns"] for r in pres if r["refresh_ns"]]
    refresh = statistics.median(refresh_vals) if refresh_vals else 16_666_667
    out["refresh_ms"] = refresh / 1e6

    pres.sort(key=lambda r: r["frame"])
    ivals = [(b["t_presented_ns"] - a["t_presented_ns"]) / 1e6 for a, b in zip(pres, pres[1:])]
    ref_ms = refresh / 1e6
    misses = [x for x in ivals if x > 1.5 * ref_ms]
    lost = sum(max(0, round(x / ref_ms) - 1) for x in ivals)
    nonmono = sum(1 for x in ivals if x <= 0)
    hist = {}
    for x in ivals:
        k = max(0, round(x / ref_ms))
        k = str(k) if k < 4 else "4+"
        hist[k] = hist.get(k, 0) + 1

    span_s = (pres[-1]["t_presented_ns"] - pres[0]["t_presented_ns"]) / 1e9
    out["span_s"] = span_s
    out["fps"] = (len(pres) - 1) / span_s if span_s > 0 else float("nan")
    out["interval_ms"] = describe(ivals)
    out["misses"] = len(misses)
    out["miss_pct"] = 100.0 * len(misses) / len(ivals)
    out["lost_vblanks"] = lost
    out["interval_hist_refresh_units"] = dict(sorted(hist.items()))
    out["nonmonotonic_intervals"] = nonmono

    # Timestamp jitter: fit t = t0 + n * period over the vblank index n (least squares) and
    # look at the residuals. The fitted period is the panel's real refresh as seen by DCP.
    t0 = pres[0]["t_presented_ns"]
    ns, ts, n = [], [], 0
    prev_t = t0
    for r in pres:
        n += max(1, round((r["t_presented_ns"] - prev_t) / refresh)) if r is not pres[0] else 0
        prev_t = r["t_presented_ns"]
        ns.append(n)
        ts.append((r["t_presented_ns"] - t0) / 1e6)
    mn, mt = statistics.fmean(ns), statistics.fmean(ts)
    var = sum((x - mn) ** 2 for x in ns)
    period = sum((x - mn) * (y - mt) for x, y in zip(ns, ts)) / var if var else ref_ms
    icept = mt - period * mn
    resid = [y - (icept + period * x) for x, y in zip(ns, ts)]
    out["fitted_refresh_ms"] = period
    out["timestamp_jitter_ms"] = describe(resid)

    lat = [(r["t_presented_ns"] - r["t_commit_ns"]) / 1e6 for r in pres]
    out["commit_to_present_ms"] = describe(lat)
    out["commit_to_present_frames_hist"] = {}
    for x in lat:
        k = str(math.ceil(x / ref_ms - 1e-9))
        out["commit_to_present_frames_hist"][k] = out["commit_to_present_frames_hist"].get(k, 0) + 1

    work = [(r["t_commit_ns"] - r["t_start_ns"]) / 1e6 for r in rows]
    out["client_work_ms"] = describe(work)
    cb2c = [(r["t_start_ns"] - r["t_cb_ns"]) / 1e6 for r in rows if r["t_cb_ns"]]
    out["callback_to_start_ms"] = describe(cb2c)
    # How long after the (reported) presentation of the previous frame does the next frame
    # callback reach us? niri sends callbacks right after it queues a frame to KMS.
    fbdelay = [(r["t_fb_recv_ns"] - r["t_presented_ns"]) / 1e6 for r in pres if r["t_fb_recv_ns"]]
    out["present_to_feedback_event_ms"] = describe(fbdelay)

    flags = {k: sum(r[k] for r in pres) for k in ("vsync", "hw_clock", "hw_completion", "zero_copy")}
    out["flags"] = flags
    out["distinct_seq"] = len({r["seq"] for r in pres})
    return out


def fmt(d, unit="ms"):
    if not d or d.get("n", 0) == 0:
        return "n/a"
    return (f"median {d['median']:.2f} {unit}, mean {d['mean']:.2f}, sd {d['stdev']:.2f}, "
            f"p95 {d['p95']:.2f}, p99 {d['p99']:.2f}, max {d['max']:.2f}")


def report(o):
    m = o["meta"]
    print(f"== {o['file']}")
    print(f"   mode={m.get('mode')} scale={m.get('scale_mode')}({m.get('scale120')}/120, int {m.get('int_scale')}) "
          f"logical={m.get('logical')} buffer={m.get('buffer')} damage={m.get('damage')} alpha={m.get('alpha')} "
          f"blur={m.get('blur')} floating={m.get('floating')} gpu_passes={m.get('gpu_passes')} cpu_us={m.get('cpu_us')}")
    print(f"   frames {o['frames']} (after warmup): presented {o['presented']}, discarded {o['discarded']}, "
          f"no feedback {o['no_feedback']}")
    if "error" in o:
        print(f"   ERROR: {o['error']}")
        return
    print(f"   refresh {o['refresh_ms']:.3f} ms, span {o['span_s']:.1f} s, effective {o['fps']:.2f} fps")
    print(f"   presented interval: {fmt(o['interval_ms'])}")
    print(f"   misses (>1.5 refresh): {o['misses']} ({o['miss_pct']:.2f} %), lost vblanks {o['lost_vblanks']}, "
          f"hist (refresh units) {o['interval_hist_refresh_units']}")
    print(f"   commit->presented:  {fmt(o['commit_to_present_ms'])}")
    print(f"     in refresh cycles: {dict(sorted(o['commit_to_present_frames_hist'].items()))}")
    print(f"   client work (start->commit): {fmt(o['client_work_ms'])}")
    print(f"   frame callback -> next frame start: {fmt(o['callback_to_start_ms'])}")
    print(f"   presented ts -> feedback event: {fmt(o['present_to_feedback_event_ms'])}")
    j = o["timestamp_jitter_ms"]
    print(f"   presentation timestamps vs fitted grid: refresh {o['fitted_refresh_ms']:.4f} ms "
          f"({1000 / o['fitted_refresh_ms']:.3f} Hz), residual sd {j['stdev']:.3f} ms, "
          f"max |{max(abs(j['max']), abs(j['min'])):.3f}| ms")
    print(f"   flags (count of presented): {o['flags']}, distinct seq values {o['distinct_seq']}")


def table(outs):
    cols = [("fps", lambda o: f"{o['fps']:.2f}"),
            ("int med", lambda o: f"{o['interval_ms']['median']:.2f}"),
            ("int sd", lambda o: f"{o['interval_ms']['stdev']:.2f}"),
            ("int p99", lambda o: f"{o['interval_ms']['p99']:.2f}"),
            ("miss%", lambda o: f"{o['miss_pct']:.2f}"),
            ("lost", lambda o: str(o["lost_vblanks"])),
            ("lat med", lambda o: f"{o['commit_to_present_ms']['median']:.1f}"),
            ("lat p99", lambda o: f"{o['commit_to_present_ms']['p99']:.1f}"),
            ("disc", lambda o: str(o["discarded"]))]
    print("\nfile | " + " | ".join(c for c, _ in cols))
    for o in outs:
        if "error" in o:
            print(f"{o['file']} | {o['error']}")
            continue
        print(f"{o['file']} | " + " | ".join(f(o) for _, f in cols))


def main(argv):
    as_json = "--json" in argv
    files = [a for a in argv if a != "--json"]
    if not files or "-h" in files or "--help" in files:
        print(__doc__)
        return 0 if files else 2
    outs = [analyze(p) for p in files]
    if as_json:
        print(json.dumps(outs, indent=1))
        return 0
    for o in outs:
        report(o)
    if len(outs) > 1:
        table(outs)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
