"""Score CICFlowMeter CSV files once with the frozen RN model (D39). Never trains.

Usage:
  PYTHONPATH=src python scripts/score_flows.py --input <csv or folder> [--input ...]
      [--model rf|xgb] [--threshold main|0.5|<float>]
      [--prefix 198.51.100. --prefix 203.0.113.] [--min-flows 1] [--out alarms.csv]

Output: one row per destination /24 per 60 s window (time_utc, subnet, proba, alarm, has_history, key
features), plus a short summary on screen. Use --prefix to score only the subnets you monitor.
The per-subnet baseline needs 5 earlier windows of the same segment: the first 5 minutes of a capture
(and after any 10 min gap without traffic) are warm-up, scored but never alarmed (has_history = False).
"""
import argparse
import sys
import time
from pathlib import Path

from carpet import live


def csv_paths(inputs: list[str]) -> list[Path]:
    out = []
    for s in inputs:
        p = Path(s)
        out += sorted(p.rglob("*.csv")) if p.is_dir() else [p]
    missing = [p for p in out if not p.exists()]
    if missing or not out:
        sys.exit(f"no CSV found: {missing or inputs}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", action="append", required=True)
    ap.add_argument("--model", default="rf", choices=["rf", "xgb"])
    ap.add_argument("--threshold", default="main")
    ap.add_argument("--prefix", action="append", default=[])
    ap.add_argument("--min-flows", type=int, default=1)
    ap.add_argument("--out", default="alarms.csv")
    a = ap.parse_args()

    bundle = live.load_model(a.model)
    thr = live.resolve_threshold(bundle, a.threshold)
    t0 = time.perf_counter()
    flows = live.read_csvs(csv_paths(a.input), tuple(a.prefix))
    table = live.add_baseline(live.window_table(flows))      # baseline on every window, then filter
    table = table[table.n_flows >= a.min_flows]
    t1 = time.perf_counter()
    res = live.report(live.score(table, bundle, thr))
    t2 = time.perf_counter()
    res.to_csv(a.out, index=False)

    n, k = len(res), int(res.alarm.sum()) if len(res) else 0
    warm = int((~res.has_history.astype(bool)).sum()) if n else 0
    print(f"model {bundle['name']}  threshold {thr:.4f}  flows {len(flows):,}  windows {n:,}  "
          f"alarms {k:,} ({100 * k / max(n, 1):.1f}%)  warm-up windows (no history, never alarm) {warm:,}")
    print(f"features {t1 - t0:.1f} s, scoring {1000 * (t2 - t1) / max(n, 1):.2f} ms/window -> {a.out}")
    if k:
        print(res[res.alarm == 1].sort_values("proba", ascending=False).head(15).to_string(index=False))


if __name__ == "__main__":
    main()
