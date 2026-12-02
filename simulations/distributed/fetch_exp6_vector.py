#!/usr/bin/env python3
"""
Extract DistIS token-TTI sensitivity (EXP6) and compare it with the
existing EXP1 MAP3/appCount=3 runtimes.

This follows the runtime definition used by the existing mecRT scripts:
  - for each scheduling invocation, DistIS completion time is the maximum
    schedulingTime:vector value across ES modules;
  - centralized algorithms use their schedulingTime:vector value for the
    invocation (taking max across matching modules is equivalent/safe);
  - reported mean runtime is the average across scheduling invocations.

Default placement:
    mecRT/simulations/distributed/extract_exp6_tti_with_baselines.py

Default inputs:
    results/EXP6/DistIS-divider-{1,2,4,8}.vec
    results/EXP1/{algorithm}-mapScale-3-appCount-3.vec

Usage:
    python3 extract_exp6_tti_with_baselines.py

Optional custom locations:
    python3 extract_exp6_tti_with_baselines.py \
        --exp1 /path/to/results/EXP1 \
        --exp6 /path/to/results/EXP6
"""

import argparse
import os
import re
import statistics

VECTOR_NAME = "schedulingTime:vector"
EXP6_RE = re.compile(r"^DistIS-divider-(1|2|4|8)\.vec$")

# Keep the repository's exact internal names; display GameTheory as Game.
EXP1_ALGORITHMS = ["DistIS", "FastIS", "SARound", "IDAssign", "Iterative", "GameTheory"]
DISPLAY_NAME = {"GameTheory": "Game"}

MAP_SCALE = 3
APP_COUNT = 3


def percentile(values, p):
    if not values:
        return float("nan")
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    frac = pos - lo
    return xs[lo] * (1.0 - frac) + xs[hi] * frac


def extract_invocation_runtimes(vec_path):
    """Return per-invocation completion times in seconds.

    This mirrors fetch_exp1_vector.py for DistIS: schedulingTime at an
    invocation is the maximum value across ES/module schedulingTime vectors.
    Applying the same max to centralized files is harmless because their
    scheduling time is recorded by the global scheduler.
    """
    id_to_module = {}

    with open(vec_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("vector"):
                parts = line.strip().split()
                if len(parts) >= 4:
                    vec_id, module_name, vec_name = parts[1], parts[2], parts[3]
                    if vec_name == VECTOR_NAME:
                        id_to_module[vec_id] = module_name
            elif re.match(r"^\d+\s+\d+", line):
                break

    if not id_to_module:
        raise RuntimeError(f"No {VECTOR_NAME} vectors found in {vec_path}")

    # Integer scheduling-invocation time -> module -> runtime (seconds).
    by_time = {}
    with open(vec_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not re.match(r"^\d+\s+\d+", line):
                continue
            parts = line.strip().split()
            if len(parts) < 4:
                continue
            vec_id = parts[0]
            if vec_id not in id_to_module:
                continue

            t = int(float(parts[2]))
            value_s = float(parts[3])
            module = id_to_module[vec_id]
            by_time.setdefault(t, {})[module] = value_s

    runtimes = []
    for t in sorted(by_time):
        values = list(by_time[t].values())
        if values:
            runtimes.append(max(values))

    if not runtimes:
        raise RuntimeError(f"No scheduling-time samples found in {vec_path}")
    return runtimes


def summarize(values_s):
    values_ms = [v * 1000.0 for v in values_s]
    return {
        "n": len(values_ms),
        "mean_ms": statistics.fmean(values_ms),
        "median_ms": statistics.median(values_ms),
        "p95_ms": percentile(values_ms, 0.95),
        "max_ms": max(values_ms),
    }


def load_exp6(exp6_dir):
    rows = []
    for filename in os.listdir(exp6_dir):
        m = EXP6_RE.match(filename)
        if not m:
            continue
        divider = int(m.group(1))
        tti_ms = 1.0 / divider
        stats = summarize(extract_invocation_runtimes(os.path.join(exp6_dir, filename)))
        rows.append({"divider": divider, "tti_ms": tti_ms, **stats})

    rows.sort(key=lambda r: r["tti_ms"])
    return rows


def load_exp1(exp1_dir):
    rows = []
    missing = []
    for algorithm in EXP1_ALGORITHMS:
        filename = f"{algorithm}-mapScale-{MAP_SCALE}-appCount-{APP_COUNT}.vec"
        path = os.path.join(exp1_dir, filename)
        if not os.path.isfile(path):
            missing.append(filename)
            continue
        stats = summarize(extract_invocation_runtimes(path))
        rows.append({"algorithm": algorithm, **stats})
    return rows, missing


def print_exp6(rows):
    if not rows:
        print("No EXP6 sensitivity files found.\n")
        return

    baseline = next((r for r in rows if r["divider"] == 8), None)
    if baseline is None:
        raise RuntimeError("EXP6 divider=8 (0.125 ms) result is missing")
    base_mean = baseline["mean_ms"]

    print("\n=== DistIS token-TTI sensitivity: EXP6 ===")
    print("MAP3, appCount=3, seed=2026")
    print("Runtime = max ES schedulingTime per invocation, averaged over invocations\n")
    print(
        f"{'TTI (ms)':>8}  {'div':>4}  {'N':>4}  {'mean (ms)':>10}  "
        f"{'median':>10}  {'p95':>10}  {'max':>10}  {'vs 0.125 ms':>20}"
    )
    print("-" * 98)
    for r in rows:
        delta_ms = r["mean_ms"] - base_mean
        delta_pct = 100.0 * delta_ms / base_mean
        print(
            f"{r['tti_ms']:8.3f}  {r['divider']:4d}  {r['n']:4d}  "
            f"{r['mean_ms']:10.3f}  {r['median_ms']:10.3f}  "
            f"{r['p95_ms']:10.3f}  {r['max_ms']:10.3f}  "
            f"{delta_ms:+8.3f} ms ({delta_pct:+7.2f}%)"
        )


def print_exp1(rows, missing):
    print("\n=== Existing EXP1 runtimes: MAP3, appCount=3 ===")
    print("Same seed-set=2026; means use the same per-invocation runtime definition.\n")
    print(f"{'Algorithm':<12} {'N':>4} {'mean (ms)':>11} {'median':>10} {'p95':>10} {'max':>10}")
    print("-" * 64)
    for r in rows:
        name = DISPLAY_NAME.get(r["algorithm"], r["algorithm"])
        print(
            f"{name:<12} {r['n']:4d} {r['mean_ms']:11.3f} "
            f"{r['median_ms']:10.3f} {r['p95_ms']:10.3f} {r['max_ms']:10.3f}"
        )
    if missing:
        print("\nWARNING: missing EXP1 files:")
        for f in missing:
            print(f"  {f}")


def print_comparisons(exp6_rows, exp1_rows):
    if not exp6_rows or not exp1_rows:
        return

    tti0125 = next((r for r in exp6_rows if r["divider"] == 8), None)
    tti1 = next((r for r in exp6_rows if r["divider"] == 1), None)
    old_distis = next((r for r in exp1_rows if r["algorithm"] == "DistIS"), None)
    centralized = [r for r in exp1_rows if r["algorithm"] != "DistIS"]

    if tti0125 and old_distis:
        diff = tti0125["mean_ms"] - old_distis["mean_ms"]
        pct = 100.0 * diff / old_distis["mean_ms"] if old_distis["mean_ms"] else float("nan")
        print("\n=== Consistency check ===")
        print(
            f"EXP6 0.125-ms DistIS: {tti0125['mean_ms']:.3f} ms; "
            f"existing EXP1 DistIS: {old_distis['mean_ms']:.3f} ms "
            f"({diff:+.3f} ms, {pct:+.2f}%)."
        )

    if tti1 and centralized:
        print("\n=== Robustness at the reviewer's 1-ms TTI ===")
        print(f"DistIS mean completion time at 1 ms TTI: {tti1['mean_ms']:.3f} ms\n")
        print(f"{'Baseline':<12} {'mean (ms)':>11} {'speedup vs 1-ms DistIS':>24} {'DistIS reduction':>18}")
        print("-" * 70)
        for r in centralized:
            name = DISPLAY_NAME.get(r["algorithm"], r["algorithm"])
            speedup = r["mean_ms"] / tti1["mean_ms"]
            reduction = 100.0 * (r["mean_ms"] - tti1["mean_ms"]) / r["mean_ms"]
            print(f"{name:<12} {r['mean_ms']:11.3f} {speedup:24.2f}x {reduction:17.2f}%")

        avg_baseline = statistics.fmean(r["mean_ms"] for r in centralized)
        avg_speedup = avg_baseline / tti1["mean_ms"]
        avg_reduction = 100.0 * (avg_baseline - tti1["mean_ms"]) / avg_baseline
        print("-" * 70)
        print(
            f"{'Baseline avg':<12} {avg_baseline:11.3f} {avg_speedup:24.2f}x "
            f"{avg_reduction:17.2f}%"
        )

        fastest = min(centralized, key=lambda r: r["mean_ms"])
        fastest_name = DISPLAY_NAME.get(fastest["algorithm"], fastest["algorithm"])
        fastest_speedup = fastest["mean_ms"] / tti1["mean_ms"]

        print("\nRebuttal-ready summary:")
        print(
            f"At a 1-ms token TTI, DistIS has a mean completion time of "
            f"{tti1['mean_ms']:.3f} ms. It remains {fastest_speedup:.2f}x faster than "
            f"the fastest centralized baseline ({fastest_name}, {fastest['mean_ms']:.3f} ms) "
            f"and {avg_speedup:.2f}x faster than the average of the five centralized baselines."
        )


def main():
    parser = argparse.ArgumentParser()
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parser.add_argument(
        "--exp1",
        default=os.path.join(script_dir, "results", "EXP1"),
        help="Directory containing existing EXP1 .vec files",
    )
    parser.add_argument(
        "--exp6",
        default=os.path.join(script_dir, "results", "EXP6"),
        help="Directory containing EXP6 TTI-sensitivity .vec files",
    )
    args = parser.parse_args()

    if not os.path.isdir(args.exp6):
        raise SystemExit(f"EXP6 directory not found: {args.exp6}")
    if not os.path.isdir(args.exp1):
        raise SystemExit(f"EXP1 directory not found: {args.exp1}")

    exp6_rows = load_exp6(args.exp6)
    exp1_rows, missing = load_exp1(args.exp1)

    if not exp6_rows:
        raise SystemExit(f"No DistIS-divider-{{1,2,4,8}}.vec files found in {args.exp6}")

    print_exp6(exp6_rows)
    print_exp1(exp1_rows, missing)
    print_comparisons(exp6_rows, exp1_rows)


if __name__ == "__main__":
    main()
