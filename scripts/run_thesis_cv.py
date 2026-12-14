"""TS-5/TS-6: baselines, tuning (DT8), ablation (PDF 3.2.2.4), SMOTE note (DT9), cross-source (DT11)
and the PDF random split as comparison (DT6). Trainval only: the test partitions never reach this script.

CARPET_CAPTURES=S1,A,B,C RECON_VOLUME=full|matched.
"""
import json
import time

import numpy as np
import pandas as pd
from sklearn.model_selection import ParameterSampler, StratifiedKFold

from carpet import config, evaluate, models, thesis_table, tune

OUT = config.THESIS_REPORTS / f"cv_{config.RECON_VOLUME}"
ABLATION = ("agg", "flow", "agg_flow", "agg_flow_no_dst_count", "agg_flow_no_volume",
            "agg_flow_no_dst_count_no_volume", "agg_flow_no_entropy", "agg_flow_no_src")


def factory(model: str, params: dict):
    if model == "rf":
        return lambda y: models.random_forest(**params)
    p = dict(params)
    f = p.pop("spw_factor", 1.0)
    return lambda y: models.xgboost(evaluate.scale_pos_weight(y) * f, **p)


def cv(df, make, feats, by_source=True) -> dict:
    folds, oof = evaluate.run_cv(df, make, feats, weak_in_train=True)
    out = {k: v for k, v in evaluate.summarize(folds).items() if k.endswith(("_mean", "_std"))}
    out["ms_per_window"] = float(folds.ms_per_window.mean())
    if by_source:
        src = oof.merge(df[["subnet", "w", "source"]], on=["subnet", "w"])
        for s, g in src.groupby("source"):
            sc = evaluate.score(g.label.to_numpy(), g.proba.to_numpy(), g.pred.to_numpy())
            out |= {f"{s}_{k}": sc[k] for k in ("recall", "fpr", "pr_auc")}
    return out


def search(df, model, feats) -> tuple[pd.DataFrame, dict]:
    rows = []
    for i, params in enumerate(ParameterSampler(config.THESIS_TUNE_SPACE[model], n_iter=config.TUNE_COMBINATIONS,
                                                random_state=config.SEED)):
        folds, _ = evaluate.run_cv(df, factory(model, params), feats, weak_in_train=True)
        rows.append({"setting": i, "params": json.dumps(params), "complexity": tune.complexity(model, params),
                     **evaluate.summarize(folds).to_dict()})
    res = pd.DataFrame(rows)
    picked = tune.pick(res)
    default = cv(df, factory(model, {}), feats, by_source=False)["pr_auc_mean"]
    params = {} if picked.pr_auc_mean < default else json.loads(picked.params)
    return res, {"params": params, "picked_pr_auc": picked.pr_auc_mean, "default_pr_auc": default,
                 "range": res.pr_auc_mean.max() - res.pr_auc_mean.min()}


def cross_source(df, model, params, feats) -> list[dict]:
    rows = []
    for a, b in (("cic", "pnetlab"), ("pnetlab", "cic")):
        tr, te = df[df.source == a], df[df.source == b]
        m = factory(model, params)(tr.label)
        m.fit(tr[feats].to_numpy(), tr.label.to_numpy())
        p = m.predict_proba(te[feats].to_numpy())[:, 1]
        rows.append({"model": model, "train": a, "test": b,
                     **evaluate.score(te.label.to_numpy(), p, (p >= 0.5).astype(int))})
    return rows


def random_split(df, model, params, feats) -> dict:
    """DT6 comparison: the PDF scheme, windows shuffled into stratified folds, groups ignored."""
    d = df.copy()
    d["fold"] = -1
    for k, (_, te) in enumerate(StratifiedKFold(config.CV_FOLDS, shuffle=True, random_state=config.SEED)
                                .split(d, d.subclass)):
        d.loc[d.index[te], "fold"] = k
    return cv(d, factory(model, params), feats, by_source=False)


def main() -> None:
    start = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    df = thesis_table.trainval(thesis_table.load())
    feats = list(config.FEATURE_SETS["agg_flow"])
    print(df.groupby(["source", "subclass"]).size().to_dict(), flush=True)

    rows = []
    for name in ("n_unique_dst", "dst_entropy_norm"):
        i = feats.index(name)
        rows.append({"model": f"threshold_{name}", **cv(df, lambda y, i=i: models.SingleFeatureThreshold(i), feats)})
    rows.append({"model": "all_negative", **cv(df, lambda y: models.AllNegative(), feats)})
    folds, _ = evaluate.run_cv(df, factory("rf", {}), feats, weak_in_train=True, shuffle_train_labels=True)
    rows.append({"model": "rf_shuffled_labels", **evaluate.summarize(folds).to_dict()})
    pd.DataFrame(rows).to_csv(OUT / "baselines.csv", index=False)
    print("baselines done", f"({time.time() - start:.0f}s)", flush=True)

    chosen = {}
    for model in ("rf", "xgb"):
        res, chosen[model] = search(df, model, feats)
        res.to_csv(OUT / f"search_{model}.csv", index=False)
        print(model, chosen[model], f"({time.time() - start:.0f}s)", flush=True)
    (OUT / "chosen_params.json").write_text(json.dumps(chosen, indent=2, default=float))

    abl, extra, cross = [], [], []
    for model in ("rf", "xgb"):
        p = chosen[model]["params"]
        for s in ABLATION:
            abl.append({"model": model, "set": s, **cv(df, factory(model, p), list(config.FEATURE_SETS[s]))})
        extra.append({"model": model, "variant": "smote",
                      **cv(df, lambda y, m=model, p=p: models.Smote(factory(m, {**p, **({"class_weight": None} if m == "rf" else {"spw_factor": 1.0 / max(evaluate.scale_pos_weight(y), 1e-9)})})(y)), feats)})
        extra.append({"model": model, "variant": "random_split_pdf", **random_split(df, model, p, feats)})
        cross += cross_source(df, model, p, feats)
        print(model, "ablation/extra done", f"({time.time() - start:.0f}s)", flush=True)
    pd.DataFrame(abl).to_csv(OUT / "ablation.csv", index=False)
    pd.DataFrame(extra).to_csv(OUT / "extra.csv", index=False)
    pd.DataFrame(cross).to_csv(OUT / "cross_source.csv", index=False)
    print(pd.DataFrame(abl)[["model", "set", "recall_mean", "fpr_mean", "pr_auc_mean", "cic_recall", "pnetlab_recall"]].round(3).to_string())
    print(pd.DataFrame(extra)[["model", "variant", "recall_mean", "fpr_mean", "pr_auc_mean"]].round(3).to_string())
    print(pd.DataFrame(cross)[["model", "train", "test", "recall", "fpr", "pr_auc"]].round(3).to_string())
    print(f"done in {time.time() - start:.0f}s -> {OUT}")


if __name__ == "__main__":
    main()
