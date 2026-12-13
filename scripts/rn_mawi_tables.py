"""RN-4: MAWI day tables with injected PNETLab runs (D37 R2-R4, R8, D38). Never reads RN test days.

Usage: rn_mawi_tables.py train|val|dev
Per day: benign windows of every /24 (one copy), plus for every busy host /24 VARIANTS injected runs on the
same background (attack minutes 6..12). Train days take only the runs dealt to them (attack_runs.csv), so a
run sits in one CV fold; val and dev days draw from every run. Labels come from the design.
MAWILab `anomalous` /24s are dropped from train and val (rule 6), flagged on dev.
Output: data/realnet/mawi_<day>.parquet, data/realnet/mawi_<day>_runs.csv
"""
import sys
import time

import numpy as np
import pandas as pd

from carpet import config, features, mawi, realnet, windows

OUT = config.ROOT / "data/realnet"
VARIANTS = 3
CARPET_SHARE = 2 / 3


def window_feats(flows: pd.DataFrame) -> pd.DataFrame:
    pairs = features.pair_counts(windows.assign(flows))
    t = features.build_features(pairs)
    t = t.merge(realnet.intensity_from_pairs(pairs), on=["subnet", "w"], how="left")
    t = t.merge(realnet.reflection_from_sports(realnet.sport_counts(flows)), on=["subnet", "w"], how="left")
    t = t.merge(features.flow_summary(windows.assign(flows, split=()), mawi.SUMMARY), on=["subnet", "w"], how="left")
    return t


def build_day(day: str, role: str, pool: pd.DataFrame, runs: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(config.SEED + int(day))
    fl = mawi.read_trace(day)
    lo = int(fl.ts.min() // 60 * 60)
    hi = int(fl.ts.max() // 60 * 60)
    seg = mawi.trace_id(day)
    base = mawi.window_table(fl)[["subnet", "w", "status"]]
    win = window_feats(fl).merge(base, on=["subnet", "w"])
    win["segment"] = seg
    win = realnet.baseline_features(win, bounds={seg: (lo, hi)})
    lab = mawi.mawilab_subnets(day)
    win["mawilab"] = np.where(win.subnet.isin(lab["anomalous"]), "anomalous",
                              np.where(win.subnet.isin(lab["suspicious"]), "suspicious", "none"))
    win = win.assign(label=0, subclass="benign", run_id="", group=day + "|" + win.subnet, variant=-1)

    hosts = realnet.host_candidates(win, lo, mawi.MIN_FLOWS)
    if role in (mawi.TRAIN, mawi.VAL):
        hosts = hosts[~hosts.subnet.isin(lab["anomalous"])]
    mine = runs[runs.train_day == day] if role == mawi.TRAIN else runs
    t0 = lo + 60 * realnet.INJECT_START_MINUTE
    span = range(t0, t0 + 60 * realnet.INJECT_MINUTES, 60)
    inj_rows, facts = [], []
    for h in hosts.itertuples():
        host_flows = fl[fl["Dst IP"].str.startswith(h.subnet.replace(".0/24", "."))]
        for v in range(VARIANTS):
            kind = "carpet" if rng.random() < CARPET_SHARE else "focused"
            cand = mine[mine.kind == kind]
            run_id = cand.run_id.iloc[int(rng.integers(len(cand)))]
            intensity = float(rng.choice(realnet.INTENSITIES))
            f, fact = realnet.inject_run(pool[pool.run_id == run_id], h.subnet, t0, intensity * h.median_ppm, rng)
            both = pd.concat([host_flows, f[host_flows.columns]], ignore_index=True)
            t = window_feats(both)
            t = t[t.subnet == h.subnet].assign(segment=seg)
            t = realnet.baseline_features(t, bounds={seg: (lo, hi)})
            t = t[t.w.isin(span)].merge(base, on=["subnet", "w"], how="left")
            g = f"{day}|{h.subnet}|v{v}|{run_id}"
            t = t.assign(label=int(kind == "carpet"), subclass=kind, run_id=run_id, group=g, variant=v,
                         mawilab="none" if h.subnet not in lab["suspicious"] else "suspicious")
            inj_rows.append(t)
            facts.append({"day": day, "subnet": h.subnet, "variant": v, "run_id": run_id, "kind": kind,
                          "intensity": intensity, "host_median_ppm": h.median_ppm, **fact})
    out = pd.concat([win, *inj_rows], ignore_index=True)
    out = out.assign(day=day, role=role, source="mawi")
    if role in (mawi.TRAIN, mawi.VAL):
        out = out[out.mawilab != "anomalous"]
    return out, pd.DataFrame(facts)


def main() -> None:
    role = sys.argv[1] if len(sys.argv) == 2 else ""
    if role not in (mawi.TRAIN, mawi.VAL, mawi.DEV):
        sys.exit("usage: rn_mawi_tables.py train|val|dev   (test days are built by the RN final run only)")
    pool = pd.read_parquet(OUT / "attack_pool.parquet")
    runs = pd.read_csv(OUT / "attack_runs.csv", dtype={"train_day": str})
    t0 = time.time()
    for day in mawi.days(role):
        if not mawi.is_extracted(day):
            print(f"{day}: not extracted yet, skipped", flush=True)
            continue
        out, facts = build_day(day, role, pool, runs)
        out.to_parquet(OUT / f"mawi_{day}.parquet", index=False)
        facts.to_csv(OUT / f"mawi_{day}_runs.csv", index=False)
        ok = out[(out.status == "ok") & out.has_history]
        print(f"{day} ({role}): {ok.subnet.nunique()} /24s, usable windows {len(ok)}: "
              f"{ok.subclass.value_counts().to_dict()}, runs {len(facts)}, "
              f"targets hit mean {facts.targets.mean():.1f} ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
