#!/usr/bin/env bash
# ==============================================================================
# BiConnect Production Health & Readiness Verification Script
# Probes loopback-only API & systemd services without exposing secrets.
# ==============================================================================
set -euo pipefail

BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8792}"
MAX_RETRIES="${MAX_RETRIES:-5}"
VENV_PY="${BICONNECT_DEPLOY_BASE:-/opt/biconnect}/venv/bin/python"

echo "[1/4] Checking systemd service states..."
systemctl is-active --quiet biconnect-backend || { echo "FAIL: biconnect-backend not active" >&2; exit 1; }
systemctl is-active --quiet biconnect-worker || { echo "FAIL: biconnect-worker not active" >&2; exit 1; }
echo "  PASS: biconnect-backend & biconnect-worker are ACTIVE."

echo "[2/4] Probing liveness endpoint (${BACKEND_URL}/health)..."
ok_health=0
for i in $(seq 1 "${MAX_RETRIES}"); do
    if curl -sf --max-time 3 "${BACKEND_URL}/health" | "${VENV_PY}" -c 'import json,sys; sys.exit(json.load(sys.stdin).get("status") != "ok")' ; then
        ok_health=1
        break
    fi
    sleep 1
done
[ "${ok_health}" -eq 1 ] || { echo "FAIL: /health probe failed" >&2; exit 2; }
echo "  PASS: /health responded 200 OK."

echo "[3/4] Probing readiness endpoint (${BACKEND_URL}/ready)..."
if ! curl -sf --max-time 3 "${BACKEND_URL}/ready" | "${VENV_PY}" -c 'import json,sys; sys.exit(json.load(sys.stdin).get("status") != "ready")' ; then
    echo "FAIL: /ready probe degraded or failed" >&2
    exit 3
fi
echo "  PASS: /ready confirmed SQLite + config + DRY_RUN AI observer readiness."

echo "[4/4] Checking root disk & memory headroom..."
DISK_PCT=$(df /var/lib/biconnect --output=pcent | tail -n 1 | tr -dc '0-9')
if [ "${DISK_PCT}" -gt 85 ]; then
    echo "WARN: Disk usage high (${DISK_PCT}%)" >&2
fi
echo "  INFO: Disk usage=${DISK_PCT}% | Free RAM=$(free -m | awk '/Mem:/ {print $7}') MB"
echo "HEALTHCHECK PASSED."
