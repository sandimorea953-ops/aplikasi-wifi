# BiConnect M32.1 — Corrected Official WhatsApp Role Audit & Readiness Report

- **Timestamp:** `2026-12-02`
- **Verdict:** **`LIVE_PILOT_BLOCKED`** (`M32_1_LIVE_PILOT_BLOCKED`)
- **Authoritative Transport Strategy:** **Official-Channel `MockTransport` & Offline Sandbox Simulation ONLY** (Zero live WhatsApp messages dispatched; zero Baileys pairing attempted)

---

## 1. Authoritative WhatsApp Role Correction

Per the M32.1 operator role correction:

| Role | Number (E.164) | Binding Rules |
|---|---|---|
| **`BOT_NUMBER`** (BiConnect Bot) | `6285121114667` | Official Meta WABA / API.CO.ID business channel only (`phone_number_id=632034683334775`, API.CO.ID ID `cmvua5domzxbljk9gl7u598tx`). **NEVER pair or send via Baileys.** Hard-blocked by `BLOCKED_PRODUCTION_PHONE` in [config.ts](file:///c:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/config.ts#L35-L41). |
| **`TEST_CUSTOMER_NUMBER`** (Passive Customer Handset) | `6285899221961` | Sends inbound messages **FROM `6285899221961` TO `6285121114667`**; receives bot replies **TO `6285899221961`**. **MUST NEVER act as the BiConnect bot.** |

> [!IMPORTANT]
> Historical M32 documentation ([BICONNECT_M32_LIVE_PILOT_SAFETY_PLAN.md](file:///c:/Users/CYBORG/BiConnect/docs/operations/BICONNECT_M32_LIVE_PILOT_SAFETY_PLAN.md)) and legacy defaults in [config.py](file:///c:/Users/CYBORG/BiConnect/backend/app/core/config.py#L110-L120) / `AUTHORIZED_TRIAL_SENDER` in [config.ts](file:///c:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/src/config.ts#L35-L41) reflected the superseded M30.4 test direction and MUST NOT be interpreted as authorizing `6285899221961` as a BiConnect bot or `6285121114667` as a Baileys sender.

---

## 2. Preserved Forensic & Safety Baseline

Verified directly against local artifacts before and after M32.1 verification:

1. **Historical M30.4 SQLite Ledger Preserved:**
   `.private/whatsapp-direct-adapter/adapter.sqlite` retains unchanged `EXHAUSTED` budgets for:
   - `TRIAL-M30-4-001` (`provider_message_id = 3EB0DBB3F91AB0108E1FAD`, `EXHAUSTED`)
   - `TRIAL-M30-4-002` (`provider_message_id = 3EB01916664B42E3AA36C8`, `EXHAUSTED`)
2. **Emergency Stop File Intact:**
   `.private/api-co-id-pilot.stop` remains active (`M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z`).
3. **Zero Live Actions Taken:**
   - `PILOT_AUTH: []` — no M32.1 Baileys pairing, QR/pairing-code request, or live WhatsApp send occurred.
   - No production VPS files, DNS, nginx routes, Ruijie profiles, or live payment gateways were touched.
4. **Runtime Safety Mode Note:**
   - [backend/.env](file:///c:/Users/CYBORG/BiConnect/backend/.env) sets `BICONNECT_ENVIRONMENT=development` with `BICONNECT_META_PROVIDER_MODE=MOCK`, and root [.env](file:///c:/Users/CYBORG/BiConnect/.env) sets `BICONNECT_DOKU_MODE=sandbox`. [Settings](file:///c:/Users/CYBORG/BiConnect/backend/app/core/config.py#L31-L36) enforces `ruijie_mode="mock"`, `ruijie_production_enabled=False`, `ruijie_open_api_transport_mode="MOCK"`, and `doku_production_enabled=False`.
   - Because `Settings.stop_sale_enabled` defaults to `False` in [config.py](file:///c:/Users/CYBORG/BiConnect/backend/app/core/config.py#L259) and `BICONNECT_STOP_SALE_ENABLED` / `BICONNECT_LIVE_WRITES_DISABLED` are not written inside `backend/.env`, any local staging process run outside tests MUST explicitly export `BICONNECT_STOP_SALE_ENABLED=true` and `BICONNECT_LIVE_WRITES_DISABLED=true`.

---

## 3. Verified Blockers Preventing Official-Channel Live Test (`LIVE_PILOT_BLOCKED`)

Read-only diagnostic probes against Meta Graph API (`GET` via `validate_graph_api.py`) and API.CO.ID (`GET /api/v1/public/{phone-numbers,webhooks,conversations/...}`) identified **five hard blockers**:

1. **Meta Direct Graph API Access Token Expired (`HTTP 401`):**
   - `GET https://graph.facebook.com/v18.0/1473310042523635` returned **`401 Unauthorized`** (`OAuthException`, `error_code: 190`: *"Error validating access token: Session has expired on Tuesday, 03-Nov-26 07:00:00 PST."*).
   - Because the Meta token is expired, Meta Business/WABA compliance status cannot be refreshed via Graph API to verify whether WABA `938285798175147` Error `131031` (*"Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."*, last observed failing outbound attempt on `2026-11-24T10:50:56Z`) has been cleared.
   - `backend/.env` also leaves Meta configured for sandbox test number (`BICONNECT_META_PROVIDER_MODE=MOCK`, `BICONNECT_META_PHONE_NUMBER_ID=1473310042523635`, `BICONNECT_META_TEST_SENDER_E164=15556360251`, `BICONNECT_META_TEST_RECIPIENT_ALLOWLIST=["62895618314660", "15556360251", "6285121114667"]`), which neither binds production `phone_number_id=632034683334775` nor includes `6285899221961`.

2. **API.CO.ID Subscription License `EXPIRED`:**
   - Live read-only `GET /api/v1/public/phone-numbers` returned `200 OK` for `id="cmvua5domzxbljk9gl7u598tx"` (`phone_number_id="632034683334775"`, `display_phone_number="+62 851-2111-4667"`, `verified_name="BiConnect"`, `quality_rating="GREEN"`, `waba_id="938285798175147"`, `connection_status="connected"`), showing **`license.status = "EXPIRED"`** (`plan_type="MONTHLY"`, `end_date="2026-11-28T08:35:37.959Z"`, `grace_ends_at="2026-12-05T08:35:37.959Z"`, `auto_renew=false`, `days_until_disconnect=27`).

3. **No Isolated Staging Webhook Ingress (Production-Only Active Target):**
   - Live read-only `GET /api/v1/public/webhooks` returned `200 OK`: the sole active webhook (`cmwgh1u3g3d50kd0m6h45fdpu`, `"Konfigurasi webhook permanen"`) points exclusively to production VPS `https://api.biconnect.click/webhooks/api-co-id/native` (`events: ["message.received"]`, `status: "active"`, `failure_count: 0`, `updated_at: "2026-11-30T09:44:09.658Z"`).
   - Both alternate diagnostic webhooks (`capture` and `trycloudflare.com`) are `disabled` (10 failures). Local staging cannot receive real inbound messages from `6285899221961 -> 6285121114667` without altering production webhook routing or touching production infrastructure (prohibited).

4. **Channel Allowlist, Emergency Stop, and Mode Scope Locks:**
   - `.private/api-co-id-pilot.stop` (`M30_4_TRIAL_COMPLETED`) halts API.CO.ID pilot execution fail-closed.
   - `backend/.env` still pins `BICONNECT_API_CO_ID_TEST_RECIPIENT=62895618314660` (revoked tester), blocking `6285899221961` in pilot mode (`ALLOWLIST_BLOCKED`).
   - `BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE=PILOT` routes `api_co_id_durable_pilot` in informational-only mode (`PILOT_INFORMATION_ONLY`), and `/webhooks/api-co-id/native` blocks `LIVE` mode dispatch when `BICONNECT_API_CO_ID_OUTBOUND_LIMIT_MODE=LIMITED_PILOT`.

5. **Baileys Hard-Prohibited for `6285121114667`:**
   - Unofficial Web/Baileys transport MUST NOT be paired with `6285121114667` (`BLOCKED_PRODUCTION_PHONE`), and `6285899221961` cannot be substituted as BiConnect bot.

---

## 4. Verification Results (`MockTransport` & Guard Suites)

While live official-channel messaging is blocked, end-to-end correctness with corrected roles (`customer = 6285899221961`, `bot = 6285121114667`) was added and executed offline after the final edits:

### 4.1 Targeted Backend Official-Channel & MockTransport Tests
Command:
`backend/tests/test_m32_1_corrected_roles_mock.py`, `test_m32_complete_e2e_and_pilot.py`, `test_api_co_id_webhook_endpoint.py`, `test_api_co_id_durable_pilot.py`, `test_meta_whatsapp_e2e.py`, `test_meta_pilot.py` (isolated temp `BICONNECT_VAULT_DB_PATH`):
- **Result:** **`55 PASS / 0 FAIL / 0 ERROR / 1 SKIP`** (`Ran 56 tests in 9.721s`; 1 skipped test is `PostgreSQLPilotTests` because `BICONNECT_TEST_POSTGRES_URL` was intentionally unset in this targeted re-run — PostgreSQL acceptance was separately verified in M32).
- **New [test_m32_1_corrected_roles_mock.py](file:///c:/Users/CYBORG/BiConnect/backend/tests/test_m32_1_corrected_roles_mock.py) (4/4 PASS):**
  1. `test_01_meta_mocktransport_stop_sale_enforced_with_corrected_roles`: Inbound from `6285899221961` to `632034683334775` (`6285121114667`) with `stop_sale_enabled=True` replies via `httpx.MockTransport` addressed strictly to `6285899221961` and blocks order/voucher creation (`Stop-Sale Aktif`).
  2. `test_02_official_channels_mocktransport_e2e_customer_to_bot_to_sandbox_voucher`: Exercises API.CO.ID `/webhooks/api-co-id/native` (`MOCK`) + Meta `/webhooks/meta` (`httpx.MockTransport`) for `6285899221961 -> 6285121114667`, orders `BOT_1HARI_5GB` (`Rp10,000`), settles via authenticated DOKU sandbox webhook, and fulfills synthetic mock voucher (`5120` MB, `1440` min).
  3. `test_03_historical_m30_4_forensics_untouched_and_staging_env_safe`: Verifies non-production/mock flags (`doku_mode=sandbox`, `doku_production_enabled=False`, `ruijie_mode=mock`, `ruijie_production_enabled=False`, `meta_provider_mode=MOCK`, `api_co_id_sender_e164=6285121114667`), `.private/api-co-id-pilot.stop`, and unchanged `TRIAL-M30-4-001` / `TRIAL-M30-4-002` `EXHAUSTED` rows in SQLite.
  4. `test_04_allowlist_blocks_unlisted_customer_in_staging_pilot_mode`: Verifies `/webhooks/meta` and `/webhooks/api-co-id/native` in non-test `PILOT` mode fail-closed without dispatching to `6285899221961` when the allowlist excludes it.

### 4.2 WhatsApp Direct Adapter Security Guard Tests
Command: `npm --prefix whatsapp-direct-adapter test` (includes new [m32_1_corrected_roles_guard.test.ts](file:///c:/Users/CYBORG/BiConnect/whatsapp-direct-adapter/tests/m32_1_corrected_roles_guard.test.ts)):
- **Result:** **`37 PASS / 0 FAIL / 0 SKIP`** (`644.19ms`).
- Explicitly asserts `BLOCKED_PRODUCTION_PHONE` (`6285121114667`) is hard-blocked in `loadConfig()` (`PRODUCTION_SENDER_BLOCKED`) and `BaileysTransport`, while `MockTransport` handles offline dispatch to `6285899221961` cleanly.

---

## 5. Operator Prerequisites to Unblock Official-Channel Live Testing

Before requesting a new authorized official-channel test (`6285899221961` <-> `6285121114667`):

1. **Renew API.CO.ID Subscription & Confirm Meta WABA Health:**
   Renew license on `cmvua5domzxbljk9gl7u598tx` (currently `EXPIRED`, grace window ends `2026-12-05T08:35:37.959Z`), rotate the expired Meta Graph API token (`1473310042523635` / WABA `938285798175147`), and verify Meta Business Manager account lock `131031` is cleared.
2. **Provision Isolated Staging Webhook Ingress:**
   Configure a dedicated staging HTTPS tunnel/domain or dedicated test phone number ID separate from production `https://api.biconnect.click/webhooks/api-co-id/native`.
3. **Update Role-Corrected Pilot Allowlist & Safety Exports:**
   Explicitly export `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`, `BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_RUIJIE_MODE=mock`, set pilot recipient allowlist to `["6285899221961"]`, and issue fresh operator sign-off before clearing `.private/api-co-id-pilot.stop` for a bounded official-channel pilot window.
