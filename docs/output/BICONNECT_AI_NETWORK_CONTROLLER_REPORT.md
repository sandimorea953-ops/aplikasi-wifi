# BICONNECT — AI NETWORK CONTROLLER PHASE 1 AUDIT & LOCAL AGENT REPORT

**Target Hardware Architecture:** Starlink User Terminal (`192.168.100.1:9200`) + Ruijie Reyee `RG-EG310GH-P-E` Gateway  
**Operational Lock State:** **`READ_ONLY` & `DRY_RUN` (`SIMULATION_ONLY` — Autonomous router/Starlink writes DISABLED)**

---

## 1. Strict Evidence & Vendor Capability Matrix

Zero undocumented assumptions are treated as live capabilities. Current statuses:

| Subsystem / Capability | Classification | Technical Basis |
| :--- | :--- | :--- |
| **Ruijie OAuth Token Exchange** | **`BLOCKED_EXTERNAL`** | Blocked by vendor code 5 (`VENDOR_CODE_5_CAUSE_UNVERIFIED` — tenant binding or other vendor root cause NOT claimed without vendor confirmation). Fail-closed confirmed (`Scenario H`). |
| **Ruijie Read Endpoints** (`/maint/devices`, `/current-user`, `/usergroup/list`, `/voucher/getList`) | **`DOCUMENTED_UNVERIFIED`** & **`MOCK_VERIFIED`** | **`0` endpoints are `VERIFIED_LIVE`**. Verified only against local fixtures in mock tests (`test_read_only_transport`: 26/26 PASS). |
| **Real-Time WAN Throughput / RTT / Packet Loss / Dynamic Per-Voucher QoS** | **`UNSUPPORTED_BY_VENDOR`** | Ruijie Open API does not expose instantaneous WAN throughput/latency/loss or dynamic per-session shaping; missing fields stay `None` (`UNAVAILABLE`). |
| **Live Router Configuration Write / Kick** | **`BLOCKED_BY_SAFETY_POLICY`** | Strictly prohibited in Phase 1. |
| **Starlink Dishy Local gRPC (`192.168.100.1:9200`)** | **`PENDING_HARDWARE_EVIDENCE`** | VPS (`Biznet Gio NEO Lite`) has **no L2/L3 LAN path** to Dishy `192.168.100.1:9200` and port `9200` must never be exposed publicly. Requires on-site `local_agent/`. |
| **AI Congestion Detector & Policy Advisor** | **`SIMULATED_ONLY` (`DRY_RUN`)** | Pure deterministic math (`EMA`, sustained window, `300s` cooldown, max `20%` step dampening, emergency kill switch, rollback stack). Zero PyTorch/TensorFlow/LLM dependencies. |

---

## 2. Canonical Package Guardrail Policy (No Fabricated Entitlements)

BiConnect's canonical catalog (`backend/app/domain/packages.py`) defines all 8 packages as *best-effort* hotspot service capped at `speed_mbps = 5` (`NOMINAL_PACKAGE_CEILING = 5.0` Mbps). There is **no contractual Committed Information Rate (CIR)** or statutory minimum rate. Any lower bound (`HEURISTIC_MIN_USABLE_MBPS = 1.0` Mbps) is purely an **operational usability guardrail** to prevent DNS/TLS/WhatsApp session stalls during rain fade — never framed as a contractual SLA entitlement.

---

## 3. Hardened Local Monitoring Agent & Backend Telemetry Endpoint

Implemented in `local_agent/` (`adapters.py`, `queue_store.py`, `agent.py`, `biconnect-local-agent.service`, `README.md`) and `backend/app/api/network_controller.py`:
- **Bounded Queue:** `queue_store.py` uses SQLite capped at `500` items so site WAN outages never cause OOM on a Raspberry Pi / Mini PC probe.
- **Explicit Source Separation:** Simulated local runs emit `source_mode="SIMULATED"` and never masquerade as live hardware probes.
- **Security Controls on `POST /network-ai/telemetry/report`:**
  1. Gated behind `BICONNECT_LOCAL_AGENT_ENABLED` (default `false` in `deploy/vps.env.example`).
  2. Requires per-agent HMAC-SHA256 (`X-Agent-Timestamp`, `X-Agent-Nonce`, `X-Agent-Signature`) or Bearer secret (`BICONNECT_LOCAL_AGENT_TOKENS_JSON`).
  3. Validates timestamp skew (`-60s` to `+300s`) and rejects duplicate nonces (replay cache).
  4. Rate limit (`BICONNECT_LOCAL_AGENT_RATE_LIMIT_PER_MINUTE`) applied **after** authentication so unauthenticated floods cannot exhaust legitimate agent quotas.
  5. Streams request body capped at `32 KB`.
- **Admin Endpoints Hardened:** All `/admin/network-ai/*` routes moved behind `require_admin`.
- **Verification:** `test_ai_network_controller` (11/11 PASS), `test_09_local_agent_bounded_queue_hmac_to_backend_e2e` PASS, and `benchmark_workload.py` (40 concurrent HMAC telemetry reports at `307.3 rps`, `p50=13.05 ms`, `0` errors). Completely decoupled from voucher sales and payment processing.
