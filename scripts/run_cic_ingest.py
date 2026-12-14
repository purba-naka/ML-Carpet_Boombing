"""TS-1/TS-2: CIC-DDoS2019 01-12 to one cleaned parquet (D11 rule) plus a header and cleaning report."""
import json

import numpy as np
import pandas as pd

from carpet import cic, config, io
from carpet.clean import feature_columns


# D10 runs on full raw rows (0 exact duplicates in the first 1M rows of DNS, NTP, Syn), not here: this reader keeps only some columns, and on those
# columns 10.5M legit flows look alike (same 2 packet DNS reply to the same victim in the same second).
def clean(chunk: pd.DataFrame, counts: dict) -> pd.DataFrame:
    out = chunk.copy()
    cols = [c for c in feature_columns(list(out.columns)) if c not in ("is_attack", "vector")]
    bad = np.isinf(out[cols]) | (out[cols] < 0)
    out[cols] = out[cols].mask(bad)
    counts["rows_in"] += len(chunk)
    counts["rows_with_blanked_cell"] += int(bad.any(axis=1).sum())
    counts["attack"] += int(out.is_attack.sum())
    counts["benign"] += int((out.is_attack == 0).sum())
    return out


def main() -> None:
    config.THESIS_REPORTS.mkdir(parents=True, exist_ok=True)
    pnet_header = pd.read_csv(next(iter(config.CAPTURE_FILES["S1"]["csvs"].values())), nrows=0).columns.tolist()
    first = config.CIC_RAW / f"{config.CIC_VECTORS[0]}.csv"
    diff = cic.header_diff(first, pnet_header)
    report = {"header_diff": diff, "vectors": {}}

    def frames():
        for v in config.CIC_VECTORS:
            counts = dict.fromkeys(["rows_in", "rows_with_blanked_cell", "attack", "benign"], 0)
            for chunk in cic.read_chunks(config.CIC_RAW / f"{v}.csv", v):
                out = clean(chunk, counts)
                yield out
            report["vectors"][v] = counts
            print(v, counts, flush=True)

    rows, _ = io.write_parquet_stream(config.CIC_FLOWS, frames())
    io.write_meta(config.CIC_FLOWS, rows=rows, columns=list(cic.KEEP), script="run_cic_ingest.py",
                  config_keys=["SEED"], notes={"vectors": report["vectors"]})
    (config.THESIS_REPORTS / "cic_ingest.json").write_text(json.dumps(report, indent=2))
    print("rows", rows, "| only_cic", diff["only_cic"], "| only_pnetlab", diff["only_pnetlab"])


if __name__ == "__main__":
    main()
