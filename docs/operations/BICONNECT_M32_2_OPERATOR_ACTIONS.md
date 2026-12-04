# BiConnect M32.2 — Required External Operator Actions & Pilot Authorization Boundary

- **Target Bot:** `6285121114667` (Official Meta WABA / API.CO.ID ONLY — never Baileys)
- **Target Customer:** `6285899221961` (Passive tester ONLY — never BiConnect bot)
- **Current Live Authorization Status:** **`NONE — PREVIOUS REVERSED M32.1 PROPOSAL INVALIDATED; NEW OFFICIAL-CHANNEL APPROVAL REQUIRED`**

---

## 1. Responsibilities Split

### 1.1 Completed Automatically by Antigravity (Verified Locally)
- Recovered interrupted M32.2 checkpoint cleanly with zero discarded work and zero M30.4 ledger mutations.
- Hardened `Settings` fail-closed defaults (`stop_sale_enabled=True`, `live_writes_disabled=True`, `doku_checkout_enabled=False`, `experimental_baileys_enabled=False`, `validate_safe_staging_posture()`, `"staging"` HTTPS/host hardening).
- Repaired test compatibility across commerce fixtures using explicit isolated `environment="test"` settings.
- Implemented fail-closed Meta allowlist hardening ([meta_webhook.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/meta_webhook.py)), isolated staging webhook routes ([staging_webhook.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/staging_webhook.py)), isolated staging env template ([staging.official-whatsapp.env.example](file:///c:/Users/CYBORG/BiConnect/deploy/staging.official-whatsapp.env.example)), and the read-only Readiness Checker ([official_channel_readiness.py](file:///c:/Users/CYBORG/BiConnect/backend/app/services/official_channel_readiness.py), [check_official_channel_readiness.py](file:///c:/Users/CYBORG/BiConnect/backend/scripts/check_official_channel_readiness.py)).
- Verified official-channel `MockTransport` E2E (`6285899221961 -> 6285121114667`, all 10 `BOT_*` packages, DOKU sandbox webhook, mock voucher fulfillment, outbox delivery, replay/dedup, allowlist & STOP_SALE enforcement).

### 1.2 Requires Operator Login to Meta Business Manager
1. Open Meta Business Support Home / WhatsApp Manager for WABA `938285798175147`.
2. Confirm whether historical account restriction **`131031`** (`2026-11-24`) is lifted (submit appeal/verification if restricted).
3. Verify phone `+62 851-2111-4667` (`phone_number_id=632034683334775`) is **Connected** with **Green** quality rating.
4. Generate a non-expired System User permanent access token with `whatsapp_business_messaging` & `whatsapp_business_management` permissions (replace expired token `error_code=190`) and store securely outside Git.

### 1.3 Requires Operator Subscription Action in API.CO.ID Dashboard
1. Log in to `chat.api.co.id` portal for device `cmvua5domzxbljk9gl7u598tx` (`+62 851-2111-4667`).
2. Manually review and renew the **`EXPIRED`** monthly subscription license (`end_date=2026-11-28T08:35:37.959Z`, `grace_ends_at=2026-12-05T08:35:37.959Z`, `auto_renew=false`). Do **not** let grace expire (`days_until_disconnect=27`).

### 1.4 Requires Provider / Support Confirmation (If Restriction Persists)
- If WABA `938285798175147` still surfaces `131031` or API.CO.ID blocks outbound after renewal, open support ticket with Meta Business Support (quoting `WABA_ID=938285798175147`, `phone_number_id=632034683334775`) and API.CO.ID BSP support (quoting device `cmvua5domzxbljk9gl7u598tx`).
- Decide staging ingress path (Option A dedicated staging phone ID vs Option B bounded staging webhook URL) without disrupting `https://api.biconnect.click/webhooks/api-co-id/native`.

### 1.5 Requires Separate Written Operator Authorization (Phase 8 Proposal Boundary)
Before any official-channel live message test can execute (M32.1's prior 6-message reversed-role Baileys proposal MUST NOT be reused):
- **Confirmed Bot Sender:** `6285121114667`
- **Confirmed Customer Recipient:** `6285899221961`
- **Selected Official Provider:** `API_CO_ID` **OR** `META_CLOUD` *(operator selects one after account recovery)*
- **Verified Provider Account Status Required:** Meta token HTTP `200`, `131031` cleared, API.CO.ID `license.status == "ACTIVE"`
- **Proposed Inbound Count:** Up to `6` messages from `6285899221961 -> 6285121114667` (`Halo`, `Paket`, package select, `Beli`, `Status`)
- **Proposed Max Outbound Budget:** Strictly **`6`** messages addressed to `6285899221961`
- **Session Scope:** Isolated staging host + staging SQLite only, `15 minutes` max (`expires_at`), ZERO production VPS/DB/Ruijie mutations
- **Payment & Voucher Mode:** `BICONNECT_DOKU_MODE=sandbox` + `BICONNECT_RUIJIE_MODE=mock` + `BICONNECT_LIVE_WRITES_DISABLED=true` + `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`
- **Emergency Stop Procedure:** Retain/restore `.private/api-co-id-pilot.stop`, switch `BICONNECT_API_CO_ID_MODE=MOCK` / `BICONNECT_META_PROVIDER_MODE=MOCK`, and enforce `BICONNECT_STOP_SALE_ENABLED=true`.

### 1.6 Current External Blockers Preventing Live Testing
1. `META_TOKEN_STATUS = EXPIRED_OR_INVALID` (`HTTP 401`, `error_code=190`, expired `2026-11-03`).
2. `META_WABA_STATUS = NOT_VERIFIED` (prior `131031` lock unverified via Graph API).
3. `API_CO_ID_LICENSE_STATUS = BLOCKED_EXPIRED` (`2026-11-28`, grace ends `2026-12-05`).
4. `WEBHOOK_STAGING_STATUS = NOT_VERIFIED_PRODUCTION_ONLY` (sole active webhook points to prod `https://api.biconnect.click/webhooks/api-co-id/native`).
5. `CUSTOMER_ALLOWLIST_STATUS` in local `backend/.env` still points to revoked `62895618314660` (`pilot.stop` active).
