# BICONNECT M27 — CONTROLLED LIVE MESSAGE PILOT APPROVAL MANIFEST
## Single-Message Verification, Circuit Breakers, Financial Controls & Formal Operator Sign-off

**Document ID:** `DOC-BICONNECT-M27-PILOT-APPROVAL-01`  
**Milestone:** M27 — Meta & API.CO.ID WhatsApp Recovery  
**Date:** 2026-11-24  
**Author:** Principal WhatsApp Business Platform Engineer, Security Engineer & SRE  
**Target Environment:** Production VPS `139.190.99.196`  
**Target Recipient:** Operator Personal Handset `+62 895-6183-14660` (E.164: `62895618314660`)  
**Target Sender:** BiConnect Hotspot `+62 851-2111-4667` (E.164: `6285121114667`)  
**WABA Identifier:** `938285798175147`  
**Operational Status:** `PILOT_STAGED_OPERATOR_AUTHORIZATION_PENDING`  

---

## 1. Executive Summary & Purpose

This manifest governs the execution of **one controlled single-message live probe** through the existing API.CO.ID integration to definitively confirm whether Meta has lifted the phone-level messaging restriction (Error 131031) following the approved business portfolio appeal.

> [!CAUTION]
> **NO LIVE OUTBOUND MESSAGE HAS BEEN TRANSMITTED.**  
> Outbound dispatching remains completely disabled across all environments. The pilot sequence described herein is staged and requires explicit operator sign-off on the approval checklist in Section 5.

```mermaid
sequenceDiagram
    autonumber
    actor Operator as Operator Handset<br>(+62 895-6183-14660)
    participant Meta as Meta Cloud API Edge
    participant APICo as API.CO.ID BSP Gateway
    participant VPS as BiConnect VPS Ingress<br>(api.biconnect.click)
    participant Core as FSM Router & Outbox
    participant Stop as Kill Switch / Safety Gate

    Note over Operator,Stop: Phase A: Preflight Checklist & Approval (Section 5)
    Operator->>Meta: Inbound SMS/WhatsApp ("Halo")
    Meta->>APICo: Route inbound event
    APICo->>VPS: POST /webhooks/api-co-id/native (HMAC Signed)
    VPS->>Core: Validate Allowlist (62895618314660 only)
    Core->>Stop: Check /var/lib/biconnect/api-co-id-pilot.stop
    Stop-->>Core: Stop file absent -> Proceed
    Core->>APICo: POST /messages/send (Main Menu List)
    APICo->>Meta: Forward to carrier edge
    alt Error 131031 Active at Edge
        Meta-->>APICo-->>VPS: Asynchronous Delivery Failure (Code 131031)
        VPS->>Stop: Touch api-co-id-pilot.stop (Circuit Breaker Tripped)
    else Messaging Restriction Lifted
        Meta->>Operator: Native List Displayed on Handset
        Meta-->>APICo-->>VPS: Status callbacks: sent -> delivered -> read
    end
```

---

## 2. Non-Negotiable Safety Boundaries & Preconditions

Before the live test can be executed, the following non-negotiable safety conditions must be maintained:

1. **Strict Recipient Allowlist:**
   - **Allowed Phone:** Exactly `62895618314660` (`+62 895-6183-14660`).
   - Any message arriving from any other number is dropped by the router without processing, queuing, or outbound response.
2. **Inbound-First Trigger Protocol:**
   - The pilot begins exclusively when the operator's physical handset initiates the conversation by sending `"Halo"`.
   - Never initiate an outbound push template. The customer-initiated message opens a 24-hour customer service window under Meta policies.
3. **Hard Message Quota & Time Window:**
   - **Initial Probe:** Exactly 1 incoming message $\rightarrow$ exactly 1 outbound menu reply.
   - **Total Budget:** Maximum 5 replies within a 15-minute test window.
   - Upon reaching 5 messages or 15 minutes, the outbox worker immediately transitions to `BUDGET_EXHAUSTED` and halts.
4. **Zero Production Inventory Mutation:**
   - `STOP_SALE=true` remains enforced throughout the pilot.
   - If the tester attempts to select a package, the bot returns a maintenance message. Zero vouchers are reserved, issued, or unquarantined.
5. **Instant Emergency Stop Kill Switch:**
   - Touching `/var/lib/biconnect/api-co-id-pilot.stop` immediately suspends all outbound message dispatching across the system.
6. **No Premature Release Deployment:**
   - Release candidate M26 is NOT deployed during this phase. The VPS remains on baseline release M21.1.

---

## 3. Financial Cost & Risk Assessment

| Parameter | Impact Assessment | Controls & Mitigations |
| :--- | :--- | :--- |
| **Meta Platform Messaging Fees** | IDR 0.00 (Free) | Meta provides 1,000 free user-initiated service conversations per WABA per month. The pilot consumes exactly 1 service conversation. |
| **API.CO.ID Routing Fees** | ~IDR 300 – 400 | Billed against existing merchant credit on API.CO.ID. Zero unexpected charges. |
| **Customer Financial Risk** | IDR 0.00 | Payment gateway integrations are disabled or sandboxed. No payment URLs generated. |
| **Inventory Depletion Risk** | 0 vouchers | Database writes to voucher inventory remain locked (`STOP_SALE=true`). |
| **Spam / Account Reputation Risk**| Negligible | Inbound-initiated interaction with authorized operator handset. No unsolicited broadcasts. |

---

## 4. Controlled Execution Runbook

When authorized by the operator, follow these exact procedural steps:

### Step 4.1: Production VPS Pre-Flight Setup
```bash
# 1. SSH into Production VPS
ssh biconnectadmin@139.190.99.196

# 2. Confirm current release and baseline inventory
/opt/biconnect/scripts/inventory_cli.py summary
# Expected: 39 AVAILABLE, 1 QUARANTINED (INV-388279CFE5E1)

# 3. Create emergency stop file prior to configuration
sudo touch /var/lib/biconnect/api-co-id-pilot.stop

# 4. Verify environment configuration in /etc/biconnect/biconnect.env
# Ensure:
# BICONNECT_WHATSAPP_PROVIDER=api_co_id
# BICONNECT_PILOT_ALLOWLIST=62895618314660
# BICONNECT_PILOT_MAX_OUTBOUND=5
# BICONNECT_STOP_SALE=true

# 5. Open live worker log tail
sudo journalctl -u biconnect-worker -f
```

### Step 4.2: Open Pilot Window & Transmit Probe
```bash
# 6. Remove emergency stop file to enable the 15-minute test window
sudo rm /var/lib/biconnect/api-co-id-pilot.stop

# 7. Operator sends WhatsApp message from +62 895-6183-14660 to +62 851-2111-4667:
# Message Text: "Halo"

# 8. Observe log output:
# Expected: INBOUND_MESSAGE_PROCESSING -> FSM_ROUTER_RESULT -> OUTBOUND_DISPATCH -> HTTP 200 ACCEPTED
```

### Step 4.3: Post-Test Lockdown & Reversion
Immediately upon observing handset delivery, or if any error occurs:
```bash
# 9. Re-engage emergency stop immediately
sudo touch /var/lib/biconnect/api-co-id-pilot.stop

# 10. Revert provider to MOCK
sudo sed -i 's/BICONNECT_WHATSAPP_PROVIDER=api_co_id/BICONNECT_WHATSAPP_PROVIDER=mock/' /etc/biconnect/biconnect.env

# 11. Restart services
sudo systemctl restart biconnect-backend biconnect-worker

# 12. Verify inventory integrity
/opt/biconnect/scripts/inventory_cli.py summary
# Expected: Exactly 39 AVAILABLE, 1 QUARANTINED
```

---

## 5. Formal Operator Approval Sign-off Checklist

To authorize execution of the controlled live message probe, the system operator must review and confirm each prerequisite:

- [ ] **Item 1:** Meta Business Suite (`business.facebook.com/accountquality`) confirms Business Portfolio review approved.
- [ ] **Item 2:** Meta Phone Numbers Console confirms `+62 851-2111-4667` displays status: `CONNECTED`.
- [ ] **Item 3:** API.CO.ID merchant portal confirms channel `cmvua5domzxbljk9gl7u598tx` displays status: `Active`.
- [ ] **Item 4:** Physical handset `+62 895-6183-14660` is in the operator's possession with active network connectivity.
- [ ] **Item 5:** Operator authorizes sending exactly 1 incoming greeting (`"Halo"`) to initiate the test sequence.
- [ ] **Item 6:** Operator approves fail-closed commercial boundary (`STOP_SALE=true`, 0 voucher sales).

### Operator Sign-off Action:
To trigger execution, respond to the engineering console with:
> **`OPERATOR AUTHORIZATION GRANTED: EXECUTE M27 CONTROLLED LIVE WHATSAPP PILOT`**
