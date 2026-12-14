"""TS-3/TS-4: build the CIC reconstruction windows with features, and the PNETLab split that goes with it.

Run with CARPET_CAPTURES=S1,A,B,C (the split with B and C as hold-out). RECON_VOLUME=full|matched (DT14).
"""
import json
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from carpet import config, features, io, recon, windows
from carpet.table import load_table

FLOW_COLS = list(dict.fromkeys([*features.FLOW_COLUMNS, *config.FLOW_SUMMARY_COLUMNS, *config.ARTIFACT_FLOW_COLUMNS]))


def pnet_split(rng: np.random.Generator) -> pd.DataFrame:
    """PNETLab windows with partition and fold. DT3: a share of S1+A benign groups is set aside as the
    background of the CIC test windows, so no CIC test window carries a background the model trained on."""
    t = load_table()[["subnet", "w", "capture", "group", "subclass", "label", "partition", "fold"]]
    benign_groups = t[(t.partition == "trainval") & (t.subclass == "benign")].group.unique()
    n = round(len(benign_groups) * config.RECON_BG_TEST_SHARE)
    reserved = set(rng.choice(np.sort(benign_groups), size=n, replace=False))
    return t.assign(partition=np.where(t.group.isin(reserved), "bg_reserved", t.partition))


def pick_backgrounds(designs: pd.DataFrame, pnet: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    pool = pnet[pnet.subclass == "benign"]
    bg_subnet, bg_w = [], []
    for d in designs.itertuples():
        cand = pool[pool.partition == "bg_reserved"] if d.partition == "test" else \
            pool[(pool.partition == "trainval") & (pool.fold == d.fold)]
        i = rng.integers(len(cand))
        bg_subnet.append(cand.subnet.iloc[i])
        bg_w.append(int(cand.w.iloc[i]))
    return designs.assign(bg_subnet=bg_subnet, bg_w=bg_w)


def background_flows(designs: pd.DataFrame) -> dict[tuple[str, int], pd.DataFrame]:
    """Flows of each chosen PNETLab benign window, including flows that started up to two windows
    earlier: under `spread` a window can hold only the tails of such flows (120 s CICFlowMeter timeout)."""
    step = config.WINDOW_SECONDS
    want: dict[tuple[str, int], set] = {}
    for s, w in set(zip(designs.bg_subnet, designs.bg_w)):
        for k in range(3):
            want.setdefault((s, w - k * step), set()).add((s, w))
    found: dict[tuple[str, int], list[pd.DataFrame]] = {}
    for chunk in io.iter_artifact(config.FLOWS_CLEAN, FLOW_COLS):
        k = windows.window_keys(chunk)
        keys = pd.Series(list(zip(k.subnet, k.w)), index=chunk.index)
        hit = keys.isin(list(want)).to_numpy()
        for key, g in chunk[hit].groupby(keys[hit]):
            for target in want[key]:
                found.setdefault(target, []).append(g)
    return {t: pd.concat(parts, ignore_index=True) for t, parts in found.items()}


def featurize(flows: pd.DataFrame, subnet: str, w: int) -> pd.DataFrame:
    """Features of one built window. Pieces that spill into the next minute are dropped (that minute is not built)."""
    def own(f):
        k = windows.window_keys(f)
        return f[(k.w == w).to_numpy() & (k.subnet == subnet).to_numpy()]
    agg = features.build_features(features.pair_counts(own(windows.assign(flows))))
    whole = own(windows.assign(flows, split=()))
    flow = features.flow_summary(whole, [*config.FLOW_SUMMARY_COLUMNS, *config.ARTIFACT_FLOW_COLUMNS])
    return agg.merge(flow, on=features.KEY, validate="1:1")


def main() -> None:
    start = time.time()
    rng = np.random.default_rng(config.SEED)
    config.RECON_DIR.mkdir(parents=True, exist_ok=True)
    pnet = pnet_split(rng)
    io.write_artifact(pnet, config.PNET_SPLIT, script="scripts/run_recon.py",
                      config_keys=["RECON_BG_TEST_SHARE", "SEED"], inputs=(config.SPLIT,))

    meta_cols = pq.read_table(config.CIC_FLOWS, columns=["vector", "ts", "is_attack", "Dst IP"]).to_pandas()
    att = meta_cols[(meta_cols.is_attack == 1) & (meta_cols["Dst IP"] == config.CIC_VICTIM)]
    counts = att.assign(minute=att.ts // 60).groupby(["vector", "minute"]).size().rename("n_flows").reset_index()
    plan = recon.minute_plan(counts)
    designs = pick_backgrounds(recon.window_designs(plan), pnet, rng)
    print(f"{len(plan)} minutes, {len(designs)} windows to build: "
          f"{designs.groupby(['partition', 'role']).size().to_dict()} ({time.time() - start:.0f}s)", flush=True)
    bg = background_flows(designs)
    print(f"{len(bg)} background windows loaded ({time.time() - start:.0f}s)", flush=True)

    rows = []
    for vector in config.CIC_VECTORS:
        cic = pq.read_table(config.CIC_FLOWS, columns=[*FLOW_COLS, "is_attack"],
                            filters=[("vector", "==", vector)]).to_pandas()
        cic = cic.assign(minute=cic.ts // 60)
        attack = cic[(cic.is_attack == 1) & (cic["Dst IP"] == config.CIC_VICTIM)].groupby("minute")
        benign = cic[(cic.is_attack == 0) & cic["Dst IP"].str.startswith("192.168.50.")].groupby("minute")
        empty = cic.iloc[:0]
        for d in designs[designs.vector == vector].itertuples():
            a = attack.get_group(d.minute) if d.minute in attack.groups else empty
            b = benign.get_group(d.minute) if d.minute in benign.groups else empty
            g = bg[(d.bg_subnet, d.bg_w)]
            g = g.assign(ts=g.ts - d.bg_w + d.w)
            flows = recon.build_window(d, a[FLOW_COLS], b[FLOW_COLS], g[FLOW_COLS], rng)
            rows.append(featurize(flows, d.subnet, d.w))
        print(f"{vector} done, {len(rows)} windows ({time.time() - start:.0f}s)", flush=True)

    feats = pd.concat(rows, ignore_index=True)
    out = designs.merge(feats, on=features.KEY, how="left", validate="1:1")
    missing = out[config.AGG_FEATURES[0]].isna()
    if missing.any():
        raise ValueError(f"{int(missing.sum())} designed windows came out empty")
    if not ((out.label == 1) == (out.role == "carpet")).all():
        raise ValueError("label does not follow the design role")
    path = config.RECON_DIR / "windows.parquet"
    io.write_artifact(out, path, script="scripts/run_recon.py", inputs=(config.CIC_FLOWS, config.PNET_SPLIT),
                      config_keys=["RECON_N", "RECON_SPREADS", "RECON_ZIPF_S", "RECON_PER_MINUTE", "RECON_HARD_HOSTS",
                                   "RECON_MIN_ATTACK_FLOWS", "RECON_TEST_SHARE", "RECON_GAP_MINUTES",
                                   "RECON_BLOCK_MINUTES", "RECON_MATCHED_PKTS", "CIC_VICTIM",
                                   "WINDOW_ASSIGNMENT", "AGG_FEATURES", "FLOW_SUMMARY_COLUMNS"])
    summary = {"plan": plan.groupby(["vector", "partition"]).size().unstack(fill_value=0).to_dict(),
               "windows": out.groupby(["partition", "role"]).size().astype(int).to_dict().__repr__(),
               "pnet_partition": pnet.groupby(["partition", "capture"]).size().astype(int).to_dict().__repr__()}
    (config.THESIS_REPORTS / f"recon_{config.RECON_VOLUME}.json").write_text(json.dumps(summary, indent=2, default=int))
    print(out.groupby(["role"])[["n_unique_dst", "dst_entropy_norm", "total_pkts"]].median())
    print(f"wrote {path} {out.shape} in {time.time() - start:.0f}s")


if __name__ == "__main__":
    main()
