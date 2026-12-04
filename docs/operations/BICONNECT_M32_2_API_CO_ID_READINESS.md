# BiConnect M32.2 — API.CO.ID Channel Readiness Report

- **Timestamp:** `2026-12-02T10:17:31+07:00`
- **Device ID:** `cmvua5domzxbljk9gl7u598tx`
- **Target Bot Number:** `6285121114667` (`+62 851-2111-4667`, `phone_number_id=632034683334775`, `waba_id=938285798175147`)
- **Statuses:**
  - `API_CO_ID_LICENSE_STATUS`: **`BLOCKED_EXPIRED`**
  - `API_CO_ID_DEVICE_STATUS`: **`VERIFIED`** *(connected metadata only; license expired)*
  - `WEBHOOK_STAGING_STATUS`: **`NOT_VERIFIED_PRODUCTION_ONLY`**

---

## 1. Live Read-Only API.CO.ID Inspection (`2026-12-02T10:17:31+07:00`)

### 1.1 `GET /api/v1/public/phone-numbers` -> `HTTP 200`
```json
{
  "id": "cmvua5domzxbljk9gl7u598tx",
  "phone_number_id": "632034683334775",
  "display_phone_number": "+62 851-2111-4667",
  "verified_name": "BiConnect",
  "quality_rating": "GREEN",
  "waba_id": "938285798175147",
  "connection_status": "connected",
  "license": {
    "status": "EXPIRED",
    "plan_type": "MONTHLY",
    "end_date": "2026-11-28T08:35:37.959Z",
    "grace_ends_at": "2026-12-05T08:35:37.959Z",
    "auto_renew": false,
    "days_until_disconnect": 27
  }
}
```

### 1.2 `GET /api/v1/public/webhooks` -> `HTTP 200`
1. **Active Production Webhook:**
   - `id`: `cmwgh1u3g3d50kd0m6h45fdpu` (`"Konfigurasi webhook permanen"`)
   - `url`: `https://api.biconnect.click/webhooks/api-co-id/native`
   - `events`: `["message.received"]`, `status`: **`active`**, `failure_count`: `0`
2. **Disabled Legacy Diagnostic Webhooks:**
   - `cmwdcn2t8vvv4jk9gr6i98sl7`: `https://api.biconnect.click/webhooks/api-co-id/capture` (`status="disabled"`, `failure_count=10`)
   - `cmvxo1zx2t39jjk9geiifegm2`: `https://then-purple-cas-cholesterol.trycloudflare.com/webhooks/api-co-id/native` (`status="disabled"`, `failure_count=10`)

---

## 2. Diagnostic Answers

| Question | Verified Finding |
|---|---|
| **Is subscription active?** | **No.** `license.status` remains **`EXPIRED`** (`end_date=2026-11-28T08:35:37.959Z`, `auto_renew=false`). |
| **Does grace period permit test messages?** | **Not assumed / treated as BLOCKED.** Although `grace_ends_at` is `2026-12-05T08:35:37.959Z`, expired subscription licensing plus prior `131031` WABA failure cannot guarantee authorized commercial or pilot dispatch. |
| **Is device registered & associated with `6285121114667`?** | **Yes.** `display_phone_number="+62 851-2111-4667"`, `verified_name="BiConnect"`, `connection_status="connected"`, `phone_number_id="632034683334775"`, `waba_id="938285798175147"`. |
| **Is staging webhook functional without replacing production?** | While `GET /api/v1/public/webhooks` lists multiple webhook entries (`3` total: `1` active, `2` disabled), the **single phone number `+62 851-2111-4667` receives real user traffic on the active webhook `https://api.biconnect.click/webhooks/api-co-id/native`**. Adding another active `message.received` subscription for the same live number risks fanning out or duplicating live production events unless filtered cleanly or hosted on a separate staging number. No webhook mutation was performed. |
| **Does API support two-way bot messaging?** | **Yes architecturally** (`message.received` inbound + `POST /api/v1/public/messages/send` outbound text/interactive verified against local `CustomerSessionRouter` and existing `test_api_co_id_*` suites), **blocked externally** until license renewal and Meta `131031` clearance. |
| **Safe to authorize an isolated pilot right now?** | **No (`BLOCKED`).** Blocked by `license.status=EXPIRED`, `131031` unverified Meta status, production-only webhook ingress, `backend/.env` legacy recipient `62895618314660`, and active `.private/api-co-id-pilot.stop`. |
