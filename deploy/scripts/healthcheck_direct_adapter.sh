#!/usr/bin/env bash
set -Eeuo pipefail

URL=${BICONNECT_DIRECT_ADAPTER_HEALTH_URL:-http://127.0.0.1:8788/health}
SERVICE=${BICONNECT_DIRECT_ADAPTER_SERVICE:-biconnect-direct-adapter.service}
LOGGER_TAG=biconnect-direct-adapter-healthcheck

if curl --fail --silent --show-error --max-time 5 "$URL" >/dev/null 2>&1; then
    exit 0
fi

logger -p daemon.err -t "$LOGGER_TAG" "Adapter health check failed; requesting systemd recovery"
systemctl restart "$SERVICE"
sleep 3
if curl --fail --silent --show-error --max-time 5 "$URL" >/dev/null 2>&1; then
    logger -p daemon.warning -t "$LOGGER_TAG" "Adapter recovered after systemd restart"
    exit 0
fi

logger -p daemon.crit -t "$LOGGER_TAG" "Adapter remains unhealthy after systemd restart"
exit 1
