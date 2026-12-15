#!/usr/bin/env bash
# Build both sensor images from the bundle (or repo) root, or load them from saved tar files.
#   ./tools/sensor/build_images.sh            build (needs internet: Docker Hub, GitHub, PyPI)
#   ./tools/sensor/build_images.sh load       docker load images/*.tar (offline VM, tars from make_sensor_bundle --with-images)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
if [ "${1:-}" = "load" ]; then
  for t in images/*.tar; do echo "[load] $t"; docker load -i "$t"; done
else
  docker build -t cicflowmeter:4.0 tools/cicflowmeter
  docker build -t carpet-scorer:rn-d39 -f tools/sensor/Dockerfile .
fi
echo "[images] cicflowmeter commit: $(docker run --rm --entrypoint cat cicflowmeter:4.0 /opt/cfm/COMMIT)"
docker run --rm --entrypoint python carpet-scorer:rn-d39 -c "from carpet import live; b=live.load_model('rf'); print('[images] scorer', b['name'], b['thresholds'])"
