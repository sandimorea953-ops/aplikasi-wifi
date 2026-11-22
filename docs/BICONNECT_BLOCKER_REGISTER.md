# BiConnect — External Blocker Register

This document tracks all external, third-party, and administrative blockers that prevent live production activation.
Per the Executive Directive, external blockers do **NOT** pause independent offline engineering, mock development, sandbox integration, or safe VPS release deployments.

---

## Blocker Summary Table

| Canonical ID | Legacy ID | Domain | Severity | Current Status | Impact | Required External Remediation | Relevant Milestone Runbook / Reference |
|---|---|---|---|---|---|---|---|
| **BLK-RUIJIE** | **BLK-02** | Ruijie Cloud Open API | **RESOLVED** | `RESOLVED_REAL_API_INTEGRATED_READ_ONLY` | OAuth Code 5 resolved via query parameter `?token=d63dss0a81e4415a889ac5b78fsc904a`. RuijieTokenManager formalized (30-day lifetime, 25-min inactivity TTL). 100% pilot inventory reconciled (40/40 SHA-256 match). Real voucher telemetry service integrated. Write pilot prepared for M20. | None. Read-only integration verified. Live write pilot requires operator authorization for M20. | [`docs/M19_3_RUIJIE_REAL_API_INTEGRATION.md`](file:///c:/Users/CYBORG/BiConnect/docs/M19_3_RUIJIE_REAL_API_INTEGRATION.md), [`docs/M19_3_CLOUD_INVENTORY_RECONCILIATION.md`](file:///c:/Users/CYBORG/BiConnect/docs/M19_3_CLOUD_INVENTORY_RECONCILIATION.md), [`docs/M19_3_REAL_VOUCHER_TELEMETRY_ACCEPTANCE.md`](file:///c:/Users/CYBORG/BiConnect/docs/M19_3_REAL_VOUCHER_TELEMETRY_ACCEPTANCE.md) |
| **BLK-M20-STALE** | **BLK-05** | Inventory Safety Preflight | **MEDIUM** | `PREFLIGHT_CORRECTED_QUARANTINE_APPROVAL_PENDING` | Live Ruijie Cloud reports UUID `f152e95ddaa841899c59dbb09a5125e3` is active on hardware (`status: "2"`, clients=1). M20.1 decoupled safety gate: cloud deletion / client disconnect no longer required. Preflight passes once local record `INV-2883BB16AFAB` is quarantined. | Operator authorization to execute atomic quarantine SQL in `/var/lib/biconnect/customer_vault.sqlite`. | [`docs/M20_1_WRITE_PREFLIGHT_CORRECTION.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_1_WRITE_PREFLIGHT_CORRECTION.md), [`docs/M20_1_VOUCHER_QUARANTINE_PREFLIGHT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_1_VOUCHER_QUARANTINE_PREFLIGHT.md), [`docs/M20_1_WRITE_PILOT_REVALIDATION.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_1_WRITE_PILOT_REVALIDATION.md) |
| **BLK-WA** | **BLK-01** | Meta WhatsApp Business Platform | **HIGH** | `ACCOUNT_LOCKED_131031` | Outbound WhatsApp messages rejected (`Error 131031: Business Account Locked`). Inbound webhooks continue to be received. | Operator must submit appeal / review via Meta Business Suite > Account Quality. | [`docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md) |
| **BLK-PAYMENT** | **BLK-03** | Payment Gateway (DOKU) | **LOW** | `DEFERRED_BY_OPERATOR` | Live DOKU development and activation deferred by operator directive in M19. Sandbox and adapter code preserved. | Operator decision on future payment activation. | [`docs/M19_OPERATIONAL_READINESS_REPORT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M19_OPERATIONAL_READINESS_REPORT.md) |
| **BLK-CREDENTIAL** | **BLK-04** | API.CO.ID Integration Security | **LOW** | `MITIGATED_PENDING_ROTATION` | Historical `apicoid_live_...` key in git history. Mitigated by `MOCK` mode and webhook deactivation. | 7-step rotation procedure prepared. Awaiting operator authorization. | [`docs/M18_API_CO_ID_CREDENTIAL_ROTATION_RUNBOOK.md`](file:///c:/Users/CYBORG/BiConnect/docs/M18_API_CO_ID_CREDENTIAL_ROTATION_RUNBOOK.md) |

---

## Detailed Blocker Profiles

### BLK-RUIJIE (BLK-02): Ruijie Cloud API Authentication [RESOLVED]
- **Resolution Status:** `RESOLVED_AUTHENTICATION_VERIFIED` (Milestone M19.2)
- **Account & Hardware Details:**
  - Gateway: `EG310GH-P-E` running ReyeeOS `2.430.1.2128`.
  - Group ID: `8141116` (`BiConnect`).
  - Region: `Asia/Jakarta` (Ticket: `CS261024-0020`, Tenant ID: `UCZbyokCQcxpACFggXKAbCnmsiCeRmOx`).
  - Endpoint: `POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token?token=d63dss0a81e4415a889ac5b78fsc904a`.
- **Root Cause & Fix:**
  - Ruijie Cloud API Reference Manual V2.0.3 Section 2.1.1 designates `token=d63dss0a81e4415a889ac5b78fsc904a` as a mandatory fixed query parameter for edge API gateway routing.
  - Omission of this parameter defaulted edge routing to a legacy handler that emitted application Code 5.
  - Adding the parameter resulted in immediate `code: 0`, `msg: "OK."`, and issuance of an authentic 30-day Bearer access token.
- **Read-Only Telemetry Verification:**
  - **Account Info (2.1.3):** Verified admin account `540***748` under tenant `UCZbyokCQcxpACFggXKAbCnmsiCeRmOx`.
  - **Network Tree (2.2.1):** Verified Group `8141116` (`BiConnect`) in building hierarchy.
  - **User Groups (2.7.1):** Verified 19 user groups, including all 10 BOT packages with 100% catalog alignment.
  - **Voucher Inventory (2.3.3):** Verified 5,713 live vouchers, including authentic pilot batch `PILOT-M16.7-20261120-B01`.
- **Decoupled Architecture & Production Safety:**
  - Production runtime remains strictly protected in `MOCK` mode with `STOP_SALE=true` to prevent unauthorized commercial actions.
  - Dual-path voucher management confirmed: Path A (offline encrypted local SQLite vault with 40 vouchers) is fully aligned with live Cloud telemetry.

---

### BLK-WA (BLK-01): Meta WABA Account Restriction (Error 131031)
- **Account Details:**
  - WABA ID: `938285798175147`
  - Phone Number ID: `cmvua5domzxbljk9gl7u598tx` (Meta ID: `632034683334775`)
  - Display Number: `+62 851-2111-4667`
  - Provider Message ID Failed: `cmwgi62b23moikd0mgbdac6tx`
- **Error Payload:**
  ```json
  {
    "status": "FAILED",
    "error": {
      "code": 131031,
      "message": "Akun WhatsApp Business Anda dikunci karena melanggar kebijakan"
    }
  }
  ```
- **Safety Containment:**
  - Callback URLs `https://api.biconnect.click/webhooks/api-co-id/native` and `/capture` set to `is_active: False`.
  - Production `BICONNECT_API_CO_ID_MODE=MOCK`.
  - Emergency stop `/var/lib/biconnect/api-co-id-pilot.stop` active.
  - Fail-closed auto-suspension implemented in `api_co_id_durable_pilot.py`.
- **Operator Reactivation Steps:**
  1. Open Meta Business Support Home (`https://business.facebook.com/accountquality`).
  2. Locate WhatsApp Business Account `938285798175147` and phone `+62 851-2111-4667`.
  3. Submit review/appeal request with formal business justification per [`docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md).

---

### BLK-PAYMENT (BLK-03): Payment Gateway Integration
- **Current Status:** `DEFERRED_BY_OPERATOR`.
- **Details:** Under Milestone M19, the operator formally deferred live DOKU integration and production merchant activation. All existing DOKU and Midtrans sandbox implementations, adapters, crypto primitives, and webhook routes remain intact in the codebase.
- **Safety Containment:**
  - `BICONNECT_DOKU_MODE=sandbox`.
  - `BICONNECT_DOKU_PRODUCTION_ENABLED=false`.
  - `BICONNECT_DOKU_CHECKOUT_ENABLED=false`.

---

### BLK-CREDENTIAL (BLK-04): API.CO.ID Key Rotation
- **Details:** Historical live key was committed in early git history.
- **Safety Containment:**
  - Production VPS stores active key strictly in `/opt/biconnect/shared/.private/biconnect.env` (permissions `0600`).
  - Zero raw secrets in local code, logs, git head, or frontend UI.
  - Services currently operate in `MOCK` mode with emergency stop active.
- **Remediation Procedure:**
  - Immutable 7-step rotation procedure authored in [`docs/M18_API_CO_ID_CREDENTIAL_ROTATION_RUNBOOK.md`](file:///c:/Users/CYBORG/BiConnect/docs/M18_API_CO_ID_CREDENTIAL_ROTATION_RUNBOOK.md).
  - Strictly requires explicit operator authorization before execution.

---

### BLK-M20-STALE (BLK-05): Stale Voucher Quarantine Preflight
- **Status:** `PREFLIGHT_CORRECTED_QUARANTINE_APPROVAL_PENDING` (Milestone M20.1)
- **Target Record:** `INV-2883BB16AFAB` (`f152e95ddaa841899c59dbb09a5125e3`, package `BOT_7HARI_30GB`, code hash `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4`).
- **Telemetry Reality:** Ruijie Cloud reports status `"2"` (`IN_USE`) with 1 active connected client and 2.5 GB consumed. Ruijie Open API V2.0.3 documentation confirms no voucher delete route exists.
- **Safety Decoupling:** In Milestone M20.1, the safety gate was decoupled. Active hardware clients will NOT be kicked or disconnected. Quarantining the local record `INV-2883BB16AFAB` in `/var/lib/biconnect/customer_vault.sqlite` is sufficient to prevent customer re-allocation and satisfy the write preflight.
- **Execution Runbook:** Prepared in [`docs/M20_1_VOUCHER_QUARANTINE_PREFLIGHT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_1_VOUCHER_QUARANTINE_PREFLIGHT.md). Awaiting explicit operator authorization to execute on production VPS.

