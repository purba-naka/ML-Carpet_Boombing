"""RN-8: one-shot final test of the RN model (D39, models/rn_declaration.json). Refuses a second run.

Trains the declared RF (main) and XGB (comparison) on all RN training data, then scores, once:
- the 4 MAWI test days (benign windows + runs injected from the whole pool, built here for the first time),
- sesi B and C (secondary, already seen),
- D32 on the same MAWI test rows (reference).
Output: reports/realnet/final/ (metrics.csv, targets_R7.csv, per-day/per-target tables, predictions).
"""
import json
import os
import sys
import time

import joblib
import numpy as np
import pandas as pd

os.environ["RN_FINAL"] = "1"          # opens the RN test days in carpet.mawi (D37 lock)
sys.path.insert(0, os.path.dirname(__file__))

from carpet import config, mawi  # noqa: E402
import rn_mawi_tables  # noqa: E402
import rn_train  # noqa: E402

OUT = config.REPORTS / "realnet/final"
DATA = config.ROOT / "data/realnet"
DECL = json.loads((config.MODELS / "rn_declaration.json").read_text())


def alarm_stats(t: pd.DataFrame, proba: np.ndarray, thr: float) -> dict:
    a = proba >= thr
    lab1 = (t.label == 1).to_numpy()
    foc = (t.subclass == "focused").to_numpy()
    ben = t.subclass.isin(["benign", "benign_hard"]).to_numpy()
    out = {"windows": len(t), "carpet_windows": int(lab1.sum()), "recall": a[lab1].mean() if lab1.any() else np.nan,
           "focused_alarm_rate": a[foc].mean() if foc.any() else np.nan,
           "benign_alarm_rate": a[ben].mean() if ben.any() else np.nan, "benign_alarms": int(a[ben].sum())}
    if "targets" in t and lab1.any():
        big = lab1 & (t.targets >= 8).to_numpy()
        out["recall_ge8_targets"] = a[big].mean() if big.any() else np.nan
    if "day" in t and ben.any():
        hours = t[ben].groupby(["day", "subnet"]).w.nunique().sum() / 60
        out["alarms_per_24_per_hour"] = a[ben].sum() / hours
    return out


def main() -> None:
    if (OUT / "metrics.csv").exists():
        sys.exit(f"{OUT / 'metrics.csv'} exists: the RN test has been used. One shot only (D39).")
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    cols = DECL["features"]

    # 1. final models on all RN training data
    tr = rn_train.train_table()
    X, y = tr[cols].to_numpy(), tr.label.to_numpy()
    models = {}
    for name, spec in DECL["models"].items():
        models[name] = rn_train.make(name, y, spec["params"]).fit(X, y)
        joblib.dump({"model": models[name], "features": cols, "params": spec["params"], "threshold": spec["threshold"],
                     "declaration": "D39"}, config.MODELS / f"rn_{name}.joblib")
    print(f"trained on {len(tr):,} windows ({time.time() - t0:.0f}s)", flush=True)

    # 2. MAWI test days, built now for the first time (injection pool = every run, like val)
    pool = pd.read_parquet(DATA / "attack_pool.parquet")
    runs = pd.read_csv(DATA / "attack_runs.csv", dtype={"train_day": str})
    parts, facts = [], []
    for day in DECL["test"]["mawi_days"]:
        out, f = rn_mawi_tables.build_day(day, mawi.TEST, pool, runs)
        out = out[(out.status == "ok") & out.has_history]
        f["group"] = f.day.astype(str) + "|" + f.subnet + "|v" + f.variant.astype(str) + "|" + f.run_id
        parts.append(out.merge(f[["group", "targets", "intensity"]], on="group", how="left"))
        facts.append(f)
        print(f"{day}: {len(out)} windows {out.subclass.value_counts().to_dict()} ({time.time() - t0:.0f}s)", flush=True)
    test = pd.concat(parts, ignore_index=True)
    pd.concat(facts).to_csv(OUT / "test_runs.csv", index=False)

    # 3. B and C (secondary), from the RN PNETLab table
    p = pd.read_parquet(DATA / "pnet.parquet")
    bc = p[p.capture.isin(["B", "C"]) & (p.partition == "holdout") & p.has_history]

    rows, preds = [], {}
    for name, spec in DECL["models"].items():
        for scope, t in [("mawi_test", test), *[(f"mawi_{d}", test[test.day == d]) for d in DECL["test"]["mawi_days"]],
                         ("B", bc[bc.capture == "B"]), ("C", bc[bc.capture == "C"])]:
            pr = models[name].predict_proba(t[cols].to_numpy())[:, 1]
            if scope in ("mawi_test", "B", "C"):
                preds[(name, scope)] = pr
            for tname, thr in (("main", spec["threshold"]), ("0.5", spec["second_threshold"])):
                rows.append({"model": f"rn_{name}", "scope": scope, "threshold": tname, "thr": thr, **alarm_stats(t, pr, thr)})
    # D32 reference on the same MAWI test rows (its own 45 features, threshold 0.5)
    for name in ("rf", "xgb"):
        d32 = joblib.load(config.MODELS / f"final_pl12_{name}.joblib")
        pr = d32["model"].predict_proba(test[list(d32["features"])].to_numpy())[:, 1]
        rows.append({"model": f"d32_{name}", "scope": "mawi_test", "threshold": "0.5", "thr": 0.5, **alarm_stats(test, pr, 0.5)})
    m = pd.DataFrame(rows)
    m.to_csv(OUT / "metrics.csv", index=False)

    # per target count and per MAWILab flag, RF main
    rf_thr = DECL["models"]["rf"]["threshold"]
    tt = test.assign(proba=preds[("rf", "mawi_test")])
    tt["alarm"] = tt.proba >= rf_thr
    c = tt[tt.label == 1].assign(tb=lambda d: pd.cut(d.targets, [0, 7, 15, 31, 255], labels=["<8", "8-15", "16-31", "32+"]))
    c.groupby("tb", observed=True).alarm.agg(["mean", "size"]).to_csv(OUT / "recall_by_targets_rf.csv")
    c.groupby("intensity").alarm.agg(["mean", "size"]).to_csv(OUT / "recall_by_intensity_rf.csv")
    tt[tt.subclass == "benign"].groupby("mawilab").alarm.agg(["mean", "sum", "size"]).to_csv(OUT / "benign_alarms_by_mawilab_rf.csv")
    tt.drop(columns=[c for c in tt.columns if c not in rn_train.KEY + ["proba", "alarm", "targets", "intensity"]]).to_parquet(OUT / "mawi_test_pred_rf.parquet")

    # R7 targets, RF main threshold
    def get(scope, col):
        r = m[(m.model == "rn_rf") & (m.scope == scope) & (m.threshold == "main")]
        return float(r[col].iloc[0])
    tg = DECL["targets_R7"]
    checks = [("MAWI benign alarm rate", get("mawi_test", "benign_alarm_rate"), "<=", tg["mawi_benign_alarm_rate_max"]),
              ("alarms per /24 per hour", get("mawi_test", "alarms_per_24_per_hour"), "<=", tg["alarms_per_24_per_hour_max"]),
              ("injected recall, >= 8 targets", get("mawi_test", "recall_ge8_targets"), ">=", tg["injected_recall_ge8_targets_min"]),
              ("B recall", get("B", "recall"), ">=", tg["B_recall_min"]),
              ("C recall", get("C", "recall"), ">=", tg["C_recall_min"]),
              ("B benign+focused FPR", max(get("B", "benign_alarm_rate"), get("B", "focused_alarm_rate")), "<=", tg["BC_fpr_max"]),
              ("C benign+focused FPR", max(get("C", "benign_alarm_rate"), get("C", "focused_alarm_rate")), "<=", tg["BC_fpr_max"])]
    chk = pd.DataFrame([{"target": n, "value": v, "rule": f"{op} {lim}",
                         "met": (v <= lim) if op == "<=" else (v >= lim)} for n, v, op, lim in checks])
    chk.to_csv(OUT / "targets_R7.csv", index=False)
    (OUT / "note.txt").write_text("D39: RN final, one shot. models/rn_declaration.json. Test days opened here for the first time.\n")
    pd.set_option("display.width", 220)
    show = ["model", "scope", "threshold", "thr", "windows", "carpet_windows", "recall", "recall_ge8_targets",
            "focused_alarm_rate", "benign_alarm_rate", "benign_alarms", "alarms_per_24_per_hour"]
    print(m[[c for c in show if c in m]].round(4).to_string(index=False))
    print(chk.round(4).to_string(index=False))
    print(f"done in {time.time() - t0:.0f}s -> {OUT}")


if __name__ == "__main__":
    main()
