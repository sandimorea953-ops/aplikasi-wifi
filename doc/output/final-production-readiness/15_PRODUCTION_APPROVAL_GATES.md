# 15. Production Approval Gates & Preflight Checklist

## 1. Approval Gate Policy
Before BiConnect can transition from `SANDBOX_E2E_PASS` to `PRODUCTION_LIVE`, each of the following strict approval gates must be formally signed off by the system owner/operator.

---

## 2. Gate Verification Checklist

| Gate ID | Gate Name | Required Condition | Current State | Sign-off Required |
|---|---|---|---|---|
| **GATE-01** | Production Domain | `api.biconnect.id` DNS active with permanent Cloudflare Named Tunnel or TLS cert | Prepared (`deploy/cloudflared/`) | **Operator Approval** |
| **GATE-02** | DOKU Live Merchant | Production Client ID, Shared Secret Key, and live merchant credentials configured | Sandbox Verified | **Operator Approval** |
| **GATE-03** | DOKU Production Notification | `https://api.biconnect.id/api/v1/payments/doku/notify` registered in DOKU Live Dashboard | Endpoint Ready | **Operator Approval** |
| **GATE-04** | API.CO.ID Production Tier | WhatsApp Business Account verified; outbound message limit verified | PILOT Mode Active | **Operator Approval** |
| **GATE-05** | Ruijie Hotspot Provisioning | Pre-provisioned voucher inventory batch imported or write authorization granted | Read-Only Verified | **Operator Approval** |
| **GATE-06** | Database Migration | Production vault verified with initial schema and backup snapshot taken | 106,496 Bytes Pristine | **Operator Approval** |
| **GATE-07** | Financial Isolation | Dedicated merchant bank account / QRIS merchant linked to DOKU live | In Review | **Operator Approval** |

---

## 3. Explicit Prohibitions Without Approval
- **NO** live financial transactions or real money transfers.
- **NO** modification of `.private/customer_vault.sqlite` without manual backup.
- **NO** programmatic write operations to Ruijie Cloud hardware.
- **NO** unprompted broadcast messages to customer phone numbers.
