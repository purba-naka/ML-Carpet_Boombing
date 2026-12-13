"""Overfitting diagnostics for the D32 models. Diagnostic only: nothing here picks or changes a model.

Run with CARPET_CAPTURES=S1,A,B,C. Trainval CV folds are the ones of split.py (grouped by run). B and C are
only scored with the frozen models saved by run_final.py --final, exactly as in phase10_final / sesiC.
Output: reports/experiments_spread_S1+A+B+C/overfit_analysis/ (csv + png + summary.md).
"""
import json
import sys
import time

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.calibration import calibration_curve
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold

from carpet import config, models, split, table

OUT = config.EXPERIMENTS / "overfit_analysis"
DECL = json.loads((config.MODELS / "pl12_declaration.json").read_text())
COLS = list(DECL["features"])
P = {k: v["params"] for k, v in DECL["models"].items()}
SEED = config.SEED
N_PERM = 30
LC_FRACS = (0.2, 0.4, 0.6, 0.8, 1.0)
LC_REPEATS = 5


def make(name: str, y: np.ndarray, **override):
    params = {**P[name], **override}
    if name == "rf":
        return models.random_forest(**params)
    return models.xgboost(float((y == 0).sum() / max((y == 1).sum(), 1)), **params)


def metrics(y, proba) -> dict:
    proba = np.clip(proba, 1e-6, 1 - 1e-6)
    pred = proba >= 0.5
    both = len(np.unique(y)) == 2
    pos, neg = y == 1, y == 0
    return {"pr_auc": average_precision_score(y, proba) if both else np.nan,
            "roc_auc": roc_auc_score(y, proba) if both else np.nan,
            "recall": pred[pos].mean() if pos.any() else np.nan,
            "fpr": pred[neg].mean() if neg.any() else np.nan,
            "brier": brier_score_loss(y, proba), "log_loss": log_loss(y, proba, labels=[0, 1])}


def cv_oof(tv: pd.DataFrame, name: str, labels: np.ndarray | None = None, folds: np.ndarray | None = None,
           **override) -> tuple[np.ndarray, list[dict]]:
    """Out-of-fold proba over trainval with the split.py folds (or given folds). Also per-fold train scores."""
    y = tv.label.to_numpy() if labels is None else labels
    folds = tv.fold.to_numpy() if folds is None else folds
    X = tv[COLS].to_numpy()
    oof, train_scores = np.zeros(len(tv)), []
    for k in np.unique(folds):
        te, tr = folds == k, folds != k
        m = make(name, y[tr], **override).fit(X[tr], y[tr])
        oof[te] = m.predict_proba(X[te])[:, 1]
        train_scores.append(metrics(y[tr], m.predict_proba(X[tr])[:, 1]))
    return oof, train_scores


def mean_dict(ds: list[dict]) -> dict:
    return pd.DataFrame(ds).mean().to_dict()


def t1_gap(tv, ho) -> pd.DataFrame:
    rows = []
    y = tv.label.to_numpy()
    for name in ("rf", "xgb"):
        oof, tr = cv_oof(tv, name)
        frozen = joblib.load(config.MODELS / f"final_pl12_{name}.joblib")["model"]
        rows.append({"model": name, "set": "1 train (in-sample, fold models)", **mean_dict(tr)})
        rows.append({"model": name, "set": "2 CV out-of-fold (grouped by run)", **metrics(y, oof)})
        for cap in ("B", "C"):
            part = ho[ho.capture == cap]
            rows.append({"model": name, "set": f"3 hold-out {cap} (frozen model)",
                         **metrics(part.label.to_numpy(), frozen.predict_proba(part[COLS].to_numpy())[:, 1])})
    return pd.DataFrame(rows)


def t2_learning_curve(tv) -> pd.DataFrame:
    rng = np.random.default_rng(SEED)
    X, y, folds, groups = tv[COLS].to_numpy(), tv.label.to_numpy(), tv.fold.to_numpy(), tv.group.to_numpy()
    rows = []
    for name in ("rf", "xgb"):
        for frac in LC_FRACS:
            for rep in range(LC_REPEATS if frac < 1 else 1):
                for k in np.unique(folds):
                    te = folds == k
                    train_groups = np.unique(groups[~te])
                    # sample whole runs, stratified so both classes stay present
                    pos_g = np.unique(groups[~te & (y == 1)])
                    neg_g = np.setdiff1d(train_groups, pos_g)
                    pick = np.concatenate([rng.choice(g, max(1, int(round(frac * len(g)))), replace=False)
                                           for g in (pos_g, neg_g)])
                    tr = np.isin(groups, pick) & ~te
                    m = make(name, y[tr]).fit(X[tr], y[tr])
                    rows.append({"model": name, "frac_runs": frac, "rep": rep, "fold": int(k), "n_train": int(tr.sum()),
                                 **{f"train_{a}": b for a, b in metrics(y[tr], m.predict_proba(X[tr])[:, 1]).items()},
                                 **{f"test_{a}": b for a, b in metrics(y[te], m.predict_proba(X[te])[:, 1]).items()}})
    return pd.DataFrame(rows)


def t3_complexity(tv) -> pd.DataFrame:
    y = tv.label.to_numpy()
    grid = [("rf", "max_depth", v) for v in (1, 2, 3, 4, 6, 8, 12, None)] + \
           [("rf", "min_samples_leaf", v) for v in (1, 2, 5, 10, 20)] + \
           [("xgb", "max_depth", v) for v in (1, 2, 3, 4, 6, 8, 10)] + \
           [("xgb", "n_estimators", v) for v in (10, 25, 50, 100, 200, 400, 800)]
    rows = []
    for name, param, v in grid:
        oof, tr = cv_oof(tv, name, **{param: v})
        rows.append({"model": name, "param": param, "value": "None" if v is None else v,
                     "declared": P[name].get(param) == v,
                     **{f"train_{a}": b for a, b in mean_dict(tr).items()},
                     **{f"cv_{a}": b for a, b in metrics(y, oof).items()}})
    return pd.DataFrame(rows)


def t4_permutation(tv) -> pd.DataFrame:
    """Y-randomization: labels shuffled at RUN level (a run keeps one label), so run identity cannot leak."""
    y = tv.label.to_numpy()
    groups = tv.group.to_numpy()
    g_label = tv.groupby("group").label.max()
    rows = []
    for name in ("rf", "xgb"):
        real, _ = cv_oof(tv, name)
        rows.append({"model": name, "perm": -1, **metrics(y, real)})
        for i in range(N_PERM):
            rng = np.random.default_rng(SEED + 1000 + i)
            shuffled = pd.Series(rng.permutation(g_label.to_numpy()), index=g_label.index)
            ys = groups_to_labels(groups, shuffled)
            oof, tr = cv_oof(tv, name, labels=ys)
            rows.append({"model": name, "perm": i, **metrics(ys, oof),
                         **{f"train_{a}": b for a, b in mean_dict(tr).items() if a in ("pr_auc", "recall")}})
    return pd.DataFrame(rows)


def groups_to_labels(groups: np.ndarray, label_of: pd.Series) -> np.ndarray:
    return label_of.reindex(groups).to_numpy().astype(int)


def t5_random_vs_grouped(tv) -> pd.DataFrame:
    y = tv.label.to_numpy()
    rnd = np.zeros(len(tv), dtype=int)
    for k, (_, te) in enumerate(StratifiedKFold(config.CV_FOLDS, shuffle=True, random_state=SEED).split(tv, y)):
        rnd[te] = k
    rows = []
    for name in ("rf", "xgb"):
        g, _ = cv_oof(tv, name)
        r, _ = cv_oof(tv, name, folds=rnd)
        rows += [{"model": name, "cv": "grouped by run (used)", **metrics(y, g)},
                 {"model": name, "cv": "random windows (leaky)", **metrics(y, r)}]
    return pd.DataFrame(rows)


def t6_cross_capture(tv, ho) -> pd.DataFrame:
    rows = []
    for name in ("rf", "xgb"):
        for tr_c, te_c in (("S1", "A"), ("A", "S1"), ("S1", "B"), ("A", "B"), ("S1", "C"), ("A", "C")):
            tr = tv[tv.capture == tr_c]
            te = pd.concat([tv, ho])
            te = te[te.capture == te_c]
            m = make(name, tr.label.to_numpy()).fit(tr[COLS].to_numpy(), tr.label.to_numpy())
            rows.append({"model": name, "train": tr_c, "test": te_c, "n_test": len(te),
                         **metrics(te.label.to_numpy(), m.predict_proba(te[COLS].to_numpy())[:, 1])})
    return pd.DataFrame(rows)


def t7_adversarial(tv, ho) -> pd.DataFrame:
    """Can a classifier tell trainval windows from hold-out windows? AUC 0.5 = same distribution."""
    rows = []
    for cap in ("B", "C"):
        d = pd.concat([tv.assign(is_ho=0), ho[ho.capture == cap].assign(is_ho=1)])
        for subset, part in (("all windows", d), ("carpet only", d[d.label == 1]), ("negatives only", d[d.label == 0])):
            X, y = part[COLS].fillna(-1).to_numpy(), part.is_ho.to_numpy()
            oof = np.zeros(len(part))
            for tr, te in StratifiedKFold(5, shuffle=True, random_state=SEED).split(X, y):
                m = RandomForestClassifier(200, max_depth=6, random_state=SEED, n_jobs=-1).fit(X[tr], y[tr])
                oof[te] = m.predict_proba(X[te])[:, 1]
            m = RandomForestClassifier(200, max_depth=6, random_state=SEED, n_jobs=-1).fit(X, y)
            top = pd.Series(m.feature_importances_, COLS).nlargest(5)
            rows.append({"holdout": cap, "subset": subset, "n_holdout": int(y.sum()), "adv_auc": roc_auc_score(y, oof),
                         "top_shift_features": ", ".join(f"{k} ({v:.2f})" for k, v in top.items())})
    return pd.DataFrame(rows)


def t8_calibration(tv, ho) -> tuple[pd.DataFrame, dict]:
    curves, y = [], tv.label.to_numpy()
    probs = {}
    for name in ("rf", "xgb"):
        oof, _ = cv_oof(tv, name)
        frozen = joblib.load(config.MODELS / f"final_pl12_{name}.joblib")["model"]
        probs[(name, "CV")] = (y, oof)
        for cap in ("B", "C"):
            part = ho[ho.capture == cap]
            probs[(name, cap)] = (part.label.to_numpy(), frozen.predict_proba(part[COLS].to_numpy())[:, 1])
    for (name, s), (yy, pp) in probs.items():
        frac, mean = calibration_curve(yy, pp, n_bins=10, strategy="uniform")
        curves += [{"model": name, "set": s, "mean_pred": a, "frac_pos": b} for a, b in zip(mean, frac)]
        unsure = ((pp > 0.2) & (pp < 0.8)).mean()
        curves.append({"model": name, "set": s, "mean_pred": np.nan, "frac_pos": np.nan, "share_0.2_0.8": unsure,
                       "ece": ece(yy, pp)})
    return pd.DataFrame(curves), probs


def ece(y, p, bins=10) -> float:
    idx = np.minimum((p * bins).astype(int), bins - 1)
    return float(sum(abs(p[idx == b].mean() - y[idx == b].mean()) * (idx == b).mean() for b in range(bins) if (idx == b).any()))


def t9_importance(tv) -> pd.DataFrame:
    X, y, folds = tv[COLS].to_numpy(), tv.label.to_numpy(), tv.fold.to_numpy()
    imp = {}
    for k in np.unique(folds):
        m = make("rf", y[folds != k]).fit(X[folds != k], y[folds != k])
        imp[f"fold{k}"] = m.named_steps["randomforestclassifier"].feature_importances_
    df = pd.DataFrame(imp, index=COLS)
    return df


def main() -> None:
    if sorted(config.ACTIVE_CAPTURES) != ["A", "B", "C", "S1"]:
        sys.exit("needs CARPET_CAPTURES=S1,A,B,C")
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    df = table.load_table()
    tv, ho = table.trainval(df), df[df.partition == split.HOLDOUT]
    print(f"trainval {len(tv)} windows ({tv.group.nunique()} groups), hold-out {len(ho)}", flush=True)

    gap = t1_gap(tv, ho); gap.to_csv(OUT / "1_gap.csv", index=False); print("1 gap", f"{time.time()-t0:.0f}s", flush=True)
    lc = t2_learning_curve(tv); lc.to_csv(OUT / "2_learning_curve.csv", index=False); print("2 lc", f"{time.time()-t0:.0f}s", flush=True)
    cx = t3_complexity(tv); cx.to_csv(OUT / "3_complexity.csv", index=False); print("3 cx", f"{time.time()-t0:.0f}s", flush=True)
    pm = t4_permutation(tv); pm.to_csv(OUT / "4_permutation.csv", index=False); print("4 perm", f"{time.time()-t0:.0f}s", flush=True)
    rg = t5_random_vs_grouped(tv); rg.to_csv(OUT / "5_random_vs_grouped.csv", index=False)
    xc = t6_cross_capture(tv, ho); xc.to_csv(OUT / "6_cross_capture.csv", index=False)
    av = t7_adversarial(tv, ho); av.to_csv(OUT / "7_adversarial.csv", index=False); print("5-7", f"{time.time()-t0:.0f}s", flush=True)
    cal, probs = t8_calibration(tv, ho); cal.to_csv(OUT / "8_calibration.csv", index=False)
    imp = t9_importance(tv); imp.to_csv(OUT / "9_importance_by_fold.csv")
    rho = imp.corr(method="spearman").to_numpy()[np.triu_indices(imp.shape[1], 1)]
    top5 = [set(imp[c].nlargest(5).index) for c in imp]
    stab = {"spearman_min": rho.min(), "spearman_mean": rho.mean(),
            "top5_in_every_fold": sorted(set.intersection(*top5)), "top5_any_fold": sorted(set.union(*top5))}
    (OUT / "9_importance_stability.json").write_text(json.dumps(stab, indent=2, default=float))

    # figures
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, name in zip(axes, ("rf", "xgb")):
        g = lc[lc.model == name].groupby("frac_runs")[["train_log_loss", "test_log_loss", "train_pr_auc", "test_pr_auc"]].mean()
        ax.plot(g.index, g.train_log_loss, "o-", label="train log-loss"); ax.plot(g.index, g.test_log_loss, "o-", label="CV log-loss")
        ax2 = ax.twinx(); ax2.plot(g.index, g.test_pr_auc, "s--", color="g", label="CV PR-AUC"); ax2.set_ylim(0.8, 1.01)
        ax.set_title(f"learning curve {name}"); ax.set_xlabel("fraction of training runs"); ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout(); fig.savefig(OUT / "2_learning_curve.png", dpi=110); plt.close(fig)
    fig, axes = plt.subplots(1, 4, figsize=(16, 3.6))
    for ax, (key, g) in zip(axes, cx.groupby(["model", "param"], sort=False)):
        x = g.value.astype(str)
        ax.plot(x, g.train_log_loss, "o-", label="train"); ax.plot(x, g.cv_log_loss, "o-", label="CV")
        d = g[g.declared]
        if len(d): ax.axvline(str(d.value.iloc[0]), color="r", ls=":", label="D32")
        ax.set_title(f"{key[0]} {key[1]} (log-loss)"); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(OUT / "3_complexity.png", dpi=110); plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, name in zip(axes, ("rf", "xgb")):
        g = pm[pm.model == name]
        ax.hist(g[g.perm >= 0].pr_auc, bins=15, label="shuffled labels"); ax.axvline(g[g.perm < 0].pr_auc.iloc[0], color="r", label="real")
        ax.set_title(f"permutation test {name} (CV PR-AUC)"); ax.legend()
    fig.tight_layout(); fig.savefig(OUT / "4_permutation.png", dpi=110); plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, name in zip(axes, ("rf", "xgb")):
        for s in ("CV", "B", "C"):
            sub = cal[(cal.model == name) & (cal.set == s)].dropna(subset=["mean_pred"])
            ax.plot(sub.mean_pred, sub.frac_pos, "o-", label=s)
        ax.plot([0, 1], [0, 1], "k:"); ax.set_title(f"reliability {name}"); ax.legend()
    fig.tight_layout(); fig.savefig(OUT / "8_calibration.png", dpi=110); plt.close(fig)

    pd.set_option("display.width", 200)
    print(gap.round(3).to_string(index=False))
    print(lc.groupby(["model", "frac_runs"])[["n_train", "train_pr_auc", "test_pr_auc", "train_log_loss", "test_log_loss", "test_recall", "test_fpr"]].mean().round(3).to_string())
    print(cx[["model", "param", "value", "declared", "train_log_loss", "cv_log_loss", "train_pr_auc", "cv_pr_auc", "cv_recall", "cv_fpr"]].round(3).to_string(index=False))
    for name in ("rf", "xgb"):
        g = pm[pm.model == name]; real = g[g.perm < 0].pr_auc.iloc[0]; sh = g[g.perm >= 0]
        print(f"perm {name}: real CV PR-AUC {real:.3f}; shuffled mean {sh.pr_auc.mean():.3f} max {sh.pr_auc.max():.3f}; "
              f"shuffled train PR-AUC {sh.train_pr_auc.mean():.3f}; p = {(1 + (sh.pr_auc >= real).sum()) / (1 + len(sh)):.3f}")
    print(rg.round(3).to_string(index=False)); print(xc.round(3).to_string(index=False)); print(av.round(3).to_string(index=False))
    print(cal[cal.mean_pred.isna()][["model", "set", "share_0.2_0.8", "ece"]].round(3).to_string(index=False))
    print(json.dumps(stab, default=float))
    print(f"done in {time.time()-t0:.0f}s -> {OUT}")


if __name__ == "__main__":
    main()
