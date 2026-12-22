import numpy as np
import pandas as pd
import pytest

from carpet import config, live


def raw_flows(n=400, seed=0, start=1_797_000_000):
    rng = np.random.default_rng(seed)
    ts = start + np.sort(rng.integers(0, 600, n))
    dur = rng.integers(0, 90_000_000, n)  # up to 90 s, in microseconds
    df = pd.DataFrame({
        "Src IP": [f"10.0.0.{i}" for i in rng.integers(1, 6, n)],
        "Dst IP": [f"198.51.100.{i}" for i in rng.integers(1, 40, n)],
        "Protocol": rng.choice([6, 17], n),
        "Timestamp": pd.to_datetime(ts, unit="s").strftime(config.TIMESTAMP_FORMAT),
        "Flow Duration": dur,
        "Total Fwd Packet": rng.integers(1, 50, n),
        "Total Length of Fwd Packet": rng.integers(60, 5000, n),
    })
    for c in config.FLOW_SUMMARY_COLUMNS:
        if c not in df:
            df[c] = rng.random(n) * 100
    end = ts + dur / 1e6
    return df.iloc[np.argsort(end, kind="stable")].reset_index(drop=True)


def test_prepare_filters_and_blanks():
    df = raw_flows(20)
    df.loc[0, "Dst IP"] = "fe80::1"
    df.loc[1, "Flow IAT Min"] = -5
    df.loc[2, "Dst IP"] = "8.8.8.8"
    out = live.prepare(df, ("198.51.100.",))
    assert len(out) == 18
    assert out["Flow IAT Min"].isna().sum() == 1


def test_prepare_rejects_missing_columns():
    with pytest.raises(ValueError):
        live.prepare(raw_flows(5).drop(columns=["Flow Duration"]))


def test_csv_tail_reads_only_complete_lines(tmp_path):
    p = tmp_path / "f.csv"
    data = raw_flows(50).to_csv(index=False).encode()
    tail, parts = live.CsvTail(), []
    for a, b in zip(range(0, len(data), 333), range(333, len(data) + 333, 333)):
        with open(p, "ab") as f:
            f.write(data[a:b])
        parts.append(tail.read(p))
    got = pd.concat([x for x in parts if not x.empty], ignore_index=True)
    assert len(got) == 50


def test_stream_equals_batch(tmp_path):
    df = raw_flows(600)
    batch = live.window_table(live.prepare(df))
    st, out = live.WindowStream(), []
    for chunk in np.array_split(np.arange(len(df)), 15):
        st.add(live.prepare(df.iloc[chunk]))
        out.append(st.release())
    out.append(st.release(flush=True))
    stream = pd.concat(out, ignore_index=True)
    assert st.late == 0
    assert not stream.duplicated(["subnet", "w"]).any()
    m = stream.merge(batch, on=["subnet", "w"], suffixes=("", "_b"))
    assert len(m) == len(batch) == len(stream)
    for c in batch.columns.drop(["subnet", "w"]):
        np.testing.assert_allclose(m[c].astype(float), m[c + "_b"].astype(float), rtol=1e-9, equal_nan=True)


def test_window_not_released_before_grace():
    df = raw_flows(200)
    st = live.WindowStream(grace_s=120)
    st.add(live.prepare(df))
    released = st.release()
    if not released.empty:
        assert released.w.max() + 60 + 120 <= st.watermark
