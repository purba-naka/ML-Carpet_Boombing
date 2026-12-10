"""Step 3: inject every run into its MAWI trace, then windows, features and labels, one trace at a time.

    python synthetic/scripts/s3_build.py
"""
import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(_root / "src"), str(_root / "synthetic" / "src")]

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from synth import config, featurize, inject  # noqa: E402

if __name__ == "__main__":
    runs = pd.read_parquet(config.SCENARIOS)
    hosts = pd.read_parquet(config.HOST_SUBNETS)
    tables, facts = [], []
    for trace, trace_runs in runs.groupby("trace"):
        benign = pd.read_parquet(config.BENIGN_POOL, filters=[("trace", "==", trace)])
        attacks = []
        for scen in trace_runs.itertuples():
            seg = pd.read_parquet(config.ATTACK_POOL, filters=[
                ("file", "==", scen.file), ("vector", "==", scen.vector),
                ("ts", ">=", scen.seg_start), ("ts", "<", scen.seg_end)])
            flows, fact = inject.inject(seg, pd.Series(scen._asdict()))
            attacks.append(flows)
            facts.append(fact)
        fold = int(hosts.loc[hosts.trace == trace, "fold"].iloc[0])
        tables.append(featurize.build_trace(benign, attacks, trace_runs, trace, fold))
        print(f"{trace}: {len(trace_runs)} runs, {len(benign)} benign flows, {len(tables[-1])} windows")
    full = pd.concat(tables, ignore_index=True)
    table = featurize.sample_negatives(full, np.random.default_rng(config.SEED))
    table.to_parquet(config.TABLE, index=False)
    facts = runs.merge(pd.DataFrame(facts), on="scen_id")
    config.REPORTS.mkdir(parents=True, exist_ok=True)
    facts.to_csv(config.REPORTS / "run_facts.csv", index=False)
    short = facts[(facts.kind == "carpet") & (facts.hosts_hit < 4)]
    print(f"table: {len(table)} windows ({int(table.label.sum())} carpet) -> {config.TABLE}")
    print(f"status of all windows: {full.status.value_counts().to_dict()}")
    print(f"carpet runs that hit fewer than 4 hosts after thinning: {len(short)} (see run_facts.csv)")
