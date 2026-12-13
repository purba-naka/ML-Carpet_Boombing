#!/usr/bin/env bash
# D36: download MAWI samplepoint-F traces, cut into 5 min pieces like sesi B, keep a sample of destination
# /24s, run the same CICFlowMeter.
# Usage: tools/mawi_extract.sh 20230115 20230401 20230701   (from the repo root, Docker Desktop running)
#
# /24 sample: a packet is kept when it is IPv4 and the low 5 bits of the 3rd destination octet are 0,
# so about 1 in 32 destination /24s, each one whole (all its hosts, all its packets). MAWI addresses are
# prefix-preserving anonymized, so the pick is unrelated to what the network is. Full backbone traffic is
# out of reach for CICFlowMeter (about 3,200 flows a minute on a 2 GB piece).
set -euo pipefail
ROOT=$(pwd)
W="$ROOT/dataset/mawi/work"; C="$ROOT/dataset/mawi/csv"
FILTER='ip and (ip[18] & 0x1f) == 0'
mkdir -p "$W" "$C"
WW=$(cygpath -w "$W" 2>/dev/null || echo "$W")
for d in "$@"; do
  id="${d}1400"
  [ -f "$C/$id/.done" ] && { echo "$id already done"; continue; }
  mkdir -p "$C/$id"
  if ! ls "$W/${id}_part"*.pcap >/dev/null 2>&1; then
    echo "$(date +%T) $id download"
    url="https://mawi.wide.ad.jp/mawi/samplepoint-F/${d:0:4}/$id.pcap.gz"
    size=$(curl -sI "$url" | tr -d '\r' | awk 'tolower($1)=="content-length:"{print $2}')
    N=16; part=$(( (size + N - 1) / N ))
    for i in $(seq 0 $((N-1))); do
      s=$((i*part)); e=$((s+part-1)); [ $e -ge $size ] && e=$((size-1))
      ( until [ -f "$W/$id.r$i" ] && [ $(stat -c %s "$W/$id.r$i") -eq $((e-s+1)) ]; do
          curl -s --retry 10 -r $s-$e -o "$W/$id.r$i" "$url" || sleep 5; done ) &
    done
    wait
    cat $(for i in $(seq 0 $((N-1))); do echo "$W/$id.r$i"; done) > "$W/$id.pcap.gz" && rm -f "$W/$id".r*
    [ $(stat -c %s "$W/$id.pcap.gz") -eq $size ] || { echo "size mismatch $id"; exit 1; }
    echo "$(date +%T) $id unzip + /24 sample"
    MSYS_NO_PATHCONV=1 docker run --rm -v "$WW":/w --entrypoint sh editcap -c \
      "zcat /w/$id.pcap.gz | tcpdump -r - -w /w/$id.sampled.pcap '$FILTER' 2>/dev/null"
    rm -f "$W/$id.pcap.gz"
    echo "$(date +%T) $id split 300 s"
    MSYS_NO_PATHCONV=1 docker run --rm -v "$WW":/w editcap -i 300 /w/$id.sampled.pcap /w/${id}_part.pcap
    rm -f "$W/$id.sampled.pcap"
  else
    # pieces from an earlier unfiltered run: apply the same /24 sample to each piece
    for p in $(cd "$W" && ls ${id}_part*.pcap | grep -v '\.s\.pcap$' | sort); do
      echo "$(date +%T) $id /24 sample $p"
      MSYS_NO_PATHCONV=1 docker run --rm -v "$WW":/w --entrypoint tcpdump editcap -r /w/$p -w /w/${p%.pcap}.s.pcap "$FILTER" 2>/dev/null
      rm -f "$W/$p"; mv "$W/${p%.pcap}.s.pcap" "$W/$p"
    done
  fi
  for p in $(cd "$W" && ls ${id}_part*.pcap | sort); do
    echo "$(date +%T) $id cicflowmeter $p ($(stat -c %s "$W/$p") bytes)"
    MSYS_NO_PATHCONV=1 docker run --rm -e JAVA_OPTS=-Xmx10g -v "$WW":/w -v "$(cygpath -w "$C/$id")":/out \
      cicflowmeter:4.0 /w/$p /out 2>&1 | grep -v FlowGenerator > "$C/$id/$p.log" || true
    rm -f "$W/$p"
  done
  touch "$C/$id/.done"
  echo "$(date +%T) $id done: $(ls "$C/$id"/*.csv | wc -l) csv"
done
