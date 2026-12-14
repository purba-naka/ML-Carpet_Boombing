"""CIC-DDoS2019 reader (DT1). Maps the CICFlowMeter-V3 header onto the 4.0 names the pipeline uses."""
from pathlib import Path

import pandas as pd

from carpet import config

# V3 name -> 4.0 name, only names that differ. Same quantity is assumed; whether the units agree
# (Flow Duration in microseconds) is checked on real rows by scripts/run_cic_profile.py.
RENAME = {
    "Source IP": "Src IP", "Source Port": "Src Port", "Destination IP": "Dst IP", "Destination Port": "Dst Port",
    "Total Fwd Packets": "Total Fwd Packet", "Total Backward Packets": "Total Bwd packets",
    "Total Length of Fwd Packets": "Total Length of Fwd Packet",
    "Total Length of Bwd Packets": "Total Length of Bwd Packet",
    "Min Packet Length": "Packet Length Min", "Max Packet Length": "Packet Length Max",
    "CWE Flag Count": "CWR Flag Count",
    "Avg Fwd Segment Size": "Fwd Segment Size Avg", "Avg Bwd Segment Size": "Bwd Segment Size Avg",
    "Fwd Avg Bytes/Bulk": "Fwd Bytes/Bulk Avg", "Fwd Avg Packets/Bulk": "Fwd Packet/Bulk Avg",
    "Fwd Avg Bulk Rate": "Fwd Bulk Rate Avg", "Bwd Avg Bytes/Bulk": "Bwd Bytes/Bulk Avg",
    "Bwd Avg Packets/Bulk": "Bwd Packet/Bulk Avg", "Bwd Avg Bulk Rate": "Bwd Bulk Rate Avg",
    "Init_Win_bytes_forward": "FWD Init Win Bytes", "Init_Win_bytes_backward": "Bwd Init Win Bytes",
    "act_data_pkt_fwd": "Fwd Act Data Pkts", "min_seg_size_forward": "Fwd Seg Size Min",
}
# V3 only. "Fwd Header Length.1" is pandas' name for the second copy of Fwd Header Length (a V3 bug).
V3_ONLY = ("Unnamed: 0", "Fwd Header Length.1", "SimillarHTTP", "Inbound")

KEEP = ("Src IP", "Dst IP", "Protocol", "Timestamp", "Label", "Flow Duration", "Total Fwd Packet",
        "Total Length of Fwd Packet", *config.FLOW_SUMMARY_COLUMNS, *config.ARTIFACT_FLOW_COLUMNS)


def header_map(path: Path) -> dict[str, str]:
    """Raw (space padded) V3 name -> 4.0 name, for the columns in KEEP."""
    raw = pd.read_csv(path, nrows=0).columns
    mapped = {c: RENAME.get(c.strip(), c.strip()) for c in raw if c.strip() not in V3_ONLY}
    missing = set(KEEP) - set(mapped.values())
    if missing:
        raise ValueError(f"{path.name}: columns not found after mapping: {sorted(missing)}")
    return {raw_name: new for raw_name, new in mapped.items() if new in KEEP}


def header_diff(path: Path, pnetlab_header: list[str]) -> dict[str, list[str]]:
    """Which mapped CIC columns have no 4.0 twin and the other way round. For the thesis note."""
    raw = [c.strip() for c in pd.read_csv(path, nrows=0).columns if c.strip() not in V3_ONLY]
    cic = {RENAME.get(c, c) for c in raw}
    return {"only_cic": sorted(cic - set(pnetlab_header)), "only_pnetlab": sorted(set(pnetlab_header) - cic),
            "renamed": sorted(f"{a} -> {b}" for a, b in RENAME.items() if a in raw)}


def read_chunks(path: Path, vector: str, chunksize: int = 1_000_000):
    """Typed chunks of one CIC file: epoch `ts` (naive, CIC lab clock), `vector`, `is_attack`."""
    names = header_map(path)
    dtype = {c: "float64" for c, n in names.items() if n not in ("Src IP", "Dst IP", "Timestamp", "Label")}
    for chunk in pd.read_csv(path, usecols=list(names), dtype=dtype, chunksize=chunksize):
        chunk = chunk.rename(columns=names)
        t = pd.to_datetime(chunk.pop("Timestamp"), format="%Y-%m-%d %H:%M:%S.%f", errors="coerce")
        if t.isna().any():
            raise ValueError(f"{path.name}: {int(t.isna().sum())} unparsable timestamps")
        chunk.insert(3, "ts", ((t - pd.Timestamp("1970-01-01")) // pd.Timedelta("1s")).astype("int64"))
        chunk["Protocol"] = chunk["Protocol"].astype("int32")
        chunk["is_attack"] = (chunk.pop("Label") != "BENIGN").astype("int8")
        chunk["vector"] = pd.Series(vector, index=chunk.index, dtype="string")
        chunk[["Src IP", "Dst IP"]] = chunk[["Src IP", "Dst IP"]].astype("string")
        yield chunk
