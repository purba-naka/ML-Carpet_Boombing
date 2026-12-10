"""Synthetic reconstruction: unit checks on injection, plus one end-to-end run on fake CIC and MAWI files."""
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "synthetic" / "src")]

from synth import config, inject, sources  # noqa: E402

FLOW_COLS = ["Flow IAT Std", "Fwd Packet Length Std", "Packet Length Std", "Flow Packets/s", "Flow Bytes/s",
             "Flow IAT Min", "Fwd Header Length", "Down/Up Ratio", "Packet Length Mean"]


def _attack(n=600, t0=1_000_000, seconds=900, rng=None):
    rng = rng or np.random.default_rng(0)
    return pd.DataFrame({
        "file": "f", "vector": "dns", "ts": np.sort(rng.integers(t0, t0 + seconds, n)),
        "Src IP": rng.choice(["172.16.0.5", "172.16.0.6", "10.0.0.9"], n), "Dst IP": "192.168.50.1",
        "Src Port": 53, "Dst Port": rng.integers(1024, 65000, n), "Protocol": 17,
        "Flow Duration": rng.integers(1, 5_000_000, n).astype(float),
        "Total Fwd Packet": rng.integers(1, 50, n).astype(float),
        "Total Length of Fwd Packet": rng.integers(100, 5000, n).astype(float),
        **{c: rng.random(n) for c in FLOW_COLS}})


def _scen(**kw):
    base = dict(scen_id="C0001", seed=7, target_ppm=1e9, subnet="133.4.7.0/24", n_targets=16, spread="uniform",
                sources="100", seg_start=1_000_000, t0=2_000_040)
    return pd.Series({**base, **kw})


def test_inject_spreads_over_n_hosts_of_the_subnet_only():
    f, facts = inject.inject(_attack(), _scen())
    assert f["Dst IP"].str.startswith("133.4.7.").all()
    assert f["Dst IP"].nunique() == 16 == facts["hosts_hit"]


def test_inject_keeps_flow_columns_and_shifts_time():
    seg = _attack()
    f, _ = inject.inject(seg, _scen())
    pd.testing.assert_frame_equal(f[FLOW_COLS].reset_index(drop=True), seg[FLOW_COLS].reset_index(drop=True))
    assert (f.ts - seg.ts).eq(2_000_040 - 1_000_000).all()


def test_source_pool_size():
    f, _ = inject.inject(_attack(), _scen(sources="1"))
    assert f["Src IP"].nunique() == 1 and f["Src IP"].str.startswith(config.ATTACKER_POOL_PREFIX).all()


def test_skewed_weights():
    w = inject.dst_weights(10, "skewed")
    assert w.sum() == pytest.approx(1) and w[:2].sum() == pytest.approx(0.5)
    assert inject.dst_weights(3, "uniform") == pytest.approx([1 / 3] * 3)


def test_thinning_hits_the_target_rate():
    seg = _attack(n=5000, seconds=600)
    ppm = seg["Total Fwd Packet"].sum() / 10
    f, keep = inject.thin(seg, ppm / 10, 10, np.random.default_rng(1))
    assert 0.07 < keep < 0.13 and len(f) < len(seg)
    same, keep = inject.thin(seg, ppm * 2, 10, np.random.default_rng(1))
    assert keep == 1.0 and len(same) == len(seg)


def test_cic_header_mapping():
    header = [" Source IP", " Destination IP", " Source Port", " Destination Port", " Protocol", " Timestamp",
              " Flow Duration", " Total Fwd Packets", "Total Length of Fwd Packets", " Flow IAT Std",
              " Fwd Packet Length Std", " Packet Length Std", " Flow Packets/s", "Flow Bytes/s", " Flow IAT Min",
              " Fwd Header Length", " Fwd Header Length.1", " Down/Up Ratio", " Packet Length Mean", " Label"]
    m = sources.cic_columns(header)
    assert m[" Total Fwd Packets"] == "Total Fwd Packet" and " Fwd Header Length.1" not in m
    with pytest.raises(ValueError):
        sources.cic_columns(header[:-1])


def test_segments_fold_by_block():
    keys = pd.DataFrame({"file": "f", "vector": "dns",
                         "ts": np.r_[np.arange(0, 1500, 2), np.arange(5000, 6300, 2)]})
    seg = sources.segments(keys)
    assert len(seg) == 4                                   # 25 min -> 2 pieces, 21.6 min -> 2 pieces
    assert seg.groupby("block").fold.nunique().eq(1).all()
    assert (seg.seg_end - seg.seg_start).eq(config.RUN_MINUTES * 60).all()


# ---------- end to end on fake files ----------

def _fake_cic(path: Path, rng):
    rows = []
    for v_i, label in enumerate(["DrDoS_DNS", "DrDoS_NTP", "Syn", "UDP", "DrDoS_SSDP", "DrDoS_LDAP"]):
        for block in range(2):
            start = pd.Timestamp("2018-12-01 10:00") + pd.Timedelta(hours=v_i * 2 + block)
            a = _attack(n=1500, t0=0, seconds=1500, rng=rng)
            t = start + pd.to_timedelta(a.ts, unit="s")
            rows.append(pd.DataFrame({
                " Source IP": a["Src IP"], " Destination IP": a["Dst IP"], " Source Port": a["Src Port"],
                " Destination Port": a["Dst Port"], " Protocol": 6 if label == "Syn" else 17,
                " Timestamp": t.dt.strftime("%Y-%m-%d %H:%M:%S.%f"), " Flow Duration": a["Flow Duration"],
                " Total Fwd Packets": a["Total Fwd Packet"], "Total Length of Fwd Packets": a["Total Length of Fwd Packet"],
                **{(" " if c != "Flow Bytes/s" else "") + c: a[c] for c in FLOW_COLS},
                " Fwd Header Length.1": 0, " Label": label}))
    df = pd.concat(rows, ignore_index=True)
    df.loc[df.sample(frac=0.05, random_state=0).index, " Label"] = "BENIGN"
    df.to_csv(path, index=False)


def _fake_mawi(folder: Path, rng, traces=5, subnets=20, per_min=30):
    for t in range(traces):
        start = pd.Timestamp("2026-01-01 05:00:00") + pd.Timedelta(days=t)
        n = 15 * subnets * per_min
        ts = start + pd.to_timedelta(rng.integers(0, 15 * 60, n), unit="s")
        dst = [f"163.{t}.{s}.{h}" for s, h in zip(rng.integers(0, subnets, n), rng.integers(1, 255, n))]
        a = _attack(n=n, rng=rng)
        pd.DataFrame({"Flow ID": "x", "Src IP": [f"80.1.{i % 200}.{i % 250}" for i in range(n)], "Dst IP": dst,
                      "Src Port": 443, "Dst Port": 50000, "Protocol": 6,
                      "Timestamp": ts.strftime("%d/%m/%Y %I:%M:%S %p"),
                      "Flow Duration": a["Flow Duration"], "Total Fwd Packet": a["Total Fwd Packet"],
                      "Total Length of Fwd Packet": a["Total Length of Fwd Packet"], **{c: a[c] for c in FLOW_COLS},
                      "Label": "NeedManualLabel"}).to_csv(folder / f"mawi_2026010{t + 1}_1400.csv", index=False)


def test_end_to_end_on_fake_data(tmp_path):
    rng = np.random.default_rng(3)
    (tmp_path / "cic").mkdir()
    (tmp_path / "mawi").mkdir()
    _fake_cic(tmp_path / "cic" / "DrDoS_fake.csv", rng)
    _fake_mawi(tmp_path / "mawi", rng)
    env = {**os.environ, "SYNTH_RAW_CIC": str(tmp_path / "cic"), "SYNTH_RAW_MAWI": str(tmp_path / "mawi"),
           "SYNTH_DATA": str(tmp_path / "data"), "SYNTH_REPORTS": str(tmp_path / "reports"),
           "SYNTH_N_CARPET": "40", "SYNTH_N_FOCUSED": "15", "CARPET_CAPTURES": "S1"}
    for step in (["s1_pools.py"], ["s2_design.py"], ["s3_build.py"], ["s4_experiments.py", "e1", "e2"]):
        r = subprocess.run([sys.executable, str(ROOT / "synthetic" / "scripts" / step[0]), *step[1:]],
                           env=env, capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, f"{step}: {r.stdout[-2000:]}\n{r.stderr[-3000:]}"
    table = pd.read_parquet(tmp_path / "data" / "table.parquet")
    carpet = table[table.label == 1]
    assert len(carpet) and carpet.n_unique_dst.ge(2).all()
    assert set(table.subclass) >= {"benign", "carpet", "focused"}
    assert table[table.scen_id != ""].groupby("scen_id").fold.nunique().le(1).all()
    m = pd.read_csv(tmp_path / "reports" / "e1_cv_agg_flow" / "metrics.csv")
    assert set(m.model) >= {"rf", "xgb"}
