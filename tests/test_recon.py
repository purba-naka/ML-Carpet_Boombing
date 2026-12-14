import numpy as np
import pandas as pd

from carpet import recon


def test_target_hosts_uniform_hits_every_host_and_focused_hits_one():
    rng = np.random.default_rng(0)
    assert len(set(recon.target_hosts(64, 16, "uniform", rng))) == 16
    assert len(set(recon.target_hosts(64, 1, "uniform", rng))) == 1


def test_minute_plan_keeps_test_after_train_with_a_gap_and_groups_in_one_fold():
    counts = pd.DataFrame({"vector": "v", "minute": np.arange(20), "n_flows": 100})
    plan = recon.minute_plan(counts)
    train, test = plan[plan.partition == "train"], plan[plan.partition == "test"]
    assert train.minute.max() < test.minute.min() - 1
    assert (test.fold == -1).all()
    assert (train.groupby("group").fold.nunique() == 1).all()


def test_label_comes_from_role_only():
    plan = pd.DataFrame({"vector": "v", "minute": [0], "n_flows": [9], "partition": ["train"],
                         "group": ["v:0"], "fold": [0]})
    d = recon.window_designs(plan)
    assert ((d.label == 1) == (d.role == "carpet")).all()
    assert d.subnet.is_unique
