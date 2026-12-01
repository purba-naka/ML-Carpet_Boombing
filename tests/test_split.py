import pandas as pd
import pytest

from carpet import config, split, table


def _windows(n_carpet_runs=8, n_focused_runs=4, n_blocks=10, n_hard_runs=0, per_group=6, holdout_runs=()):
    """Synthetic usable windows of capture A, plus whole runs of the hold-out capture B."""
    groups = ([(f"A-C{i}", "carpet", 1, "A") for i in range(1, n_carpet_runs + 1)]
              + [(f"A-F{i}", "focused", 0, "A") for i in range(1, n_focused_runs + 1)]
              + [(f"A-W{i}", "benign_hard", 0, "A") for i in range(1, n_hard_runs + 1)]
              + [(f"B{i}", "benign", 0, "A") for i in range(n_blocks)]
              + [(g, sub, int(sub == "carpet"), "B") for g, sub in holdout_runs])
    rows, w = [], 0
    for g, sub, label, capture in groups:
        for _ in range(per_group):
            rows.append(dict(subnet="s", w=w, group=g, run_id=g, subclass=sub, label=label, status="ok",
                             capture=capture))
            w += 60
    return pd.DataFrame(rows)


HELD = (("B-C1", "carpet"), ("B-F1", "focused"), ("B-W1", "benign_hard"), ("B999", "benign"))


@pytest.fixture
def three_folds(monkeypatch):
    monkeypatch.setattr(config, "HOLDOUT_CAPTURES", ("B",))
    monkeypatch.setattr(config, "CV_FOLDS", 3)


def test_hold_out_is_exactly_the_hold_out_capture(three_folds):
    windows = _windows(holdout_runs=HELD)
    s = split.make_split(windows)
    split.check_split(s, windows)
    j = s.merge(windows, on=["subnet", "w"])
    assert (j.partition == split.HOLDOUT).eq(j.capture == "B").all()
    assert (j[j.partition == split.HOLDOUT].fold == split.NO_FOLD).all()
    assert (j[j.partition == split.TRAINVAL].fold >= 0).all()


def test_no_hold_out_capture_active_means_everything_trains(three_folds):
    windows = _windows()
    s = split.make_split(windows)
    split.check_split(s, windows)
    assert (s.partition == split.TRAINVAL).all()


def test_split_is_reproducible(three_folds):
    windows = _windows(holdout_runs=HELD)
    pd.testing.assert_frame_equal(split.make_split(windows), split.make_split(windows))


def test_excluded_windows_never_enter_the_split(three_folds):
    windows = _windows()
    windows.loc[0, "status"] = config.Status.EXCLUDE_BOUNDARY
    assert windows.loc[0, "w"] not in set(split.make_split(windows).w)


def test_check_split_catches_a_group_cut_in_two(three_folds):
    windows = _windows()
    s = split.make_split(windows)
    tv = s.index[s.partition == split.TRAINVAL]
    s.loc[tv[0], "fold"] = (s.loc[tv[0], "fold"] + 1) % config.CV_FOLDS
    with pytest.raises(ValueError, match="more than one bucket"):
        split.check_split(s, windows)


def test_check_split_catches_a_hold_out_window_in_trainval(three_folds):
    windows = _windows(holdout_runs=HELD)
    s = split.make_split(windows)
    held = s.index[s.partition == split.HOLDOUT]
    s.loc[held, "partition"] = split.TRAINVAL
    s.loc[held, "fold"] = 0
    with pytest.raises(ValueError, match="wrong side of the hold-out line"):
        split.check_split(s, windows)


def test_every_cv_fold_gets_each_subclass_with_enough_groups(three_folds):
    windows = _windows(n_carpet_runs=8, n_focused_runs=6, n_blocks=12)
    s = split.make_split(windows)
    tv = s[s.partition == split.TRAINVAL].merge(windows, on=["subnet", "w"])
    assert (tv.groupby("fold").subclass.nunique() == 3).all()


def test_fewer_hard_benign_runs_than_folds_land_in_different_folds(monkeypatch):
    monkeypatch.setattr(config, "HOLDOUT_CAPTURES", ("B",))
    windows = _windows(n_carpet_runs=10, n_focused_runs=10, n_blocks=20, n_hard_runs=4)
    s = split.make_split(windows)
    split.check_split(s, windows)
    tv = s.merge(windows, on=["subnet", "w"])
    assert tv[tv.subclass == "benign_hard"].fold.nunique() == 4
    assert split.fold_coverage_gaps(tv) == {}


def test_fold_coverage_gaps_names_a_subclass_packed_into_too_few_folds():
    tv = pd.DataFrame({"subclass": ["benign_hard"] * 4 + ["benign"] * 5,
                       "group": ["W1", "W2", "W3", "W4", "B1", "B2", "B3", "B4", "B5"],
                       "fold": [0, 0, 1, 2, 0, 1, 2, 3, 4]})
    assert split.fold_coverage_gaps(tv) == {"benign_hard": (3, 4)}


def test_check_split_catches_focused_runs_packed_into_one_fold(three_folds):
    windows = _windows()
    s = split.make_split(windows)
    focused = s.merge(windows, on=["subnet", "w"]).subclass.eq("focused").to_numpy()
    s.loc[focused, "fold"] = 0
    with pytest.raises(ValueError, match="missing a subclass"):
        split.check_split(s, windows)


def _table(captures, partition=split.TRAINVAL):
    return pd.DataFrame({"capture": captures, "partition": partition, "group": "g", "fold": 0})


def test_trainval_refuses_a_hold_out_capture(monkeypatch):
    monkeypatch.setattr(config, "HOLDOUT_CAPTURES", ("B",))
    assert len(table.trainval(_table(["S1", "A"]))) == 2
    with pytest.raises(ValueError, match="hold-out capture leaked"):
        table.trainval(_table(["A", "B"]))


def test_trainval_refuses_a_code_check_capture():
    with pytest.raises(ValueError, match="only test the code"):
        table.trainval(_table(["S1", "TA"]))
