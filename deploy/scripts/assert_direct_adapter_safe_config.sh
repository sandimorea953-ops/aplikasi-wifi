#!/usr/bin/env bash
set -Eeuo pipefail

fail() {
    echo "Direct adapter safe-configuration check failed: $1" >&2
    exit 1
}

[[ ${BICONNECT_ENVIRONMENT:-} == production ]] || fail "environment must remain production"
[[ ${BICONNECT_DIRECT_ADAPTER_MODE:-} == MOCK ]] || fail "mode must remain MOCK for this deployment artifact"
[[ ${BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED:-} == false ]] || fail "experimental Baileys must remain disabled"
[[ ${BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT:-} == false ]] || fail "Baileys catalog auto-init must remain disabled"
[[ ${BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED:-} == false ]] || fail "live outbound must remain unauthorized"
[[ ${BICONNECT_DIRECT_ADAPTER_AUTO_REPLY_INBOUND:-} == false ]] || fail "automatic inbound replies must remain disabled"
[[ ${BICONNECT_DIRECT_ADAPTER_HOST:-} == 127.0.0.1 ]] || fail "adapter host must remain loopback"
[[ ${BICONNECT_DIRECT_ADAPTER_PORT:-} == 8788 ]] || fail "adapter port must remain 8788"
[[ ${BICONNECT_DIRECT_ADAPTER_SESSION_PATH:-} == /var/lib/biconnect-direct-adapter/session ]] || fail "session path must remain on the protected state volume"
[[ ${BICONNECT_API_CO_ID_PILOT_STOP_FILE:-} == /etc/biconnect/direct-adapter.stop ]] || fail "emergency-stop path must remain fixed"
[[ -f /etc/biconnect/direct-adapter.stop && ! -L /etc/biconnect/direct-adapter.stop ]] || fail "root-managed emergency-stop marker must exist"
[[ $(stat -c '%U:%G %a' /etc/biconnect/direct-adapter.stop) == 'root:biconnect-wa 640' ]] || fail "emergency-stop marker must be root:biconnect-wa mode 0640"
[[ ${BICONNECT_DIRECT_ADAPTER_API_KEY:-} =~ ^.{32,}$ &&
   ${BICONNECT_DIRECT_ADAPTER_API_KEY:-} != *REPLACE_WITH* &&
   ${BICONNECT_DIRECT_ADAPTER_API_KEY:-} != dev-direct-adapter-key-change-in-prod-0123456789 ]] || fail "strong adapter API key is required"
[[ ${BICONNECT_DIRECT_ADAPTER_HMAC_SECRET:-} =~ ^[a-fA-F0-9]{64}$ &&
   ${BICONNECT_DIRECT_ADAPTER_HMAC_SECRET:-} != *0000000000000000* &&
   ${BICONNECT_DIRECT_ADAPTER_HMAC_SECRET:-} != 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef ]] || fail "non-placeholder 64-hex HMAC secret is required"
[[ ${BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY:-} =~ ^[a-fA-F0-9]{64}$ &&
   ${BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY:-} != *0000000000000000* &&
   ${BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY:-} != fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210 ]] || fail "non-placeholder 64-hex encryption key is required"
[[ ${BICONNECT_DIRECT_ADAPTER_BACKEND_WEBHOOK_URL:-} == http://127.0.0.1:8792/webhooks/direct-adapter/inbound ]] || fail "backend webhook must target the verified loopback API endpoint"

echo "Direct adapter safe configuration verified (MOCK, loopback, emergency stop active)."
