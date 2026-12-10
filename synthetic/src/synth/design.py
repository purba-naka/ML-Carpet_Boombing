"""The run design: which attack segment goes into which (MAWI trace, /24) with which carpet settings.

Written once, seeded, before any feature exists. A segment and its host always share a fold, so
cross validation by fold never puts the same attack block or the same trace on both sides.
"""
import numpy as np
import pandas as pd

from synth import config


def _draw(kind: str, n: int, segs: pd.DataFrame, hosts: pd.DataFrame, used: set, rng: np.random.Generator,
          start_id: int) -> list[dict]:
    rows = []
    folds = sorted(set(segs.fold) & set(hosts.fold))
    if not folds:
        raise ValueError("no fold has both attack segments and MAWI hosts")
    targets = config.CARPET_TARGETS if kind == "carpet" else config.FOCUSED_TARGETS
    for i in range(n):
        fold = folds[i % len(folds)]
        free = hosts[(hosts.fold == fold) & ~hosts.index.isin(used)]
        if free.empty:
            raise ValueError(f"fold {fold} ran out of MAWI hosts after {i} {kind} runs: add traces or lower N")
        h = free.loc[rng.choice(free.index)]
        used.add(h.name)
        s = segs[segs.fold == fold].iloc[rng.integers((segs.fold == fold).sum())]
        intensity = float(rng.choice(config.INTENSITY))
        rows.append({
            "scen_id": f"{kind[0].upper()}{start_id + i:04d}", "kind": kind, "fold": fold,
            "seg_id": s.seg_id, "file": s.file, "vector": s.vector,
            "seg_start": int(s.seg_start), "seg_end": int(s.seg_end),
            "trace": h.trace, "subnet": h.subnet, "t0": int(h.t0),
            "n_targets": int(rng.choice(targets)),
            "spread": str(rng.choice(config.SPREADS)) if kind == "carpet" else "uniform",
            "sources": str(rng.choice(config.SOURCES)),
            "intensity": intensity,
            "target_ppm": intensity * float(h.median_ppm),
            "seed": int(rng.integers(2**31)),
        })
    return rows


def make_design(segs: pd.DataFrame, hosts: pd.DataFrame, n_carpet: int = config.N_CARPET_RUNS,
                n_focused: int = config.N_FOCUSED_RUNS) -> pd.DataFrame:
    """One row per run. Each (trace, subnet) hosts at most one run, so runs never overlap."""
    rng = np.random.default_rng(config.SEED)
    hosts = hosts.reset_index(drop=True)
    used: set = set()
    rows = _draw("carpet", n_carpet, segs, hosts, used, rng, 0)
    rows += _draw("focused", n_focused, segs, hosts, used, rng, 0)
    return pd.DataFrame(rows)
