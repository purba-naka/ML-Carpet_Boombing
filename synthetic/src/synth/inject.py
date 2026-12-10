"""Turn one single-victim CIC-DDoS2019 attack segment into a carpet (or focused) run inside a MAWI /24.

DoLLM 6.1: destination IPs are rewritten into the chosen subnet and source IPs are rewritten. Here,
unlike DoLLM, the order and spacing of the flows stay as they were (only shifted to t0), because the
model works on 60 s windows and random arrival would flatten the per minute rate.

Only Src IP, Dst IP and ts change. Every flow-level column stays the original single-victim value,
so flow features carry no carpet signal by construction (PLAN_SYNTHETIC.md, rule 3).
"""
import numpy as np
import pandas as pd

from synth import config


def prefix_of(subnet: str) -> str:
    """'133.4.7.0/24' -> '133.4.7.'"""
    return subnet.split("/")[0].rsplit(".", 1)[0] + "."


def target_hosts(subnet: str, n: int, rng: np.random.Generator) -> np.ndarray:
    hosts = rng.choice(np.arange(1, 255), size=n, replace=False)
    return np.array([f"{prefix_of(subnet)}{h}" for h in hosts], dtype=object)


def dst_weights(n: int, spread: str) -> np.ndarray:
    """uniform: equal shares. skewed: 20 % of the hosts (at least one) take half, the rest share the other half.

    Same definition as the PNETLab capture schema, so the two sources mean the same thing by 'skewed'.
    """
    if spread == "uniform" or n < 2:
        return np.full(n, 1 / n)
    k = max(1, round(0.2 * n))
    if k == n:
        return np.full(n, 1 / n)
    return np.r_[np.full(k, 0.5 / k), np.full(n - k, 0.5 / (n - k))]


def thin(flows: pd.DataFrame, target_ppm: float, minutes: int, rng: np.random.Generator) -> tuple[pd.DataFrame, float]:
    """Keep whole flows at random until the packets per minute come down to `target_ppm`.

    Whole flows, never cut ones, so each kept flow keeps its real columns. An attack weaker than the
    target is left as it is (no copies are made: copies would be exact duplicate rows). Returns the
    kept flows and the keep share.
    """
    ppm = flows["Total Fwd Packet"].sum() / minutes
    if ppm <= target_ppm or ppm == 0:
        return flows, 1.0
    keep = target_ppm / ppm
    return flows[rng.random(len(flows)) < keep], keep


def source_ips(src: pd.Series, mode: str) -> pd.Series:
    """'1': one attacker IP. '100': the original sources folded onto a pool of 100 (like PNETLab multi).
    'original': CIC sources as they are."""
    if mode == "original":
        return src
    pool = int(mode)
    idx = pd.util.hash_array(src.to_numpy(dtype=object)) % pool
    return pd.Series([f"{config.ATTACKER_POOL_PREFIX}{i // 256}.{i % 256 + 1}" for i in idx],
                     index=src.index, dtype=object)


def inject(segment: pd.DataFrame, scen: pd.Series) -> tuple[pd.DataFrame, dict]:
    """The attack flows of one run, ready to sit next to the MAWI benign flows. Returns (flows, facts).

    `segment` holds the CIC flows with seg_start <= ts < seg_end of the scenario's segment.
    """
    rng = np.random.default_rng(int(scen.seed))
    f = segment.copy()
    f, keep = thin(f, float(scen.target_ppm), config.RUN_MINUTES, rng)
    hosts = target_hosts(scen.subnet, int(scen.n_targets), rng)
    f["Dst IP"] = rng.choice(hosts, size=len(f), p=dst_weights(len(hosts), scen.spread))
    f["Src IP"] = source_ips(f["Src IP"], scen.sources)
    f["ts"] = (f["ts"] - int(scen.seg_start) + int(scen.t0)).astype("int64")
    f = f.drop(columns=["file", "vector"], errors="ignore").assign(scen_id=scen.scen_id)
    facts = {"scen_id": scen.scen_id, "keep_share": keep, "attack_flows": len(f),
             "attack_ppm": float(f["Total Fwd Packet"].sum() / config.RUN_MINUTES),
             "hosts_hit": int(f["Dst IP"].nunique())}
    return f, facts
