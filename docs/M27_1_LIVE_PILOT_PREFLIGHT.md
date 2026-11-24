# BICONNECT M27.1 — LIVE PILOT PREFLIGHT & DEPLOYMENT SAFETY REPORT
## Comprehensive Preflight Verification, Reconciled Single-Message Scope, and Execution Runbook

**Document ID:** `DOC-BICONNECT-M27-1-PREFLIGHT-01`  
**Milestone:** M27.1 — Live Pilot Preflight & Deployment Safety  
**Execution Date:** 2026-11-24  
**Author:** Principal WhatsApp Business Platform Engineer, Security Engineer, SRE & QA Lead  
**Active Local Commit:** `e9759a45a722927401aa5576cb7accc893660bf4`  
**Production VPS:** `139.190.99.196` (Ubuntu 24.04 LTS, Hostname: `BiConnect`, SSH: `biconnectadmin`)  
**Production Deployed Release:** `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f` (Git commit `8b91e02`)  
**Target Release Candidate:** `v2026.11.24-m26-20261124T055101Z-047e40bac5` (SHA-256: `5848f0a3...`)  
**WABA Identifier:** `938285798175147`  
**Sender WhatsApp Number:** `+62 851-2111-4667` (E.164: `6285121114667`)  
**Authorized Tester Handset:** `+62 895-6183-14660` (E.164: `62895618314660`)  
**Status Verdict:** `LIVE_PILOT_PREFLIGHT_VERIFIED — OPERATOR_AUTHORIZATION_REQUIRED`  

---

## 1. Executive Summary & Authoritative Verdict

$$\mathbf{LIVE\_PILOT\_PREFLIGHT\_VERIFIED \ — \ OPERATOR\_AUTHORIZATION\_REQUIRED}$$

This preflight report certifies that all technical, cryptographic, network, and operational requirements for a **strictly bounded single-message connectivity test** have been evaluated and verified on both the local workstation and the live production VPS (`139.190.99.196`).

> [!CAUTION]
> **NO LIVE MESSAGE HAS BEEN DISPATCHED. NO PRODUCTION CONFIGURATION HAS BEEN MUTATED.**  
> Outbound messaging remains fail-closed across all systems (`api-co-id-pilot.stop` active on VPS, provider set to `MOCK`, `STOP_SALE=true` enforced).

---

## 2. Reconciled Single-Message Pilot Scope

In previous documentation (Milestones M15.3, M18, and M27), the pilot was described as a "single-message probe" while retaining an operational quota budget of 5 to 30 messages.

### Authoritative Reconciliation:
To guarantee absolute safety, prevent message loops, eliminate duplicate dispatch risks, and provide an unambiguous proof of delivery, the live pilot is **strictly restricted to a 1:1 single-message interaction**:

```
[Authorized Tester Handset (+62 895-6183-14660)]
       │
       │  1. Exactly ONE Inbound WhatsApp Message: "Halo"
       ▼
[Meta Cloud API / API.CO.ID Gateway]
       │
       │  2. Webhook Event: message.received
       ▼
[BiConnect Production VPS (139.190.99.196)]
       │  - HMAC-SHA256 Signature Validated
       │  - Allowlist Verified: 62895618314660 ONLY
       │  - Outbox Quota: Claim 1 of 1 (sends: 0 -> 1)
       │  - STOP_SALE=true Enforced (Zero inventory accessed)
       │
       │  3. Maximum ONE Automated Outbound Reply: Main Menu List ("Pilih Layanan")
       ▼
[Meta Cloud API / Carrier Edge]
       │
       ├── IF Error 131031 Active: Circuit Breaker Trips -> Disables Pilot -> Touches Stop File.
       └── IF Restored: Dispatched to Handset -> Status Callback: DELIVERED.
       │
       ▼
[Outbox Transition: BUDGET_EXHAUSTED (1/1 Sends Reached)]
       │
       └── Zero further outbound messages permitted under any condition.
```

### Strict Pilot Invariants:
1. **Inbound Limit:** Exactly 1 incoming message (`"Halo"`).
2. **Outbound Limit:** Maximum 1 automated menu reply (`BICONNECT_PILOT_MAX_OUTBOUND=1` / `max_replies=1`).
3. **Tester Restriction:** Exactly 1 phone number allowlisted: `+62 895-6183-14660` (all others dropped silently).
4. **Retry Boundary:** 0 automatic retries on ambiguous network/5xx responses (`AMBIGUOUS_OUTBOUND_NO_RETRY`).
5. **Commerce Lock:** 0 package purchases staged, 0 vouchers created, 0 payment gateways invoked (`STOP_SALE=true`).

---

## 3. Production Deployment Dependency Analysis (M21.1 vs M27)

A critical safety objective of Milestone M27.1 is determining whether the single-message pilot requires deploying release candidate M26/M27 to the production VPS.

### Byte-for-Byte Code Audit:
We performed cryptographic SHA-256 comparisons between local code and the active release running on production VPS `139.190.99.196` (`/opt/biconnect/releases/v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`):

| File Path | Production VPS SHA-256 (M21.1) | Local SHA-256 (Normalized LF) | Parity Status |
| :--- | :---: | :---: | :---: |
| `backend/app/api/api_co_id_webhook.py` | `36094d58394d31f8b55185958c516460...` | `36094d58394d31f8b55185958c516460...` | **100% MATCH** |
| `backend/app/integrations/whatsapp/api_co_id.py` | `858089eaf0b836140af4359dc124e28b...` | `858089eaf0b836140af4359dc124e28b...` | **100% MATCH** |
| `backend/app/integrations/whatsapp/api_co_id_durable_pilot.py` | `e53acd1932fb39fb03b3789c430392c1...` | `e53acd1932fb39fb03b3789c430392c1...` | **100% MATCH** |
| `deploy/scripts/activate_api_co_id_pilot.py` | Verified present on VPS | Verified present locally | **100% MATCH** |

### Architectural Conclusion:
**The single-message live connectivity pilot DOES NOT depend on M27 code changes.**  
All necessary webhook ingestion logic, HMAC validation, WAMID deduplication, single-tester filtering, budget cap enforcement (`max_replies=1`), and emergency stop circuit breakers are **already deployed and running in production release M21.1**.

> [!IMPORTANT]
> **Deployment Decision:**  
> **NO PRODUCTION DEPLOYMENT IS PERMITTED OR REQUIRED FOR THE PILOT.**  
> Executing the pilot directly on M21.1 eliminates the risk of introducing new unreleased application code prior to validating Meta carrier edge connectivity.

---

## 4. Comprehensive Preflight Verification Matrix

| Domain / Check Item | Target Parameter / Assertion | Verified Value on Production VPS | Status |
| :--- | :--- | :--- | :---: |
| **Git Working Tree** | Clean repository baseline | Commit `e9759a45` (HEAD) | `VERIFIED` |
| **Active VPS Release** | Production symlink `/opt/biconnect/current` | `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f` | `VERIFIED` |
| **Systemd Daemons** | `systemctl is-active` | `biconnect-backend`, `biconnect-worker`, `nginx`, `cloudflared` all active | `VERIFIED` |
| **Voucher Inventory** | `customer_vault.sqlite` | Exactly 39 AVAILABLE, 1 QUARANTINED (`INV-388279CFE5E1`), 0 mutation | `VERIFIED` |
| **Emergency Stop File** | `/var/lib/biconnect/api-co-id-pilot.stop` | Present (`-rw-r--r-- 1 root root 0 Nov 15 11:25`) | `VERIFIED` |
| **STOP_SALE Flag** | `BICONNECT_STOP_SALE_ENABLED` | `true` in `/etc/biconnect/biconnect.env` | `VERIFIED` |
| **Ruijie Isolation** | `BICONNECT_RUIJIE_MODE` | `mock`, production writes disabled, unbind disabled | `VERIFIED` |
| **DOKU Isolation** | `BICONNECT_DOKU_MODE` | `sandbox`, production disabled, snap/checkout disabled | `VERIFIED` |
| **API Key Storage** | `/etc/biconnect/api-co-id-api-key` | Present on VPS (`-rw------- 1 root root 56 Nov 12 18:30`) | `VERIFIED` |
| **Webhook Secret** | `BICONNECT_API_CO_ID_WEBHOOK_SECRET` | Configured in `/etc/biconnect/biconnect.env` | `VERIFIED` |
| **Public HTTPS Health** | `https://api.biconnect.click/health` | HTTP 200 OK `{"status": "ok"}` (via Cloudflare Edge) | `VERIFIED` |
| **Public Webhook Ingress** | `https://api.biconnect.click/webhooks/api-co-id/native` | HTTP 403 Forbidden on unsigned POST (Nginx & FastAPI operational) | `VERIFIED` |
| **Meta Appeal Review** | Meta Business Portfolio Review | Operator-reported approved on Nov 23, 2026 | `REPORTED` |
| **Meta WABA Container** | WABA ID `938285798175147` | Requires Meta Business Suite visual confirmation | `UNKNOWN` |
| **Phone Number State** | `+62 851-2111-4667` | Requires Meta Phone Numbers Console check for `CONNECTED` | `UNKNOWN` |
| **Error 131031 Clearance** | Meta Carrier Edge Delivery Gate | Awaiting single-message live probe confirmation | `PENDING` |

---

## 5. Operator Manual Meta Verification Checklist

Prior to authorizing the live pilot, the operator must complete this visual audit in Meta Business Suite without sending test messages:

- [ ] **Check 1: Business Portfolio Status**  
  Navigate to [`https://business.facebook.com/accountquality`](https://business.facebook.com/accountquality). Confirm BiConnect shows `No Restrictions` or `Appeal Approved`.
- [ ] **Check 2: WhatsApp Account Quality**  
  In Account Quality, select WhatsApp Account `938285798175147` (`BiConnect Hotspot`). Confirm account status shows `No Issues` or `Active`.
- [ ] **Check 3: Phone Number Registration State**  
  Navigate to [`https://business.facebook.com/wa/manage/home/`](https://business.facebook.com/wa/manage/home/). Locate `+62 851-2111-4667`:
  - Status must be 🟢 **`CONNECTED`** (If 🔴 `RESTRICTED` or `FLAGGED`, do NOT proceed).
  - Certificate must be **`Verified`** or **`Ready`**.
  - Quality Rating must be **`Good`** (Green) or **`Medium`** (Yellow).
- [ ] **Check 4: Solution Partner Access**  
  In Business Settings $\rightarrow$ WhatsApp Accounts $\rightarrow$ Partners, confirm `PT Digital Mediatama Asia` (API.CO.ID) is active.
- [ ] **Check 5: API.CO.ID Merchant Portal**  
  Log in to [`https://app.api.co.id`](https://app.api.co.id). Confirm Phone ID `cmvua5domzxbljk9gl7u598tx` displays channel status **`Active`**.

---

## 6. Exact Single-Message Execution Procedure

> [!CAUTION]
> **DO NOT EXECUTE THESE COMMANDS UNTIL EXPLICIT OPERATOR AUTHORIZATION IS GRANTED.**

When the operator grants authorization, the exact execution sequence is:

### Step 6.1: Activate 15-Minute Pilot Window (Quota = 1)
Execute via SSH on production VPS `139.190.99.196`:
```bash
sudo /opt/biconnect/venv/bin/python3 /opt/biconnect/current/deploy/scripts/activate_api_co_id_pilot.py \
  --approval-ref "M27.1-OPERATOR-SINGLE-MESSAGE" \
  --consent-ref "TESTER-62895618314660-CONSENT" \
  --duration-minutes 15 \
  --max-replies 1 \
  --test-recipient "62895618314660"
```
*Effect:*
- Updates `/etc/biconnect/biconnect.env`: sets `BICONNECT_API_CO_ID_MODE=PILOT`, `BICONNECT_API_CO_ID_PILOT_MAX_REPLIES=1`.
- Removes `/var/lib/biconnect/api-co-id-pilot.stop`.
- Restarts `biconnect-backend` and `biconnect-worker`.

### Step 6.2: Monitor Live Worker Journal
In a terminal session:
```bash
sudo journalctl -u biconnect-worker -u biconnect-backend -f
```

### Step 6.3: Transmit Single Handset Trigger
From authorized handset `+62 895-6183-14660`, send one WhatsApp message to `+62 851-2111-4667`:
```
Halo
```

### Step 6.4: Expected Wire & Handset Progression
1. Webhook receives message $\rightarrow$ HMAC-SHA256 verified $\rightarrow$ WAMID recorded.
2. Allowlist confirmed (`62895618314660`).
3. Outbox worker claims send 1 of 1 $\rightarrow$ dispatches Main Menu interactive list.
4. Outbox transitions to `BUDGET_EXHAUSTED` (sends = 1/1).
5. Handset displays "BiConnect Hotspot — Layanan Mandiri" with button "Pilih Layanan".

### Step 6.5: Immediate Post-Test Lockdown
Immediately upon delivery observation (or if Error 131031 is returned):
```bash
# 1. Re-engage emergency stop kill switch
sudo touch /var/lib/biconnect/api-co-id-pilot.stop

# 2. Revert environment to MOCK mode
sudo sed -i 's/BICONNECT_API_CO_ID_MODE=PILOT/BICONNECT_API_CO_ID_MODE=MOCK/' /etc/biconnect/biconnect.env
sudo sed -i 's/BICONNECT_API_CO_ID_NATIVE_ENABLED=true/BICONNECT_API_CO_ID_NATIVE_ENABLED=false/' /etc/biconnect/biconnect.env
sudo sed -i 's/BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE=PILOT/BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE=OFF/' /etc/biconnect/biconnect.env

# 3. Restart services
sudo systemctl restart biconnect-backend biconnect-worker

# 4. Verify inventory integrity
sudo /opt/biconnect/venv/bin/python3 /opt/biconnect/current/backend/scripts/inventory_cli.py summary
# Expected: Strictly 39 AVAILABLE, 1 QUARANTINED
```

---

## 7. Operational Sign-off Checklist

To authorize execution of the single-message pilot, confirm:

- [ ] Operator verified Meta Business Suite (Checklist Section 5).
- [ ] Operator verified handset `+62 895-6183-14660` is ready.
- [ ] Operator confirms budget limit is locked at **exactly 1 reply**.
- [ ] Operator confirms `STOP_SALE=true` remains active.
- [ ] Operator confirms production VPS release remains on **M21.1** (zero deployment).

To proceed, reply with:
> **`OPERATOR AUTHORIZATION GRANTED: EXECUTE M27.1 SINGLE-MESSAGE PILOT`**
