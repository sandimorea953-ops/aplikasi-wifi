# BiConnect Local Starlink Monitoring Agent (Optional)

Optional lightweight read-only probe running inside the physical hotspot site LAN
(e.g., Raspberry Pi / Mini PC on local router subnet) to collect Starlink Dishy (`192.168.100.1:9200`)
and local gateway status without exposing management ports to the public internet.

## Architecture Guarantees
1. **Outbound-only HTTPS:** Pushes HMAC-SHA256 signed telemetry to `POST https://api.biconnect.click/network-ai/telemetry/report`.
2. **Read-Only Hardware Access:** Zero QoS, router, or Dishy write operations exist in this agent.
3. **Bounded Local Queue:** Backed by SQLite (`queue_store.py`, max 500 items); network disconnects cannot cause OOM crashes.
4. **Decoupled from Sales:** Not required for WhatsApp voucher sales or DOKU Checkout operation.
5. **Strict Provenance:** Simulated metrics are tagged `SIMULATED` and never impersonate live hardware probes.

## Quick Diagnostics (Local Simulated Mode)
```bash
BICONNECT_AGENT_ID=SITE-PROBE-01 \
BICONNECT_AGENT_SECRET="<per-agent-hmac-secret>" \
BICONNECT_AGENT_QUEUE_DB="/tmp/agent-queue.sqlite" \
BICONNECT_INGEST_URL="https://api.biconnect.click/network-ai/telemetry/report" \
python3 -m local_agent.agent --mode simulated --once
```

## Hardware Probe Prerequisites (`--mode hardware`)
- Agent host must have direct LAN L3 reachability to `192.168.100.1:9200`.
- Physical hardware verification has NOT yet been completed (`PENDING_HARDWARE_EVIDENCE`).
- Keep `--mode simulated` until site hardware gRPC validation passes.
