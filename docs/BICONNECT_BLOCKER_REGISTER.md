# BiConnect — External Blocker Register

This document tracks all external, third-party, and administrative blockers that prevent live production activation.
Per the Executive Directive, external blockers do **NOT** pause independent offline engineering, mock development, sandbox integration, or safe VPS release deployments.

---

## Blocker Summary Table

| Canonical ID | Legacy ID | Domain | Severity | Current Status | Impact | Required External Remediation | Relevant Milestone Runbook / Reference |
|---|---|---|---|---|---|---|---|
| **BLK-RUIJIE** | **BLK-02** | Ruijie Cloud Open API | **RESOLVED** | `RESOLVED_OPERATIONAL_ACCEPTED` | OAuth Code 5 resolved via query parameter `?token=d63dss0a81e4415a889ac5b78fsc904a`. RuijieTokenManager formalized (30-day lifetime, 25-min inactivity TTL). 100% pilot inventory reconciled (40/40 SHA-256 match). Real voucher telemetry service integrated. Authorized single-voucher write pilot executed (M20.2 Stage B): created voucher `ba2ae3bc6feb45f8b17d3d0317201f4a` for `BOT_1HARI_5GB` in user group `741675`. Re-queried and confirmed in live cloud listing (count 4 -> 5). AES-256-GCM securely staged in `STG-95B24E6B0714`. Automated voucher replenishment engine (M21) engineered with 10-package policies, daily caps, concurrency locks, circuit breaker, and Admin Dashboard integration. Release `v2026.11.23-m21.1-...` atomically deployed to production VPS `139.190.99.196` (M21.1). Operational reliability audited and accepted (M22). Production database preserved at 39 `AVAILABLE`, 1 `QUARANTINED`. | None. Both read-only and write capabilities independently verified with authentic provider evidence. M22 operational reliability verified. Automatic replenishment live writes remain disabled under `LIVE_WRITES_DISABLED = True` and `STOP_SALE = True`. | [`docs/M22_PRODUCTION_OPERATIONAL_ACCEPTANCE.md`](file:///c:/Users/CYBORG/BiConnect/docs/M22_PRODUCTION_OPERATIONAL_ACCEPTANCE.md), [`docs/M21_1_PRODUCTION_DEPLOYMENT_REPORT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M21_1_PRODUCTION_DEPLOYMENT_REPORT.md), [`docs/M21_AUTOMATIC_REPLENISHMENT_ACCEPTANCE.md`](file:///c:/Users/CYBORG/BiConnect/docs/M21_AUTOMATIC_REPLENISHMENT_ACCEPTANCE.md) |
| **BLK-M20-STALE** | **BLK-05** | Inventory Safety Preflight | **RESOLVED** | `RESOLVED_PRODUCTION_QUARANTINE_COMPLETED` | Forensic audit confirmed production record is `INV-388279CFE5E1` (hash `3c1e8e49c587...`). Authorized atomic quarantine executed on VPS `139.190.99.196` under `OP-ADMIN-M20.2-AUTHORIZED`. Exactly 1 row transitioned to `QUARANTINED`; 1 audit row `LED-Q-40D36C99352A` appended. Invariants verified: 39 `AVAILABLE`, 1 `QUARANTINED`, `PRAGMA integrity_check` ok. Live Ruijie client uninterrupted on gateway. | None. Stage A quarantine complete. Stage B write pilot awaiting separate operator approval. | [`docs/M20_2_STAGE_A_QUARANTINE_EXECUTION.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_2_STAGE_A_QUARANTINE_EXECUTION.md), [`docs/M20_2_STAGE_A_PRODUCTION_INTEGRITY.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_2_STAGE_A_PRODUCTION_INTEGRITY.md), [`docs/M20_2_STAGE_A_AUDIT_EVIDENCE.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_2_STAGE_A_AUDIT_EVIDENCE.md) |
| **BLK-WA** | **BLK-01** | Meta WhatsApp Business Platform | **HIGH** | `ACCOUNT_LOCKED_131031` | Outbound WhatsApp messages rejected (`Error 131031: Business Account Locked`). Inbound webhooks functional. All 10 BOT package flows and 10 webhook acceptance scenarios 100% verified in M23. System held in safe MOCK mode. | Operator must submit appeal / review via Meta Business Suite > Account Quality per M23 runbook. | [`docs/M23_WHATSAPP_PRODUCTION_RECOVERY.md`](file:///c:/Users/CYBORG/BiConnect/docs/M23_WHATSAPP_PRODUCTION_RECOVERY.md), [`docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md) |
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
  3. Submit review/appeal request with formal business justification per [`docs/M23_WHATSAPP_PRODUCTION_RECOVERY.md`](file:///c:/Users/CYBORG/BiConnect/docs/M23_WHATSAPP_PRODUCTION_RECOVERY.md) and [`docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md`](file:///c:/Users/CYBORG/BiConnect/docs/M18_WHATSAPP_ACCOUNT_STATUS_AUDIT.md).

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

### BLK-M20-STALE (BLK-05): Stale Voucher Quarantine Preflight [RESOLVED]
- **Status:** `RESOLVED_PRODUCTION_QUARANTINE_COMPLETED` (Milestone M20.2 Stage A)
- **Target Record:** `INV-388279CFE5E1` (Forensic resolution: `INV-2883BB16AFAB` was a transient test ID from local isolated staging; production record is `INV-388279CFE5E1`, package `BOT_7HARI_30GB`, code hash `3c1e8e49c58753653fd55195e95264b84f7e3fcf2a9ca07bb2509fdf0b0d80c4`, masked code `r8***ae`).
- **Telemetry Reality:** Ruijie Cloud Open API confirms UUID `f152e95ddaa841899c59dbb09a5125e3` remains active on live hardware gateway `EG310GH-P-E` (`status: 2`, 1 active connected client, 2981.0 MB traffic consumed).
- **Authorized Execution:** Explicit operator authorization received (`OP-ADMIN-M20.2-AUTHORIZED`). Pre-mutation WAL checkpoint and verified backup created (`51b6f814a75cffb992c1f9ccdadc7ae90fa76ab0125e44141b02d64920d9292b`), followed by a successful isolated restore drill. Atomic single-record transaction executed in `/var/lib/biconnect/customer_vault.sqlite` on VPS `139.190.99.196`.
- **Post-Mutation Invariants:** Exactly 1 row transitioned to `QUARANTINED`; exactly 1 audit row `LED-Q-40D36C99352A` appended. Invariants verified: 40 total inventory records (39 `AVAILABLE`, 1 `QUARANTINED`, 0 `RESERVED`, 0 `ISSUED`), 41 total audit ledger rows, `PRAGMA integrity_check` ok. Customer allocation exclusion verified. Zero client disconnections on live network hardware.
- **Reference Runbooks:** [`docs/M20_2_STAGE_A_QUARANTINE_EXECUTION.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_2_STAGE_A_QUARANTINE_EXECUTION.md), [`docs/M20_2_STAGE_A_PRODUCTION_INTEGRITY.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_2_STAGE_A_PRODUCTION_INTEGRITY.md), [`docs/M20_2_STAGE_A_AUDIT_EVIDENCE.md`](file:///c:/Users/CYBORG/BiConnect/docs/M20_2_STAGE_A_AUDIT_EVIDENCE.md). Stage B single-voucher write pilot remains strictly pending operator approval.


