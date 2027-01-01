#!/usr/bin/env bash
# Installation smoke test of the sensor images, no attack and no capture needed.
# Replays a known sample (sesi C, subnet 203.0.113.0/24, flows sorted by end time) through the scorer
# image, once in batch (score_flows.py) and once streaming (live_monitor.py --once), and compares with the
# scores this laptop produced (sample/expected_scores.csv: 84 windows, 22 alarms, 5 warm-up).
# Usage: ./tools/sensor/smoke_test.sh        (from the bundle root, after build_images.sh)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SAMPLE="$HERE/sample"
IMG=${SCORER_IMAGE:-carpet-scorer:rn-d39}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
VOL=$(cygpath -w "$TMP" 2>/dev/null || echo "$TMP")   # Git Bash on Windows needs a Windows path
mkdir -p "$TMP/flows" "$TMP/out"
gunzip -c "$SAMPLE/sesiC_subnet2_sorted.csv.gz" > "$TMP/flows/sample.csv"
cp "$SAMPLE/expected_scores.csv" "$TMP/out/"

echo "[smoke] cicflowmeter image"
docker run --rm cicflowmeter:4.0 2>&1 | grep -q "Please select pcap" && echo "  ok    cicflowmeter runs" \
  || { echo "  FAIL  cicflowmeter image"; exit 1; }

echo "[smoke] batch scoring (score_flows.py)"
docker run --rm -e TZ=UTC -v "$VOL":/t --entrypoint python "$IMG" scripts/score_flows.py \
  --input /t/flows/sample.csv --prefix 203.0.113. --out /t/out/batch.csv | head -1

echo "[smoke] streaming scoring (live_monitor.py --once)"
docker run --rm -e TZ=UTC -v "$VOL":/t "$IMG" --watch /t/flows --prefix 203.0.113. --once \
  --out /t/out/stream.csv | grep -v '^\[ALARM\]' | tail -2

echo "[smoke] compare with expected_scores.csv"
docker run --rm -i -v "$VOL":/t --entrypoint python "$IMG" - <<'EOF'
import sys
import pandas as pd
exp = pd.read_csv("/t/out/expected_scores.csv")
bad = 0
for name in ("batch", "stream"):
    got = pd.read_csv(f"/t/out/{name}.csv")
    m = exp.merge(got, on=["subnet", "w"], suffixes=("_e", "_g"))
    d = (m.proba_e - m.proba_g).abs().max()
    same = len(m) == len(exp) == len(got) and d < 1e-9 and (m.alarm_e == m.alarm_g).all() \
        and (m.has_history_e == m.has_history_g).all()
    print(f"  {'ok  ' if same else 'FAIL'}  {name}: windows {len(got)}/{len(exp)}, alarms {int(got.alarm.sum())}/{int(exp.alarm.sum())}, "
          f"max proba diff {d:.1e}")
    bad += not same
sys.exit(bad)
EOF
echo "[smoke] PASSED: images and model give the laptop's results"
