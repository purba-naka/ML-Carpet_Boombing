import numpy as np
import pandas as pd
import pytest

from carpet import config, live, realnet


def raw_flows(n=400, seed=0, start=1_797_000_000, span=600, subnets=("198.51.100.",)):
    rng = np.random.default_rng(seed)
    ts = start + np.sort(rng.integers(0, span, n))
    dur = rng.integers(0, 90_000_000, n)  # up to 90 s, in microseconds
    pre = rng.choice(list(subnets), n)
    df = pd.DataFrame({
        "Src IP": [f"10.0.0.{i}" for i in rng.integers(1, 6, n)],
        "Dst IP": [f"{p}{i}" for p, i in zip(pre, rng.integers(1, 40, n))],
        "Protocol": rng.choice([6, 17], n),
        "Timestamp": pd.to_datetime(ts, unit="s").strftime(config.TIMESTAMP_FORMAT),
        "Flow Duration": dur,
        "Total Fwd Packet": rng.integers(1, 50, n),
        "Total Length of Fwd Packet": rng.integers(60, 5000, n),
    })
    end = ts + dur / 1e6
    return df.iloc[np.argsort(end, kind="stable")].reset_index(drop=True)


def stream_all(df, chunks=15):
    st, out = live.WindowStream(), []
    for chunk in np.array_split(np.arange(len(df)), chunks):
        st.add(live.prepare(df.iloc[chunk]))
        out.append(st.release())
    out.append(st.release(flush=True))
    return st, pd.concat(out, ignore_index=True)


def assert_same(a, b):
    m = a.merge(b, on=["subnet", "w"], suffixes=("", "_b"))
    assert len(m) == len(a) == len(b)
    assert (m.has_history == m.has_history_b).all()
    for c in [*config.AGG_FEATURES, *realnet.INTENSITY_FEATURES, *realnet.BASELINE_FEATURES]:
        np.testing.assert_allclose(m[c].astype(float), m[c + "_b"].astype(float), rtol=1e-9, equal_nan=True)


def test_prepare_filters_and_blanks():
    df = raw_flows(20)
    df.loc[0, "Dst IP"] = "fe80::1"
    df.loc[1, "Flow Duration"] = -5
    df.loc[2, "Dst IP"] = "8.8.8.8"
    out = live.prepare(df, ("198.51.100.",))
    assert len(out) == 18
    assert out["Flow Duration"].isna().sum() == 1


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


def test_batch_baseline_is_the_realnet_code():
    t = live.window_table(live.prepare(raw_flows(500, span=900)))
    a = live.add_baseline(t)
    b = realnet.baseline_features(t.assign(segment=1)).drop(columns=["segment"])
    assert_same(a, b)


def test_stream_equals_batch_with_baseline():
    df = raw_flows(1500, span=1500, subnets=("198.51.100.", "203.0.113."))
    batch = live.add_baseline(live.window_table(live.prepare(df)))
    st, stream = stream_all(df, 25)
    assert st.late == 0
    assert not stream.duplicated(["subnet", "w"]).any()
    assert batch.has_history.any() and (~batch.has_history).any()
    assert_same(stream, batch)


def test_silent_subnet_minutes_count_as_zero_in_stream():
    a = raw_flows(300, seed=1, span=900, subnets=("198.51.100.",))
    b = raw_flows(30, seed=2, start=1_797_000_600, span=300, subnets=("203.0.113.",))   # starts 10 min later
    df = pd.concat([a, b])
    t = pd.to_datetime(df.Timestamp, format=config.TIMESTAMP_FORMAT)
    end = (t - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s") + df["Flow Duration"] / 1e6
    df = df.iloc[np.argsort(end.to_numpy(), kind="stable")]
    batch = live.add_baseline(live.window_table(live.prepare(df)))
    st, stream = stream_all(df, 10)
    assert st.late == 0
    assert_same(stream, batch)
    late_subnet = batch[batch.subnet == "203.0.113.0/24"]
    assert late_subnet.has_history.all()          # history counts from the segment start, not the subnet's


def test_gap_starts_a_new_segment_with_warm_up():
    a = raw_flows(200, seed=3, span=600)
    b = raw_flows(200, seed=4, start=1_797_000_000 + 600 + live.SEGMENT_GAP_S + 120, span=600)
    df = pd.concat([a, b], ignore_index=True)
    batch = live.add_baseline(live.window_table(live.prepare(df)))
    _, stream = stream_all(df, 12)
    assert_same(stream, batch)
    second = stream[stream.w >= 1_797_000_000 + 600 + live.SEGMENT_GAP_S]
    first_w = second.w.min()
    assert not second[second.w < first_w + 60 * realnet.BASELINE_K].has_history.any()
    assert second[second.w >= first_w + 60 * realnet.BASELINE_K].has_history.all()


def test_warm_up_window_never_alarms():
    t = live.add_baseline(live.window_table(live.prepare(raw_flows(300, span=600))))
    bundle = {"model": type("M", (), {"predict_proba": lambda self, X: np.c_[np.zeros(len(X)), np.ones(len(X))]})(),
              "features": list(realnet.REALNET_FEATURES)}
    s = live.score(t, bundle, 0.5)
    assert (s.alarm == s.has_history.astype(int)).all()


def test_window_not_released_before_grace():
    st = live.WindowStream(grace_s=120)
    st.add(live.prepare(raw_flows(200)))
    released = st.release()
    if not released.empty:
        assert released.w.max() + 60 + 120 <= st.watermark


def test_model_bundle_matches_declaration():
    b = live.load_model("rf")
    assert b["features"] == list(realnet.REALNET_FEATURES)
    assert b["thresholds"]["main"] == pytest.approx(0.5833)


def test_eval_live_labels_from_schedule():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("eval_live", pathlib.Path(__file__).parents[1] / "scripts/eval_live.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    s = "198.51.100.0/24"
    log = pd.DataFrame({"run_id": ["D-C01", "D-W01"], "scenario": ["carpet", "benign-wide"], "subnet": [s, s],
                        "start_ts": [600, 2400], "end_ts": [1320, 3120]})
    w = np.arange(0, 3600, 60)
    alarms = pd.DataFrame({"subnet": s, "w": w, "alarm": 0, "has_history": True})
    t = ev.label(alarms, log, failed=set()).set_index("w").kind
    assert t[600] == "carpet" and t[1260] == "carpet"            # fully inside 600..1320
    assert t[540] == "boundary" and t[1320] == "boundary" and t[1440] == "boundary"   # touches / 180 s tail
    assert t[1500] == "benign" and t[2400] == "benign_hard"
    t2 = ev.label(alarms, log, failed={"D-C01"}).set_index("w").kind
    assert t2[600] == "failed"
