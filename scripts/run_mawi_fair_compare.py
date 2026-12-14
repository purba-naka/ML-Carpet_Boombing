"""Diagnostic: score the frozen D32 models on the same 7 MAWI days as the thesis-scope models, so the
two false alarm rates compare on the same windows. No model, threshold or decision is changed.
Output: reports/thesis_scope/mawi_fair_compare/.
"""
import importlib.util
import json

import joblib
import numpy as np
import pandas as pd

from carpet import config


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, config.ROOT / f"scripts/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    out = config.THESIS_REPORTS / "mawi_fair_compare"
    out.mkdir(parents=True, exist_ok=True)
    final, mawi = load_script("run_thesis_final"), load_script("run_mawi")
    windows = final.mawi_windows()
    d32 = json.loads((config.MODELS / "pl12_declaration.json").read_text())
    rows, scored = [], windows[["trace", "subnet", "w"]].copy()
    for m in ("rf", "xgb"):
        saved = joblib.load(config.MODELS / f"final_pl12_{m}.joblib")
        p = saved["model"].predict_proba(windows[list(saved["features"])].to_numpy())[:, 1]
        scored[f"d32_{m}"] = p
        for thr_name, thr in (("0.5", 0.5), ("low_fpr", saved["d27_threshold"])):
            a = p >= thr
            rows.append({"model_set": "D32 (PNETLab S1+A)", "model": m, "threshold": thr_name,
                         "windows": len(p), "alarm_rate_windows": a.mean(),
                         "subnets": windows.subnet.nunique(),
                         "alarm_rate_subnets": windows.subnet[a].nunique() / windows.subnet.nunique()})
    pred = pd.read_parquet(config.THESIS_REPORTS / "final" / "predictions.parquet")
    for m in ("rf", "xgb"):
        t = pred[(pred.variant == "full") & (pred.model == m) & (pred.test == "mawi")]
        t = scored[["trace", "subnet", "w"]].merge(t, on=["trace", "subnet", "w"], validate="1:1")
        scored[f"thesis_{m}"] = t.proba.to_numpy()
        for thr_name, col in (("0.5", "pred"), ("low_fpr", "pred_low")):
            a = t[col].to_numpy() == 1
            rows.append({"model_set": "thesis-scope full (CIC + PNETLab)", "model": m, "threshold": thr_name,
                         "windows": len(t), "alarm_rate_windows": a.mean(), "subnets": t.subnet.nunique(),
                         "alarm_rate_subnets": t.subnet[a].nunique() / t.subnet.nunique()})
    res = pd.DataFrame(rows)
    res.to_csv(out / "alarm_rates.csv", index=False)
    per_day = scored.assign(**{c: scored[c] >= 0.5 for c in ("d32_rf", "thesis_rf")}).groupby("trace")[
        ["d32_rf", "thesis_rf"]].mean()
    per_day.to_csv(out / "rf_alarm_rate_per_day.csv")
    both = (scored.d32_rf >= 0.5) & (scored.thesis_rf >= 0.5)
    only_d32 = (scored.d32_rf >= 0.5) & (scored.thesis_rf < 0.5)
    only_new = (scored.d32_rf < 0.5) & (scored.thesis_rf >= 0.5)
    overlap = {"both": int(both.sum()), "only_d32": int(only_d32.sum()), "only_thesis": int(only_new.sum()),
               "neither": int((~both & ~only_d32 & ~only_new).sum())}
    (out / "rf_overlap.json").write_text(json.dumps(overlap, indent=2))
    scored.to_parquet(out / "scored.parquet", index=False)
    pd.set_option("display.width", 200)
    print(res.round(3).to_string(index=False))
    print(per_day.round(3))
    print("RF alarm overlap:", overlap)
    print("D32 declared features == thesis features:", list(d32["features"]) == list(final.FEATURES))


if __name__ == "__main__":
    main()
