# BiConnect — External Blocker Register

This document tracks all external, third-party, and administrative blockers that prevent live production activation.
Per the Executive Directive, external blockers do **NOT** pause independent offline engineering, mock development, sandbox integration, or safe VPS release deployments.

---

## Blocker Summary Table

| Blocker ID | Domain | Severity | Current Status | Impact | Required External Remediation |
|---|---|---|---|---|---|
| **BLK-01** | Meta WhatsApp Business API | **HIGH** | `BLOCKED_EXTERNAL` | Live WhatsApp outbound messages rejected (`Error 131031: Business Account Locked`). Inbound webhooks still accepted. | Operator must submit appeal / review via Meta Business Suite > Account Quality. |
| **BLK-02** | Ruijie Cloud Open API | **MEDIUM** | `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED` | OAuth Code 5 on live token exchange. Account ownership mismatch is an unconfirmed vendor hypothesis. Zero customer impact: Path A (pre-provisioned encrypted inventory for all 8 packages) verified and production deployed in safe mock mode (`M16_2_PRODUCTION_MOCK_DEPLOYED`). | Ruijie Support verification under Ticket CS261024-0020 or operator account/scope binding in Ruijie Cloud Console. |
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

### BLK-02: Ruijie Cloud API OAuth Code 5 (Root Cause Unconfirmed)
- **Account & Hardware Details:**
  - Gateway: `EG310GH-P-E` running ReyeeOS `2.430.1.2128`.
  - Group ID: `8141116` (`BiConnect`).
  - Region: `Asia/Jakarta` (CS Ticket: `CS261024-0020`).
  - Endpoint: `https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`.
  - Vendor Error: `Code 5: 'You do not have permission to perform this operation.'`
  - Blocker Status: `RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED`.
  - Support Interaction (Ticket CS261024-0020, Kyrie): Ruijie support confirmed no token parameter is required and stated: *"Open API credentials applied for by Account A can only access cloud devices belonging to Account A."* However, whether an actual cross-account mismatch exists between Account A and Group 8141116 remains an unconfirmed hypothesis until Ruijie verifies the App ID and Secret on their backend registry.
- **Diagnostics Completed (M16 & M16.1):**
  - Wire schema 100% compliant with V2.0.3 manual (`POST`, `application/json`, `{"appid", "secret"}`).
  - Tokenless query verified: no `?token=` parameter needed.
  - Regional hosts (`cloud-as`, `cloud`, `cloud-eu`) all return identical Code 5.
  - Credentials in `.private/ruijie_api.env` verified clean UTF-8 with zero formatting defects.
- **Safety Containment & Decoupled Operation:**
  - `BICONNECT_RUIJIE_MODE=mock`.
  - `BICONNECT_RUIJIE_PRODUCTION_ENABLED=false`.
  - `BICONNECT_STOP_SALE_ENABLED=true`.
  - Path A (pre-provisioned AES-256-GCM encrypted local voucher inventory in `customer_vault.sqlite`) preserved as independent fulfillment path.
  - Path B (Ruijie Open API) preserved in codebase and configuration, awaiting vendor resolution.
- **Operator Remediation Steps:**
  1. Follow up with Ruijie Support Kyrie under Ticket `CS261024-0020` to verify App ID activation and tenant association.
  2. Inspect Ruijie Cloud Console (`https://cloud.ruijienetworks.com`) to check whether Group `8141116` is associated with the Open API App ID.
  3. Run VPS read-only verification: `sudo -u biconnect /opt/biconnect/venv/bin/python3 /opt/biconnect/current/backend/scripts/audit_ruijie_live_stock.py`.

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
