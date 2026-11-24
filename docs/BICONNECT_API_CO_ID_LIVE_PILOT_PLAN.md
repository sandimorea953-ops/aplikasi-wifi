# BICONNECT — CONTROLLED API.CO.ID LIVE WHATSAPP PILOT PLAN
## Single-Message Verification, Circuit Breakers & Post-Recovery Production Protocol

**Document ID:** `DOC-BICONNECT-API-CO-ID-PILOT-01`  
**Milestone:** M26 Master Final Execution  
**Date:** 2026-11-24  
**Author:** Principal Software Architect, WhatsApp Platform Lead & Security Engineer  
**Status:** `PILOT_STAGED_OPERATOR_AUTHORIZATION_PENDING`  
**Target Environment:** Production VPS `139.190.99.196`  
**Target Release:** Consolidated Candidate `v2026.11.24-m26-20261124T055101Z-047e40bac5`  

---

## 1. Executive Summary & Purpose

This plan defines the strictly bounded operational protocol for executing a controlled live pilot over the API.CO.ID WhatsApp Cloud API once Meta account recovery is verified.

The primary objective is to validate real two-way packet exchange, interactive message rendering on a physical handset, and webhook delivery status transitions under production conditions, **with absolute protection against inventory depletion, financial charges, and unauthorized customer messaging**.

```mermaid
sequenceDiagram
    autonumber
    actor Tester as Authorized Operator Handset<br>(+62 895-6183-14660)
    participant Meta as Meta Cloud API Edge
    participant APICo as API.CO.ID Gateway
    participant Ingress as Nginx / Webhook Controller<br>(api.biconnect.click)
    participant Core as BiConnect Router & FSM
    participant Safety as Pilot Circuit Breaker & Safety Gate

    Tester->>Meta: Inbound Message ("Halo")
    Meta->>APICo: Route to BSP
    APICo->>Ingress: POST /api/v1/public/whatsapp/webhook (HMAC signed)
    Ingress->>Core: Ingest & WAMID Dedup
    Core->>Safety: Check Sender Allowlist & Quota
    Note over Safety: Sender == 62895618314660<br>Budget: 1 of 5 max replies<br>Stop File: ABSENT
    Safety-->>Core: Allow Single Outbound Response
    Core->>APICo: POST /api/v1/public/messages/send (Interactive Menu)
    APICo->>Meta: Deliver to Handset
    Meta->>Tester: Display "BiConnect Hotspot" Main Menu
    Meta-->>APICo-->>Ingress: Webhook Status: "sent" -> "delivered" -> "read"
```

---

## 2. Strict Operational Boundaries & Safety Constraints

Execution is subject to the following non-negotiable safety rules:

1. **Rule 1 — Single Allowlisted Tester Only:**  
   The pilot only permits communication with the authorized operator handset:
   - **Allowed Phone:** `+62 895-6183-14660` (E.164: `62895618314660`).
   - Any message from any other phone number is dropped without processing or queuing.
2. **Rule 2 — Hard Quota Limits:**  
   - **Initial Probe:** Exactly 1 single inbound trigger $\rightarrow$ 1 outbound response.
   - **Full Interaction Budget:** Maximum 5 outbound responses within a 15-minute test window.
   - Once quota reaches 5, the outbox worker immediately transitions to `BUDGET_EXHAUSTED` and halts.
3. **Rule 3 — Zero Production Inventory Mutation:**  
   - All 39 `AVAILABLE` production vouchers and 1 `QUARANTINED` voucher (`INV-388279CFE5E1`) in `/var/lib/biconnect/customer_vault.sqlite` are locked.
   - `STOP_SALE=true` remains enforced. Selecting a purchase option returns a polite maintenance notification and issues zero vouchers.
4. **Rule 4 — Hardware Isolation (Ruijie Read-Only):**  
   - Zero write commands or unbind requests will be dispatched to Ruijie Cloud.
5. **Rule 5 — Instant Emergency Stop File:**  
   - Presence of `/var/lib/biconnect/api-co-id-pilot.stop` instantly halts all outbound dispatch worker tasks with zero latency.

---

## 3. Pilot Test Matrix (Scenarios PL01 through PL05)

| Scenario ID | Test Phase | Action / Tester Input | Expected Inbound / Outbound Wire Behavior | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **PL01** | **Single-Message Health Probe** | Handset sends: `"Halo"` | Webhook ingests HMAC payload $\rightarrow$ Router validates allowlist $\rightarrow$ Outbox queues interactive list $\rightarrow$ Dispatcher sends Menu. | Handset displays "Pilih Layanan" menu; Outbox status moves to `DELIVERED`. |
| **PL02** | **Interactive List Rendering** | Tester clicks "Pilih Layanan" $\rightarrow$ selects `menu_faq` | Webhook receives `interactive.list_reply.id = "menu_faq"` $\rightarrow$ Router formats FAQ text and quick actions. | Handset renders FAQ text and WiFi portal link (`http://10.10.10.1`); zero UI artifacts. |
| **PL03** | **Package Catalog Display** | Tester selects `menu_buy` | Webhook receives `interactive.list_reply.id = "menu_buy"` $\rightarrow$ Router returns 10 BOT packages catalog. | Exactly 10 packages listed with correct canonical pricing (e.g., BOT 80GB = Rp 80.000). |
| **PL04** | **Fail-Closed STOP-SALE Rejection** | Tester selects `pkg_bot_1hari_5gb` | Router evaluates `STOP_SALE=true` $\rightarrow$ returns maintenance message $\rightarrow$ zero order staged. | Bot replies: *"Mohon maaf, pembelian voucher WiFi saat ini sedang pemeliharaan."* Zero inventory touched. |
| **PL05** | **Emergency Stop Circuit Breaker** | Operator executes `touch /var/lib/biconnect/api-co-id-pilot.stop` $\rightarrow$ Tester sends `"Tes"` | Webhook returns HTTP 200 $\rightarrow$ Outbox worker detects stop file $\rightarrow$ blocks dispatch. | Zero outbound message sent; log outputs `EMERGENCY_STOP_TRIGGERED`. |

---

## 4. Preflight & Execution Runbook

### Step 4.1: Preflight Verification Checklist (Local / Staging)
Before touching the production VPS:
- [x] Release candidate `v2026.11.24-m26-20261124T053404Z-047e40bac5` built and verified (SHA-256: `fe90ccac549074440232de3d82ea63585327fd5f2ea08f4509ff634f258f57d0`).
- [x] Full test regression passed: 1,255 tests (1,032 passed, 223 skipped, 0 failed, 0 errors).
- [x] Operator verified Meta Business Suite shows Phone Number status: `CONNECTED`.
- [x] Operator verified API.CO.ID portal channel status: `Active`.

### Step 4.2: Production VPS Execution (Requires Explicit Operator Authorization)
When authorized by the operator, the deployment engineer executes:

```bash
# 1. SSH into Production VPS
ssh biconnectadmin@139.190.99.196

# 2. Confirm current release and baseline inventory
/opt/biconnect/scripts/inventory_cli.py summary
# Expected: 39 AVAILABLE, 1 QUARANTINED (INV-388279CFE5E1)

# 3. Create emergency stop file prior to configuration
sudo touch /var/lib/biconnect/api-co-id-pilot.stop

# 4. Configure pilot environment variables in /etc/biconnect/biconnect.env
# Ensure:
# BICONNECT_WHATSAPP_PROVIDER=api_co_id
# BICONNECT_PILOT_ALLOWLIST=62895618314660
# BICONNECT_PILOT_MAX_OUTBOUND=5
# BICONNECT_STOP_SALE=true

# 5. Remove emergency stop file to open the 15-minute test window
sudo rm /var/lib/biconnect/api-co-id-pilot.stop

# 6. Handset sends "Halo" -> Monitor outbox logs
sudo journalctl -u biconnect-worker -f
```

### Step 4.3: Immediate Rollback & Post-Test Quarantine
Upon completion of the 5 test scenarios, or immediately if any anomaly occurs:
```bash
# Re-engage emergency stop
sudo touch /var/lib/biconnect/api-co-id-pilot.stop

# Revert WhatsApp provider to MOCK
sudo sed -i 's/BICONNECT_WHATSAPP_PROVIDER=api_co_id/BICONNECT_WHATSAPP_PROVIDER=mock/' /etc/biconnect/biconnect.env

# Restart services
sudo systemctl restart biconnect-backend biconnect-worker

# Verify inventory integrity
/opt/biconnect/scripts/inventory_cli.py summary
# Expected: Exactly 39 AVAILABLE, 1 QUARANTINED
```

---

## 5. Rollback & Troubleshooting Matrix

| Symptom / Event | Root Cause | Immediate Action |
| :--- | :--- | :--- |
| **Meta Error 131031 in logs** | Phone number restriction not fully lifted by Meta edge | Touch `api-co-id-pilot.stop`. Revert provider to `MOCK`. Escalate via BSP ticket. |
| **HTTP 401 Unauthorized from API.CO.ID** | Invalid API key or expired signature token | Verify credentials against encrypted vault; do not retry repeatedly. |
| **Inbound message not received by webhook** | Webhook URL mismatch or Cloudflare Access block | Check Nginx access logs `/var/log/nginx/biconnect_access.log`; verify bypass rule for `/api/v1/public/whatsapp/webhook`. |
| **Unexpected non-tester inbound traffic** | Public user message received | Safe: Router drops message immediately because sender $\neq$ `62895618314660`. |
| **Any voucher state change** | Unintended inventory transaction | Immediately abort pilot: touch `api-co-id-pilot.stop`. Inspect SQLite transaction logs. |

---

## 6. Pilot Completion Sign-off Criteria

The live pilot shall be declared successful when:
1. Physical handset `+62 895-6183-14660` renders the interactive menu and answers within 3.0 seconds.
2. The outbox log records exact state transitions: `PENDING` $\rightarrow$ `ACCEPTED` $\rightarrow$ `DELIVERED` $\rightarrow$ `READ`.
3. Exactly $\le 5$ outbound messages were dispatched.
4. `inventory_cli.py summary` confirms exactly 39 `AVAILABLE` and 1 `QUARANTINED` vouchers remain unchanged.
5. The system fail-closed stop mechanism is verified by touching `api-co-id-pilot.stop`.
