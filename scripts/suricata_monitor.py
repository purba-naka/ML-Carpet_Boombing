import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from carpet import eve, live


def emit(table, bundle, out):
    scored = live.score(table, bundle, bundle["thresholds"]["main"])
    if scored.empty:
        return
    now = datetime.now(timezone.utc).isoformat()
    with (out / "scores.jsonl").open("a", encoding="utf-8") as scores, (out / "alerts.jsonl").open("a", encoding="utf-8") as alerts:
        for row in json.loads(live.report(scored).to_json(orient="records", double_precision=15)):
            event = {**row, "engine": "carpet-rn-d39", "input": "suricata-flow", "scored_at": now,
                     "threshold": bundle["thresholds"]["main"], "event_id": f"rn-d39:{row['subnet']}:{row['w']}"}
            scores.write(json.dumps(event) + "\n")
            if row["alarm"]:
                alerts.write(json.dumps({**event, "event_type": "carpet_alert"}) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--eve", type=Path, required=True)
    parser.add_argument("--subnet", action="append", type=eve.prefix, required=True)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--follow", action="store_true")
    mode.add_argument("--compare", type=Path, nargs="+", metavar="CIC_CSV")
    args = parser.parse_args()
    if not args.eve.is_file():
        parser.error("EVE input must be a regular file")
    if not args.follow and args.out.exists() and any(args.out.iterdir()):
        parser.error("replay requires a new or empty output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    for name in ("scores.jsonl", "alerts.jsonl"):
        if (args.out / name).resolve() == args.eve.resolve():
            parser.error("input and output must be separate")
    bundle = live.load_model("rf")
    counts = Counter()
    prefixes = tuple(args.subnet)
    stream = live.WindowStream()
    recent = eve.RecentFlows()
    chunks = []
    print(f"{bundle['name']} EVE: experimental, start={'EOF' if args.follow else 'beginning'}", file=sys.stderr)
    for lines in eve.batches(args.eve, args.follow):
        if lines is None:
            ready = eve.release_idle(stream, time.time())
            if ready is not None and not ready.empty:
                emit(ready, bundle, args.out)
            continue
        flows = eve.decode(lines, prefixes, counts, recent)
        if args.follow:
            if stream.done_until is not None:
                late = flows.ts < stream.done_until
                counts["late"] += int(late.sum())
                flows = flows[~late]
            if not flows.empty:
                stream.add(flows)
                emit(stream.release(), bundle, args.out)
            print(json.dumps(counts), file=sys.stderr, flush=True)
        elif not flows.empty:
            chunks.append(flows)
    if not chunks:
        print(json.dumps(counts), file=sys.stderr)
        parser.error("no usable EVE flow events")
    table = live.add_baseline(live.window_table(pd.concat(chunks, ignore_index=True)))
    emit(table, bundle, args.out)
    result = {"counts": dict(counts), "windows": len(table)}
    ok = not any(counts[key] for key in ("invalid", "over_timeout", "unsupported_protocol"))
    if args.compare:
        raw = live.read_csvs(args.compare, prefixes)
        ref = live.add_baseline(live.window_table(raw))
        threshold = bundle["thresholds"]["main"]
        result["comparison"] = eve.compare(live.score(ref, bundle, threshold), live.score(table, bundle, threshold))
        result['collector_totals'] = {
            name: {col: float(t[col].sum()) for col in ('n_flows', 'total_pkts', 'total_bytes')}
            for name, t in [('cic', ref), ('eve', table)]
        }
        result['history_windows'] = {'cic': int(ref.has_history.sum()), 'eve': int(table.has_history.sum())}
        ok = ok and result["comparison"]["equal"] and not counts['duplicates']
    result["passed"] = ok
    summary = json.dumps(result, indent=2)
    (args.out / "summary.json").write_text(summary + "\n", encoding="utf-8")
    print(summary)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
