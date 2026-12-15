"""Near real time monitor with the frozen RN model (D39). Scores every finished /24 window of a CSV folder.

Works with CICFlowMeter writing one CSV per rotated pcap, or one CSV that keeps growing (live mode).
A /24 window of 60 s is scored once the traffic has moved FLOW_TIMEOUT (120 s) past its end, so the
alarm delay is about 3 minutes after the attack minute starts. Model frozen, never trains.
Warm-up: the per-subnet baseline needs 5 earlier minutes, so the first 5 minutes after start (and after a
10 minute gap without traffic) are scored with has_history = False and never raise an alarm.

Usage:
  PYTHONPATH=src python scripts/live_monitor.py --watch <folder> [--prefix 198.51.100.]
      [--model rf] [--threshold main] [--poll 5] [--out live_alarms.csv]
      [--once]          # read what is there, flush every window, exit (replay / test)
Stop with Ctrl+C: open windows are flushed and scored before exit.
"""
import argparse
import time
from pathlib import Path

import pandas as pd

from carpet import live


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", required=True)
    ap.add_argument("--pattern", default="*.csv")
    ap.add_argument("--model", default="rf", choices=["rf", "xgb"])
    ap.add_argument("--threshold", default="main")
    ap.add_argument("--prefix", action="append", default=[])
    ap.add_argument("--min-flows", type=int, default=1)
    ap.add_argument("--grace", type=int, default=live.FLOW_TIMEOUT_S)
    ap.add_argument("--poll", type=float, default=5.0)
    ap.add_argument("--out", default="live_alarms.csv")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()

    bundle = live.load_model(a.model)
    thr = live.resolve_threshold(bundle, a.threshold)
    watch, out = Path(a.watch), Path(a.out)
    tail, stream = live.CsvTail(), live.WindowStream(a.grace)
    header = not out.exists()
    print(f"[monitor] model {bundle['name']} threshold {thr:.3f} watching {watch / a.pattern}", flush=True)

    def emit(table: pd.DataFrame) -> None:
        nonlocal header
        table = table[table.n_flows >= a.min_flows]
        if table.empty:
            return
        warm = table[~table.has_history.astype(bool)]
        if len(warm):
            left = stream.history.warmup_left(int(warm.w.max()) + 60)
            print(f"[monitor] WARM-UP: {len(warm)} windows without baseline history (scored, no alarm); "
                  + (f"alarms possible in about {left} more minute(s)" if left else "alarms enabled from the next window"),
                  flush=True)
        t0 = time.perf_counter()
        res = live.report(live.score(table, bundle, thr))
        ms = 1000 * (time.perf_counter() - t0) / len(res)
        res.assign(scored_at=pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M:%S"), ms_per_window=round(ms, 3)
                   ).to_csv(out, mode="a", header=header, index=False)
        header = False
        for r in res[res.alarm == 1].itertuples():
            print(f"[ALARM] {r.time_utc} UTC  {r.subnet:<18} p={r.proba:.2f}  dst={r.n_unique_dst} "
                  f"ratio={r.n_unique_dst_ratio:.1f} entropy={r.dst_entropy_norm:.2f} src={r.n_unique_src} "
                  f"pkts={r.total_pkts} history={bool(r.has_history)}", flush=True)
        print(f"[monitor] scored {len(res)} windows up to {res.time_utc.max()} UTC, "
              f"{int(res.alarm.sum())} alarm, {ms:.2f} ms/window, late flows dropped {stream.late}", flush=True)

    try:
        while True:
            for p in sorted(watch.glob(a.pattern)):
                raw = tail.read(p)
                if not raw.empty:
                    stream.add(live.prepare(raw, tuple(a.prefix)))
            emit(stream.release())
            if a.once:
                break
            time.sleep(a.poll)
    except KeyboardInterrupt:
        print("[monitor] stopping", flush=True)
    emit(stream.release(flush=True))


if __name__ == "__main__":
    main()
