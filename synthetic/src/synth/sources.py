"""Read the two outside sources into our column names: CIC-DDoS2019 attack flows and MAWI benign flows.

CIC-DDoS2019 gives the attack (single victim, CICFlowMeter-V3 CSV). MAWI gives the benign background
(backbone pcap, turned into CSV by our own CICFlowMeter 4.0). Nothing here labels a window.
"""
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd

from carpet.windows import window_keys
from synth import config

STRINGS = ("Src IP", "Dst IP")
INTS = ("ts", "Protocol", "Src Port", "Dst Port")


def normalize_vector(label: pd.Series) -> pd.Series:
    """'DrDoS_DNS' -> 'dns', 'UDP-lag' -> 'udplag', 'BENIGN' -> 'benign'."""
    return (label.astype(str).str.strip().str.lower()
            .str.replace("drdos_", "", regex=False).str.replace("-", "", regex=False))


def cic_columns(header: list[str]) -> dict[str, str]:
    """Raw CIC header name -> our name, for the columns we need plus Label. Raises if one is missing."""
    out = {}
    for raw in header:
        name = raw.strip()
        if name in config.CIC_DROP:
            continue
        name = config.CIC_RENAME.get(name, name)
        if (name in config.NEEDED or name == "Label") and name not in out.values():
            out[raw] = name
    missing = sorted((set(config.NEEDED) | {"Label"}) - set(out.values()))
    if missing:
        raise ValueError(f"CIC CSV lacks columns {missing}")
    return out


def _types(df: pd.DataFrame) -> pd.DataFrame:
    """One dtype per column in every chunk, so the parquet schema never changes halfway."""
    for c in df.columns:
        if c in STRINGS or c in ("file", "vector", "trace"):
            df[c] = df[c].astype(str)
        elif c in INTS:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(-1).astype("int64")
        else:
            df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    return df


def _epoch(t: pd.Series) -> pd.Series:
    return ((t - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s")).astype("int64")


def iter_cic_attack(paths: list[Path], chunksize: int = 500_000) -> Iterator[pd.DataFrame]:
    """Attack flows of CIC-DDoS2019, benign rows dropped. Adds `file` and `vector`.

    The CIC clock is only used for order and gaps inside one file; the time gets rebuilt at injection.
    """
    for path in paths:
        cols = cic_columns(list(pd.read_csv(path, nrows=0).columns))
        for chunk in pd.read_csv(path, usecols=list(cols), chunksize=chunksize, low_memory=False):
            chunk = chunk.rename(columns=cols)
            vector = normalize_vector(chunk.pop("Label"))
            chunk = chunk[vector != config.CIC_BENIGN_LABEL].copy()
            if chunk.empty:
                continue
            t = pd.to_datetime(chunk.pop("Timestamp"), format="ISO8601", errors="coerce")
            chunk = chunk[t.notna()]
            chunk.insert(0, "ts", _epoch(t[t.notna()]))
            chunk.insert(0, "vector", vector[chunk.index])
            chunk.insert(0, "file", path.stem)
            yield _types(chunk.reset_index(drop=True))


def iter_mawi(paths: list[Path], chunksize: int = 500_000) -> Iterator[pd.DataFrame]:
    """MAWI flows from our CICFlowMeter 4.0. IPv4 destinations only. Adds `trace` (file stem)."""
    for path in paths:
        for chunk in pd.read_csv(path, usecols=lambda c: c in config.NEEDED, chunksize=chunksize,
                                 low_memory=False):
            chunk = chunk[chunk["Dst IP"].astype(str).str.count(r"\.") == 3]
            t = pd.to_datetime(chunk.pop("Timestamp"), format=config.MAWI_TIMESTAMP_FORMAT, errors="coerce")
            chunk = chunk[t.notna()].copy()
            chunk.insert(0, "ts", _epoch(t[t.notna()]))
            chunk.insert(0, "trace", path.stem)
            yield _types(chunk.reset_index(drop=True))


def segments(keys: pd.DataFrame) -> pd.DataFrame:
    """Cut the attack flows into runs of RUN_MINUTES. `keys` has file, vector, ts (one row per flow).

    A block is one continuous attack: same file and vector, no pause over SEGMENT_GAP_SECONDS.
    Each block is cut into back to back pieces of the run length; a short last piece is dropped.
    The fold goes to the BLOCK, so two pieces of the same attack never sit in different folds.
    """
    run = config.RUN_MINUTES * 60
    k = keys.sort_values(["file", "vector", "ts"]).reset_index(drop=True)
    new = ((k.file != k.file.shift()) | (k.vector != k.vector.shift())
           | (k.ts - k.ts.shift() > config.SEGMENT_GAP_SECONDS))
    k["block"] = new.cumsum() - 1
    start = k.groupby("block").ts.transform("min")
    k["piece"] = (k.ts - start) // run
    seg = (k.groupby(["block", "piece"])
           .agg(file=("file", "first"), vector=("vector", "first"), n_flows=("ts", "size"))
           .reset_index())
    blocks = k.groupby("block").agg(b_start=("ts", "min"), b_end=("ts", "max"))
    seg = seg.join(blocks, on="block")
    seg["seg_start"] = seg.b_start + seg.piece * run
    seg["seg_end"] = seg.seg_start + run
    seg = seg[seg.seg_end <= seg.b_end + 1].drop(columns=["b_start", "b_end"])
    # Round robin over blocks in a seeded order: every fold gets blocks of as many vectors as possible.
    order = (seg[["block", "vector"]].drop_duplicates().sample(frac=1, random_state=config.SEED)
             .sort_values("vector", kind="stable").reset_index(drop=True))
    order["fold"] = np.arange(len(order)) % config.FOLDS
    seg = seg.merge(order[["block", "fold"]], on="block")
    seg["seg_id"] = seg.file + "|" + seg.vector + "|b" + seg.block.astype(str) + "|p" + seg.piece.astype(str)
    return seg.reset_index(drop=True)


def host_subnets(flows: pd.DataFrame) -> pd.DataFrame:
    """(trace, subnet) pairs busy enough to host a run, with the run start t0 and the benign rate.

    `flows` holds trace, ts, Dst IP and Total Fwd Packet of the MAWI pool. A pair qualifies when every
    window from one before t0 to the end of the run has at least MIN_HOST_FLOWS_PER_WINDOW flows.
    The fold goes to the TRACE, so one trace never feeds two folds.
    """
    out = []
    for trace, f in flows.groupby("trace"):
        first = -(-int(f.ts.min()) // config.WINDOW_SECONDS) * config.WINDOW_SECONDS
        t0 = first + config.LEAD_SECONDS
        need = np.arange(t0 - config.WINDOW_SECONDS, t0 + config.RUN_MINUTES * 60, config.WINDOW_SECONDS)
        if int(f.ts.max()) < need[-1] + config.WINDOW_SECONDS - 1:
            continue                                        # trace too short for the run (tails are excluded anyway)
        keys = window_keys(f).assign(pkts=f["Total Fwd Packet"].to_numpy())
        per = keys[keys.w.isin(need)].groupby(["subnet", "w"]).agg(flows=("pkts", "size"), pkts=("pkts", "sum"))
        per = per.reset_index()
        busy = per[per.flows >= config.MIN_HOST_FLOWS_PER_WINDOW].groupby("subnet").agg(
            windows=("w", "size"), median_ppm=("pkts", "median"))
        busy = busy[busy.windows == len(need)].reset_index()
        out.append(busy.assign(trace=trace, t0=t0))
    if not out:
        raise ValueError("no MAWI trace has a /24 busy enough to host a run")
    hosts = pd.concat(out, ignore_index=True)[["trace", "subnet", "t0", "median_ppm"]]
    traces = sorted(hosts.trace.unique())
    hosts["fold"] = hosts.trace.map({t: i % config.FOLDS for i, t in enumerate(traces)})
    return hosts
