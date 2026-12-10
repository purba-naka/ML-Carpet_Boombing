"""Experiments on the synthetic table. Models and params come from D32 as they are: no tuning here.

E1  CV by fold on synthetic data (sanity, and recall per number of targets).
E2  zero-shot by vector (DoLLM): train on TRAIN_VECTORS, test on ZERO_SHOT_VECTORS, folds kept apart.
E3  cross-source: synthetic -> PNETLab trainval (S1+A) and back. Sesi B is never read.
"""
import json

import numpy as np
import pandas as pd

from carpet import config as main
from carpet import evaluate, models
from synth import config

THRESHOLD_FEATURES = ("dst_entropy_norm", "n_unique_dst")
SLICES = ("n_targets", "vector", "intensity", "spread", "sources")


def declaration() -> dict:
    return json.loads(config.DECLARATION.read_text())


def feature_sets(decl: dict) -> dict[str, list[str]]:
    """agg_flow is the D32 set. agg drops the flow summaries: CIC (CICFlowMeter-V3) and ours (4.0) compute
    those columns with different code, so a cross-source result on agg is the cleaner one."""
    return {"agg_flow": list(decl["features"]), "agg": list(main.AGG_FEATURES)}


def _models(decl: dict, cols: list[str], y: pd.Series) -> dict:
    out = {"rf": models.random_forest(**decl["models"]["rf"]["params"]),
           "xgb": models.xgboost(evaluate.scale_pos_weight(y), **decl["models"]["xgb"]["params"])}
    for f in THRESHOLD_FEATURES:
        out[f"threshold_{f}"] = models.SingleFeatureThreshold(cols.index(f))
    return out


def fit_predict(train: pd.DataFrame, test: pd.DataFrame, cols: list[str], decl: dict) -> pd.DataFrame:
    """Test rows with one `proba_<model>` column per model."""
    if train.label.nunique() < 2:
        raise ValueError("training side has one class only")
    out = test.copy()
    for name, m in _models(decl, cols, train.label).items():
        m.fit(train[cols].to_numpy(), train.label.to_numpy())
        out[f"proba_{name}"] = m.predict_proba(test[cols].to_numpy())[:, 1]
    return out


def _usable(t: pd.DataFrame) -> pd.DataFrame:
    return t[t.status == "ok"]


def e1_cv(table: pd.DataFrame, cols: list[str], decl: dict) -> pd.DataFrame:
    t = _usable(table)
    parts = [fit_predict(t[t.fold != f], t[t.fold == f], cols, decl).assign(test_fold=f)
             for f in sorted(t.fold.unique())]
    return pd.concat(parts, ignore_index=True)


def e2_zero_shot(table: pd.DataFrame, cols: list[str], decl: dict) -> pd.DataFrame:
    """Benign windows (no run) go to both sides, split by fold like everything else."""
    t = _usable(table)
    benign = t.scen_id == ""
    seen = benign | t.vector.isin(config.TRAIN_VECTORS)
    unseen = benign | t.vector.isin(config.ZERO_SHOT_VECTORS)
    parts = []
    for f in sorted(t.fold.unique()):
        train, test = t[(t.fold != f) & seen], t[(t.fold == f) & unseen]
        if test.label.sum() and train.label.nunique() == 2:
            parts.append(fit_predict(train, test, cols, decl).assign(test_fold=f))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def pnetlab_trainval() -> pd.DataFrame:
    """S1+A trainval through the main pipeline's own gate. Refuses anything but S1,A."""
    if sorted(main.ACTIVE_CAPTURES) != ["A", "S1"]:
        raise SystemExit("E3 needs CARPET_CAPTURES=S1,A (sesi B is never read here)")
    from carpet import table
    return table.trainval(table.load_table())


def e3_cross(syn: pd.DataFrame, pnet: pd.DataFrame, cols: list[str], decl: dict) -> dict[str, pd.DataFrame]:
    syn = _usable(syn)
    return {"syn_to_pnetlab": fit_predict(syn, pnet, cols, decl),
            "pnetlab_to_syn": fit_predict(pnet, syn, cols, decl)}


def metrics(pred: pd.DataFrame, threshold: float = 0.5) -> pd.DataFrame:
    rows = []
    for c in [c for c in pred.columns if c.startswith("proba_")]:
        p = pred[c].to_numpy()
        rows.append({"model": c.removeprefix("proba_"), "n": len(pred), "n_pos": int(pred.label.sum()),
                     **evaluate.score(pred.label.to_numpy(), p, (p >= threshold).astype(int))})
    return pd.DataFrame(rows)


def recall_by(pred: pd.DataFrame, by: str, threshold: float = 0.5) -> pd.DataFrame:
    """Recall per value of `by` on carpet rows, and flag share on non-carpet rows of the same value."""
    probas = [c for c in pred.columns if c.startswith("proba_")]
    if by not in pred.columns:
        return pd.DataFrame()
    g = pred.assign(**{c: pred[c] >= threshold for c in probas}).groupby([by, "label"])[probas].mean()
    g = g.rename(columns=lambda c: c.removeprefix("proba_")).reset_index()
    g["metric"] = np.where(g.label == 1, "recall", "flag_rate")
    g["windows"] = pred.groupby([by, "label"]).size().to_numpy()
    return g.drop(columns="label")
