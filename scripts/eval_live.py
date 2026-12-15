"""Evaluate a live run (sesi D) of the frozen RN model against the attack schedule. Labels come from the
schedule (attack_log), never from features; the model is never changed (D39, D40).

A scored window (subnet, w) is
  carpet / focused / benign_hard : the window lies fully inside a logged run on that /24 (benign-* = benign_hard)
  boundary (excluded)            : it touches a run but is not fully inside, lies in the 60 s before it, or in
                                   the 60 s + 120 s flow timeout after it ends
  failed (excluded)              : inside a run listed with --failed (decided from the validator BEFORE
                                   looking at this output)
  benign                         : everything else
Warm-up windows (has_history False) are excluded from the metrics and counted apart (D40).

Usage: PYTHONPATH=src python scripts/eval_live.py --alarms live_alarms.csv --log attack_log.csv
           [--failed D-C03 --failed ...] [--out eval_sesiD]
Output: <out>/metrics.csv, per_run.csv, windows_labeled.csv
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

WINDOW = 60
TAIL = 60 + 120
LEAD = 60          # buffer before a run, like config.BOUNDARY_BUFFER_SECONDS (clock skew between hosts)


def label(alarms: pd.DataFrame, log: pd.DataFrame, failed: set[str]) -> pd.DataFrame:
    a = alarms.copy()
    a["kind"], a["run_id"] = "benign", ""
    for r in log.itertuples():
        kind = "benign_hard" if str(r.scenario).startswith("benign") else str(r.scenario).split("-")[0]
        same = a.subnet == r.subnet
        inside = same & (a.w >= r.start_ts) & (a.w + WINDOW <= r.end_ts)
        touch = same & (a.w + WINDOW > r.start_ts - LEAD) & (a.w < r.end_ts + TAIL) & ~inside
        a.loc[touch & (a.kind == "benign"), "kind"] = "boundary"
        a.loc[inside, ["kind", "run_id"]] = ["failed" if r.run_id in failed else kind, r.run_id]
    return a


def rate(x: pd.Series) -> float:
    return float(x.mean()) if len(x) else np.nan


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--alarms", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--failed", action="append", default=[])
    ap.add_argument("--out", default="eval_live")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    alarms = pd.read_csv(a.alarms).drop_duplicates(["subnet", "w"], keep="last")
    log = pd.read_csv(a.log, dtype={"run_id": str})
    log = log[~log.run_id.str.upper().str.startswith(("TEST", "RETEST"))]
    t = label(alarms, log, set(a.failed))
    t.to_csv(out / "windows_labeled.csv", index=False)
    warm = ~t.has_history.astype(bool)
    use = t[~warm & t.kind.isin(["carpet", "focused", "benign", "benign_hard"])]
    hours = use[use.kind == "benign"].groupby("subnet").w.nunique().sum() / 60
    m = {
        "windows_scored": len(t), "warm_up_windows": int(warm.sum()),
        "excluded_boundary": int((t.kind == "boundary").sum()), "excluded_failed": int((t.kind == "failed").sum()),
        "carpet_windows": int((use.kind == "carpet").sum()),
        "recall": rate(use[use.kind == "carpet"].alarm),
        "focused_alarm_rate": rate(use[use.kind == "focused"].alarm),
        "benign_hard_alarm_rate": rate(use[use.kind == "benign_hard"].alarm),
        "benign_alarm_rate": rate(use[use.kind == "benign"].alarm),
        "benign_alarms": int(use[use.kind == "benign"].alarm.sum()),
        "alarms_per_24_per_hour": float(use[use.kind == "benign"].alarm.sum() / hours) if hours else np.nan,
        "carpet_windows_lost_to_warm_up": int((warm & (t.kind == "carpet")).sum()),
    }
    runs = []
    for r in log.itertuples():
        w = t[t.run_id == r.run_id]
        hit = w[(w.alarm == 1) & w.has_history.astype(bool)]
        first = hit.w.min() if len(hit) else np.nan
        row = {"run_id": r.run_id, "scenario": r.scenario, "subnet": r.subnet, "status": "failed" if r.run_id in a.failed else "ok",
               "windows": len(w), "warm_up": int((~w.has_history.astype(bool)).sum()), "alarms": len(hit),
               "alarm_share": len(hit) / max(int(w.has_history.astype(bool).sum()), 1),
               "first_alarm_window_after_start_s": first - r.start_ts if len(hit) else np.nan}
        if "scored_at" in w and len(hit):
            seen = pd.to_datetime(hit.scored_at, utc=True).min()
            row["first_alarm_seen_after_start_s"] = (seen - pd.Timestamp(r.start_ts, unit="s", tz="UTC")).total_seconds()
        runs.append(row)
    per_run = pd.DataFrame(runs)
    carpet = per_run[per_run.scenario.str.startswith("carpet") & (per_run.status == "ok")]
    m["carpet_runs_detected"] = f"{int((carpet.alarms > 0).sum())}/{len(carpet)}"
    m["median_first_alarm_seen_after_start_s"] = float(carpet.get("first_alarm_seen_after_start_s", pd.Series(dtype=float)).median())
    pd.DataFrame([m]).to_csv(out / "metrics.csv", index=False)
    per_run.to_csv(out / "per_run.csv", index=False)
    pd.set_option("display.width", 200)
    print(pd.Series(m).to_string())
    print(per_run.to_string(index=False))


if __name__ == "__main__":
    main()
