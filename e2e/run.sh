#!/bin/bash
# End-to-end test: a real Home Assistant with this integration and two
# simulated chargers: go-e-apiv1 (127.0.0.1:8701, API v1 only) and
# go-e-apiv2 (127.0.0.1:8702, API v1 and v2). Steps: e2e/scenarios.py.
#
#   PY=/path/to/venv/bin/python  (Home Assistant, home-assistant-frontend,
#                                 aiogoecharger installed)
#   e2e/run.sh
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
PY=${PY:-python3}
export WORK=${WORK:-$(mktemp -d -p "${TMPDIR:-/tmp}")}
CONFIG=$WORK/config
mkdir -p "$CONFIG/custom_components"
ln -sfn "$HERE/../custom_components/goecharger" "$CONFIG/custom_components/goecharger"
# Test helper: service e2e_helper.refresh reads the status at once
ln -sfn "$HERE/custom_components/e2e_helper" "$CONFIG/custom_components/e2e_helper"
cat > "$CONFIG/configuration.yaml" <<YAML
homeassistant:
  name: E2E
http:
api:
config:
repairs:
diagnostics:
onboarding:
auth:
websocket_api:
e2e_helper:
logger:
  default: warning
  logs:
    custom_components.goecharger: debug
YAML
cd "$HERE"
pkill -f "hass -c $CONFIG" || true
"$PY" sim.py 8701 v1only > "$WORK/sim1.log" 2>&1 &
SIM1=$!
"$PY" sim.py 8702 > "$WORK/sim2.log" 2>&1 &
SIM2=$!
start() {
  "$(dirname "$PY")/hass" -c "$CONFIG" --skip-pip > "$WORK/ha.log" 2>&1 &
  HA=$!
  for _ in $(seq 90); do
    curl -s -o /dev/null -w "%{http_code}" 127.0.0.1:8123/api/onboarding | grep -q 200 && break
    sleep 2
  done
  sleep 3
}
trap 'kill $SIM1 $SIM2 $HA 2>/dev/null || true' EXIT
stop() { kill $HA; wait $HA || true; }
start
"$PY" scenarios.py add
# go-e-apiv2 as an entry from before the API setting
stop
"$PY" - "$CONFIG/.storage/core.config_entries" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
for e in d["data"]["entries"]:
    if e["domain"] == "goecharger" and e["title"] == "go-e-apiv2":
        e["data"].pop("api_version")
json.dump(d, open(p, "w"), indent=2)
PY
start
sleep 8
"$PY" scenarios.py main
"$PY" scenarios.py pv_data
"$PY" scenarios.py offline_start
"$PY" scenarios.py before_restart
stop
start
"$PY" scenarios.py after_restart
"$PY" scenarios.py remove
"$PY" scenarios.py discovery
echo "Log: $WORK/ha.log"
