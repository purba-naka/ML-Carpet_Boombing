"""Hold-out and CV folds. Always by group, because neighbour windows of one run are near twins."""
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

from carpet import config

HOLDOUT = "holdout"
TRAINVAL = "trainval"
NO_FOLD = -1


def make_split(windows: pd.DataFrame) -> pd.DataFrame:
    """Usable windows to (subnet, w, partition, fold). Fold is NO_FOLD for the hold-out.

    The hold-out is every window of the hold-out captures (D25), whole sessions, so nothing from
    the test day can sit in a training fold.
    """
    usable = windows[windows.status.isin(list(config.USABLE_STATUSES))].reset_index(drop=True)
    held = usable.capture.isin(config.HOLDOUT_CAPTURES).to_numpy()
    fold = np.full(len(usable), NO_FOLD)
    tv = np.flatnonzero(~held)
    cv = StratifiedGroupKFold(n_splits=config.CV_FOLDS, shuffle=True, random_state=config.SEED)
    # Stratify by subclass, not label: with label only, one fold got no focused window at all,
    # and telling carpet from focused is the point of the thesis.
    for k, (_, test) in enumerate(cv.split(tv, usable.subclass.iloc[tv], usable.group.iloc[tv])):
        fold[tv[test]] = k
    return pd.DataFrame({"subnet": usable.subnet, "w": usable.w,
                         "partition": np.where(held, HOLDOUT, TRAINVAL), "fold": fold})


def fold_coverage_gaps(trainval: pd.DataFrame) -> dict[str, tuple[int, int]]:
    """Subclasses spread over fewer folds than they could be: {subclass: (folds holding it, folds it needs)}.

    A subclass needs every fold when it has at least CV_FOLDS groups, else one fold per group,
    because a group never splits. Session A has four hard benign runs, so with five folds they
    must land in four different folds.
    """
    per = trainval.groupby("subclass").agg(folds=("fold", "nunique"), groups=("group", "nunique"))
    need = per.groups.clip(upper=config.CV_FOLDS)
    short = per[per.folds < need]
    return {str(k): (int(r.folds), int(need[k])) for k, r in short.iterrows()}


def check_split(split: pd.DataFrame, windows: pd.DataFrame) -> None:
    """Every group sits in one bucket, the hold-out is exactly the hold-out captures, every bucket has
    both classes, and every subclass is spread over as many CV folds as it can be."""
    s = split.merge(windows[["subnet", "w", "group", "label", "capture"]], on=["subnet", "w"], validate="1:1")
    bucket = s.fold.astype(str).where(s.partition == TRAINVAL, HOLDOUT)
    problems = []
    spread = s.assign(bucket=bucket).groupby("group").bucket.nunique()
    if (spread > 1).any():
        problems.append(f"groups in more than one bucket: {spread[spread > 1].index.tolist()}")
    wrong_side = (s.partition == HOLDOUT) != s.capture.isin(config.HOLDOUT_CAPTURES)
    if wrong_side.any():
        problems.append(f"{int(wrong_side.sum())} windows on the wrong side of the hold-out line: "
                        f"{s.loc[wrong_side, 'capture'].value_counts().to_dict()}")
    sub = windows[["subnet", "w", "subclass"]]
    s = s.merge(sub, on=["subnet", "w"], validate="1:1")
    gaps = fold_coverage_gaps(s[s.partition == TRAINVAL])
    if gaps:
        problems.append(f"CV folds missing a subclass (folds holding it, folds it needs): {gaps}")
    one_class = s.groupby(bucket).label.nunique()
    if (one_class < 2).any():
        problems.append(f"buckets with one class only: {one_class[one_class < 2].index.tolist()}")
    if problems:
        raise ValueError("split broken:\n  " + "\n  ".join(problems))
