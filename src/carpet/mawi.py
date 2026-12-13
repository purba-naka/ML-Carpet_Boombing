"""MAWI samplepoint-F traces: day registry (D36, D37), flow loading, window table, MAWILab labels.

Flows come from tools/mawi_extract.sh (same CICFlowMeter as sesi B, /24 sample). Test days of the RN
enhancement (D37) are refused unless the caller passes `allow_test=True`, which only the RN final run does.
"""
import os

import numpy as np
import pandas as pd

from carpet import config, features, windows

CSV = config.ROOT / "dataset/mawi/csv"
LAB = config.ROOT / "dataset/mawi/mawilab"
DEV, TRAIN, VAL, TEST = "dev", "train", "val", "test"
# D36 days are dev only (their D32 results are known). D37 roles drawn with seed 42, locked before download.
MAWI_DAYS = {
    "20230115": DEV, "20230401": DEV, "20230701": DEV,
    "20230110": TRAIN, "20230310": TRAIN, "20230505": TRAIN, "20230520": TRAIN, "20230625": TRAIN, "20240101": TRAIN,
    "20230225": VAL, "20230415": VAL,
    "20230205": TEST, "20230325": TEST, "20230610": TEST, "20230801": TEST,
}
MIN_FLOWS = 20
EDGE_TAIL_S = 120
SUMMARY = list(config.FLOW_SUMMARY_COLUMNS)
NEEDED = ["Src IP", "Src Port", "Dst IP", "Dst Port", "Protocol", "Timestamp", *dict.fromkeys(
    ["Flow Duration", "Total Fwd Packet", "Total Length of Fwd Packet", *SUMMARY])]


def trace_id(day: str) -> str:
    return f"{day}1400"


def days(role: str) -> list[str]:
    return sorted(d for d, r in MAWI_DAYS.items() if r == role)


def is_extracted(day: str) -> bool:
    return (CSV / trace_id(day) / ".done").exists()


def read_trace(day: str, allow_test: bool = False) -> pd.DataFrame:
    """IPv4 flows of one day, typed, with epoch `ts`, cleaned with the carpet.clean rule (inf/negative blanked)."""
    if MAWI_DAYS.get(day) == TEST and not (allow_test or os.environ.get("RN_FINAL") == "1"):
        raise PermissionError(f"MAWI {day} is an RN test day (D37): read only by the RN final run")
    parts = []
    for p in sorted((CSV / trace_id(day)).glob("*.csv")):
        for chunk in pd.read_csv(p, usecols=NEEDED, chunksize=1_000_000, low_memory=False):
            if chunk.empty:                      # editcap leaves a header-only last piece on some days
                continue
            chunk = chunk[chunk["Dst IP"].str.count(r"\.") == 3]
            t = pd.to_datetime(chunk.pop("Timestamp"), format=config.TIMESTAMP_FORMAT, errors="coerce")
            chunk = chunk[t.notna()].assign(
                ts=((t[t.notna()] - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s")).astype("int64"))
            num = [c for c in NEEDED if c not in ("Src IP", "Dst IP", "Timestamp")]
            chunk[num] = chunk[num].apply(pd.to_numeric, errors="coerce")
            blank = list(dict.fromkeys([*SUMMARY, "Flow Duration"]))
            v = chunk[blank]
            chunk[blank] = v.mask(np.isinf(v) | (v < 0))
            for c in ("Total Fwd Packet", "Total Length of Fwd Packet"):
                chunk[c] = chunk[c].fillna(0).clip(lower=0)
            parts.append(chunk)
    return pd.concat(parts, ignore_index=True)


def window_table(flows: pd.DataFrame) -> pd.DataFrame:
    """One row per (subnet, w): agg + flow features and a D36 status (quiet, trace edge, ok)."""
    agg = features.build_features(features.pair_counts(windows.assign(flows)))
    flow = features.flow_summary(windows.assign(flows, split=()), SUMMARY)
    t = agg.merge(flow, on=["subnet", "w"], how="left")
    lo, hi = flows.ts.min(), flows.ts.max()
    first_w = lo // config.WINDOW_SECONDS * config.WINDOW_SECONDS
    t["status"] = "ok"
    t.loc[t.n_flows < MIN_FLOWS, "status"] = "exclude_quiet"
    t.loc[t.w == first_w, "status"] = "exclude_edge"
    t.loc[t.w + config.WINDOW_SECONDS > hi - EDGE_TAIL_S, "status"] = "exclude_edge"
    return t


def mawilab_subnets(day: str) -> dict[str, set[str]]:
    """Destination /24s of MAWILab v1.1 events. The CSV header names 10 columns but rows carry 9 values,
    so the label is the last non-empty cell of the row and dstIP is the 4th cell."""
    rows = [line.rstrip("\n").split(",") for line in open(LAB / f"{day}_anomalous_suspicious.csv")][1:]
    out = {"anomalous": set(), "suspicious": set()}
    for r in rows:
        kind = [c.strip() for c in r if c.strip()][-1]
        dst = r[3].strip()
        if kind in out and dst.count(".") == 3:
            out[kind].add(dst.rsplit(".", 1)[0] + ".0/24")
    return out
