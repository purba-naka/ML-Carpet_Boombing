import numpy as np
import pandas as pd
import pytest

from carpet import mawi, realnet


def _table(values, subnet="10.0.0.0/24", seg="s", start=0):
    w = start + 60 * np.arange(len(values))
    return pd.DataFrame({"segment": seg, "subnet": subnet, "w": w, "n_unique_dst": values,
                         "dst_entropy_norm": 0.5, "total_pkts": values, "n_unique_src": 1})


def test_baseline_needs_k_windows_of_history():
    out = realnet.baseline_features(_table([3] * 8))
    assert out.has_history.tolist() == [False] * realnet.BASELINE_K + [True] * (8 - realnet.BASELINE_K)


def test_constant_series_gives_ratio_near_one_and_zero_delta():
    out = realnet.baseline_features(_table([9] * 8))
    last = out.iloc[-1]
    assert last.n_unique_dst_ratio == pytest.approx(9 / 10)
    assert last.n_unique_dst_delta == 0


def test_jump_shows_in_ratio_and_low_quantile_resists_the_attack():
    vals = [4, 4, 4, 4, 4, 40, 40, 40, 40]
    out = realnet.baseline_features(_table(vals))
    assert out.n_unique_dst_ratio.iloc[5] == pytest.approx(40 / 5)
    # three attack minutes in the history [4, 4, 40, 40, 40]: p20 still sits on the normal level 4
    assert out.n_unique_dst_ratio.iloc[8] == pytest.approx(40 / 5)


def test_long_attack_does_not_lift_the_baseline():
    vals = [4] * 30 + [40] * 12
    out = realnet.baseline_features(_table(vals))
    assert out.n_unique_dst_ratio.iloc[-1] == pytest.approx(40 / 5)


def test_silent_minutes_count_as_zero():
    t = _table([5, 5], start=0)
    t = pd.concat([t, _table([6], start=600)])            # quiet gap between
    out = realnet.baseline_features(t)
    assert out.iloc[-1].n_unique_dst_delta == 6           # 8 of the 10 earlier minutes were silent


def test_segments_do_not_share_history():
    t = pd.concat([_table([50] * 6, seg="a"), _table([2] * 6, seg="b", start=10_000)])
    out = realnet.baseline_features(t)
    b = out[out.segment == "b"]
    assert b.has_history.sum() == 1 and b.n_unique_dst_delta.iloc[-1] == 0


def test_intensity_top20_share():
    pairs = pd.DataFrame({"subnet": "x", "w": 0, "src": 1, "dst": range(10), "pkts": [91] + [1] * 9,
                          "bytes": 100, "flows": 1})
    out = realnet.intensity_from_pairs(pairs)
    assert out.top20_share.iloc[0] == pytest.approx(92 / 100)     # top 2 of 10 hosts
    assert out.bytes_per_dst.iloc[0] == pytest.approx(100)


def test_reflection_share_and_entropy():
    counts = pd.DataFrame({"subnet": "x", "w": 0, "sport": [53, 53, 123, 40000], "n": [5, 5, 5, 5]})
    out = realnet.reflection_from_sports(counts)
    assert out.reflect_sport_share.iloc[0] == pytest.approx(15 / 20)
    assert 0 < out.sport_entropy_norm.iloc[0] <= 1


def test_mawi_test_days_are_locked(monkeypatch):
    monkeypatch.delenv("RN_FINAL", raising=False)
    day = mawi.days(mawi.TEST)[0]
    with pytest.raises(PermissionError):
        mawi.read_trace(day)


def test_mawi_roles_are_disjoint_and_complete():
    assert len(mawi.days(mawi.TRAIN)) == 6 and len(mawi.days(mawi.VAL)) == 2 and len(mawi.days(mawi.TEST)) == 4
    assert set(mawi.days(mawi.DEV)) == {"20230115", "20230401", "20230701"}
