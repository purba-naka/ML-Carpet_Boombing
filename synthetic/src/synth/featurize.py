"""Windows, labels and features of one MAWI trace with its injected runs, through the main pipeline code.

Window assignment (spread), the 12 aggregate features and the 33 flow summaries come from src/carpet
unchanged, so a synthetic window and a PNETLab window are computed the same way.
Labels come from the design only (which run sat where), never from a measured feature.
"""
import numpy as np
import pandas as pd

from carpet import config as main
from carpet import features, windows
from synth import config

KEY = ["subnet", "w"]


def clean(flows: pd.DataFrame) -> pd.DataFrame:
    """Same rule as carpet.clean: an inf or negative cell is blanked, the flow stays."""
    cols = [c for c in main.FLOW_SUMMARY_COLUMNS if c in flows.columns]
    v = flows[cols]
    flows[cols] = v.mask(np.isinf(v) | (v < 0))
    for c in ("Total Fwd Packet", "Total Length of Fwd Packet"):
        flows[c] = flows[c].fillna(0).clip(lower=0)
    return flows


def window_features(flows: pd.DataFrame) -> pd.DataFrame:
    """One row per (subnet, w): AGG_FEATURES + FLOW_FEATURES."""
    agg = features.build_features(features.pair_counts(windows.assign(flows)))
    flow = features.flow_summary(windows.assign(flows, split=()), list(main.FLOW_SUMMARY_COLUMNS))
    return agg.merge(flow, on=KEY, how="left")


def label_windows(feats: pd.DataFrame, runs: pd.DataFrame, trace: str, fold: int) -> pd.DataFrame:
    """Label, status and run facts per window, from the design rows `runs` of this trace.

    In the run: carpet -> 1, focused -> 0 (subclass focused). Right after the run, where spread
    tails and the 120 s flow timeout still carry attack packets: status exclude_tail.
    Everything else: benign, kept only if it has at least MIN_HOST_FLOWS_PER_WINDOW flows (P9 style).
    """
    out = feats.assign(trace=trace, fold=fold, label=0, subclass="benign", status="ok", scen_id="",
                       vector="", n_targets=0, spread="", sources="", intensity=np.nan)
    run_s = config.RUN_MINUTES * 60
    for r in runs.itertuples():
        same = out.subnet == r.subnet
        inside = same & (out.w >= r.t0) & (out.w < r.t0 + run_s)
        tail = same & (out.w >= r.t0 + run_s) & (out.w < r.t0 + run_s + config.TAIL_SECONDS)
        out.loc[inside, ["label", "subclass", "scen_id", "vector", "n_targets", "spread", "sources", "intensity"]] = [
            int(r.kind == "carpet"), r.kind, r.scen_id, r.vector, r.n_targets, r.spread, r.sources, r.intensity]
        out.loc[tail, ["status", "scen_id"]] = ["exclude_tail", r.scen_id]
    benign = out.scen_id == ""
    out.loc[benign & (out.n_flows < config.MIN_HOST_FLOWS_PER_WINDOW), "status"] = "exclude_quiet"
    out["group"] = np.where(benign, trace + "|" + out.subnet, out.scen_id)
    return out


def build_trace(benign: pd.DataFrame, attacks: list[pd.DataFrame], runs: pd.DataFrame, trace: str,
                fold: int) -> pd.DataFrame:
    cols = ["ts", *(c for c in config.NEEDED if c != "Timestamp")]
    flows = clean(pd.concat([benign[cols], *(a[cols] for a in attacks)], ignore_index=True))
    return label_windows(window_features(flows), runs, trace, fold)


def sample_negatives(table: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Keep every run window, and NEG_WINDOWS_PER_POS untouched benign windows per carpet window, per fold."""
    usable = table[table.status == "ok"]
    runs = usable[usable.scen_id != ""]
    parts = [runs]
    for fold, b in usable[usable.scen_id == ""].groupby("fold"):
        n = int((runs[runs.fold == fold].label == 1).sum()) * config.NEG_WINDOWS_PER_POS
        parts.append(b.sample(n=min(n, len(b)), random_state=int(rng.integers(2**31))))
    return pd.concat(parts, ignore_index=True)
