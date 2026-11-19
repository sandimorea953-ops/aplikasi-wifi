# BiConnect — External Blocker Register

This document tracks all external, third-party, and administrative blockers that prevent live production activation.
Per the Executive Directive, external blockers do **NOT** pause independent offline engineering, mock development, sandbox integration, or safe VPS release deployments.

---

## Blocker Summary Table

| Blocker ID | Domain | Severity | Current Status | Impact | Required External Remediation |
|---|---|---|---|---|---|
| **BLK-01** | Meta WhatsApp Business API | **HIGH** | `BLOCKED_EXTERNAL` | Live WhatsApp outbound messages rejected (`Error 131031: Business Account Locked`). Inbound webhooks still accepted. | Operator must submit appeal / review via Meta Business Suite > Account Quality. |
| **BLK-02** | Ruijie Cloud Open API | **MEDIUM** | `BLOCKED_EXTERNAL` | OAuth authorization code 5 on live token exchange. Read-only inventory fallback active. | Operator credentials / tenant verification in Ruijie Cloud developer portal. |
| **BLK-03** | Payment Gateway (DOKU / Midtrans) | **MEDIUM** | `SANDBOX_VERIFIED` | Production merchant approval & personal bank QRIS settlement pending live activation. | Operator merchant onboarding completion for live QRIS production keys. |
| **BLK-04** | Historical API Key Exposure | **LOW** | `MITIGATED_PENDING_ROTATION` | Historical `apicoid_live_...` key in git history. Mitigated by `MOCK` mode and webhook deactivation. | Key rotation playbook prepared for execution at final public go-live. |

---

## Detailed Blocker Profiles

### BLK-01: Meta WABA Account Restriction (Error 131031)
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
  1. Open Meta Business Support Home (https://business.facebook.com/accountquality).
  2. Locate WhatsApp Business Account `938285798175147`.
  3. Submit review/appeal request with business justification.
  4. Once restored to `Active`, execute single-tester live pilot per playbook.

---

### BLK-02: Ruijie Cloud API OAuth Code 5 (Permission Denied)
- **Account & Hardware Details:**
  - Gateway: `EG310GH-P-E` running ReyeeOS `2.430.1.2128`.
  - Group ID: `8141116` (`BiConnect`).
  - Region: `Asia/Jakarta` (CS Ticket: `CS261024-0020`).
  - Endpoint: `https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`.
  - Vendor Error: `Code 5: 'You do not have permission to perform this operation.'`
- **Safety Containment:**
  - `BICONNECT_RUIJIE_MODE=mock`.
  - `BICONNECT_RUIJIE_PRODUCTION_ENABLED=false`.
  - Real voucher write and device disconnect operations remain fail-closed.
  - Encrypted pre-provisioned local voucher inventory (`real_voucher_inventory` table) used safely.
- **Operator Remediation Steps:**
  1. Login to Ruijie Cloud Developer Portal (https://cloud-as.ruijienetworks.com).
  2. Verify Application Scopes under Open API application management for App ID `ope...`.
  3. Ensure Open API permission is granted for Group ID `8141116` and voucher management scope.
  4. Run `backend/scripts/audit_ruijie_live_stock.py` to confirm token grant.

---

### BLK-03: Live Payment Gateway Activation
- **Details:** DOKU Sandbox Checkout and QRIS payment generation are 100% verified. Live merchant account requires legal identity and bank account verification for settlement.
- **Safety Containment:**
  - `BICONNECT_DOKU_MODE=sandbox`.
  - `BICONNECT_DOKU_PRODUCTION_ENABLED=false`.
  - `BICONNECT_DOKU_CHECKOUT_ENABLED=false`.
- **Operator Remediation Steps:**
  - Submit business/individual documents to DOKU merchant portal for live QRIS activation.

---

### BLK-04: API.CO.ID Key Rotation
- **Details:** Key was exposed in earlier chat/commit.
- **Remediation Plan:**
  - Do not rotate now to avoid breaking sandbox testing.
  - Coordinate 1-step key generation in API.CO.ID portal + installation via `install_api_co_id_key.ps1` immediately prior to live production activation.
