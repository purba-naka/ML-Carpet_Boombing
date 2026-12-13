"""RN enhancement features (D37 R1, R5): per-subnet baseline, intensity and reflection.

Baseline: for every (subnet, w) the 20th percentile of the same subnet's value over the windows before it,
at most BASELINE_MAX of them and at least BASELINE_K (D38: a fixed 5 window history was absorbed by a
12 minute attack after 5 minutes). Minutes with no traffic count as 0, so the series runs on a full minute grid per
segment (a capture session or a MAWI trace). A window with fewer than K minutes of segment before it
has no baseline and gets `has_history = False`.
"""
import numpy as np
import pandas as pd

from carpet import config
from carpet.windows import KEY, window_keys

BASELINE_K = 5
BASELINE_MAX = 60
BASELINE_Q = 0.2
BASELINE_OF = ("n_unique_dst", "dst_entropy_norm", "total_pkts", "n_unique_src")
REFLECT_PORTS = (53, 123, 161, 389, 1900, 11211, 19, 17)
BASELINE_FEATURES = tuple(f"{x}_{k}" for x in BASELINE_OF for k in ("ratio", "delta"))
INTENSITY_FEATURES = ("bytes_per_dst", "top20_share")
REFLECT_FEATURES = ("reflect_sport_share", "sport_entropy_norm")
NEW_FEATURES = BASELINE_FEATURES + INTENSITY_FEATURES + REFLECT_FEATURES
# D38: reflection only in the ablation (testbed attacks are direct floods, reflect_sport_share is 0 on them)
REALNET_FEATURES = tuple(config.AGG_FEATURES) + BASELINE_FEATURES + INTENSITY_FEATURES


def intensity_from_pairs(pairs: pd.DataFrame) -> pd.DataFrame:
    """bytes_per_dst and top20_share (packet share of the busiest 20% of destination hosts, at least one)."""
    per_dst = pairs.groupby([*KEY, "dst"], as_index=False)[["pkts", "bytes"]].sum()
    per_dst = per_dst[per_dst.groupby(KEY).pkts.transform("sum") > 0]
    per_dst = per_dst.sort_values([*KEY, "pkts"], ascending=[True, True, False])
    per_dst["rank"] = per_dst.groupby(KEY).cumcount()
    n = per_dst.groupby(KEY).dst.transform("size")
    top = per_dst[per_dst["rank"] < np.ceil(0.2 * n)]
    g = per_dst.groupby(KEY)
    out = pd.DataFrame({"bytes_per_dst": g.bytes.sum() / g.size(),
                        "top20_share": top.groupby(KEY).pkts.sum() / g.pkts.sum()})
    return out.reset_index()


def sport_counts(flows: pd.DataFrame) -> pd.DataFrame:
    """Flows per (subnet, w, Src Port), window of the flow start (split=() style). Sum chunks with .sum()."""
    k = window_keys(flows)
    return (pd.DataFrame({"subnet": k.subnet, "w": k.w, "sport": flows["Src Port"].astype("int64"), "n": 1})
            .groupby([*KEY, "sport"], as_index=False).n.sum())


def reflection_from_sports(counts: pd.DataFrame) -> pd.DataFrame:
    c = counts.groupby([*KEY, "sport"], as_index=False).n.sum()
    total = c.groupby(KEY).n.transform("sum")
    p = c.n / total
    c["h"] = -(p * np.log2(p))
    c["refl"] = np.where(c.sport.isin(REFLECT_PORTS), c.n, 0)
    g = c.groupby(KEY)
    k = g.size()
    out = pd.DataFrame({"reflect_sport_share": g.refl.sum() / g.n.sum(),
                        "sport_entropy_norm": np.where(k > 1, g.h.sum() / np.log2(k.clip(lower=2)), 0.0)})
    return out.reset_index()


def baseline_features(table: pd.DataFrame, segment: str = "segment",
                      bounds: dict | None = None) -> pd.DataFrame:
    """Adds BASELINE_FEATURES and `has_history` to a (segment, subnet, w) table holding BASELINE_OF.

    The segment's minute grid runs from its first to its last window over all subnets, so a subnet that
    is silent before its first flow gets zeros, not a missing history.
    """
    w0 = config.WINDOW_SECONDS
    parts = []
    for seg, t in table.groupby(segment, sort=False):
        lo, hi = bounds[seg] if bounds and seg in bounds else (t.w.min(), t.w.max())
        lo, hi = min(lo, t.w.min()), max(hi, t.w.max())   # spread windows can run past the trace end
        grid_w = np.arange(lo, hi + w0, w0)
        for subnet, s in t.groupby("subnet", sort=False):
            full = (s.set_index("w")[list(BASELINE_OF)].reindex(grid_w, fill_value=0))
            base = full.shift(1).rolling(BASELINE_MAX, min_periods=BASELINE_K).quantile(BASELINE_Q)
            b = base.loc[s.w.to_numpy()]
            row = pd.DataFrame({segment: seg, "subnet": subnet, "w": s.w.to_numpy(),
                                "has_history": b.notna().all(axis=1).to_numpy()})
            for x in BASELINE_OF:
                v = s[x].to_numpy(dtype=float)
                row[f"{x}_ratio"] = v / (b[x].to_numpy() + 1.0)
                row[f"{x}_delta"] = v - b[x].to_numpy()
            parts.append(row)
    return table.merge(pd.concat(parts, ignore_index=True), on=[segment, "subnet", "w"], how="left",
                       validate="1:1")


INJECT_MINUTES = 7          # attack minutes 6..12 of a 15 min trace: 5 minutes of history before, edge after
INJECT_START_MINUTE = 6
HOST_MINUTES = range(1, 13)  # a host /24 needs >= MIN_FLOWS benign flows in each of these minutes
INTENSITIES = (0.5, 2.0, 10.0)


def inject_run(run: pd.DataFrame, host_subnet: str, t0: int, target_ppm: float,
               rng: np.random.Generator) -> tuple[pd.DataFrame, dict]:
    """One PNETLab attack run moved onto a MAWI /24 (D37 R4, R8). Labels come from this design, not from features.

    A random INJECT_MINUTES slice of the run is shifted to start at t0. Its target hosts map one to one onto
    random hosts of `host_subnet`. Volume is brought down to `target_ppm` packets a minute when the run is
    louder: runs of single packet flows (spoofed sources) lose flows at random, runs of big flows keep every
    flow and scale their packet and byte counts. A weaker run is left as it is, never duplicated.
    """
    span = INJECT_MINUTES * 60
    last = max(int(run.rel_ts.max()) - span, 0)
    s = int(rng.integers(0, last + 1)) if last > 0 else 0
    f = run[(run.rel_ts >= s) & (run.rel_ts < s + span)].copy()
    ppm = f["Total Fwd Packet"].sum() / INJECT_MINUTES
    r = min(1.0, target_ppm / max(ppm, 1.0))
    if r < 1.0:
        if f["Total Fwd Packet"].mean() < 2:
            f = f[rng.random(len(f)) < r]
        else:
            for c in ("Total Fwd Packet", "Total Length of Fwd Packet"):
                f[c] = np.maximum(1, np.round(f[c] * r))
    dsts = sorted(f["Dst IP"].unique())
    hosts = rng.choice(np.arange(1, 255), size=len(dsts), replace=False)
    prefix = host_subnet.replace(".0/24", ".")
    f["Dst IP"] = f["Dst IP"].map({d: f"{prefix}{h}" for d, h in zip(dsts, hosts)})
    f["ts"] = t0 + (f.rel_ts - s).astype("int64")
    facts = {"slice_start_s": s, "source_ppm": ppm, "target_ppm": target_ppm, "kept_ppm": f["Total Fwd Packet"].sum() / INJECT_MINUTES,
             "targets": int(f["Dst IP"].nunique()), "flows": len(f)}
    return f.drop(columns=["rel_ts"]), facts


def host_candidates(win: pd.DataFrame, w0: int, min_flows: int) -> pd.DataFrame:
    """/24s busy enough to host a run: >= min_flows benign flows in every minute of HOST_MINUTES."""
    need = [w0 + 60 * m for m in HOST_MINUTES]
    busy = win[win.w.isin(need) & (win.n_flows >= min_flows)].groupby("subnet").w.nunique()
    hosts = busy[busy == len(need)].index
    hist = win[win.subnet.isin(hosts) & win.w.isin(need[:INJECT_START_MINUTE - 1])]
    return hist.groupby("subnet").total_pkts.median().rename("median_ppm").reset_index()
