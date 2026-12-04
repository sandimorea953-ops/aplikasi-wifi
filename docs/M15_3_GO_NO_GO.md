# BiConnect M15.3 — Production GO / NO-GO Assessment

**Milestone:** M15.3 — WhatsApp Automated Live Pilot  
**Date:** 2026-11-14 (Asia/Jakarta)  
**Evaluator:** Google Antigravity Principal DevSecOps & Release Engineering Team  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**VPS:** `biconnectadmin@139.190.99.196`  
**Overall Verdict:** `M15_3_LIVE_PILOT_ACTIVE — INBOUND_TESTING_IN_PROGRESS`  

---

## 1. Readiness Decision Matrix

| Dimension | Decision | Evidence & Status |
|---|:---:|---|
| **1. Engineering Readiness** | **GO** | Durable pilot queue, FSM session routing, anti-tamper validation, and worker tick loop verified. **14/14 unit tests PASS**; **5/5 installer tests PASS**; **5/5 activator unit tests PASS**. |
| **2. Production Deployment** | **GO** | Release `v2026.11.14-m15.2-20261114T120335Z-13851b8d53` healthy; ports 8792/8793 active; SQLite integrity OK; rollback release M15.1 preserved. |
| **3. Provider Read-Only API** | **GO** | API.CO.ID account connected (`cmvua5domzxbljk9gl7u598tx`, `+6285121114667`); HTTP 200 via HTTPX; Cloudflare `urllib` block resolved. |
| **4. Permanent Webhook Registry** | **GO** | Webhook `cmwgh1u3g3d50kd0m6h45fdpu` is registered on API.CO.ID with exact URL `https://api.biconnect.click/webhooks/api-co-id/native` and status **active**. |
| **5. Webhook Secret Provisioning** | **GO** | `BICONNECT_API_CO_ID_WEBHOOK_SECRET` installed in `/etc/biconnect/biconnect.env` (len=43, root:root 0600) with verified backup in `/var/backups/biconnect/config/`. |
| **6. Security Readiness** | **CONDITIONAL GO** | Operator accepted temporary API key security exception. Root filesystem isolation (`0600`) and application allowlisting in place. External key risk acknowledged. |
| **7. Live Pilot Activation** | **ACTIVE / GO** | Activated at 2026-11-14 14:15:55 UTC (21:15:55 WIB); services restarted; worker heartbeat `PILOT_INFORMATION_ONLY`; awaiting first test message. |

---

## 2. Gate-by-Gate Evaluation Detail

### Gate 1: Code & Architecture Readiness — [ PASS / GO ]
- Encrypted SQLite inbox/outbox architecture implemented (`api_co_id_durable_pilot.py`).
- Automatic worker daemon loop incorporates `process_worker_once()` every 5 seconds without laptop dependency.
- FSM customer router correctly implements all 8 canonical services and 8 internet packages with 5 Mbps normal speed.
- Verified by **14 unit tests (0.466s, 0 failures, 0 errors)**.

### Gate 2: Production Deployment Baseline — [ PASS / GO ]
- Symlink `/opt/biconnect/current` resolves to `v2026.11.14-m15.2-20261114T120335Z-13851b8d53`.
- SHA-256: `0ebecd5596a71a91ae20ffe6a004a94b5ca5fc92bda8d2b0c5c204a742b3616e`.
- 163 release files match archive manifest exactly.
- Systemd units `biconnect-backend.service`, `biconnect-worker.service`, `nginx.service`, `cloudflared.service` active and enabled.
- Endpoints `/health` and `/ready` return `HTTP 200 OK`. Diagnostic capture unit and port 8795 dismantled.

### Gate 3: Database Integrity & Worker Heartbeat — [ PASS / GO ]
- Persistent SQLite vault `/var/lib/biconnect/customer_vault.sqlite` verified: `PRAGMA integrity_check` = `ok`.
- Dedicated deduplication table `inbound_wamid_dedup` active.
- Background worker heartbeat active: status `OK`, mode `MOCK`, consecutive errors `0`.

### Gate 4: Provider Read-Only Connectivity — [ PASS / GO ]
- `GET https://chat.api.co.id/api/v1/public/phone-numbers` returns `HTTP 200 OK`.
- Phone Number ID: `cmvua5domzxbljk9gl7u598tx` (connected, primary).
- Previous `urllib` HTTP 403 proven to be Cloudflare edge filtering of Python's default User-Agent; BiConnect runtime uses `httpx.Client`, which operates normally.
- Single-use keyed challenge proved VPS and local API keys match byte-for-byte.

### Gate 5: Webhook Signature Contract — [ PASS / GO ]
- Inbound endpoint `/webhooks/api-co-id/native` validates constant-time HMAC-SHA256 (`X-Webhook-Signature`) on raw body.
- Missing or invalid signature returns `HTTP 403 Forbidden` (`{"detail": "Invalid webhook signature"}`).
- Payload streaming bounded to 64 KB max.

### Gate 6: Permanent Webhook Discovery — [ PASS / GO ]
- Full pagination query to `https://chat.api.co.id/api/v1/public/webhooks` identified webhook `cmwgh1u3g3d50kd0m6h45fdpu`:
  - URL: `https://api.biconnect.click/webhooks/api-co-id/native` (Exact match).
  - Status: `active` (`is_active: true`).
  - Event: `['message.received']`.
  - Created: `2026-11-14 13:59:02 UTC`.

### Gate 7: Permanent Webhook Secret Provisioning — [ PASS / GO ]
- Verified installed in `/etc/biconnect/biconnect.env` (permissions `0600`, owner `root:root`, length 43).
- Installed by `receive_api_co_id_webhook_secret.py` at `2026-11-14 13:59:13 UTC`.
- Timestamped backup verified in `/var/backups/biconnect/config/biconnect.env.webhook-secret-20261114T135913Z-103030.bak`.

### Gate 8: API Key Security Exception — [ CONDITIONAL PASS / GO ]
- The API key was previously visible in historic Codex tooling outputs.
- Operator accepted this risk as a temporary exception.
- File permissions (`0600`) and application allowlisting protect the key on the VPS, but do not eliminate external unauthorized risk if compromised. Key rotation remains mandatory before general public rollout.

### Gate 9: Bounded Allowlist & Consent — [ PASS / GO ]
- Restricted strictly to authorized tester handset (`628956***4660`).
- Pilot duration capped at 1 hour from activation.
- Outbound replies capped at budget of 5.

### Gate 10: Production Safety Safeguards — [ PASS / GO ]
- Active in production:
  - `BICONNECT_STOP_SALE_ENABLED=true`
  - `BICONNECT_RUIJIE_MODE=mock`
  - `BICONNECT_DOKU_MODE=sandbox`
  - Zero live payments, zero real vouchers, zero live Ruijie writes.

---

## 3. Final Sign-Off & Verdict

All technical, infrastructure, provider, and credential requirements are fulfilled:

**Final Verdict:** `M15_3_LIVE_PILOT_READY — ACTIVATION_AWAITING_APPROVAL`

Activation awaits the operator's consolidated approval.
