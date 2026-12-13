"""RN-4 step 1: the attack flows of every usable S1 + A carpet and focused run (D37 R4), for injection into MAWI.

Run with CARPET_CAPTURES=S1,A. A flow belongs to a run when the labeling rule calls it an attacker flow,
its destination sits in the run's subnet and it starts inside the run. Failed runs (D29) are skipped.
Each run is given to one MAWI train day (fold) by seed 42, so a run never shows up in two CV folds.
Output: data/realnet/attack_pool.parquet, data/realnet/attack_runs.csv.
"""
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from carpet import config, io, labeling, mawi

OUT = config.ROOT / "data/realnet"
KEEP = ["Src IP", "Src Port", "Dst IP", "Dst Port", "Protocol", "ts", "capture", *dict.fromkeys(
    ["Flow Duration", "Total Fwd Packet", "Total Length of Fwd Packet", *config.FLOW_SUMMARY_COLUMNS])]


def main() -> None:
    if sorted(config.ACTIVE_CAPTURES) != ["A", "S1"]:
        sys.exit("needs CARPET_CAPTURES=S1,A (the D32 training captures)")
    OUT.mkdir(parents=True, exist_ok=True)
    log = io.read_attack_log()
    log = log.assign(kind=labeling.run_kinds(log))
    runs = log[log.kind.isin([labeling.CARPET, labeling.FOCUSED]) & ~log.run_id.isin(config.FAILED_RUN_IDS)]
    runs = runs.assign(prefix=runs.subnet.str.replace(".0/24", ".", regex=False))
    parts = []
    f = pq.ParquetFile(config.FLOWS_CLEAN)
    for i in range(f.num_row_groups):
        fl = f.read_row_group(i, columns=KEEP).to_pandas()
        fl = fl[labeling.is_attacker(fl)]
        for r in runs.itertuples():
            m = (fl.capture == r.capture) & fl["Dst IP"].str.startswith(r.prefix) & \
                (fl.ts >= r.start_ts) & (fl.ts < r.end_ts)
            if m.any():
                parts.append(fl[m].assign(run_id=r.run_id, kind=r.kind, rel_ts=fl.ts[m] - r.start_ts))
    pool = pd.concat(parts, ignore_index=True)
    days = mawi.days(mawi.TRAIN)
    rng = np.random.default_rng(config.SEED)
    facts = pool.groupby(["run_id", "kind", "capture"]).agg(
        flows=("ts", "size"), pkts=("Total Fwd Packet", "sum"), targets=("Dst IP", "nunique"),
        sources=("Src IP", "nunique"), minutes=("rel_ts", lambda s: int(s.max() // 60) + 1)).reset_index()
    facts["pkts_per_min"] = facts.pkts / facts.minutes
    # one train day per run, carpet and focused dealt separately so every day gets both kinds
    facts["train_day"] = ""
    for kind, idx in facts.groupby("kind").groups.items():
        order = rng.permutation(np.asarray(idx))
        facts.loc[order, "train_day"] = [days[j % len(days)] for j in range(len(order))]
    pool = pool.merge(facts[["run_id", "train_day"]], on="run_id")
    pool.to_parquet(OUT / "attack_pool.parquet", index=False)
    facts.to_csv(OUT / "attack_runs.csv", index=False)
    print(facts.sort_values(["kind", "run_id"]).to_string(index=False))
    print(facts.groupby(["train_day", "kind"]).size().unstack())


if __name__ == "__main__":
    main()
