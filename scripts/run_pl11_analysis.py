"""PL-11 analysis on trainval: recall per run condition, FPR per negative kind, cross-capture,
the D27 operating point, and what sets the missed small carpets apart. Hold-out untouched.

Run factors come from the attack log and are used here to slice results only, never as features.
"""
import json
import time

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from carpet import config, evaluate, io, models, table

OUT = config.EXPERIMENTS / "pl11_analysis"
CHOSEN = config.EXPERIMENTS / "phase8_tuning" / "chosen_params.json"
SET = "agg_flow"
MAX_FPR = 0.01


def factory(model: str):
    params = json.loads(CHOSEN.read_text())[f"{model}_{SET}_weak1"]["params"]
    if model == "rf":
        return lambda y: models.random_forest(**params)
    return lambda y: models.xgboost(evaluate.scale_pos_weight(y), **params)


def vector(row) -> str:
    if row.run_proto == "tcp":
        return "tcpsyn"
    return {"53": "udp53", "123": "udp123", "0": "udp-rand"}.get(str(row.run_dst_port), f"udp{row.run_dst_port}")


def operating_point(oof: pd.DataFrame) -> dict:
    """D27: lowest threshold whose out of fold FPR stays at or under MAX_FPR."""
    neg = np.sort(oof.proba[oof.label == 0].to_numpy())[::-1]
    k = int(np.floor(MAX_FPR * len(neg)))
    thr = float(np.nextafter(neg[k], 1)) if k < len(neg) else 0.0
    pred = oof.proba >= thr
    return {"threshold": thr, "recall": float(pred[oof.label == 1].mean()),
            "fpr": float(pred[oof.label == 0].mean()), "n_neg": len(neg)}


def main() -> None:
    start = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    df = table.trainval(table.load_table())
    log = io.read_attack_log().set_index("run_id")
    for f in ("dst", "proto", "dst_port", "n_src", "spread", "background"):
        df[f"run_{f}"] = df.run_id.map(log[f]).astype(str)
    cols = list(config.FEATURE_SETS[SET])

    oofs = {}
    for model in ("rf", "xgb"):
        _, oof = evaluate.run_cv(df, factory(model), cols, weak_in_train=True)
        oofs[model] = oof.merge(df[["subnet", "w", "capture", *[c for c in df if c.startswith("run_") and c != "run_id"]]],
                                on=["subnet", "w"])
    _, thr = evaluate.run_cv(df, lambda y: models.SingleFeatureThreshold(0), ["dst_entropy_norm"], weak_in_train=True)
    oofs["threshold_entropy"] = thr.merge(df[["subnet", "w", "capture", *[c for c in df if c.startswith("run_") and c != "run_id"]]],
                                          on=["subnet", "w"])

    # Per capture
    rows = []
    for name, o in oofs.items():
        for cap, g in o.groupby("capture"):
            rows.append({"model": name, "capture": cap, "recall": g.pred[g.label == 1].mean(),
                         "fpr": g.pred[g.label == 0].mean(), "pr_auc": average_precision_score(g.label, g.proba),
                         "pos": int(g.label.sum()), "neg": int((g.label == 0).sum())})
    per_capture = pd.DataFrame(rows)
    per_capture.to_csv(OUT / "per_capture.csv", index=False)
    print(per_capture.round(3).to_string(index=False))

    # Recall per run condition (carpet only), FPR per negative kind
    rf = oofs["rf"]
    carpet = rf[rf.label == 1].copy()
    carpet["vector"] = carpet.apply(vector, axis=1)
    carpet["subnet2"] = carpet.subnet.str.startswith("203.")
    slices = []
    for by in ("run_dst", "vector", "run_n_src", "run_spread", "run_background", "subnet2"):
        s = carpet.groupby(["capture", by]).agg(windows=("pred", "size"), recall=("pred", "mean"),
                                                runs=("run_id", "nunique")).reset_index()
        slices.append(s.rename(columns={by: "value"}).assign(slice=by))
    slices = pd.concat(slices)[["slice", "capture", "value", "runs", "windows", "recall"]]
    slices.to_csv(OUT / "recall_by_condition.csv", index=False)
    print(slices.round(3).to_string(index=False))
    fpr = rf[rf.label == 0].groupby(["capture", "subclass"]).agg(windows=("pred", "size"), fpr=("pred", "mean"),
                                                                max_proba=("proba", "max")).reset_index()
    fpr.to_csv(OUT / "fpr_by_kind.csv", index=False)
    print(fpr.round(3).to_string(index=False))

    # D27 operating point from out of fold predictions
    op = {m: operating_point(oofs[m]) for m in ("rf", "xgb")}
    (OUT / "operating_point.json").write_text(json.dumps(op, indent=2))
    print("D27 operating point:", json.dumps(op))
    for m in ("rf", "xgb"):
        o = oofs[m]
        hit = o[(o.label == 1)].assign(p=o.proba >= op[m]["threshold"]).groupby("run_id").p.mean()
        print(m, "recall per A carpet run at D27 threshold:", hit[hit.index.str.startswith("A-")].round(2).to_dict())

    # Cross capture: train on one capture, test on the other
    cross = []
    for tr, te in (("S1", "A"), ("A", "S1")):
        a, b = df[df.capture == tr], df[df.capture == te]
        for model in ("rf", "xgb"):
            m = factory(model)(a.label)
            m.fit(a[cols].to_numpy(), a.label.to_numpy())
            p = m.predict_proba(b[cols].to_numpy())[:, 1]
            pred = p >= 0.5
            cross.append({"train": tr, "test": te, "model": model, "recall": pred[b.label == 1].mean(),
                          "fpr": pred[b.label == 0].mean(), "pr_auc": average_precision_score(b.label, p)})
    cross = pd.DataFrame(cross)
    cross.to_csv(OUT / "cross_capture.csv", index=False)
    print(cross.round(3).to_string(index=False))

    # Small carpets missed in A versus everything else in A: medians of the aggregate features
    a = df[df.capture == "A"].copy()
    missed = {"A-C01", "A-C02", "A-C03"}
    a["kind"] = np.where(a.run_id.isin(missed), "carpet_missed",
                         np.where(a.label == 1, "carpet_caught", a.subclass))
    agg_cols = [c for c in config.FEATURE_SETS["agg"]]
    med = a.groupby("kind")[agg_cols].median().T
    med.to_csv(OUT / "small_carpet_medians.csv")
    print(med.round(3).to_string())
    (OUT / "note.txt").write_text("PL-11 analysis on trainval S1+A, agg_flow, phase 8 params, weak in train. "
                                 "Run factors slice results only. Hold-out untouched.\n")
    print(f"done in {time.time() - start:.0f}s -> {OUT}")


if __name__ == "__main__":
    main()
