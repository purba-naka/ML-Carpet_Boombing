"""TS-7 (DT15-DT19): declare, rehearse, then score the thesis-scope test data once.

  --declare   train both models per volume variant on all trainval, pick the D27 style threshold from
              out-of-fold CV predictions, write models/thesis_declaration.json and the joblibs.
  --rehearse  same code path, with CV fold 0 playing the test set. Touches no test row.
  --final     score test_cic, test_pnet (B + C) and MAWI new days with the declared models. Refuses a second run.

CARPET_CAPTURES=S1,A,B,C.
"""
import argparse
import importlib.util
import json
import sys
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance

from carpet import config, evaluate, models, thesis_table

DECL = config.MODELS / "thesis_declaration.json"
OUT = config.THESIS_REPORTS / "final"
VARIANTS = ("full", "matched")
MAIN_VARIANT = "full"
FEATURES = list(config.FEATURE_SETS["agg_flow"])
MAWI_DAYS = ("202301101400", "202302051400", "202303251400", "202305201400", "202306101400",
             "202306251400", "202308011400")
MAX_FPR = 0.01


def make(model: str, params: dict, y) -> object:
    if model == "rf":
        return models.random_forest(**params)
    p = dict(params)
    return models.xgboost(evaluate.scale_pos_weight(pd.Series(y)) * p.pop("spw_factor", 1.0), **p)


def low_fpr_threshold(oof: pd.DataFrame) -> float:
    """Smallest threshold whose out-of-fold false positive rate is at most MAX_FPR (D27 rule)."""
    neg = np.sort(oof.loc[oof.label == 0, "proba"].to_numpy())
    k = int(np.floor(MAX_FPR * len(neg)))
    return float(np.nextafter(neg[len(neg) - k - 1], 1.0)) if k < len(neg) else 0.0


def declare() -> None:
    if DECL.exists():
        sys.exit(f"{DECL} exists, the declaration is locked")
    decl = {"date": time.strftime("%Y-%m-%d"), "features": FEATURES, "seed": config.SEED, "main_variant": MAIN_VARIANT,
            "window_assignment": config.WINDOW_ASSIGNMENT, "main_threshold": 0.5, "max_fpr_rule": MAX_FPR,
            "mawi_days": MAWI_DAYS, "main_model": "rf", "comparison_model": "xgb", "variants": {}}
    for v in VARIANTS:
        df = thesis_table.trainval(thesis_table.load(v))
        chosen = json.loads((config.THESIS_REPORTS / f"cv_{v}" / "chosen_params.json").read_text())
        decl["variants"][v] = {"n_train": len(df), "n_pos": int(df.label.sum())}
        for m in ("rf", "xgb"):
            params = chosen[m]["params"]
            _, oof = evaluate.run_cv(df, lambda y: make(m, params, y), FEATURES, weak_in_train=True)
            thr = low_fpr_threshold(oof)
            model = make(m, params, df.label).fit(df[FEATURES].to_numpy(), df.label.to_numpy())
            path = config.MODELS / f"thesis_{v}_{m}.joblib"
            joblib.dump({"model": model, "features": FEATURES}, path)
            decl["variants"][v][m] = {"params": params, "low_fpr_threshold": thr, "file": path.name}
            print(v, m, params, f"threshold {thr:.3f}", flush=True)
    DECL.write_text(json.dumps(decl, indent=2))
    print(f"declared -> {DECL}")


def scored(df: pd.DataFrame, model, thr: float) -> pd.DataFrame:
    t0 = time.perf_counter()
    p = model.predict_proba(df[FEATURES].to_numpy())[:, 1]
    ms = (time.perf_counter() - t0) / max(len(df), 1) * 1000
    return df.assign(proba=p, pred=(p >= 0.5).astype(int), pred_low=(p >= thr).astype(int), ms=ms)


def metric_rows(res: pd.DataFrame, **tags) -> list[dict]:
    out = []
    for name, col in (("0.5", "pred"), ("low_fpr", "pred_low")):
        sc = evaluate.score(res.label.to_numpy(), res.proba.to_numpy(), res[col].to_numpy())
        out.append({**tags, "threshold": name, "n": len(res), "n_pos": int(res.label.sum()),
                    "ms_per_window": float(res.ms.iloc[0]) if len(res) else np.nan, **sc})
    return out


def importance(model, m: str, df: pd.DataFrame) -> pd.DataFrame:
    est = model.steps[-1][1]
    if m == "rf":
        imp = pd.DataFrame({"feature": FEATURES, "impurity": est.feature_importances_})
        perm = permutation_importance(model, df[FEATURES].to_numpy(), df.label.to_numpy(), scoring="average_precision",
                                      n_repeats=10, random_state=config.SEED, n_jobs=-1)
        imp["permutation_pr_auc"] = perm.importances_mean
        return imp.sort_values("permutation_pr_auc", ascending=False)
    gain = est.get_booster().get_score(importance_type="gain")
    return pd.DataFrame({"feature": FEATURES, "gain": [gain.get(f"f{i}", 0.0) for i in range(len(FEATURES))]}
                        ).sort_values("gain", ascending=False)


def read_trace(mawi, trace: str) -> pd.DataFrame:
    """run_mawi.read_trace with every number forced to float64. On 20230610 a chunk kept an object
    column after to_numeric and np.isinf refused it; the D36 script itself stays untouched."""
    num = [c for c in mawi.NEEDED if c not in ("Src IP", "Dst IP", "Timestamp")]
    blank = list(dict.fromkeys([*mawi.SUMMARY, "Flow Duration"]))
    parts = []
    for p in sorted((mawi.CSV / trace).glob("*.csv")):
        for chunk in pd.read_csv(p, usecols=mawi.NEEDED, chunksize=1_000_000, low_memory=False):
            chunk = chunk[chunk["Dst IP"].astype(str).str.count(r"\.") == 3]
            t = pd.to_datetime(chunk.pop("Timestamp"), format=config.TIMESTAMP_FORMAT, errors="coerce")
            chunk = chunk[t.notna()].assign(ts=((t[t.notna()] - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s")).astype("int64"))
            for c in num:
                chunk[c] = pd.to_numeric(chunk[c], errors="coerce").astype("float64")
            v = chunk[blank]
            chunk[blank] = v.mask(np.isinf(v) | (v < 0))
            for c in ("Total Fwd Packet", "Total Length of Fwd Packet"):
                chunk[c] = chunk[c].fillna(0).clip(lower=0)
            chunk[["Src IP", "Dst IP"]] = chunk[["Src IP", "Dst IP"]].astype("string")
            parts.append(chunk)
    return pd.concat(parts, ignore_index=True)


def mawi_windows() -> pd.DataFrame:
    spec = importlib.util.spec_from_file_location("run_mawi", config.ROOT / "scripts/run_mawi.py")
    mawi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mawi)
    parts = []
    for day in MAWI_DAYS:
        if not (mawi.CSV / day / ".done").exists():
            raise ValueError(f"MAWI {day} not extracted")
        t = mawi.window_table(read_trace(mawi, day)).assign(trace=day)
        parts.append(t[t.status == "ok"])
        print(f"MAWI {day}: {len(parts[-1])} windows", flush=True)
    return pd.concat(parts, ignore_index=True).assign(label=0)


def evaluate_split(tests: dict[str, pd.DataFrame], decl: dict, out) -> None:
    rows, detail = [], []
    for v in VARIANTS:
        for m in ("rf", "xgb"):
            saved = joblib.load(config.MODELS / decl["variants"][v][m]["file"])
            if saved["features"] != FEATURES:
                raise ValueError("saved features differ from the declaration")
            thr = decl["variants"][v][m]["low_fpr_threshold"]
            for name, df in tests.items():
                if name == "test_cic" and isinstance(df, dict):
                    df = df[v]
                res = scored(df, saved["model"], thr)
                rows += metric_rows(res, variant=v, model=m, test=name)
                keep = [c for c in ("subnet", "w", "source", "capture", "group", "subclass", "vector", "design_n",
                                    "design_spread", "trace", "label") if c in res]
                detail.append(res[keep + ["proba", "pred", "pred_low"]].assign(variant=v, model=m, test=name))
                if name != "mawi" and v == MAIN_VARIANT:
                    importance(saved["model"], m, df).to_csv(out / f"importance_{name}_{m}.csv", index=False)
    pd.DataFrame(rows).to_csv(out / "metrics.csv", index=False)
    d = pd.concat(detail, ignore_index=True)
    d.to_parquet(out / "predictions.parquet", index=False)
    by = []
    for keys in (["vector"], ["design_n"], ["design_spread"], ["group"], ["subclass"], ["trace"]):
        k = [c for c in keys if c in d]
        part = d.dropna(subset=k)
        part = part[part[k[0]].astype(str) != ""] if k else part
        if k and len(part):
            g = part.groupby(["variant", "model", "test", *k, "label"]).agg(n=("pred", "size"), flagged=("pred", "sum"),
                                                                          mean_proba=("proba", "mean")).reset_index()
            by.append(g.assign(by=k[0]).rename(columns={k[0]: "value"}))
    pd.concat(by, ignore_index=True).to_csv(out / "breakdown.csv", index=False)
    show = pd.DataFrame(rows)
    print(show[["variant", "model", "test", "threshold", "n", "n_pos", "recall", "precision", "f1", "fpr", "pr_auc",
                "roc_auc", "accuracy", "ms_per_window"]].round(3).to_string(index=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--declare", action="store_true")
    g.add_argument("--rehearse", action="store_true")
    g.add_argument("--final", action="store_true")
    a = ap.parse_args()
    if a.declare:
        return declare()
    decl = json.loads(DECL.read_text())
    if a.rehearse:
        out = config.THESIS_REPORTS / "final_rehearsal"
        out.mkdir(parents=True, exist_ok=True)
        # Fold 0 stands in for the test, models refit without it, so no test row is read.
        for v in VARIANTS:
            df = thesis_table.trainval(thesis_table.load(v))
            tr, te = df[df.fold != 0], df[df.fold == 0]
            for m in ("rf", "xgb"):
                model = make(m, decl["variants"][v][m]["params"], tr.label).fit(tr[FEATURES].to_numpy(), tr.label.to_numpy())
                res = scored(te, model, decl["variants"][v][m]["low_fpr_threshold"])
                print(pd.DataFrame(metric_rows(res, variant=v, model=m, test="fold0"))[
                    ["variant", "model", "threshold", "recall", "fpr", "pr_auc"]].round(3).to_string(index=False))
                importance(model, m, te).head(5).to_csv(out / f"importance_{v}_{m}.csv", index=False)
        return print(f"rehearsal ok -> {out}")
    if (OUT / "metrics.csv").exists():
        sys.exit(f"{OUT / 'metrics.csv'} exists: the thesis-scope test was scored. One shot only.")
    OUT.mkdir(parents=True, exist_ok=True)
    tables = {v: thesis_table.load(v) for v in VARIANTS}
    pnet = tables[MAIN_VARIANT]
    pnet = pnet[pnet.partition == "test_pnet"]
    if not set(pnet.capture) == {"B", "C"}:
        raise ValueError(f"test_pnet captures {sorted(set(pnet.capture))}, expected B and C")
    tests = {"test_cic": {v: t[t.partition == "test_cic"] for v, t in tables.items()}, "test_pnet": pnet,
             "mawi": mawi_windows()}
    evaluate_split(tests, decl, OUT)
    (OUT / "note.txt").write_text("Thesis-scope final (DT15-DT19), declared in models/thesis_declaration.json, one shot.\n")
    print(f"done -> {OUT}")


if __name__ == "__main__":
    main()
