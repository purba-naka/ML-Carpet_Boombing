"""D36: external false alarm test on real backbone traffic (MAWI samplepoint-F), frozen D32 models, one shot.

Input: dataset/mawi/csv/<trace>/*.csv from tools/mawi_extract.sh (same CICFlowMeter as sesi B),
dataset/mawi/mawilab/<day>_anomalous_suspicious.csv (MAWILab v1.1).
Windows: every IPv4 destination /24, 60 s, `spread`, same feature code as the main pipeline.
Kept: >= MIN_FLOWS flows, not the first window, not the last EDGE_TAIL_S seconds of the trace.
Every MAWI window is benign by assumption; alarms are matched to MAWILab events, never relabeled.
Output: reports/experiments_mawi/ (refuses a second run).
"""
import json
import os
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from carpet import config, mawi, windows

OUT = Path(os.environ.get("MAWI_OUT", config.REPORTS / "experiments_mawi"))
DAYS = ("20230115", "20230401", "20230701")
TRACES = tuple(mawi.trace_id(d) for d in DAYS)
CSV = mawi.CSV
DECL = json.loads((config.MODELS / "pl12_declaration.json").read_text())
COLS = list(DECL["features"])
read_trace = lambda trace: mawi.read_trace(trace[:8])
window_table = mawi.window_table
mawilab_subnets = mawi.mawilab_subnets


def top_port(flows: pd.DataFrame, keys: pd.DataFrame) -> pd.DataFrame:
    """Most common (protocol, dst port) and its share of flows, for the flagged windows only."""
    k = windows.window_keys(flows)
    f = flows.assign(subnet=k.subnet, w=k.w).merge(keys, on=["subnet", "w"])
    if f.empty:
        return keys.assign(top_proto_port="", top_share=np.nan)
    f["pp"] = f.Protocol.astype("Int64").astype(str) + ":" + f["Dst Port"].astype("Int64").astype(str)
    g = f.groupby(["subnet", "w"]).pp.agg(lambda s: (s.value_counts().index[0], s.value_counts(normalize=True).iloc[0]))
    return g.apply(pd.Series).set_axis(["top_proto_port", "top_share"], axis=1).reset_index()


def main() -> None:
    if (OUT / "metrics.csv").exists():
        sys.exit(f"{OUT / 'metrics.csv'} exists: MAWI has been scored. One shot only (D36).")
    missing = [t for t in TRACES if not (CSV / t / ".done").exists()]
    if missing:
        sys.exit(f"traces not extracted yet: {missing}")
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    models = {n: joblib.load(config.MODELS / f"final_pl12_{n}.joblib") for n in ("rf", "xgb")}
    for n, m in models.items():
        if list(m["features"]) != COLS:
            raise ValueError(f"{n}: saved features differ from the declaration")
    tables = []
    for trace in TRACES:
        flows = read_trace(trace)
        t = window_table(flows).assign(trace=trace)
        lab = mawilab_subnets(trace[:8])
        t["mawilab"] = np.where(t.subnet.isin(lab["anomalous"]), "anomalous",
                                np.where(t.subnet.isin(lab["suspicious"]), "suspicious", "none"))
        ok = t.status == "ok"
        for n, m in models.items():
            t[f"proba_{n}"] = np.nan
            t.loc[ok, f"proba_{n}"] = m["model"].predict_proba(t.loc[ok, COLS].to_numpy())[:, 1]
            t[f"alarm_{n}"] = (t[f"proba_{n}"] >= 0.5).astype(int)
            t[f"alarm_d27_{n}"] = (t[f"proba_{n}"] >= m["d27_threshold"]).astype(int)
        flagged = t[ok & ((t.alarm_rf == 1) | (t.alarm_xgb == 1))][["subnet", "w"]]
        t = t.merge(top_port(flows, flagged), on=["subnet", "w"], how="left")
        print(f"{trace}: {len(flows):,} IPv4 flows, {len(t):,} windows, {int(ok.sum()):,} kept, "
              f"{t.loc[ok, 'subnet'].nunique():,} /24s, RF alarms {int(t.alarm_rf.sum())}, "
              f"XGB alarms {int(t.alarm_xgb.sum())} ({time.time() - t0:.0f}s)", flush=True)
        tables.append(t)
        del flows
    allw = pd.concat(tables, ignore_index=True)
    allw.to_parquet(OUT / "windows_scored.parquet", index=False)
    ok = allw[allw.status == "ok"]
    rows = []
    for scope, part in [("all", ok), *[(t, ok[ok.trace == t]) for t in TRACES]]:
        for n in ("rf", "xgb"):
            for thr, col in (("0.5", f"alarm_{n}"), ("d27", f"alarm_d27_{n}")):
                a = part[col] == 1
                rows.append({"scope": scope, "model": n, "threshold": thr, "windows": len(part),
                             "subnets": part.subnet.nunique(), "alarms": int(a.sum()),
                             "alarm_rate_windows": a.mean(),
                             "subnets_with_alarm": part.loc[a, "subnet"].nunique(),
                             "alarm_rate_subnets": part.loc[a, "subnet"].nunique() / max(part.subnet.nunique(), 1),
                             "alarms_on_mawilab_anomalous": int((a & (part.mawilab == "anomalous")).sum()),
                             "alarms_on_mawilab_suspicious": int((a & (part.mawilab == "suspicious")).sum()),
                             "alarms_unlabeled": int((a & (part.mawilab == "none")).sum()),
                             "alarm_rate_unlabeled_windows": (a & (part.mawilab == "none")).sum() / max((part.mawilab == "none").sum(), 1)})
    metrics = pd.DataFrame(rows)
    metrics.to_csv(OUT / "metrics.csv", index=False)
    show = ["trace", "subnet", "w", "n_flows", "total_pkts", "n_unique_dst", "n_unique_src", "dst_entropy_norm",
            "concentration_ratio", "udp_ratio", "top_proto_port", "top_share", "mawilab", "proba_rf", "proba_xgb"]
    alarms = ok[(ok.alarm_rf == 1) | (ok.alarm_xgb == 1)][[c for c in show if c in ok]].sort_values("proba_rf", ascending=False)
    alarms.to_csv(OUT / "alarms.csv", index=False)
    desc = ok.groupby(ok.alarm_rf)[["n_flows", "n_unique_dst", "dst_entropy_norm", "n_unique_src", "udp_ratio"]].describe().T
    desc.to_csv(OUT / "kept_windows_by_rf_alarm.csv")
    ok[["n_flows", "n_unique_dst", "dst_entropy_norm", "n_unique_src", "total_pkts"]].describe().to_csv(OUT / "kept_windows_profile.csv")
    (OUT / "note.txt").write_text("D36: MAWI external false alarm test, frozen D32 models, one shot. See IMPLEMENTATION.md D36.\n")
    pd.set_option("display.width", 220)
    print(metrics.round(4).to_string(index=False))
    print(alarms.head(25).round(3).to_string(index=False))
    print(f"done in {time.time() - t0:.0f}s -> {OUT}")


if __name__ == "__main__":
    main()
