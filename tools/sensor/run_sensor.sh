#!/usr/bin/env bash
# Sensor for the frozen RN model (D39, rules D40). Runs on Ubuntu with Docker, next to or without an IDS.
#
#   tcpdump (host, rotation ROTATE s)  ->  pcap/            closed pcaps only
#   cicflowmeter:4.0 (Docker, 120 s)   ->  flows/*.csv      one CSV per pcap, pcap moved to pcap_done/
#   carpet-scorer:rn-d39 (Docker)      ->  live_alarms.csv  + [ALARM] lines in logs/monitor.log
#
# Usage:  sudo ./run_sensor.sh check|start|stop|status|logs     (settings: sensor.env next to this file)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ -f "$HERE/sensor.env" ] && . "$HERE/sensor.env"
IFACE=${IFACE:-ens4}
PREFIXES=${PREFIXES:-"198.51.100. 203.0.113."}           # monitored /24s (first 3 octets + dot)
BPF=${BPF:-"net 198.51.100.0/24 or net 203.0.113.0/24"}
ROTATE=${ROTATE:-300}                                    # D40: 300 s like the sesi B pcaps
SNAPLEN=${SNAPLEN:-0}                                    # D40: full packets
THRESHOLD=${THRESHOLD:-main}                             # D40: 0.5833 (D39); any change = deviation
WORK=${WORK:-/var/lib/carpet-sensor}
CFM_HEAP=${CFM_HEAP:-2g}
KEEP_PCAP=${KEEP_PCAP:-1}                                # 1 keeps converted pcaps in pcap_done/ (evidence)
MIN_FREE_GB=${MIN_FREE_GB:-5}
CFM_IMAGE=${CFM_IMAGE:-cicflowmeter:4.0}
SCORER_IMAGE=${SCORER_IMAGE:-carpet-scorer:rn-d39}
PIDS="$WORK/pids"; LOGS="$WORK/logs"

die() { echo "ERROR: $*" >&2; exit 1; }
ok() { echo "  ok    $*"; }
warn() { echo "  WARN  $*"; }

check() {
  echo "[check] sensor preflight"
  command -v tcpdump >/dev/null && ok "tcpdump $(tcpdump --version 2>&1 | head -1)" || die "tcpdump missing (apt install tcpdump)"
  command -v docker >/dev/null && docker info >/dev/null 2>&1 && ok "docker running" || die "docker missing or not running"
  ip link show "$IFACE" >/dev/null 2>&1 && ok "interface $IFACE" || die "interface $IFACE not found (set IFACE in sensor.env)"
  docker image inspect "$CFM_IMAGE" >/dev/null 2>&1 && ok "image $CFM_IMAGE ($(docker run --rm --entrypoint cat "$CFM_IMAGE" /opt/cfm/COMMIT | cut -c1-12))" \
    || die "image $CFM_IMAGE missing (./build_images.sh or docker load)"
  docker image inspect "$SCORER_IMAGE" >/dev/null 2>&1 && ok "image $SCORER_IMAGE" || die "image $SCORER_IMAGE missing"
  docker run --rm --entrypoint python "$SCORER_IMAGE" -c "from carpet import live; b=live.load_model('rf'); print(b['name'], b['thresholds'])" \
    | sed 's/^/  ok    model /'
  tz=$(date +%Z); [ "$tz" = "UTC" ] && ok "host time zone UTC" || warn "host time zone is $tz; tcpdump file names use local time (data itself is fine). Prefer: timedatectl set-timezone UTC"
  if command -v timedatectl >/dev/null; then
    [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = "yes" ] && ok "clock synced by NTP" \
      || warn "clock NOT synced by NTP (D40 requires it): timedatectl set-ntp true"
  fi
  mkdir -p "$WORK"
  free_gb=$(df -BG --output=avail "$WORK" | tail -1 | tr -dc 0-9)
  [ "$free_gb" -ge "$MIN_FREE_GB" ] && ok "free disk ${free_gb} GB in $WORK" || die "only ${free_gb} GB free in $WORK (need $MIN_FREE_GB)"
  mem_gb=$(awk '/MemAvailable/ {printf "%d", $2/1048576}' /proc/meminfo)
  [ "$mem_gb" -ge 3 ] && ok "available RAM ${mem_gb} GB" || warn "available RAM ${mem_gb} GB: lower CFM_HEAP (now $CFM_HEAP)"
  echo "  info  prefixes: $PREFIXES | bpf: $BPF | rotation ${ROTATE}s | snaplen $SNAPLEN | threshold $THRESHOLD"
  echo "[check] done"
}

running() { [ -f "$PIDS/$1" ] && kill -0 "$(cat "$PIDS/$1")" 2>/dev/null; }

converter_loop() {
  # Convert every pcap that tcpdump has closed (not the newest file, which is still being written).
  while true; do
    mapfile -t files < <(ls -1 "$WORK/pcap"/*.pcap 2>/dev/null | sort)
    n=${#files[@]}
    for ((i = 0; i < n - 1; i++)); do
      f=${files[$i]}; b=$(basename "$f")
      if docker run --rm -e TZ=UTC -e JAVA_OPTS="-Xmx$CFM_HEAP" -v "$WORK/pcap":/in -v "$WORK/flows":/out \
           "$CFM_IMAGE" "/in/$b" /out > "$LOGS/cfm_$b.log" 2>&1; then
        if [ "$KEEP_PCAP" = 1 ]; then mv "$f" "$WORK/pcap_done/"; else rm -f "$f"; fi
        echo "$(date -u +%FT%TZ) converted $b -> $(tail -n +2 "$WORK/flows/${b}_Flow.csv" 2>/dev/null | wc -l) flows"
      else
        echo "$(date -u +%FT%TZ) FAILED $b (see $LOGS/cfm_$b.log), moved to pcap_failed/"; mv "$f" "$WORK/pcap_failed/"
      fi
    done
    sleep 10
  done
}

start() {
  check
  mkdir -p "$WORK"/{pcap,pcap_done,pcap_failed,flows,out} "$PIDS" "$LOGS"
  running tcpdump && die "already running (./run_sensor.sh status)"
  args=(); for p in $PREFIXES; do args+=(--prefix "$p"); done
  nohup tcpdump -i "$IFACE" -s "$SNAPLEN" -G "$ROTATE" -w "$WORK/pcap/cap_%Y%m%d_%H%M%S.pcap" $BPF \
    > "$LOGS/tcpdump.log" 2>&1 & echo $! > "$PIDS/tcpdump"
  nohup bash -c "$(declare -f converter_loop); WORK='$WORK' LOGS='$LOGS' CFM_HEAP='$CFM_HEAP' CFM_IMAGE='$CFM_IMAGE' KEEP_PCAP='$KEEP_PCAP' converter_loop" \
    > "$LOGS/converter.log" 2>&1 & echo $! > "$PIDS/converter"
  docker rm -f carpet-monitor >/dev/null 2>&1 || true
  docker run -d --name carpet-monitor -e TZ=UTC -v "$WORK/flows":/flows -v "$WORK/out":/out "$SCORER_IMAGE" \
    --watch /flows "${args[@]}" --threshold "$THRESHOLD" --poll 10 --out /out/live_alarms.csv > /dev/null
  nohup docker logs -f carpet-monitor > "$LOGS/monitor.log" 2>&1 & echo $! > "$PIDS/monitorlog"
  {
    echo "start_utc=$(date -u +%FT%TZ) iface=$IFACE prefixes=$PREFIXES rotate=$ROTATE snaplen=$SNAPLEN threshold=$THRESHOLD"
    echo "cfm_commit=$(docker run --rm --entrypoint cat "$CFM_IMAGE" /opt/cfm/COMMIT) scorer_image=$(docker image inspect -f '{{.Id}}' "$SCORER_IMAGE")"
  } >> "$WORK/out/session_info.txt"
  echo "[start] sensor running. First alarms only after the 5 minute warm-up (D40) and ${ROTATE}s + ~3 min delay."
  echo "        alarms: $WORK/out/live_alarms.csv   log: ./run_sensor.sh logs"
}

stop() {
  for p in tcpdump converter; do running "$p" && kill "$(cat "$PIDS/$p")" && echo "[stop] $p"; done
  sleep 2
  # convert the last (now closed) pcap, then let the monitor flush its open windows (Ctrl+C equivalent)
  ls "$WORK/pcap"/*.pcap >/dev/null 2>&1 && for f in "$WORK/pcap"/*.pcap; do
    docker run --rm -e TZ=UTC -e JAVA_OPTS="-Xmx$CFM_HEAP" -v "$WORK/pcap":/in -v "$WORK/flows":/out "$CFM_IMAGE" \
      "/in/$(basename "$f")" /out > /dev/null 2>&1 && mv "$f" "$WORK/pcap_done/"; done
  sleep 15
  docker kill -s INT carpet-monitor > /dev/null 2>&1 && sleep 10 || true
  docker rm -f carpet-monitor > /dev/null 2>&1 || true
  running monitorlog && kill "$(cat "$PIDS/monitorlog")" 2>/dev/null || true
  echo "stop_utc=$(date -u +%FT%TZ)" >> "$WORK/out/session_info.txt"
  echo "[stop] done. Results in $WORK/out/"
}

status() {
  for p in tcpdump converter; do running "$p" && echo "  $p running" || echo "  $p stopped"; done
  docker ps --filter name=carpet-monitor --format '  monitor {{.Status}}'
  echo "  pcap waiting: $(ls "$WORK/pcap" 2>/dev/null | wc -l), csv: $(ls "$WORK/flows" 2>/dev/null | wc -l), disk free: $(df -h --output=avail "$WORK" | tail -1)"
  [ -f "$WORK/out/live_alarms.csv" ] && echo "  windows scored: $(($(wc -l < "$WORK/out/live_alarms.csv") - 1)), alarms: $(awk -F, 'NR>1 && $5==1' "$WORK/out/live_alarms.csv" | wc -l)"
  tail -n 3 "$LOGS/monitor.log" 2>/dev/null | sed 's/^/  /'
}

case "${1:-}" in
  check) check ;; start) start ;; stop) stop ;; status) status ;;
  logs) tail -f "$LOGS/monitor.log" "$LOGS/converter.log" ;;
  *) echo "usage: sudo $0 check|start|stop|status|logs"; exit 1 ;;
esac
