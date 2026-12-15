"""Parity of carpet.live (deployment scorer) with the RN pipeline. Reads existing data only, writes a report.

(a) batch: live features/proba vs the RN tables
    - sesi B and C raw CSVs vs data/realnet/pnet.parquet (the rows run_rn_final scored for B/C)
    - MAWI val days raw CSVs vs data/realnet/mawi_<day>.parquet benign rows (variant -1)
    - MAWI test days: proba of benign windows vs reports/realnet/final/mawi_test_pred_rf.parquet
      (raw CSVs read again for parity only; nothing is evaluated or chosen here)
(b) streaming: WindowStream fed in chunks (flows sorted by end time) vs the live batch, on sesi C and one
    MAWI val day.
Output: reports/realnet/deploy/parity.csv
"""
import time

import numpy as np
import pandas as pd

from carpet import config, live, mawi, realnet

OUT = config.REPORTS / "realnet/deploy"
DATA = config.ROOT / "data/realnet"
PREFIXES = ("198.51.100.", "203.0.113.")
FEATS = list(realnet.REALNET_FEATURES)


def compare(name: str, a: pd.DataFrame, b: pd.DataFrame, bundle: dict, proba_b: str | None = None) -> dict:
    m = a.merge(b, on=["subnet", "w"], suffixes=("", "_b"))
    diff = {c: float(np.nanmax(np.abs(m[c].astype(float) - m[c + "_b"].astype(float)))) if len(m) else np.nan
            for c in FEATS if c + "_b" in m}
    pa = bundle["model"].predict_proba(m[FEATS].to_numpy(dtype=float))[:, 1]
    pb = m[proba_b].to_numpy() if proba_b else bundle["model"].predict_proba(m[[c + "_b" for c in FEATS]].to_numpy(dtype=float))[:, 1]
    row = {"check": name, "rows_live": len(a), "rows_ref": len(b), "matched": len(m),
           "has_history_equal": bool((m.has_history.astype(bool) == m.has_history_b.astype(bool)).all()) if "has_history_b" in m else None,
           "max_feature_diff": max(diff.values()) if diff else np.nan,
           "worst_feature": max(diff, key=diff.get) if diff else "",
           "max_proba_diff": float(np.max(np.abs(pa - pb))) if len(m) else np.nan,
           "alarm_equal_main": bool(((pa >= bundle["thresholds"]["main"]) == (pb >= bundle["thresholds"]["main"])).all())}
    print(row, flush=True)
    return row


def by_end(flows: pd.DataFrame) -> pd.DataFrame:
    end = flows.ts + flows["Flow Duration"].fillna(0) / 1e6
    return flows.iloc[np.argsort(end.to_numpy(), kind="stable")].reset_index(drop=True)


def stream(flows: pd.DataFrame, chunks: int) -> tuple[pd.DataFrame, int]:
    st, out = live.WindowStream(), []
    for idx in np.array_split(np.arange(len(flows)), chunks):
        st.add(flows.iloc[idx])
        out.append(st.release())
    out.append(st.release(flush=True))
    return pd.concat(out, ignore_index=True), st.late


def main() -> None:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    bundle = live.load_model("rf")
    rows = []
    pnet = pd.read_parquet(DATA / "pnet.parquet")
    flows_c = None
    for cap, path in (("B", "dataset/sesiB/csv/sesiB_all.csv"), ("C", "dataset/sesiC/csv/sesiC_all.csv")):
        fl = live.read_csvs([config.ROOT / path], PREFIXES)
        a = live.add_baseline(live.window_table(fl))
        ref = pnet[pnet.capture == cap]
        rows.append(compare(f"a: sesi {cap}, all windows vs pnet.parquet", a, ref, bundle))
        used = ref[(ref.partition == "holdout") & ref.has_history]
        rows.append(compare(f"a: sesi {cap}, windows scored by run_rn_final", a, used, bundle))
        if cap == "C":
            flows_c, batch_c = fl, a
    for day in mawi.days(mawi.VAL):
        fl = live.read_csvs(sorted((mawi.CSV / mawi.trace_id(day)).glob("*.csv")))
        a = live.add_baseline(live.window_table(fl))
        ref = pd.read_parquet(DATA / f"mawi_{day}.parquet")
        ref = ref[ref.variant == -1]
        rows.append(compare(f"a: MAWI val {day}, benign windows vs mawi_{day}.parquet", a, ref, bundle))
        if day == mawi.days(mawi.VAL)[0]:
            flows_v, batch_v = fl, a
    pred = pd.read_parquet(config.REPORTS / "realnet/final/mawi_test_pred_rf.parquet")
    for day in mawi.days(mawi.TEST):
        fl = live.read_csvs(sorted((mawi.CSV / mawi.trace_id(day)).glob("*.csv")))
        a = live.add_baseline(live.window_table(fl))
        ref = pred[(pred.day == day) & (pred.group == day + "|" + pred.subnet)].assign(has_history=True)
        rows.append(compare(f"a: MAWI test {day}, benign proba vs final predictions", a, ref.rename(columns={"proba": "proba_b"}),
                            bundle, proba_b="proba_b"))
    for name, fl, batch in (("b: stream vs batch, sesi C (sorted by flow end)", flows_c, batch_c),
                            (f"b: stream vs batch, MAWI val {mawi.days(mawi.VAL)[0]}", flows_v, batch_v)):
        s, late = stream(by_end(fl), 40)
        r = compare(name, s, batch, bundle)
        r["late_flows"] = late
        r["duplicated_windows"] = int(s.duplicated(["subnet", "w"]).sum())
        rows.append(r)
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "parity.csv", index=False)
    pd.set_option("display.width", 250)
    print(out.to_string(index=False))
    print(f"done in {time.time() - t0:.0f}s -> {OUT / 'parity.csv'}")


if __name__ == "__main__":
    main()
