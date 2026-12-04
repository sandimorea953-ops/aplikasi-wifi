# BICONNECT — CONTROLLED RUIJIE LIVE OAUTH AUTHENTICATION TEST REPORT

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Execution Timestamp (Local):** `2026-11-10T02:00:08-08:00`  
**Operator Authorization Scope:** Single read-only OAuth authentication check ONLY (`POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`). Zero retries, zero parameter/host brute-forcing, zero follow-up API calls, zero mutations.

---

## 1. Preflight Verification (Passed Before Live Call)

1. **Targeted Local OAuth Tests (`unittest test_ruijie_oauth_hardening test_read_only_transport`):** **`34 / 34 PASS`** (`0.085s`, exit code `0`).
2. **Configuration & Safety Gate Checks:**
   - Source: `.private/ruijie_api.env` loaded cleanly via `get_settings()`; App ID & App Secret present and non-placeholder (values, lengths, hashes, and character subsets redacted).
   - `ruijie_production_enabled = False`
   - `ruijie_mode = "mock"`
   - `ruijie_voucher_unbind_enabled = False`
   - `require_authorization(settings, auth)` (`DISCOVERY` read-only authorization, expires `+10m`, network group `8141116`) passed cleanly.
   - `resolve_oauth_bootstrap_token()` verified `CS261024-0020` stripped (`query_params = {}` — support ticket never transmitted).
   - Primary vault `.private/customer_vault.sqlite` untouched (`106,496` bytes, SHA-256 `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`, `PRAGMA integrity_check == ok`).

---

## 2. Controlled Single Live Request & Observed Result

| Metric / Field | Observed Result |
| :--- | :--- |
| **`HTTP_STATUS`** | `200` |
| **`RESPONSE_CONTENT_TYPE`** | `application/json;charset=UTF-8` |
| **`RESPONSE_KEYS`** | `['code', 'msg']` |
| **`VENDOR_CODE`** | `5` |
| **`VENDOR_MESSAGE`** | `You do not have permission to perform this operation.` |
| **`ACCESS_TOKEN_ACQUIRED`** | **`NO`** |
| **`REQUEST_SCHEMA`** | `POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`, Headers `{'Content-Type': 'application/json', 'Accept': 'application/json'}`, Query Params `{}` (no `CS261024-0020` ticket sent), JSON Body keys `['appid', 'secret']` |
| **`SAFETY_GATES_PRESERVED`** | **`YES`** (`ruijie_production_enabled=False`, `ruijie_mode='mock'`, `ruijie_voucher_unbind_enabled=False`, `follow_redirects=False`, zero write operations, zero code/config/database changes, zero token/secret leaks, max `1` request executed) |
| **`ROOT_CAUSE_STATUS`** | **`VENDOR_CODE_5_CAUSE_UNVERIFIED`** *(Local `"appId"` casing defect ruled out: server still returns `code: 5` even with audited lowercase `{"appid", "secret"}` JSON body and JSON headers; server-side App ID permission, regional endpoint, account/Group `8141116` linkage, or protocol `?token=` requirement remains unverified externally)* |
| **`NEXT_ACTION`** | Escalate to Ruijie Networks Support (Ticket `CS261024-0020`) using the sanitized technical summary below; keep BiConnect commercial rollout strictly on **Path A** (Pre-Provisioned Encrypted Ruijie CSV/TSV/JSON Voucher Inventory). |

---

## 3. Non-Sensitive Escalation Summary for Ruijie Support (Ticket `CS261024-0020`)

*(Safe to send — contains ZERO `appid`, `secret`, passwords, or customer PII)*

> **Subject:** Follow-up on Open API Credentials (`CS261024-0020`) — OAuth Token Endpoint Returns `code: 5`  
>
> Dear Ruijie Cloud Support Team (Kyrie),  
>  
> Thank you for issuing our Open API credentials under ticket **`CS261024-0020`**. When testing initial authentication from our backend against the Asia-Pacific Open API cluster, our single OAuth client-credentials request returned HTTP `200` with an authorization rejection:
>
> - **Endpoint Called:** `POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`
> - **Headers:** `Content-Type: application/json`, `Accept: application/json`
> - **JSON Body Structure:** `{"appid": "<our_issued_appid>", "secret": "<our_issued_secret>"}` (values redacted)
> - **Query Parameters:** None (`token` omitted as advised)
> - **HTTP Status & Response:** `200 OK` — `{"code": 5, "msg": "You do not have permission to perform this operation."}`
>
> Could your engineering team please verify and confirm the following four items for our App ID (associated with reference ticket `CS261024-0020`):
> 1. **App ID / Open API Permission Activation:** Confirm that the issued App ID is enabled on Ruijie Cloud backend and granted permission for `/service/api/oauth20/client/access_token` as well as read-only device/voucher endpoints.
> 2. **Target Cloud Region Host:** Confirm whether our account and App ID are provisioned under `cloud-as.ruijienetworks.com` or require a different regional API domain.
> 3. **Account & Network Group Association:** Confirm whether this App ID is bound/authorized for Ruijie Cloud Network Group **`8141116`** (`BiConnect`, timezone `Asia/Jakarta`).
> 4. **Query `?token=` Parameter Contract:** Confirm conclusively whether initial `POST /service/api/oauth20/client/access_token` works without `?token=` for our App ID, or requires a documented static handshake `?token=...` query parameter (and if required, provide the exact official documentation value—without sending our App ID/Secret back via email).
>
> Thank you for your assistance.
