"""Step 2: the run design (which segment, which host /24, which carpet settings). Seeded, written once.

    python synthetic/scripts/s2_design.py
"""
import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_root / "src"), str(_root / "synthetic" / "src")]

import pandas as pd  # noqa: E402

from synth import config, design  # noqa: E402

if __name__ == "__main__":
    if config.SCENARIOS.exists() and "--overwrite" not in sys.argv:
        sys.exit(f"{config.SCENARIOS} exists. The design is fixed before features; pass --overwrite on purpose.")
    segs = pd.read_parquet(config.SEGMENTS)
    hosts = pd.read_parquet(config.HOST_SUBNETS)
    d = design.make_design(segs, hosts)
    d.to_parquet(config.SCENARIOS, index=False)
    print(f"{len(d)} runs -> {config.SCENARIOS}")
    print(d.groupby(["kind", "fold"]).size().unstack(fill_value=0).to_string())
    print(d[d.kind == "carpet"].groupby("n_targets").size().to_string())
