"""The thesis-scope modeling table (DT3, DT5, DT6): CIC reconstruction windows next to PNETLab windows.

`partition`: trainval (CV folds 0..4), test_cic, test_pnet (sesi B + C). PNETLab benign windows lent
out as background of the CIC test are dropped: they sit inside test windows, so they cannot train.
"""
import pandas as pd

from carpet import config, io
from carpet.table import load_table

META = ["subnet", "w", "source", "capture", "group", "run_id", "subclass", "label", "status", "near_attack",
        "partition", "fold", "vector", "design_n", "design_spread"]


def cic_rows(volume: str) -> pd.DataFrame:
    d = io.read_artifact(config.THESIS_DATA / f"recon_{volume}" / "windows.parquet")
    return d.assign(source="cic", capture="CIC", run_id=d.group, subclass=d.role, status="ok", near_attack=False,
                    partition=d.partition.map({"train": "trainval", "test": "test_cic"}))


def pnet_rows() -> pd.DataFrame:
    t = load_table()
    sp = io.read_artifact(config.PNET_SPLIT)[["subnet", "w", "partition"]]
    t = t.drop(columns="partition").merge(sp, on=["subnet", "w"], validate="1:1")
    t = t[t.partition != "bg_reserved"]
    return t.assign(source="pnetlab", partition=t.partition.map({"trainval": "trainval", "holdout": "test_pnet"}),
                    vector="", design_n=0, design_spread="")


def load(volume: str = config.RECON_VOLUME) -> pd.DataFrame:
    feats = list(dict.fromkeys(config.FEATURE_SETS["agg_flow_artifact"]))
    parts = [p[META + feats] for p in (cic_rows(volume), pnet_rows())]
    df = pd.concat(parts, ignore_index=True)
    if df.duplicated(["subnet", "w"]).any():
        raise ValueError("window key collides between CIC and PNETLab")
    if df.partition.isna().any():
        raise ValueError("rows without a partition")
    shared = set(df[df.partition == "trainval"].group) & set(df[df.partition != "trainval"].group)
    if shared:
        raise ValueError(f"groups on both sides of the test line: {sorted(shared)[:5]}")
    return df


def trainval(df: pd.DataFrame) -> pd.DataFrame:
    return df[df.partition == "trainval"].reset_index(drop=True)
