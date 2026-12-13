"""RN: PNETLab windows (S1, A, B, C) with the realnet features, labels and partitions. D37 R1, R5.

Run with CARPET_CAPTURES=S1,A,B,C after the main pipeline (features_agg, windows_labeled, split exist).
Intensity and reflection come from flows_clean; the baseline from features_agg over every window with
traffic, on a full minute grid per segment (a capture's run of windows with no gap above 10 minutes).
Output: data/realnet/pnet.parquet (all windows; usable ones carry label, partition, fold).
"""
import sys
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from carpet import config, features, io, realnet, windows

OUT = config.ROOT / "data/realnet"
SEGMENT_GAP_S = 600


def segments(t: pd.DataFrame) -> pd.Series:
    t = t.sort_values(["capture", "w"])
    w = t.drop_duplicates(["capture", "w"])[["capture", "w"]]
    cap = w.capture.astype(str).to_numpy()
    ws = w.w.to_numpy()
    new = np.r_[True, (cap[1:] != cap[:-1]) | (np.diff(ws) > SEGMENT_GAP_S)]
    w["segment"] = [f"{c}#{n}" for c, n in zip(cap, np.cumsum(new))]
    return w


def main() -> None:
    if sorted(config.ACTIVE_CAPTURES) != ["A", "B", "C", "S1"]:
        sys.exit("needs CARPET_CAPTURES=S1,A,B,C")
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    f = pq.ParquetFile(config.FLOWS_CLEAN)
    cols = ["Src IP", "Src Port", "Dst IP", "Protocol", "ts", "Flow Duration", "Total Fwd Packet",
            "Total Length of Fwd Packet", "capture"]
    cache = OUT / "pnet_flowparts.parquet"
    pairs, sports, cap_of = [], [], []
    for i in ([] if cache.exists() else range(f.num_row_groups)):
        fl = f.read_row_group(i, columns=cols).to_pandas()
        pairs.append(features.pair_counts(windows.assign(fl)))
        sports.append(realnet.sport_counts(fl))
        k = windows.window_keys(fl)
        cap_of.append(pd.DataFrame({"subnet": k.subnet, "w": k.w, "capture": fl.capture}).drop_duplicates())
        if i % 10 == 0:
            print(f"row group {i + 1}/{f.num_row_groups} ({time.time() - t0:.0f}s)", flush=True)
    if not cache.exists():
        inten = realnet.intensity_from_pairs(features.combine_pairs(pairs))
        refl = realnet.reflection_from_sports(pd.concat(sports, ignore_index=True))
        cap = pd.concat(cap_of).drop_duplicates(["subnet", "w"])
        inten.merge(refl, on=["subnet", "w"], how="outer").merge(cap, on=["subnet", "w"], how="outer").to_parquet(cache)
    parts = pd.read_parquet(cache)
    cap = parts[["subnet", "w", "capture"]]
    inten = parts[["subnet", "w", *realnet.INTENSITY_FEATURES]]
    refl = parts[["subnet", "w", *realnet.REFLECT_FEATURES]]
    agg = io.read_artifact(config.FEATURES_AGG)
    t = agg.merge(cap, on=["subnet", "w"], how="left").merge(inten, on=["subnet", "w"], how="left") \
        .merge(refl, on=["subnet", "w"], how="left")
    t = t.merge(segments(t), on=["capture", "w"], how="left")
    t = realnet.baseline_features(t)
    lab = pd.read_parquet(config.WINDOWS_LABELED)
    split = pd.read_parquet(config.SPLIT)
    keep_lab = [c for c in ("subnet", "w", "run_id", "group", "subclass", "status", "label", "near_attack") if c in lab]
    t = t.merge(lab[keep_lab], on=["subnet", "w"], how="left")
    keep_split = [c for c in ("subnet", "w", "partition", "fold") if c in split]
    t = t.merge(split[keep_split], on=["subnet", "w"], how="left")
    t["source"] = "pnet"
    t.to_parquet(OUT / "pnet.parquet", index=False)
    u = t[t.partition.notna()]
    print(f"{len(t):,} windows, {len(u):,} usable, has_history {u.has_history.mean():.3f}, "
          f"null new features {int(u[list(realnet.NEW_FEATURES)].isna().any(axis=1).sum())} ({time.time() - t0:.0f}s)")
    u = u[u.capture.isin(["S1", "A"])]           # diagnostics on training captures only (D38)
    print(u.groupby(["capture", "subclass"])[["n_unique_dst_ratio", "mean_pkts_per_dst", "top20_share"]].median().round(2))


if __name__ == "__main__":
    main()
