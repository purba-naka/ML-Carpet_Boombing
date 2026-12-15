"""Live / offline scoring of CICFlowMeter flows with the frozen RN model (D39). Never trains or tunes.

Ported from the thesis-scope branch (DT20) and adapted to RN: the 22 `realnet` features are 12 window
aggregates, 2 intensity features and 8 per-subnet baseline features. The baseline of window w is the
20th percentile of the same /24's values over up to BASELINE_MAX earlier windows of the segment (silent
minutes count as 0, the minute grid starts at the segment's first window). A window with fewer than
BASELINE_K earlier windows has no baseline (`has_history` False): it is scored, but never raises an alarm.
A new segment starts after SEGMENT_GAP_S without any traffic (same rule as scripts/rn_pnet_table.py).

Same window and feature code as training (windows.assign, features.build_features,
realnet.intensity_from_pairs, realnet.baseline_features), so the batch scorer here reproduces the RN tables.
Used by scripts/score_flows.py (one shot) and scripts/live_monitor.py (streaming).
"""
import io
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from carpet import config, features, realnet, windows

VOLUME = ("Total Fwd Packet", "Total Length of Fwd Packet")
NEEDED = ["Src IP", "Dst IP", "Protocol", "Timestamp", "Flow Duration", *VOLUME]
NUMERIC = ["Protocol", "Flow Duration", *VOLUME]
# CICFlowMeter cuts a flow at 120 s and writes it when it ends, so window w can still receive flows until
# about w + 60 + 120 s of traffic time. A window is only scored once the stream has moved past that.
FLOW_TIMEOUT_S = 120
SEGMENT_GAP_S = 600
KEY = ["subnet", "w"]
DECLARATION = "rn_declaration.json"


def load_model(model: str = "rf") -> dict:
    """Frozen RN model, its feature order and thresholds from models/rn_declaration.json."""
    decl = json.loads((config.MODELS / DECLARATION).read_text())
    spec = decl["models"][model]
    saved = joblib.load(config.MODELS / f"rn_{model}.joblib")
    if list(saved["features"]) != list(decl["features"]) or list(decl["features"]) != list(realnet.REALNET_FEATURES):
        raise ValueError("model features differ from the declaration or from realnet.REALNET_FEATURES")
    return {"model": saved["model"], "features": list(saved["features"]), "name": f"rn_{model} ({decl['decision']})",
            "thresholds": {"main": spec["threshold"], "0.5": spec["second_threshold"]}}


def resolve_threshold(bundle: dict, value: str) -> float:
    return bundle["thresholds"][value] if value in bundle["thresholds"] else float(value)


def prepare(raw: pd.DataFrame, prefixes: tuple[str, ...] = ()) -> pd.DataFrame:
    """Raw CICFlowMeter rows -> flows the feature code accepts. Same cleaning rules as carpet.clean / MAWI.

    IPv4 only, unparseable timestamps dropped, inf or negative duration blanked, missing volume = 0.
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
    d = df["Flow Duration"]
    df["Flow Duration"] = d.mask(np.isinf(d) | (d < 0))
    for c in VOLUME:
        df[c] = df[c].fillna(0).clip(lower=0)
    return df.reset_index(drop=True)


def read_csvs(paths: list[Path], prefixes: tuple[str, ...] = ()) -> pd.DataFrame:
    parts = []
    for p in paths:
        for chunk in pd.read_csv(p, usecols=lambda c: c.strip() in NEEDED, chunksize=1_000_000,
                                 low_memory=False, skipinitialspace=True):
            chunk.columns = [c.strip() for c in chunk.columns]
            if not chunk.empty:
                parts.append(prepare(chunk, prefixes))
    if not parts:
        return prepare(pd.DataFrame(columns=NEEDED))
    return pd.concat(parts, ignore_index=True)


WINDOW_COLUMNS = [*KEY, *config.AGG_FEATURES, *realnet.INTENSITY_FEATURES]


def window_table(flows: pd.DataFrame) -> pd.DataFrame:
    """One row per (subnet /24, 60 s window) with the 12 aggregates and 2 intensity features (no baseline)."""
    if flows.empty:
        return pd.DataFrame(columns=WINDOW_COLUMNS)
    pairs = features.pair_counts(windows.assign(flows))
    t = features.build_features(pairs).merge(realnet.intensity_from_pairs(pairs), on=KEY, how="left")
    return t[WINDOW_COLUMNS]


def segments(table: pd.DataFrame) -> pd.Series:
    """Segment id per row: a new segment after SEGMENT_GAP_S without traffic in any monitored /24."""
    ws = np.sort(table.w.unique())
    seg = np.cumsum(np.r_[True, np.diff(ws) > SEGMENT_GAP_S])
    return table.w.map(dict(zip(ws, seg)))


def add_baseline(table: pd.DataFrame) -> pd.DataFrame:
    """Batch baseline: realnet.baseline_features on the table's own segments (the RN training code)."""
    if table.empty:
        return table.assign(has_history=pd.Series(dtype=bool), **{c: pd.Series(dtype=float) for c in realnet.BASELINE_FEATURES})
    t = realnet.baseline_features(table.assign(segment=segments(table)))
    return t.drop(columns=["segment"])


def score(table: pd.DataFrame, bundle: dict, threshold: float) -> pd.DataFrame:
    """Adds proba and alarm. A window without baseline history is scored but cannot alarm (warm-up)."""
    out = table.copy()
    if out.empty:
        return out.assign(proba=pd.Series(dtype=float), alarm=pd.Series(dtype=int))
    out["proba"] = bundle["model"].predict_proba(out[bundle["features"]].to_numpy(dtype=np.float64))[:, 1]
    out["alarm"] = ((out.proba >= threshold) & out.has_history.astype(bool)).astype(int)
    return out


REPORT_COLUMNS = ["time_utc", "subnet", "w", "proba", "alarm", "has_history", "n_unique_dst", "n_unique_dst_ratio",
                  "dst_entropy_norm", "n_unique_src", "total_pkts", "total_pkts_ratio", "mean_pkts_per_dst",
                  "n_flows", "udp_ratio"]


def report(scored: pd.DataFrame) -> pd.DataFrame:
    """Readable columns for an operator: when, which /24, how sure, warm-up flag and the features behind it."""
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


class BaselineHistory:
    """Per /24 history of BASELINE_OF values of released windows, enough to rebuild the batch baseline.

    Batch rule (realnet.baseline_features): on the segment's minute grid, value of window w =
    quantile_Q of the values at w-60 .. w-60*min(BASELINE_MAX, n) where n = windows of the segment before w;
    silent minutes are 0; n < BASELINE_K means no baseline.
    """

    def __init__(self):
        self.seg_start = None       # first window of the current segment
        self.last_traffic = None    # last released window with traffic (segment gap rule)
        self.values: dict[str, dict[int, np.ndarray]] = {}

    def add_and_compute(self, ready: pd.DataFrame) -> pd.DataFrame:
        """`ready` = final windows (any order). Returns them with has_history and BASELINE_FEATURES."""
        if ready.empty:
            return add_baseline(ready)
        ws = config.WINDOW_SECONDS
        out = []
        for w, rows in ready.sort_values("w").groupby("w", sort=True):
            w = int(w)
            if self.last_traffic is None or w - self.last_traffic > SEGMENT_GAP_S:
                self.seg_start, self.values = w, {}
            self.last_traffic = w
            n = min(realnet.BASELINE_MAX, (w - self.seg_start) // ws)
            vals = rows[list(realnet.BASELINE_OF)].to_numpy(dtype=float)
            r = rows.copy()
            if n >= realnet.BASELINE_K:
                past = [w - ws * k for k in range(1, n + 1)]
                base = np.array([np.quantile(np.array([self.values.get(s, {}).get(p, np.zeros(len(realnet.BASELINE_OF)))
                                                       for p in past]), realnet.BASELINE_Q, axis=0)
                                 for s in r.subnet])
            else:
                base = np.full((len(r), len(realnet.BASELINE_OF)), np.nan)
            r["has_history"] = n >= realnet.BASELINE_K
            for i, x in enumerate(realnet.BASELINE_OF):
                r[f"{x}_ratio"] = vals[:, i] / (base[:, i] + 1.0)
                r[f"{x}_delta"] = vals[:, i] - base[:, i]
            for s, v in zip(r.subnet, vals):
                self.values.setdefault(s, {})[w] = v
            out.append(r)
            keep_from = w - ws * realnet.BASELINE_MAX
            for s in list(self.values):
                self.values[s] = {p: v for p, v in self.values[s].items() if p >= keep_from}
        return pd.concat(out, ignore_index=True)

    def warmup_left(self, w: int) -> int:
        """Minutes of history still missing before window w can alarm (0 when warm)."""
        if self.seg_start is None:
            return realnet.BASELINE_K
        return max(0, realnet.BASELINE_K - (w - self.seg_start) // config.WINDOW_SECONDS)


class WindowStream:
    """Buffers flows and releases each (subnet, window) once no more flows can arrive for it.

    The watermark is the latest flow end seen in traffic time (start + duration). Window w is final when
    watermark >= w + 60 + grace. Released windows carry their per-subnet baseline from BaselineHistory, so a
    replay of old CSVs gives the batch result. Flows that arrive after their window was released are dropped
    and counted in `late`.
    """

    def __init__(self, grace_s: int = FLOW_TIMEOUT_S):
        self.grace = grace_s
        self.buf = prepare(pd.DataFrame(columns=NEEDED))
        self.done_until = None  # every window with w < done_until has been released
        self.watermark = None
        self.late = 0
        self.history = BaselineHistory()

    def add(self, flows: pd.DataFrame) -> None:
        if flows.empty:
            return
        if self.done_until is not None:
            late = flows.ts + flows["Flow Duration"].fillna(0) / 1e6 < self.done_until
            self.late += int(late.sum())
            flows = flows[~late]
            if flows.empty:
                return
        self.buf = pd.concat([self.buf, flows], ignore_index=True) if len(self.buf) else flows.reset_index(drop=True)
        end = float((flows.ts + flows["Flow Duration"].fillna(0) / 1e6).max())
        self.watermark = end if self.watermark is None else max(self.watermark, end)

    def release(self, flush: bool = False) -> pd.DataFrame:
        """Feature rows (with baseline) of every window that became final. `flush` releases everything."""
        if self.buf.empty or self.watermark is None:
            return add_baseline(window_table(self.buf.iloc[:0]))
        ws = config.WINDOW_SECONDS
        upto = np.inf if flush else (self.watermark - ws - self.grace) // ws * ws + ws  # first w not final
        table = window_table(self.buf)
        lo = -np.inf if self.done_until is None else self.done_until
        ready = table[(table.w >= lo) & (table.w < upto)]
        if not ready.empty or flush:
            self.done_until = (table.w.max() + ws) if flush else max(upto, lo)
            end = self.buf.ts + self.buf["Flow Duration"].fillna(0) / 1e6
            self.buf = self.buf[end >= self.done_until].reset_index(drop=True)
        return self.history.add_and_compute(ready).reset_index(drop=True)
