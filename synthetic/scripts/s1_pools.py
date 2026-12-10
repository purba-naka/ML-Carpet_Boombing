"""Step 1: read CIC-DDoS2019 and MAWI into pools, cut attack segments, find /24s that can host a run.

    python synthetic/scripts/s1_pools.py            # both
    python synthetic/scripts/s1_pools.py --cic      # only CIC-DDoS2019
    python synthetic/scripts/s1_pools.py --mawi     # only MAWI
"""
import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_root / "src"), str(_root / "synthetic" / "src")]

import pandas as pd  # noqa: E402

from carpet import io  # noqa: E402
from synth import config, sources  # noqa: E402


def cic() -> None:
    paths = sorted(config.RAW_CIC.rglob("*.csv"))
    if not paths:
        sys.exit(f"no CIC-DDoS2019 CSV under {config.RAW_CIC} (see PLAN_SYNTHETIC.md, step 0)")
    rows, _ = io.write_parquet_stream(config.ATTACK_POOL, sources.iter_cic_attack(paths))
    keys = pd.read_parquet(config.ATTACK_POOL, columns=["file", "vector", "ts"])
    seg = sources.segments(keys)
    seg.to_parquet(config.SEGMENTS, index=False)
    print(f"attack pool: {rows} flows from {len(paths)} files -> {config.ATTACK_POOL}")
    print(f"segments of {config.RUN_MINUTES} min: {len(seg)} from {seg.block.nunique()} blocks")
    print(seg.groupby("vector").agg(segments=("seg_id", "size"), blocks=("block", "nunique"),
                                    folds=("fold", "nunique")).to_string())


def mawi() -> None:
    paths = sorted(config.RAW_MAWI.rglob("*.csv"))
    if not paths:
        sys.exit(f"no MAWI CICFlowMeter CSV under {config.RAW_MAWI} (see PLAN_SYNTHETIC.md, step 0)")
    rows, _ = io.write_parquet_stream(config.BENIGN_POOL, sources.iter_mawi(paths))
    flows = pd.read_parquet(config.BENIGN_POOL, columns=["trace", "ts", "Dst IP", "Total Fwd Packet"])
    hosts = sources.host_subnets(flows)
    hosts.to_parquet(config.HOST_SUBNETS, index=False)
    print(f"benign pool: {rows} flows from {len(paths)} traces -> {config.BENIGN_POOL}")
    print(f"host /24s: {len(hosts)} over {hosts.trace.nunique()} traces, per fold "
          f"{hosts.groupby('fold').size().to_dict()}")


if __name__ == "__main__":
    args = set(sys.argv[1:])
    if args - {"--cic", "--mawi"}:
        sys.exit(__doc__)
    if not args or "--cic" in args:
        cic()
    if not args or "--mawi" in args:
        mawi()
