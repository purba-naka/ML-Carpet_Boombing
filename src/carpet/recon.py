"""CIC-DDoS2019 carpet reconstruction (PDF 3.2.2.4, DT2-DT4, DT12-DT14).

One CIC attack minute becomes several windows: carpet (destination rewritten over N hosts of one /24),
focused (same flows, one host), benign and hard benign. Every window gets one PNETLab benign window as
background. Labels come from the role the window was built for, never from what its features show.
"""
import numpy as np
import pandas as pd

from carpet import config

ROLES = ("carpet", "focused", "benign", "benign_hard")


def minute_plan(attack_counts: pd.DataFrame) -> pd.DataFrame:
    """(vector, minute, n_flows) of attack minutes to partition, group and fold (DT12).

    Per vector the last share of minutes is the CIC test, one gap minute before it is dropped, and
    the rest is cut into blocks of RECON_BLOCK_MINUTES. Blocks go round robin over folds after a
    seeded shuffle, so every vector with enough blocks sits in every fold.
    """
    rng = np.random.default_rng(config.SEED)
    parts = []
    for vector, g in attack_counts[attack_counts.n_flows >= config.RECON_MIN_ATTACK_FLOWS].groupby("vector"):
        g = g.sort_values("minute").reset_index(drop=True)
        n_test = max(1, round(len(g) * config.RECON_TEST_SHARE))
        n_train = len(g) - n_test - config.RECON_GAP_MINUTES
        if n_train < 1:
            raise ValueError(f"{vector}: {len(g)} minutes, too few for a test share and a gap")
        part = np.array(["train"] * n_train + ["gap"] * config.RECON_GAP_MINUTES + ["test"] * n_test)
        block = np.arange(len(g)) // config.RECON_BLOCK_MINUTES
        blocks = np.unique(block[part == "train"])
        fold_of = dict(zip(rng.permutation(blocks), np.arange(len(blocks)) % config.CV_FOLDS))
        g = g.assign(partition=part, group=[f"{vector}:{b}" if p == "train" else f"{vector}:test" for b, p in zip(block, part)],
                     fold=[int(fold_of[b]) if p == "train" else -1 for b, p in zip(block, part)])
        parts.append(g)
    return pd.concat(parts, ignore_index=True)


def window_designs(plan: pd.DataFrame) -> pd.DataFrame:
    """One row per window to build. Carpet cycles through the N x spread grid so every cell gets used."""
    grid = [(n, s) for n in config.RECON_N for s in config.RECON_SPREADS]
    rows, k = [], 0
    for m in plan[plan.partition != "gap"].itertuples():
        for role in ROLES:
            for _ in range(config.RECON_PER_MINUTE[role]):
                n, spread = grid[k % len(grid)] if role == "carpet" else (1 if role == "focused" else 0, "")
                k += role == "carpet"
                hard = config.RECON_HARD_HOSTS[len(rows) % len(config.RECON_HARD_HOSTS)] if role == "benign_hard" else 0
                rows.append((m.vector, m.minute, m.partition, m.group, m.fold, role, n, spread, hard))
    out = pd.DataFrame(rows, columns=["vector", "minute", "partition", "group", "fold", "role",
                                      "design_n", "design_spread", "hard_hosts"])
    out["label"] = (out.role == "carpet").astype("int8")
    out["subnet"] = [f"10.{i // 256}.{i % 256}.0/24" for i in range(len(out))]
    out["w"] = out.minute * config.WINDOW_SECONDS
    return out


def target_hosts(n_flows: int, n: int, spread: str, rng: np.random.Generator) -> np.ndarray:
    """Last octet per attack flow. uniform = shuffled round robin, skewed = Zipf weights over N hosts."""
    hosts = rng.choice(np.arange(1, 255), size=n, replace=False)
    if n == 1:
        return np.full(n_flows, hosts[0])
    if spread == "uniform":
        return hosts[rng.permutation(np.arange(n_flows) % n)]
    p = 1.0 / np.arange(1, n + 1) ** config.RECON_ZIPF_S
    return rng.choice(hosts, size=n_flows, p=p / p.sum())


def matched_fraction(pkts: int, rng: np.random.Generator) -> float:
    """DT14 (b): keep a flow share so the window lands on a log-uniform packet total in the PNETLab range."""
    lo, hi = np.log(config.RECON_MATCHED_PKTS)
    return min(1.0, float(np.exp(rng.uniform(lo, hi))) / max(pkts, 1))


def with_prefix(flows: pd.DataFrame, subnet: str, octets: np.ndarray | None = None) -> pd.DataFrame:
    """Move flows into the window's /24. Without `octets` each flow keeps its own last octet."""
    last = flows["Dst IP"].str.rsplit(".", n=1).str[1].astype("int64").to_numpy() if octets is None else octets
    prefix = subnet.rsplit(".", 1)[0]
    return flows.assign(**{"Dst IP": pd.array([f"{prefix}.{o}" for o in last], dtype="string")})


def build_window(d, attack: pd.DataFrame, cic_benign: pd.DataFrame, bg: pd.DataFrame,
                 rng: np.random.Generator) -> pd.DataFrame:
    """Flows of one designed window (before window assignment). `d` is a window_designs row."""
    parts = []
    if d.role in ("carpet", "focused") and len(attack):
        a = attack
        if config.RECON_VOLUME == "matched":
            a = a[rng.random(len(a)) < matched_fraction(int(a["Total Fwd Packet"].sum()), rng)]
        parts.append(with_prefix(a, d.subnet, target_hosts(len(a), d.design_n, d.design_spread, rng)))
    benign = pd.concat([cic_benign, bg], ignore_index=True)
    if d.role == "benign_hard" and len(benign):
        hosts = rng.choice(np.arange(1, 255), size=d.hard_hosts, replace=False)
        parts.append(with_prefix(benign, d.subnet, hosts[np.arange(len(benign)) % d.hard_hosts]))
    elif len(benign):
        parts.append(with_prefix(benign, d.subnet))
    return pd.concat(parts, ignore_index=True)
