# BiConnect M32.2 — Isolated Staging Webhook Plan & Architecture

- **Milestone:** `M32.2 — Official WhatsApp Channel Recovery & Live Pilot Readiness`
- **Active Production Webhook (UNMODIFIED):** `https://api.biconnect.click/webhooks/api-co-id/native`
- **Staging Ingress Module:** [staging_webhook.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/staging_webhook.py)
- **Staging Env Template:** [staging.official-whatsapp.env.example](file:///c:/Users/CYBORG/BiConnect/deploy/staging.official-whatsapp.env.example)

---

## 1. Non-Disruptive Isolation Architecture

1. **Production Protection:**
   - The live production endpoint `https://api.biconnect.click/webhooks/api-co-id/native` and VPS nginx/systemd configuration were **NOT modified**.
   - [staging_webhook.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/staging_webhook.py) (`/webhooks/staging/health`, `/webhooks/staging/api-co-id`, `/webhooks/staging/meta`) is mounted inside [main.py](file:///c:/Users/CYBORG/BiConnect/backend/app/main.py#L151-L153) **strictly when `config.environment != "production"`** and returns `404 Not Found` if called in production.
   - [api_security.py](file:///c:/Users/CYBORG/BiConnect/backend/app/core/api_security.py#L25-L267) restricts `STAGING_WEBHOOK_HOSTNAME` (`staging-wa.biconnect.internal`) strictly to `environment == "staging"` and allows ONLY `GET /health` and `/webhooks/staging/*` (blocking `/admin*`, `/orders*`, `/docs*`).
2. **Provider Multi-Webhook Limitation & Event-Routing Options:**
   - API.CO.ID lists multiple webhook records under a single API account, **however sharing one phone number (`+62 851-2111-4667`) across two active `message.received` subscriptions causes provider-side broadcast delivery of real customer messages to staging**.
   - **Recommended Safe Routing Options (Operator Decision Required Before Live Activation):**
     - **Option A (Cleanest):** Dedicated staging/sandbox WhatsApp Business Phone Number ID pointing exclusively to `https://<dedicated-staging-https-host>/webhooks/staging/meta` (zero overlap with `6285121114667` production traffic).
     - **Option B (Scoped Mirror Filter on Staging Allowlist):** Temporarily register a separate HTTPS staging tunnel ONLY during a bounded operator test window where staging's fail-closed allowlist strictly accepts **ONLY** `TEST_CUSTOMER_NUMBER=6285899221961` and drops/rejects all other senders, and ensure production pauses outbound pilot handling for `6285899221961` during the window (and remove the staging webhook immediately upon completion).

---

## 2. Implemented Security Controls on `/webhooks/staging/*`

| Security Requirement | Implementation in [staging_webhook.py](file:///c:/Users/CYBORG/BiConnect/backend/app/api/staging_webhook.py) |
|---|---|
| **Separate Hostname / Route** | `https://staging-wa.biconnect.internal/webhooks/staging/{api-co-id,meta}` (never `/webhooks/api-co-id/native` on `api.biconnect.click`). |
| **HTTPS Enforcement** | Rejects `X-Forwarded-Proto: http` (`403`) in `"staging"` mode. |
| **Signature Verification** | HMAC-SHA256 verification via `verify_api_co_id_signature` (`X-Webhook-Signature`) and `verify_meta_request` (`X-Hub-Signature-256`). |
| **Replay & Duplicate Prevention** | Bounded 600s `X-Webhook-Nonce` replay cache (`409`) plus durable SQLite WAMID deduplication (`record_inbound_wamid_if_new` with `STG_APICOID:` / `STG_META:` namespaces). |
| **Bot & Customer Role Enforcement** | Verifies target `phone_number_id=632034683334775` / `whatsapp_phone_number_id=cmvua5domzxbljk9gl7u598tx` (`403` mismatch); accepts ONLY allowlisted `6285899221961`, rejecting revoked `62895618314660`, bot-as-customer `6285121114667`, and unlisted senders (`403`). |
| **Rate Limits & Audit Trail** | Enforces per-customer minute/burst + global rate limits (`429`) via `CustomerRateLimiter` and logs masked events (`STAGING_*`). |
| **Storage & Commerce Isolation** | Uses `.private/staging/official_channel_*.sqlite` (test/staging isolated), enforces `doku_mode=sandbox`, `ruijie_mode=mock`, `live_writes_disabled=true`, `experimental_baileys_enabled=false`, and `503` fail-closed block if unsafe flags are present. |
