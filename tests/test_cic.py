import pandas as pd

from carpet import cic


def _write_v3(path, rows):
    raw = ["Unnamed: 0", " Source IP", " Destination IP", " Protocol", " Timestamp", " Label", " Flow Duration",
           " Total Fwd Packets", "Total Length of Fwd Packets", " Fwd Header Length", " Fwd Header Length.1"]
    names = {c.strip(): c for c in raw}
    v3_name = {new: old for old, new in cic.RENAME.items()}
    extra = [v3_name.get(c, c) for c in (*cic.config.FLOW_SUMMARY_COLUMNS, *cic.config.ARTIFACT_FLOW_COLUMNS)
             if v3_name.get(c, c) not in names]
    df = pd.DataFrame({c: [0] * rows for c in raw + extra})
    df[" Source IP"], df[" Destination IP"], df[" Protocol"] = "1.2.3.4", "192.168.50.1", 17
    df[" Timestamp"] = "2018-12-01 10:51:39.813448"
    df[" Label"] = ["DrDoS_DNS"] * (rows - 1) + ["BENIGN"]
    df[" Total Fwd Packets"] = 2
    df.to_csv(path, index=False)


def test_v3_header_maps_to_pnetlab_names_and_drops_v3_only(tmp_path):
    p = tmp_path / "DrDoS_DNS.csv"
    _write_v3(p, 3)
    chunk = next(cic.read_chunks(p, "DrDoS_DNS"))
    assert {"Src IP", "Dst IP", "Total Fwd Packet", "Total Length of Fwd Packet"} <= set(chunk.columns)
    assert not {"Unnamed: 0", "Fwd Header Length.1", "Label", "Timestamp"} & set(chunk.columns)
    assert chunk["is_attack"].tolist() == [1, 1, 0]
    assert chunk["ts"].iloc[0] == 1543661499
