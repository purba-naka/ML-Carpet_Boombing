"""Phase 10: final evaluation. Train on all of trainval, predict the one shot test set, report, never iterate.

Final mode is the real hold-out and may only be run once. Rehearsal mode (--rehearse) runs the exact
same code path on trainval fold 0 as a fake hold-out, so a mechanical bug burns a fold, not the hold-out.

Everything the run uses is locked in models/pl12_declaration.json (D32), written before the hold-out
exists: RF main, XGBoost comparison (PDF 3.2.4.1), agg_flow, weak in train, the S1+A phase 8 params,
threshold 0.5 for the main numbers and the D27 threshold (FPR <= 1% on CV) as a second operating point.
D31: carpet runs whose condition never occurs among the training carpets are reported apart.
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
from sklearn.metrics import ConfusionMatrixDisplay, PrecisionRecallDisplay, RocCurveDisplay, confusion_matrix

from carpet import config, evaluate, io, models, split, table

FINAL = config.EXPERIMENTS / "phase10_final"
REHEARSAL = config.EXPERIMENTS / "phase10_rehearsal"
DECLARATION = config.MODELS / "pl12_declaration.json"
FIG = config.FIGURES


def one_shot_split(df: pd.DataFrame, rehearse: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    if rehearse:
        tv = table.trainval(df)
        judge = tv.fold.min()
        return tv[tv.fold != judge], tv[tv.fold == judge]
    return table.trainval(df), df[df.partition == split.HOLDOUT]


N_BOOT = 1000
# PL-6: the one-threshold rules tie the models on CV, so they are judged on the same test rows,
# fitted on the same train rows. Without them the final table cannot say whether the model was needed.
BASELINES = {"threshold_dst_entropy_norm": "dst_entropy_norm", "threshold_n_unique_dst": "n_unique_dst",
             "all_negative": None}


def _vector(proto: str, port: str) -> str:
    return "tcpsyn" if proto == "tcp" else {"53": "udp53", "123": "udp123", "0": "udp-rand"}.get(port, f"udp{port}")


def add_conditions(train: pd.DataFrame, test: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run conditions from the attack log (slicing only, never features) and the D31 unseen flag.

    A test carpet window is `unseen_condition` when its vector, its (vector family, subnet) pair, its
    background or its target count never occurs among the training carpet windows.
    """
    log = io.read_attack_log().set_index("run_id")

    def cond(df: pd.DataFrame) -> pd.DataFrame:
        get = lambda f: df.run_id.map(log[f]).astype(str)
        df = df.assign(cond_dst=get("dst"), cond_subnet=df.subnet, cond_background=get("background"),
                       cond_vector=[_vector(a, b) for a, b in zip(get("proto"), get("dst_port"))])
        return df.assign(cond_family_subnet=df.cond_vector.str[:3] + "@" + df.cond_subnet)

    train, test = cond(train), cond(test)
    seen = train[train.label == 1]
    out = []
    for df in (train, test):
        unseen = pd.Series(False, index=df.index)
        for c in ("cond_vector", "cond_family_subnet", "cond_background", "cond_dst"):
            unseen |= ~df[c].isin(set(seen[c]))
        out.append(df.assign(unseen_condition=(df.label == 1) & unseen))
    return out[0], out[1]


def fit(model: str, params: dict, train: pd.DataFrame, cols: list[str]):
    y = train.label.to_numpy()
    if model == "xgb":
        m = models.xgboost(evaluate.scale_pos_weight(pd.Series(y)), **params)
    elif model == "rf":
        m = models.random_forest(**params)
    elif BASELINES[model] is None:
        m = models.AllNegative()
    else:
        m = models.SingleFeatureThreshold(feature_index=cols.index(BASELINES[model]))
    m.fit(train[cols].to_numpy(), y)
    return m


def run_model(name: str, role: str, params: dict, train: pd.DataFrame, test: pd.DataFrame,
              cols: list[str], out, figures, save: bool, where: str, d27: float | None = None) -> dict:
    m = fit(name, params, train, cols)
    X_test = test[cols].to_numpy()
    proba = m.predict_proba(X_test)[:, 1]
    pred = m.predict(X_test)
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        m.predict(X_test)
        times.append((time.perf_counter() - t0) / len(test) * 1000)
    metrics = evaluate.score(test.label.to_numpy(), proba, pred)
    metrics["ms_per_window"] = float(np.median(times))

    if d27 is not None:
        d27_pred = (proba >= d27).astype(int)
        metrics.update({f"d27_{k}": v for k, v in evaluate.score(test.label.to_numpy(), proba, d27_pred).items()
                        if k in ("recall", "precision", "fpr", "tp", "fp", "fn")})
        metrics["d27_threshold"] = d27
    res = test[["subnet", "w", "run_id", "group", "subclass", "status", "near_attack", "label",
                "capture", "unseen_condition", "cond_dst", "cond_vector", "cond_subnet", "cond_background"]].assign(
        proba=proba, pred=pred, d27_pred=(proba >= d27).astype(int) if d27 is not None else pred)
    if role != "baseline":
        carpet = res[res.label == 1]
        by = [carpet.groupby(c).agg(windows=("pred", "size"), runs=("run_id", "nunique"), recall=("pred", "mean"),
                                    recall_d27=("d27_pred", "mean")).reset_index().rename(columns={c: "value"})
              .assign(slice=c) for c in ("unseen_condition", "cond_dst", "cond_vector", "cond_subnet", "cond_background")]
        pd.concat(by).to_csv(out / f"recall_by_condition_{name}.csv", index=False)
        neg = res[res.label == 0].groupby("subclass").agg(windows=("pred", "size"), fpr=("pred", "mean"),
                                                           fpr_d27=("d27_pred", "mean"))
        neg.to_csv(out / f"fpr_by_kind_{name}.csv")
    pd.DataFrame(confusion_matrix(test.label, pred, labels=[0, 1]), columns=["pred_0", "pred_1"],
                 index=["true_0", "true_1"]).to_csv(out / f"confusion_{name}.csv")
    evaluate.per_group(res).to_csv(out / f"per_run_{name}.csv", index=False)
    missed = res[(res.label == 1) & (res.pred == 0)]
    false_alarms = res[(res.label == 0) & (res.pred == 1)]
    missed.to_csv(out / f"missed_{name}.csv", index=False)
    false_alarms.to_csv(out / f"false_alarms_{name}.csv", index=False)

    if role == "main":
        fig, ax = plt.subplots(figsize=(4, 4))
        ConfusionMatrixDisplay.from_predictions(test.label, pred, ax=ax)
        ax.set_title(f"{where}: confusion matrix ({name})")
        fig.tight_layout(); fig.savefig(figures / f"final_confusion_{name}.png", dpi=110); plt.close(fig)
        fig, ax = plt.subplots(figsize=(4.5, 4))
        RocCurveDisplay.from_predictions(test.label, proba, ax=ax)
        ax.set_title(f"{where}: ROC ({name})")
        fig.tight_layout(); fig.savefig(figures / f"final_roc_{name}.png", dpi=110); plt.close(fig)
        fig, ax = plt.subplots(figsize=(4.5, 4))
        PrecisionRecallDisplay.from_predictions(test.label, proba, ax=ax)
        ax.set_title(f"{where}: PR ({name})")
        fig.tight_layout(); fig.savefig(figures / f"final_pr_{name}.png", dpi=110); plt.close(fig)
    if "xgbclassifier" in getattr(m, "named_steps", {}):
        gain = m.named_steps["xgbclassifier"].get_booster().get_score(importance_type="gain")
        gain = pd.Series({cols[int(k[1:])]: v for k, v in gain.items()}).sort_values(ascending=True).tail(15)
        fig, ax = plt.subplots(figsize=(6, 5))
        ax.barh(gain.index, gain.values)
        ax.set_title(f"XGBoost gain importance ({where})")
        fig.tight_layout(); fig.savefig(figures / "final_importance_xgb.png", dpi=110); plt.close(fig)
    boot = evaluate.bootstrap_runs(res, N_BOOT, np.random.default_rng(config.SEED))
    boot = {k: v for k, v in boot.items() if k.split("_q")[0] in ("recall", "precision", "fpr", "pr_auc", "n_runs")}
    if save and role != "baseline":
        joblib.dump({"model": m, "features": cols, "params": params, "role": role, "d27_threshold": d27,
                     "trained_on": "trainval", "declaration": "D32"}, config.MODELS / f"final_pl12_{name}.joblib")
    return {"model": name, "role": role, "n_train": len(train), "n_train_pos": int(train.label.sum()),
            "n_test": len(test), "n_test_pos": int(test.label.sum()), "missed": len(missed),
            "false_alarms": len(false_alarms), **metrics, **boot}


def train_only() -> None:
    """Fit the declared models on all of trainval and save them. No test side, the hold-out is not read.

    Same data, params and seed as --final, so --final later refits the same models (both are deterministic).
    """
    decl = json.loads(DECLARATION.read_text())
    if sorted(config.ACTIVE_CAPTURES) != sorted(decl["training_captures"]):
        sys.exit(f"--train-only needs CARPET_CAPTURES={','.join(decl['training_captures'])}, "
                 f"got {','.join(config.ACTIVE_CAPTURES)}")
    cols = list(decl["features"])
    if cols != list(config.FEATURE_SETS[decl["feature_set"]]):
        raise ValueError("feature set changed since the declaration")
    train = table.trainval(table.load_table())
    keys = pd.util.hash_pandas_object(train[["subnet", "w"]], index=False).sum()
    config.MODELS.mkdir(parents=True, exist_ok=True)
    for name, spec in decl["models"].items():
        m = fit(name, spec["params"], train, cols)
        proba = m.predict_proba(train[cols].to_numpy())[:, 1]
        joblib.dump({"model": m, "features": cols, "params": spec["params"], "role": spec["role"],
                     "d27_threshold": spec["d27_threshold"], "threshold": decl["main_threshold"],
                     "trained_on": decl["training_captures"], "n_train": len(train),
                     "n_train_pos": int(train.label.sum()), "train_keys_hash": int(keys),
                     "declaration": decl["decision"], "trained_by": "run_final.py --train-only"},
                    config.MODELS / f"final_pl12_{name}.joblib")
        print(f"{name} ({spec['role']}): trained on {len(train)} windows ({int(train.label.sum())} carpet), "
              f"train recall {float((proba[train.label == 1] >= 0.5).mean()):.3f}, "
              f"train fpr {float((proba[train.label == 0] >= 0.5).mean()):.3f} "
              f"-> models/final_pl12_{name}.joblib")


def main() -> None:
    start = time.time()
    if len(sys.argv) == 2 and sys.argv[1] == "--train-only":
        return train_only()
    if len(sys.argv) != 2 or sys.argv[1] not in ("--rehearse", "--final"):
        sys.exit("usage: run_final.py --train-only | --rehearse | --final   "
                 "(no flag guesswork: a typo must not run the real thing)")
    rehearse = sys.argv[1] == "--rehearse"
    out, figures = (REHEARSAL, REHEARSAL) if rehearse else (FINAL, FIG)
    out.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    if not rehearse:
        config.MODELS.mkdir(parents=True, exist_ok=True)
        config.TABLES.mkdir(parents=True, exist_ok=True)
    if not rehearse and (FINAL / "metrics.csv").exists():
        sys.exit(f"{FINAL / 'metrics.csv'} exists: the hold-out has been used. One shot only (D32).")
    decl = json.loads(DECLARATION.read_text())
    if not rehearse and sorted(set(config.ACTIVE_CAPTURES) - set(decl["holdout_captures"])) != sorted(decl["training_captures"]):
        sys.exit(f"active captures {config.ACTIVE_CAPTURES} do not match the declaration "
                 f"{decl['training_captures']} + {decl['holdout_captures']}")
    df = table.load_table()
    train, test = one_shot_split(df, rehearse)
    train, test = add_conditions(train, test)
    cols = list(decl["features"])
    if cols != list(config.FEATURE_SETS[decl["feature_set"]]):
        raise ValueError("feature set changed since the declaration")
    forbidden = set(cols) & config.FORBIDDEN_FEATURES
    overlap = set(train.group) & set(test.group)
    holdout_leak = train.capture.isin(config.HOLDOUT_CAPTURES).any()
    partition_leak = not rehearse and (set(train.partition) != {split.TRAINVAL} or set(test.partition) != {split.HOLDOUT})
    problems = []
    if forbidden or overlap or holdout_leak or partition_leak:
        problems.append(f"forbidden={sorted(forbidden)} shared groups={sorted(overlap)} "
                        f"holdout in train={holdout_leak} wrong partitions={partition_leak}")
    if not {0, 1} <= set(train.label.unique()) or not {0, 1} <= set(test.label.unique()):
        problems.append(f"one-class side: train {sorted(train.label.unique())}, "
                        f"test {sorted(test.label.unique())}")
    if not rehearse and not set(config.HOLDOUT_CAPTURES) <= set(test.capture):
        problems.append(f"hold-out captures missing from the test side: "
                        f"{sorted(set(config.HOLDOUT_CAPTURES) - set(test.capture))}")
    if problems:
        raise ValueError("one shot guards failed: " + "; ".join(problems))
    print(f"train {len(train)} windows ({train.group.nunique()} groups, {int(train.label.sum())} carpet), "
          f"test {len(test)} windows ({test.group.nunique()} groups, {int(test.label.sum())} carpet), "
          f"{'REHEARSAL on trainval fold ' + str(test.fold.min()) if rehearse else 'REAL HOLD-OUT'}", flush=True)

    where = f"REHEARSAL trainval fold {test.fold.min()}" if rehearse else "hold-out"
    rows = []
    plan = [("rf", "main"), ("xgb", "comparison")] + [(b, "baseline") for b in BASELINES]
    for name, role in plan:
        spec = decl["models"].get(name, {})
        rows.append(run_model(name, role, spec.get("params", {}), train, test, cols, out, figures,
                              save=not rehearse, where=where, d27=spec.get("d27_threshold")))
        r = rows[-1]
        print(f"{name} ({role}): recall={r['recall']:.3f} precision={r['precision']:.3f} "
              f"fpr={r['fpr']:.3f} pr_auc={r['pr_auc']:.3f} roc_auc={r['roc_auc']:.3f} "
              f"missed={r['missed']} false_alarms={r['false_alarms']}"
              + (f" | d27 thr={r['d27_threshold']:.3f} recall={r['d27_recall']:.3f} fpr={r['d27_fpr']:.3f}"
                 if "d27_threshold" in r else "") + f" ({time.time() - start:.0f}s)", flush=True)
    summary = pd.DataFrame(rows)
    summary.to_csv(out / "metrics.csv", index=False)
    if not rehearse:
        summary.to_csv(config.TABLES / "final_metrics.csv", index=False)
    (out / "config.json").write_text(json.dumps({k: config.snapshot()[k] for k in
                                                 ("SEED", "HOLDOUT_CAPTURES", "FEATURE_SETS")}, indent=2))
    (out / "note.txt").write_text("PL-12 (D32): models/pl12_declaration.json. RF main, XGBoost comparison, "
                                  "agg_flow, weak in train, S1+A phase 8 params, seed 42, threshold 0.5 plus D27. " +
                                  ("REHEARSAL on a trainval fold, hold-out untouched.\n" if rehearse else
                                   "One shot on the real hold-out, no iteration after.\n"))
    print(f"done in {time.time() - start:.0f}s -> {out}")


if __name__ == "__main__":
    main()
