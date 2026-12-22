"""DT20: score CICFlowMeter flows with a frozen thesis-scope model, outside the experiment pipeline.

Same window and feature code as training (windows.assign, features.build_features, flow_summary), so a
window scored here gets the features it would get in the batch pipeline. Nothing is trained or tuned.
Used by scripts/score_flows.py (one shot) and scripts/live_monitor.py (streaming).
"""
import io
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from carpet import config, features, windows

SUMMARY = list(config.FLOW_SUMMARY_COLUMNS)
VOLUME = ("Total Fwd Packet", "Total Length of Fwd Packet")
NEEDED = ["Src IP", "Dst IP", "Protocol", "Timestamp",
          *dict.fromkeys(["Flow Duration", *VOLUME, *SUMMARY])]
NUMERIC = [c for c in NEEDED if c not in ("Src IP", "Dst IP", "Timestamp")]
# CICFlowMeter cuts a flow at 120 s and writes it when it ends, so window w can still receive flows until
# about w + 60 + 120 s of traffic time. A window is only scored once the stream has moved past that.
FLOW_TIMEOUT_S = 120


def load_model(model: str = "rf", variant: str = "") -> dict:
    """Frozen model, its feature order and thresholds from models/thesis_declaration.json."""
    decl = json.loads((config.MODELS / "thesis_declaration.json").read_text())
    variant = variant or decl["main_variant"]
    spec = decl["variants"][variant][model]
    saved = joblib.load(config.MODELS / spec["file"])
    if list(saved["features"]) != list(decl["features"]):
        raise ValueError("model features differ from the declaration")
    return {"model": saved["model"], "features": list(saved["features"]), "name": f"{variant}_{model}",
            "thresholds": {"0.5": decl["main_threshold"], "low_fpr": spec["low_fpr_threshold"]}}


def resolve_threshold(bundle: dict, value: str) -> float:
    return bundle["thresholds"][value] if value in bundle["thresholds"] else float(value)


def prepare(raw: pd.DataFrame, prefixes: tuple[str, ...] = ()) -> pd.DataFrame:
    """Raw CICFlowMeter rows -> flows the feature code accepts. Same cleaning rules as carpet.clean / MAWI.

    IPv4 only, unparseable timestamps dropped, inf or negative values blanked, missing volume = 0.
    `prefixes` keeps only destinations starting with one of them (the monitored /24s); empty keeps all.
    """
    missing = [c for c in NEEDED if c not in raw.columns]
    if missing:
        raise ValueError(f"CSV is missing CICFlowMeter columns: {missing}")
    df = raw[NEEDED].copy()
    df["Dst IP"] = df["Dst IP"].astype(str).str.strip()
    df["Src IP"] = df["Src IP"].astype(str).str.strip()
    df = df[df["Dst IP"].str.count(r"\.") == 3]
    if prefixes:
        df = df[df["Dst IP"].str.startswith(tuple(prefixes))]
    t = pd.to_datetime(df.pop("Timestamp"), format=config.TIMESTAMP_FORMAT, errors="coerce")
    df = df[t.notna()]
    df["ts"] = ((t[t.notna()] - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s")).astype("int64")
    for c in NUMERIC:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    blank = list(dict.fromkeys([*SUMMARY, "Flow Duration"]))
    v = df[blank]
    df[blank] = v.mask(np.isinf(v) | (v < 0))
    for c in VOLUME:
        df[c] = df[c].fillna(0).clip(lower=0)
    return df.reset_index(drop=True)


def read_csvs(paths: list[Path], prefixes: tuple[str, ...] = ()) -> pd.DataFrame:
    parts = []
    for p in paths:
        for chunk in pd.read_csv(p, usecols=lambda c: c.strip() in NEEDED, chunksize=1_000_000,
                                 low_memory=False, skipinitialspace=True):
            chunk.columns = [c.strip() for c in chunk.columns]
            parts.append(prepare(chunk, prefixes))
    if not parts:
        return prepare(pd.DataFrame(columns=NEEDED))
    return pd.concat(parts, ignore_index=True)


def window_table(flows: pd.DataFrame) -> pd.DataFrame:
    """One row per (subnet /24, 60 s window) with the 45 model features."""
    if flows.empty:
        return pd.DataFrame(columns=["subnet", "w", *config.AGG_FEATURES])
    agg = features.build_features(features.pair_counts(windows.assign(flows)))
    flow = features.flow_summary(windows.assign(flows, split=()), SUMMARY)
    return agg.merge(flow, on=["subnet", "w"], how="left")


def score(table: pd.DataFrame, bundle: dict, threshold: float) -> pd.DataFrame:
    """Adds proba and alarm. Missing flow-level values are imputed inside the model pipeline."""
    out = table.copy()
    if out.empty:
        return out.assign(proba=pd.Series(dtype=float), alarm=pd.Series(dtype=int))
    out["proba"] = bundle["model"].predict_proba(out[bundle["features"]].to_numpy(dtype=np.float64))[:, 1]
    out["alarm"] = (out.proba >= threshold).astype(int)
    return out


REPORT_COLUMNS = ["time_utc", "subnet", "w", "proba", "alarm", "n_unique_dst", "dst_entropy_norm",
                  "n_unique_src", "total_pkts", "n_flows", "udp_ratio"]


def report(scored: pd.DataFrame) -> pd.DataFrame:
    """Readable columns for an operator: when, which /24, how sure, and the spread features behind it."""
    out = scored.assign(time_utc=pd.to_datetime(scored.w, unit="s").dt.strftime("%Y-%m-%d %H:%M:%S"))
    return out[REPORT_COLUMNS].sort_values(["w", "subnet"]).reset_index(drop=True)


class CsvTail:
    """Reads only the complete new lines of CSV files that CICFlowMeter keeps appending to."""

    def __init__(self):
        self.offset: dict[Path, int] = {}
        self.header: dict[Path, list[str]] = {}

    def read(self, path: Path) -> pd.DataFrame:
        size = path.stat().st_size
        pos = self.offset.get(path, 0)
        if size < pos:  # file was rotated or truncated: start again
            pos, self.header[path] = 0, None
        if size == pos:
            return pd.DataFrame()
        with open(path, "rb") as f:
            f.seek(pos)
            data = f.read(size - pos)
        end = data.rfind(b"\n")
        if end < 0:
            return pd.DataFrame()
        data = data[:end + 1]
        self.offset[path] = pos + len(data)
        lines = data.decode("utf-8", errors="replace").splitlines()
        if not self.header.get(path):
            self.header[path] = [c.strip() for c in lines[0].split(",")]
            lines = lines[1:]
        lines = [ln for ln in lines if ln and not ln.startswith(self.header[path][0] + ",")]  # repeated headers
        if not lines:
            return pd.DataFrame()
        return pd.read_csv(io.StringIO("\n".join(lines)), names=self.header[path], header=None,
                           low_memory=False, skipinitialspace=True)


class WindowStream:
    """Buffers flows and releases each (subnet, window) once no more flows can arrive for it.

    The watermark is the latest flow end seen in traffic time (start + duration). Window w is final when
    watermark >= w + 60 + grace. Using traffic time (not the wall clock) makes a replay of old CSVs give the
    same result as the batch scorer.
    """

    def __init__(self, grace_s: int = FLOW_TIMEOUT_S):
        self.grace = grace_s
        self.buf = prepare(pd.DataFrame(columns=NEEDED))
        self.done_until = None  # every window with w < done_until has been released
        self.watermark = None
        self.late = 0  # flows that arrived after their windows were released (dropped)

    def add(self, flows: pd.DataFrame) -> None:
        if flows.empty:
            return
        if self.done_until is not None:
            late = flows.ts + flows["Flow Duration"].fillna(0) / 1e6 < self.done_until
            self.late += int(late.sum())
            flows = flows[~late]
        self.buf = pd.concat([self.buf, flows], ignore_index=True) if len(self.buf) else flows.reset_index(drop=True)
        end = float((flows.ts + flows["Flow Duration"].fillna(0) / 1e6).max())
        self.watermark = end if self.watermark is None else max(self.watermark, end)

    def release(self, flush: bool = False) -> pd.DataFrame:
        """Feature rows of every window that became final. `flush` releases everything (end of input)."""
        if self.buf.empty or self.watermark is None:
            return window_table(self.buf.iloc[:0])
        ws = config.WINDOW_SECONDS
        upto = np.inf if flush else (self.watermark - ws - self.grace) // ws * ws + ws  # first w not final
        table = window_table(self.buf)
        lo = -np.inf if self.done_until is None else self.done_until
        ready = table[(table.w >= lo) & (table.w < upto)]
        if not ready.empty or flush:
            self.done_until = (table.w.max() + ws) if flush else max(upto, lo)
            # A flow that ends before the next open window can never touch it again.
            end = self.buf.ts + self.buf["Flow Duration"].fillna(0) / 1e6
            self.buf = self.buf[end >= self.done_until].reset_index(drop=True)
        return ready.reset_index(drop=True)
