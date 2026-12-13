"""D35: score sesi C once with the frozen D32 models, next to B and B+C. Never trains the models again.

Run with CARPET_CAPTURES=S1,A,B,C. The RF and XGBoost come from models/final_pl12_*.joblib as saved by
`run_final.py --final`. The one-threshold baselines are refitted on the same trainval rows (deterministic).
B predictions must match reports/experiments_spread_S1+A+B/phase10_final, else the run stops before writing.
"""
import json
import sys

import joblib
import numpy as np
import pandas as pd

from carpet import config, evaluate, split, table

sys.path.insert(0, str(config.ROOT / "scripts"))
import run_final  # noqa: E402

OUT = config.EXPERIMENTS / "sesiC_supplementary"
B_FINAL = config.REPORTS / f"experiments_spread_S1+A+B/phase10_final/metrics.csv"
N_BOOT = 1000


def scopes(res: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """C_tcp: the TCP runs (C-C03, C-C05, C-F02). C_no_tcp: the rest of C, UDP runs and benign."""
    c = res[res.capture == "C"]
    tcp = c.run_id.isin(set(c.run_id[c.cond_vector == "tcpsyn"]))
    return {"B": res[res.capture == "B"], "C": c, "C_no_tcp": c[~tcp], "C_tcp": c[tcp], "B+C": res}


def main() -> None:
    if sorted(config.ACTIVE_CAPTURES) != ["A", "B", "C", "S1"]:
        sys.exit("needs CARPET_CAPTURES=S1,A,B,C")
    if (OUT / "metrics.csv").exists():
        sys.exit(f"{OUT / 'metrics.csv'} exists: sesi C has been scored. One shot only (D35).")
    decl = json.loads(run_final.DECLARATION.read_text())
    cols = list(decl["features"])
    df = table.load_table()
    train, test = table.trainval(df), df[df.partition == split.HOLDOUT]
    train, test = run_final.add_conditions(train, test)
    keep = ["subnet", "w", "run_id", "group", "subclass", "status", "near_attack", "label", "capture",
            "unseen_condition", "cond_dst", "cond_vector", "cond_subnet", "cond_background"]
    X = test[cols].to_numpy()

    preds = {}
    for name in ("rf", "xgb"):
        saved = joblib.load(config.MODELS / f"final_pl12_{name}.joblib")
        if list(saved["features"]) != cols:
            raise ValueError(f"{name}: saved features differ from the declaration")
        proba = saved["model"].predict_proba(X)[:, 1]
        preds[name] = (proba, saved.get("d27_threshold"))
    for name in run_final.BASELINES:
        m = run_final.fit(name, {}, train, cols)
        preds[name] = (m.predict_proba(X)[:, 1], None)

    b_ref = pd.read_csv(B_FINAL).set_index("model")
    rows, problems = [], []
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (proba, d27) in preds.items():
        res = test[keep].assign(proba=proba, pred=(proba >= 0.5).astype(int))
        res["d27_pred"] = (proba >= d27).astype(int) if d27 is not None else res.pred
        for scope, part in scopes(res).items():
            y = part.label.to_numpy()
            m = evaluate.score(y, part.proba.to_numpy(), part.pred.to_numpy())
            if d27 is not None:
                m |= {f"d27_{k}": v for k, v in evaluate.score(y, part.proba.to_numpy(), part.d27_pred.to_numpy()).items()
                      if k in ("recall", "fpr", "tp", "fp")}
            boot = evaluate.bootstrap_runs(part, N_BOOT, np.random.default_rng(config.SEED))
            boot = {k: v for k, v in boot.items() if k.split("_q")[0] in ("recall", "fpr", "n_runs")}
            rows.append({"model": name, "scope": scope, "n": len(part), "n_pos": int(y.sum()), **m, **boot})
            if scope == "B":
                for k in ("tp", "fp", "tn", "fn"):
                    if int(m[k]) != int(b_ref.loc[name, k]):
                        problems.append(f"{name} B {k}: {m[k]} here vs {b_ref.loc[name, k]} in phase10_final")
        if name in ("rf", "xgb"):
            c = res[res.capture == "C"]
            evaluate.per_group(c).to_csv(OUT / f"per_run_C_{name}.csv", index=False)
            c[(c.label == 1) & (c.pred == 0)].to_csv(OUT / f"missed_C_{name}.csv", index=False)
            c[(c.label == 0) & (c.pred == 1)].to_csv(OUT / f"false_alarms_C_{name}.csv", index=False)
            c[c.label == 0].groupby("subclass").agg(windows=("pred", "size"), fpr=("pred", "mean"),
                                                    fpr_d27=("d27_pred", "mean")).to_csv(OUT / f"fpr_by_kind_C_{name}.csv")
    if problems:
        raise ValueError("B predictions differ from phase10_final, nothing written:\n  " + "\n  ".join(problems))
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "metrics.csv", index=False)
    (OUT / "note.txt").write_text("D35: sesi C scored once with the frozen D32 models (final_pl12_*.joblib), "
                                  "no retraining. B rows reproduce phase10_final exactly. C deviations in IMPLEMENTATION.md.\n")
    show = ["model", "scope", "n", "n_pos", "recall", "precision", "fpr", "pr_auc", "tp", "fp", "fn",
            "recall_q025", "recall_q975", "n_runs"]
    print(out[[c for c in show if c in out]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
