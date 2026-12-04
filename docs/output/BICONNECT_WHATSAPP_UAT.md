# BICONNECT — WHATSAPP BOT & API.CO.ID NATIVE WEBHOOK UAT

**Integration Provider:** API.CO.ID Native WhatsApp Gateway  
**Ingress Endpoints (on `api.biconnect.click` -> `127.0.0.1:8792`):**
- `GET /webhooks/api-co-id/native` (Non-disclosing health probe; plaintext voucher codes & customer phone numbers stripped)
- `POST /webhooks/api-co-id/native` (Aliases: `/webhooks/api-co-id`, `/webhook/api-co-id/native`)

---

## 1. Engineering Verification Completed

| Verification Item | Status | Evidence |
| :--- | :---: | :--- |
| **Webhook Signature & Timestamp Gate** | **PASS** | Validates API.CO.ID HMAC signature & clock skew (`test_api_co_id_webhook_endpoint`: 7/7 PASS, `test_native_webhook`: 26/26 PASS) |
| **Memory & DoS Protection** | **PASS** | Request body streamed with `64 KB` ceiling; `_active_sessions` bounded to max `5,000` entries |
| **`LIVE` Outbound Dispatch Fix** | **PASS** | Resolved earlier mock fallback so `api_co_id_mode=LIVE` calls live provider dispatcher while preserving `PILOT`/`MOCK` guards (`test_04_api_co_id_live_mode_dispatches_instead_of_mock_fallback`) |
| **No Public PII Exposure** | **PASS** | `GET /webhooks/api-co-id/native` and `ReminderSchedulerWorker.get_status()` strip plaintext `voucher_code` & phone details (`test_03_readiness_probe_and_no_reminder_pii_leak`) |
| **Canonical 8-Package Bot FSM & Stop-Sale** | **PASS** | Bot displays all 8 canonical packages with `1HARI_5GB = Rp 11.000`, isolates tenant lookups by phone, and enforces `BICONNECT_STOP_SALE_ENABLED` (`test_10_stop_sale_kill_switch_blocks_new_orders_preserving_existing`) |
| **Outbox Delivery & Exponential Retry** | **PASS** | Standalone worker (`BiConnectOutboxWorker`) drains `notification_outbox` with masked logs and exponential retry (`test_05`, benchmark `40/40` in `227.28 ms`) |
| **High-Concurrency Simulation** | **PASS** | `benchmark_workload.py`: 80 concurrent native webhooks at `201.0 rps`, `p50=33.6 ms`, `p95=76.08 ms`, `0` errors |
| **WhatsApp Simulator UI (`whatsapp-bot/`)** | **PASS** | `test:unit` (`node --experimental-strip-types --test`): `7/7 PASS`, `tsc`, `eslint`, `vite build` (`3.24s`), `check:bundle` clean |

---

## 2. Live Provider & Cutover Requirements (Operator Action Pending)

1. **Paired Phone Status:** Earlier read-only UAT handoff observed API.CO.ID session connected (`628***4667`); **no live outbound WhatsApp messages were dispatched during autonomous hardening**. Re-verify live API.CO.ID device health read-only at deployment time.
2. **Webhook URL Cutover:** Update API.CO.ID webhook target to `https://api.biconnect.click/webhooks/api-co-id/native` after activating the Cloudflare Named Tunnel. Ensure Cloudflare Access interactive login is **NOT** placed on this webhook path.
3. **Controlled Mode Promotion:** Deploy `deploy/vps.env.example` with `BICONNECT_API_CO_ID_MODE=PILOT` and `BICONNECT_API_CO_ID_TEST_RECIPIENT=<operator_e164>` first. Promote to `BICONNECT_API_CO_ID_MODE=LIVE` only after operator signoff.
