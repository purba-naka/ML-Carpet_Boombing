"""Step 4: E1 (CV), E2 (zero-shot by vector), E3 (cross-source with PNETLab S1+A trainval).

    python synthetic/scripts/s4_experiments.py e1 e2
    CARPET_CAPTURES=S1,A python synthetic/scripts/s4_experiments.py e3
"""
import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_root / "src"), str(_root / "synthetic" / "src")]

import pandas as pd  # noqa: E402

from synth import config, experiments as ex  # noqa: E402


def save(name: str, pred: pd.DataFrame, slices: tuple[str, ...]) -> None:
    out = config.REPORTS / name
    out.mkdir(parents=True, exist_ok=True)
    m = ex.metrics(pred)
    m.to_csv(out / "metrics.csv", index=False)
    for s in slices:
        r = ex.recall_by(pred, s)
        if not r.empty:
            r.to_csv(out / f"by_{s}.csv", index=False)
    pred.drop(columns=[c for c in pred.columns if c not in ("subnet", "w", "trace", "run_id", "scen_id", "label",
                                                           "subclass", *ex.SLICES) and not c.startswith("proba_")]
              ).to_parquet(out / "predictions.parquet", index=False)
    print(f"--- {name}\n{m[['model', 'n', 'n_pos', 'recall', 'precision', 'fpr', 'pr_auc']].round(3).to_string(index=False)}")


if __name__ == "__main__":
    todo = set(sys.argv[1:])
    if not todo or todo - {"e1", "e2", "e3"}:
        sys.exit(__doc__)
    decl = ex.declaration()
    syn = pd.read_parquet(config.TABLE)
    for fs, cols in ex.feature_sets(decl).items():
        if "e1" in todo:
            save(f"e1_cv_{fs}", ex.e1_cv(syn, cols, decl), ex.SLICES)
        if "e2" in todo:
            pred = ex.e2_zero_shot(syn, cols, decl)
            if pred.empty:
                print(f"--- e2_zero_shot_{fs}: no fold has unseen-vector carpet windows")
            else:
                save(f"e2_zero_shot_{fs}", pred, ex.SLICES)
        if "e3" in todo:
            for name, pred in ex.e3_cross(syn, ex.pnetlab_trainval(), cols, decl).items():
                save(f"e3_{name}_{fs}", pred, ("run_id", "subclass", *ex.SLICES))
