"""Overfitting diagnostics for the thesis-scope models (diagnostic only, no model or threshold is changed).

Test rows were already scored once by run_thesis_final.py; here they are only re-read to compare
train, CV and test numbers. Nothing learned here feeds back into the declared models.
CARPET_CAPTURES=S1,A,B,C RECON_VOLUME=full.
"""
import json
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, log_loss, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

from carpet import config, evaluate, thesis_table

OUT = config.THESIS_REPORTS / "overfit"
DECL = json.loads((config.MODELS / "thesis_declaration.json").read_text())
FEATS = list(DECL["features"])
V = "full"


def build(m: str, y, **over):
    p = {**DECL["variants"][V][m]["params"], **over}
    from carpet import models
    if m == "rf":
        return models.random_forest(**p)
    f = p.pop("spw_factor", 1.0)
    return models.xgboost(evaluate.scale_pos_weight(pd.Series(y)) * f, **p)


def scores(y, p) -> dict:
    pred = (p >= 0.5).astype(int)
    s = evaluate.score(y, p, pred)
    return {"pr_auc": s["pr_auc"], "roc_auc": s["roc_auc"], "recall": s["recall"], "fpr": s["fpr"],
            "f1": s["f1"], "logloss": log_loss(y, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1])}


def oof(tv, m, labels=None, folds=None, **over):
    """Out-of-fold proba plus mean train-fold scores."""
    y = tv.label.to_numpy() if labels is None else labels
    folds = tv.fold.to_numpy() if folds is None else folds
    X = tv[FEATS].to_numpy()
    p, train = np.zeros(len(tv)), []
    for k in np.unique(folds):
        tr, te = folds != k, folds == k
        mod = build(m, y[tr], **over).fit(X[tr], y[tr])
        p[te] = mod.predict_proba(X[te])[:, 1]
        train.append(scores(y[tr], mod.predict_proba(X[tr])[:, 1]))
    return p, pd.DataFrame(train).mean().to_dict()


def ece(y, p, bins=10) -> float:
    b = np.minimum((p * bins).astype(int), bins - 1)
    return float(sum(abs(p[b == i].mean() - y[b == i].mean()) * (b == i).mean() for i in range(bins) if (b == i).any()))


def t1_gap(tv, tests, pred) -> pd.DataFrame:
    rows = []
    for m in ("rf", "xgb"):
        full = joblib.load(config.MODELS / DECL["variants"][V][m]["file"])["model"]
        rows.append({"model": m, "stage": "train (all trainval, in-sample)",
                     **scores(tv.label.to_numpy(), full.predict_proba(tv[FEATS].to_numpy())[:, 1])})
        p, tr = oof(tv, m)
        rows.append({"model": m, "stage": "train folds (mean)", **tr})
        rows.append({"model": m, "stage": "CV out-of-fold", **scores(tv.label.to_numpy(), p)})
        for name in ("test_cic", "test_pnet"):
            d = pred[(pred.variant == V) & (pred.model == m) & (pred.test == name)]
            rows.append({"model": m, "stage": name, **scores(d.label.to_numpy(), d.proba.to_numpy())})
    return pd.DataFrame(rows)


def t2_learning_curve(tv) -> pd.DataFrame:
    """Share of train groups kept per fold (test fold unchanged). Still rising = more data would help."""
    rng = np.random.default_rng(config.SEED)
    rows = []
    for frac in (0.2, 0.4, 0.6, 0.8, 1.0):
        for m in ("rf", "xgb"):
            res = []
            for k in range(config.CV_FOLDS):
                te = tv[tv.fold == k]
                tr = tv[tv.fold != k]
                groups = tr.group.unique()
                keep = rng.choice(groups, size=max(2, int(round(frac * len(groups)))), replace=False)
                tr = tr[tr.group.isin(keep)]
                if tr.label.nunique() < 2:
                    continue
                mod = build(m, tr.label).fit(tr[FEATS].to_numpy(), tr.label.to_numpy())
                res.append({"train_" + k_: v for k_, v in scores(tr.label.to_numpy(), mod.predict_proba(tr[FEATS].to_numpy())[:, 1]).items()}
                           | {"cv_" + k_: v for k_, v in scores(te.label.to_numpy(), mod.predict_proba(te[FEATS].to_numpy())[:, 1]).items()})
            rows.append({"model": m, "train_share": frac, **pd.DataFrame(res).mean().to_dict(),
                         "cv_pr_auc_std": pd.DataFrame(res).cv_pr_auc.std()})
    return pd.DataFrame(rows)


def t3_complexity(tv) -> pd.DataFrame:
    rows = []
    for d in (2, 3, 4, 6, 8, 12, 20, None):
        p, tr = oof(tv, "rf", max_depth=d)
        rows.append({"model": "rf", "param": "max_depth", "value": str(d), "train_pr_auc": tr["pr_auc"],
                     "train_logloss": tr["logloss"], **{f"cv_{k}": v for k, v in scores(tv.label.to_numpy(), p).items()}})
    for n in (10, 25, 50, 100, 200, 400, 800):
        p, tr = oof(tv, "xgb", n_estimators=n)
        rows.append({"model": "xgb", "param": "n_estimators", "value": str(n), "train_pr_auc": tr["pr_auc"],
                     "train_logloss": tr["logloss"], **{f"cv_{k}": v for k, v in scores(tv.label.to_numpy(), p).items()}})
    return pd.DataFrame(rows)


def t4_permutation(tv, real: float, n: int = 30) -> pd.DataFrame:
    """Y-randomization. Labels are shuffled within each source, folds kept. A model that still scores
    well on shuffled labels memorises rows; the grouped CV must fall to the base rate."""
    rng = np.random.default_rng(config.SEED)
    rows = []
    for i in range(n):
        y = tv.label.to_numpy().copy()
        for s in tv.source.unique():
            idx = np.flatnonzero(tv.source.to_numpy() == s)
            y[idx] = rng.permutation(y[idx])
        p, tr = oof(tv, "rf", labels=y)
        rows.append({"repeat": i, "cv_pr_auc": average_precision_score(y, p), "train_pr_auc": tr["pr_auc"]})
    out = pd.DataFrame(rows)
    out.attrs["p_value"] = float((1 + (out.cv_pr_auc >= real).sum()) / (n + 1))
    out.attrs["real"] = real
    return out


def t5_split_schemes(tv) -> pd.DataFrame:
    """Same model, three fold schemes. Random > grouped means neighbouring windows leak in a random split."""
    y = tv.label.to_numpy()
    schemes = {"grouped (used)": tv.fold.to_numpy()}
    f = np.zeros(len(tv), int)
    for k, (_, te) in enumerate(StratifiedKFold(5, shuffle=True, random_state=config.SEED).split(tv, tv.subclass)):
        f[te] = k
    schemes["random window (PDF)"] = f.copy()
    # Leave-one-source-out-like: whole CIC vectors as folds, PNETLab by capture.
    unit = np.where(tv.source == "cic", tv.vector, tv.capture)
    f2 = pd.factorize(unit)[0]
    schemes["leave one vector/capture out"] = f2
    rows = []
    for name, folds in schemes.items():
        for m in ("rf", "xgb"):
            p, tr = oof(tv, m, folds=folds)
            rows.append({"scheme": name, "model": m, "n_folds": len(np.unique(folds)), "train_pr_auc": tr["pr_auc"],
                         **{f"cv_{k}": v for k, v in scores(y, p).items()}})
    return pd.DataFrame(rows)


def t6_adversarial(tv, tests) -> pd.DataFrame:
    """Can a forest tell trainval windows from test windows? Grouped 5 fold AUC; 0.5 = same distribution."""
    rows = []
    for name, te in tests.items():
        for src in sorted(tv.source.unique()):
            a = tv[tv.source == src]
            if name == "test_cic" and src != "cic" or name == "test_pnet" and src != "pnetlab":
                continue
            d = pd.concat([a.assign(is_test=0), te.assign(is_test=1)], ignore_index=True)
            d["group"] = d.group.astype(str)
            X, y = d[FEATS].fillna(-1).to_numpy(), d.is_test.to_numpy()
            p = np.zeros(len(d))
            for tr, ts in StratifiedGroupKFold(5, shuffle=True, random_state=config.SEED).split(X, y, d.group):
                mod = RandomForestClassifier(200, max_depth=8, random_state=config.SEED, n_jobs=-1).fit(X[tr], y[tr])
                p[ts] = mod.predict_proba(X[ts])[:, 1]
            mod = RandomForestClassifier(200, max_depth=8, random_state=config.SEED, n_jobs=-1).fit(X, y)
            top = pd.Series(mod.feature_importances_, FEATS).nlargest(3)
            rows.append({"train_side": src, "test": name, "auc": roc_auc_score(y, p),
                         "top_shift_features": ", ".join(f"{k} {v:.2f}" for k, v in top.items())})
    return pd.DataFrame(rows)


def t7_calibration(tv, pred) -> pd.DataFrame:
    rows = []
    for m in ("rf", "xgb"):
        p, _ = oof(tv, m)
        y = tv.label.to_numpy()
        rows.append({"model": m, "set": "CV out-of-fold", "ece": ece(y, p), "brier": float(np.mean((p - y) ** 2))})
        for name in ("test_cic", "test_pnet"):
            d = pred[(pred.variant == V) & (pred.model == m) & (pred.test == name)]
            yy, pp = d.label.to_numpy(), d.proba.to_numpy()
            rows.append({"model": m, "set": name, "ece": ece(yy, pp), "brier": float(np.mean((pp - yy) ** 2))})
        d = pred[(pred.variant == V) & (pred.model == m) & (pred.test == "mawi")]
        rows.append({"model": m, "set": "mawi (all label 0)", "ece": np.nan, "brier": float(np.mean(d.proba ** 2)),
                     "mean_proba": float(d.proba.mean())})
    return pd.DataFrame(rows)


def t8_importance_stability(tv) -> pd.DataFrame:
    from scipy.stats import spearmanr
    imps = []
    for k in range(config.CV_FOLDS):
        tr = tv[tv.fold != k]
        mod = build("rf", tr.label).fit(tr[FEATS].to_numpy(), tr.label.to_numpy())
        imps.append(pd.Series(mod.steps[-1][1].feature_importances_, FEATS))
    M = pd.concat(imps, axis=1)
    rho = [spearmanr(M[i], M[j]).statistic for i in range(5) for j in range(i + 1, 5)]
    top = [set(M[i].nlargest(5).index) for i in range(5)]
    return pd.DataFrame({"feature": FEATS, "mean": M.mean(1), "std": M.std(1)}).sort_values("mean", ascending=False) \
        .assign(spearman_min=min(rho), spearman_mean=float(np.mean(rho)),
                top5_in_every_fold=", ".join(sorted(set.intersection(*top))))


def t9_bootstrap(pred, n=2000) -> pd.DataFrame:
    rng = np.random.default_rng(config.SEED)
    rows = []
    for m in ("rf", "xgb"):
        for name in ("test_cic", "test_pnet"):
            d = pred[(pred.variant == V) & (pred.model == m) & (pred.test == name)]
            b = evaluate.bootstrap_runs(d.assign(group=d.group.astype(str)), n, rng)
            rows.append({"model": m, "test": name, **b})
    return pd.DataFrame(rows)


def t10_gap_per_slice(tv, pred) -> pd.DataFrame:
    """CV vs test recall for the hard slices (small N, NTP, B/C runs). A drop only on test = overfit to train slices."""
    p, _ = oof(tv, "rf")
    o = tv.assign(proba=p, pred=(p >= 0.5).astype(int))
    t = pred[(pred.variant == V) & (pred.model == "rf") & (pred.test != "mawi")]
    rows = []
    for col in ("design_n", "vector", "subclass"):
        for val, g in o[o.source == "cic"].groupby(col):
            tt = t[(t.test == "test_cic") & (t[col] == val)]
            for lab in (0, 1):
                a, b = g[g.label == lab], tt[tt.label == lab]
                if len(a) and len(b):
                    rows.append({"slice": f"cic {col}={val}", "label": lab, "cv_flag_rate": a.pred.mean(), "cv_n": len(a),
                                 "test_flag_rate": b.pred.mean(), "test_n": len(b)})
    for val, g in o[o.source == "pnetlab"].groupby("subclass"):
        b = t[(t.test == "test_pnet") & (t.subclass == val)]
        rows.append({"slice": f"pnetlab subclass={val}", "label": int(g.label.iloc[0]), "cv_flag_rate": g.pred.mean(),
                     "cv_n": len(g), "test_flag_rate": b.pred.mean(), "test_n": len(b)})
    return pd.DataFrame(rows)


def main() -> None:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    df = thesis_table.load(V)
    tv = thesis_table.trainval(df)
    pred = pd.read_parquet(config.THESIS_REPORTS / "final" / "predictions.parquet")
    tests = {"test_cic": df[df.partition == "test_cic"], "test_pnet": df[df.partition == "test_pnet"]}
    mawi = pred[(pred.variant == V) & (pred.model == "rf") & (pred.test == "mawi")]
    results = {}

    def save(name, tab):
        tab.to_csv(OUT / f"{name}.csv", index=False)
        results[name] = tab
        print(f"--- {name} ({time.time() - t0:.0f}s)\n{tab.round(3).to_string(index=False)}", flush=True)

    save("t1_gap", t1_gap(tv, tests, pred))
    save("t2_learning_curve", t2_learning_curve(tv))
    save("t3_complexity", t3_complexity(tv))
    real = results["t1_gap"].query("model == 'rf' and stage == 'CV out-of-fold'").pr_auc.iloc[0]
    perm = t4_permutation(tv, real)
    save("t4_permutation", perm)
    print(f"permutation: real CV PR-AUC {real:.3f}, shuffled mean {perm.cv_pr_auc.mean():.3f} "
          f"max {perm.cv_pr_auc.max():.3f}, base rate {tv.label.mean():.3f}, p = {perm.attrs['p_value']:.3f}")
    save("t5_split_schemes", t5_split_schemes(tv))
    save("t6_adversarial", t6_adversarial(tv, tests))
    save("t7_calibration", t7_calibration(tv, pred))
    save("t8_importance_stability", t8_importance_stability(tv).head(12))
    save("t9_bootstrap", t9_bootstrap(pred)[["model", "test", "n_runs", "recall_q025", "recall_q50", "recall_q975",
                                              "fpr_q025", "fpr_q975", "pr_auc_q025", "pr_auc_q975"]])
    save("t10_gap_per_slice", t10_gap_per_slice(tv, pred))
    (OUT / "permutation_p.json").write_text(json.dumps({"real": real, "p_value": perm.attrs["p_value"],
                                                        "base_rate": float(tv.label.mean())}))
    print(f"done in {time.time() - t0:.0f}s -> {OUT}")


if __name__ == "__main__":
    main()
