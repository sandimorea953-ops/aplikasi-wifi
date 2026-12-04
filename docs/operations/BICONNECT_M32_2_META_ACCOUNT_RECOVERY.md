# BiConnect M32.2 — Meta Business Platform & WABA Account Recovery Audit

- **Timestamp:** `2026-12-02T10:17:21+07:00`
- **Target Bot Number:** `6285121114667`
- **Meta Phone Number IDs Observed:**
  - `backend/.env` Meta Direct config: `BICONNECT_META_PHONE_NUMBER_ID=1473310042523635` (paired with sandbox `BICONNECT_META_TEST_SENDER_E164=15556360251`, `BICONNECT_META_WABA_ID=1302573545310893`)
  - Live BiConnect Production / API.CO.ID WABA linkage: `waba_id=938285798175147`, `phone_number_id=632034683334775` (`+62 851-2111-4667`)
- **Statuses:**
  - `META_TOKEN_STATUS`: **`EXPIRED_OR_INVALID`** (`HTTP 401`, `OAuthException`, `error_code=190`)
  - `META_WABA_STATUS`: **`NOT_VERIFIED`**
  - `META_PHONE_STATUS`: **`NOT_VERIFIED`**

---

## 1. Live Read-Only Probe Evidence (`validate_graph_api.py`)

Executed read-only `GET https://graph.facebook.com/v18.0/1473310042523635` (no mutations, no outbound messages, no secrets logged):

```json
{
  "status": "INVALID",
  "http_code": 401,
  "error_type": "OAuthException",
  "error_message": "Error validating access token: Session has expired on Tuesday, 03-Nov-26 07:00:00 PST. The current time is Tuesday, 01-Dec-26 19:17:21 PST.",
  "error_code": 190
}
```

---

## 2. Meta Audit Checklist Summary

| Audit Dimension | Finding | Status |
|---|---|---|
| **Token Availability & Expiration** | `backend/.env` Meta token expired on `2026-11-03T07:00:00 PST` (`OAuthException` code `190`). | **`EXPIRED_OR_INVALID`** |
| **App ID & WABA Association** | Programmatic Graph API inspection blocked by expired token; `backend/.env` references sandbox `BICONNECT_META_WABA_ID=1302573545310893` & phone ID `1473310042523635`, while live `6285121114667` belongs to WABA `938285798175147` / phone ID `632034683334775`. | **`NOT_VERIFIED`** |
| **Phone Registration Status** | Meta Direct Graph API returned `401`. Only secondary API.CO.ID metadata reports `connection_status="connected"` for `+62 851-2111-4667` (`632034683334775`). | **`NOT_VERIFIED`** |
| **Account Quality & Messaging Permissions** | Historical WABA restriction `131031` (*"Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."*, last observed on `2026-11-24T10:50:56Z`) cannot be verified as lifted until a fresh Meta System User token is issued or Business Manager is inspected directly. | **`NOT_VERIFIED`** |
| **Webhook Subscriptions (Meta Direct)** | Local `backend/.env` has `BICONNECT_META_PROVIDER_MODE=MOCK`; Graph API `/subscribed_apps` blocked by `401`. | **`NOT_VERIFIED`** |
| **Test Recipient Eligibility** | `backend/.env` sets `BICONNECT_META_TEST_RECIPIENT_ALLOWLIST=["62895618314660", "15556360251", "6285121114667"]` — misses `6285899221961`, includes revoked `62895618314660` & bot `6285121114667`. | **`BLOCKED`** *(Fixed in isolated M32.2 staging template ONLY)* |
| **API Version Compatibility** | Adapter uses Graph API `v18.0` URL format (`/v18.0/{phone_number_id}/messages`); Graph endpoint reachable (returns Meta `401` JSON), compatible once valid token is provided. | **`COMPATIBLE_UNVERIFIED_LIVE`** |

---

## 3. Exact Operator Steps to Recover Meta Business Platform Access

1. **Log in to Meta Business Manager / Business Support Home** (owner admin account for BiConnect WABA `938285798175147`):
   - Inspect **Account Quality / Business Support Home** for WABA `938285798175147` and confirm whether policy lock **`131031`** has been fully lifted (or complete required business/policy appeal if still restricted).
2. **Generate Fresh Permanent System User Access Token** (never commit to Git or source files):
   - Meta Business Suite -> **Business Settings -> Users -> System Users -> Generate Token**.
   - Select the BiConnect App, grant permissions **`whatsapp_business_messaging`** and **`whatsapp_business_management`**, assign WABA `938285798175147`.
3. **Verify Phone Number `632034683334775` (`+62 851-2111-4667`)**:
   - Confirm in WhatsApp Manager that number `+62 851-2111-4667` status is **Connected**, quality rating is **Green**, and two-step verification / commerce policy compliance is intact.
4. **Verify / Configure Staging App Webhook Subscription (Only When Testing Meta Direct):**
   - Do **not** alter production VPS webhooks or live app subscriptions without explicit approval; assign a dedicated staging app callback URL (`https://<staging-host>/webhooks/staging/meta`) with HMAC SHA-256 verification.
5. **Re-run Read-Only Probe Locally (`backend/.env` or staging `.env` outside Git):**
   - Set refreshed `BICONNECT_META_ACCESS_TOKEN`, `BICONNECT_META_PHONE_NUMBER_ID=632034683334775`, `BICONNECT_META_WABA_ID=938285798175147`, and run `python backend/scripts/check_official_channel_readiness.py --probe-external`.
