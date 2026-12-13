"""RN-6 / RN-7: train on PNETLab S1+A trainval + MAWI train days (benign + injected), CV by fold, val on MAWI val days.

CV folds = the 6 MAWI train days. A PNETLab attack run sits in the fold of the train day it was dealt to
(attack_runs.csv), so the same attack never appears in two folds. PNETLab benign groups are dealt to
folds by seed 42. Never reads B, C or RN test days. Diagnostics on D36 dev days use models trained here.
Usage: rn_train.py [--quick]   (--quick: no tuning, for a smoke run)
Output: reports/realnet/train/
"""
import json
import sys
import time

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from carpet import config, mawi, models, realnet

DATA = config.ROOT / "data/realnet"
OUT = config.REPORTS / "realnet/train"
FLOW = list(config.FLOW_FEATURES)
SETS = {
    "realnet": list(realnet.REALNET_FEATURES),
    "realnet_no_baseline": [c for c in realnet.REALNET_FEATURES if c not in realnet.BASELINE_FEATURES],
    "realnet_no_intensity": [c for c in realnet.REALNET_FEATURES if c not in realnet.INTENSITY_FEATURES],
    "realnet_plus_reflect": list(realnet.REALNET_FEATURES) + list(realnet.REFLECT_FEATURES),
    "realnet_plus_flow": list(realnet.REALNET_FEATURES) + FLOW,
    "agg_flow_old": list(config.AGG_FEATURES) + FLOW,
}
D32 = json.loads((config.MODELS / "pl12_declaration.json").read_text())["models"]
TUNE = {"rf": [{"max_depth": d, "min_samples_leaf": l, "max_features": f, "n_estimators": 200}
               for d, l, f in [(6, 2, "sqrt"), (8, 2, "sqrt"), (None, 2, "sqrt"), (6, 5, "sqrt"), (10, 1, "sqrt"),
                               (6, 2, 0.3), (8, 5, 0.3), (12, 2, 0.5), (4, 2, "sqrt"), (None, 5, "log2")]]}
KEY = ["source", "group", "subclass", "label", "fold", "day", "run_id", "subnet", "w", "mawilab"]


def usable_mawi(role: str) -> pd.DataFrame:
    parts = [pd.read_parquet(DATA / f"mawi_{d}.parquet") for d in mawi.days(role) if (DATA / f"mawi_{d}.parquet").exists()]
    t = pd.concat(parts, ignore_index=True)
    return t[(t.status == "ok") & t.has_history]


def train_table() -> pd.DataFrame:
    days = mawi.days(mawi.TRAIN)
    fold_of_day = {d: i for i, d in enumerate(days)}
    m = usable_mawi(mawi.TRAIN)
    m = m.assign(fold=m.day.map(fold_of_day))
    p = pd.read_parquet(DATA / "pnet.parquet")
    p = p[(p.partition == "trainval") & p.has_history].copy()
    runs = pd.read_csv(DATA / "attack_runs.csv", dtype={"train_day": str}).set_index("run_id").train_day
    p["fold"] = p.run_id.map(runs).map(fold_of_day)
    benign_groups = sorted(p.loc[p.fold.isna(), "group"].unique())
    order = np.random.default_rng(config.SEED).permutation(benign_groups)
    p.loc[p.fold.isna(), "fold"] = p.loc[p.fold.isna(), "group"].map({g: i % len(days) for i, g in enumerate(order)})
    p = p.assign(day="pnet", mawilab="none")
    t = pd.concat([m, p], ignore_index=True)
    t["fold"] = t.fold.astype(int)
    return t


def make(name: str, y: np.ndarray, params: dict):
    if name == "rf":
        return models.random_forest(**{**D32["rf"]["params"], **params})
    return models.xgboost(float((y == 0).sum() / max((y == 1).sum(), 1)), **{**D32["xgb"]["params"], **params})


def cv(t: pd.DataFrame, cols: list[str], name: str, params: dict) -> np.ndarray:
    X, y, f = t[cols].to_numpy(), t.label.to_numpy(), t.fold.to_numpy()
    oof = np.zeros(len(t))
    for k in np.unique(f):
        m = make(name, y[f != k], params).fit(X[f != k], y[f != k])
        oof[f == k] = m.predict_proba(X[f == k])[:, 1]
    return oof


def summarize(t: pd.DataFrame, proba: np.ndarray, thr: float) -> dict:
    a = proba >= thr
    out = {"pr_auc": average_precision_score(t.label, proba) if t.label.nunique() == 2 else np.nan}
    for src in ("pnet", "mawi"):
        s = (t.source == src).to_numpy()
        out[f"{src}_recall"] = a[s & (t.label == 1).to_numpy()].mean()
        out[f"{src}_focused_fpr"] = a[s & (t.subclass == "focused").to_numpy()].mean()
        out[f"{src}_benign_fpr"] = a[s & t.subclass.isin(["benign", "benign_hard"]).to_numpy()].mean()
    return out


def threshold_for(proba_benign: np.ndarray, target: float = 0.01) -> float:
    """Smallest threshold with an alarm rate <= target on the given benign windows (R7), at least 0.5."""
    return float(max(0.5, np.quantile(proba_benign, 1 - target) + 1e-9))


def main() -> None:
    quick = "--quick" in sys.argv
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    tr = train_table()
    val = usable_mawi(mawi.VAL)
    print(f"train {len(tr):,} windows ({tr.groupby(['source', 'subclass']).size().to_dict()}), "
          f"val {len(val):,} ({val.subclass.value_counts().to_dict()})", flush=True)

    # RN-6 tuning (RF, realnet set) on CV PR-AUC, ties within one standard error go to the simpler model
    rows = []
    for i, p in enumerate([{}] if quick else TUNE["rf"]):
        oof = cv(tr, SETS["realnet"], "rf", p)
        per = [average_precision_score(tr.label[tr.fold == k], oof[tr.fold == k]) for k in sorted(tr.fold.unique())]
        rows.append({"combo": i, "params": json.dumps(p), "pr_auc_mean": np.mean(per), "pr_auc_se": np.std(per) / np.sqrt(len(per))})
        print(f"tune {i}: {p} PR-AUC {np.mean(per):.4f} ({time.time() - t0:.0f}s)", flush=True)
    tune = pd.DataFrame(rows)
    tune.to_csv(OUT / "tuning_rf.csv", index=False)
    best = tune.pr_auc_mean.max()
    ok = tune[tune.pr_auc_mean >= best - tune.loc[tune.pr_auc_mean.idxmax(), "pr_auc_se"]]
    rf_params = json.loads(ok.iloc[0].params)   # TUNE is ordered simple first

    # RN-7 ablation + XGB comparison, CV and val. Threshold from MAWI val benign (alarm <= 1%), R7.
    res = []
    for set_name, cols in SETS.items():
        for name in ("rf", "xgb"):
            if name == "xgb" and set_name != "realnet":
                continue
            params = rf_params if name == "rf" else {}
            oof = cv(tr, cols, name, params)
            m = make(name, tr.label.to_numpy(), params).fit(tr[cols].to_numpy(), tr.label.to_numpy())
            pv = m.predict_proba(val[cols].to_numpy())[:, 1]
            thr = threshold_for(pv[(val.subclass == "benign").to_numpy()])
            for where, tt, pp in (("cv", tr, oof), ("val", val, pv)):
                for tname, th in (("0.5", 0.5), ("val_1pct", thr)):
                    res.append({"set": set_name, "model": name, "where": where, "threshold": tname, "thr": th,
                                **summarize(tt, pp, th)})
            if set_name == "realnet":
                pd.DataFrame({"proba": pv, **{k: val[k].to_numpy() for k in KEY if k in val}}).to_parquet(OUT / f"val_pred_{name}.parquet")
            print(f"{set_name} {name}: done ({time.time() - t0:.0f}s)", flush=True)
    res = pd.DataFrame(res)
    res.to_csv(OUT / "cv_val_metrics.csv", index=False)
    (OUT / "chosen.json").write_text(json.dumps({"rf_params": rf_params, "train_rows": len(tr)}, indent=2))
    pd.set_option("display.width", 220)
    print(res.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
