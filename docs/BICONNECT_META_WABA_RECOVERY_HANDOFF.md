# BICONNECT — META WABA RECOVERY & VERIFICATION HANDOFF REPORT
## Operational Protocol, Diagnostic Verification & Operator Runbook for Restored WhatsApp Capabilities

**Document ID:** `DOC-BICONNECT-META-WABA-RECOVERY-01`  
**Milestone:** M26 Master Final Execution  
**Date:** 2026-11-24  
**Author:** Principal Software Architect, WhatsApp Platform Lead & SRE  
**Status:** `META_WABA_RECOVERY_READY_FOR_VALIDATION`  
**Target Release:** Consolidated Candidate `v2026.11.24-m26-20261124T055101Z-047e40bac5`  
**Production VPS:** `139.190.99.196` (Baseline Release M21.1 / Commit `8b91e02`)  

---

## 1. Executive Summary & Context

### Operator-Reported Event:
On November 23, 2026, the BiConnect system operator reported that Meta Platforms approved the business appeal regarding the BiConnect WhatsApp Business Portfolio.

### Engineering & Reliability Position:
While the operator-reported business appeal approval is a critical milestone toward unblocking official customer communications, **engineering and SRE protocols strictly classify this status as operator-reported, pending authoritative zero-outbound verification**. 

A Meta Business Account approval does not automatically guarantee that the associated WhatsApp Business Account (WABA) or its specific E.164 phone number has transitioned from restricted/locked (`ERROR 131031`) to an active, registered messaging state (`CONNECTED`).

```mermaid
flowchart TD
    subgraph Meta Platforms Layer
        A["Meta Business Account (Portfolio)\n[Appeal Approved by Meta 2026-11-23]"] --> B{"WABA Status\n(WABA ID: 938285798175147)"}
        B -->|Check Status| C["Account Quality: Good / Restricted?"]
        C --> D{"Phone Number State\n(+62 851-2111-4667)"}
        D -->|If Restricted (131031)| E["Outbound Blocked at Meta Edge\n(Error 131031)"]
        D -->|If Connected / Active| F["Two-Way Cloud API Operational\n(Messaging Tier 250/1k)"]
    end

    subgraph BiConnect Verification Boundary
        G["Zero-Outbound Diagnostic Checks\n(Read-Only Meta Graph / Cloud API)"] --> B
        H["Operator Web UI Inspection\n(business.facebook.com)"] --> C
        I["Fail-Closed Safety Guard\n(STOP_SALE=true, pilot.stop)"] -.-> E
    end
```

---

## 2. Infrastructure Identity & Account Topology

The table below documents the authoritative identifiers governing BiConnect WhatsApp communications:

| Parameter | Authoritative Configuration Value | Verification Source |
| :--- | :--- | :--- |
| **Meta WABA ID** | `938285798175147` | Meta Business Manager / API.CO.ID Integration |
| **Sender Display Number** | `+62 851-2111-4667` (E.164: `6285121114667`) | Telkomsel / By.U SIM registration |
| **Meta Phone Number ID** | `632034683334775` | Meta Graph API Cloud Endpoints |
| **Provider Phone ID** | `cmvua5domzxbljk9gl7u598tx` | API.CO.ID Partner Gateway |
| **Partner Solution Provider**| API.CO.ID (PT Digital Mediatama Asia) | Cloud API Embedded Signup Partner |
| **Registered Display Name** | `BiConnect Hotspot` | WABA Certificate / Display Registration |
| **Authorized Operator Handset** | `+62 895-6183-14660` (E.164: `62895618314660`) | Whitelisted Tester Handset |

---

## 3. Disambiguation: Portfolio Approval vs. WABA Phone Number Messaging

Meta maintains a multi-tiered hierarchy of permissions and restrictions. An approval at one tier does not immediately propagate to or unlock subordinate tiers:

```
+--------------------------------------------------------------+
| 1. Meta Business Account / Portfolio Level                  |
|    - Verified business identity                              |
|    - [OPERATOR-REPORTED: APPROVED on Nov 23, 2026]           |
+--------------------------------------------------------------+
                               |
                               v
+--------------------------------------------------------------+
| 2. WhatsApp Business Account (WABA: 938285798175147)          |
|    - Policy compliance & payment method                      |
|    - Status must be 'APPROVED' or 'ACTIVE' (Not Disabled)   |
+--------------------------------------------------------------+
                               |
                               v
+--------------------------------------------------------------+
| 3. Phone Number Level (+62 851-2111-4667 / 632034683334775)   |
|    - Certificate status, Quality Rating (GREEN / YELLOW / RED)|
|    - Restriction state (Must be 'CONNECTED', NOT 'RESTRICTED')|
|    - Historical Blocker: Meta Error 131031                   |
+--------------------------------------------------------------+
```

### Critical Distinction:
1. **Business Portfolio Approval:** Confirms legal business legitimacy and organizational identity.
2. **WABA Status:** Governs whether Meta Cloud API will accept routing requests for the WABA container.
3. **Phone Number Messaging Status:** Governs whether Meta's carrier edge will deliver packets to and from handsets. **Error 131031 is specifically a Phone Number Level lock**.

---

## 4. Meta Error 131031 Diagnostic Protocol

Meta Error 131031 manifests when an outbound dispatch is submitted via the Cloud API:
> `"Error 131031: Akun WhatsApp Business Anda dikunci karena melanggar kebijakan"`

### Diagnostic Verification Steps (Zero-Outbound, Non-Intrusive):

#### Step 4.1: Operator Web Inspection (Meta Business Suite)
The authorized operator must log into Meta Business Suite and execute the following checks without sending any test messages:
1. Navigate to: `https://business.facebook.com/wa/manage/home/`
2. Select Portfolio: `BiConnect` / WABA `938285798175147`.
3. Select **Account Quality**:
   - Verify whether any active restrictions, policy violations, or pending appeals remain listed.
   - Status must display: `No Restrictions` or `Good Quality`.
4. Select **Phone Numbers**:
   - Locate number `+62 851-2111-4667`.
   - Inspect **Status** column:
     - 🔴 `RESTRICTED` or `FLAGGED`: Still locked under Error 131031. Do not initiate messaging.
     - 🟡 `PENDING`: Provisioning in progress. Wait for Meta replication.
     - 🟢 `CONNECTED`: Unlocked and ready for single-message pilot verification.
   - Inspect **Certificate** status: Must display `Verified` or `Certificate Available`.

#### Step 4.2: Partner Gateway Inspection (API.CO.ID Dashboard)
1. Log into the API.CO.ID merchant portal: `https://app.api.co.id`
2. Navigate to **WhatsApp Integration** $\rightarrow$ **Channel Management**.
3. Locate Phone ID `cmvua5domzxbljk9gl7u598tx`.
4. Inspect Channel Status:
   - Must show `Active` / `Online`.
   - Webhook URL must be configured to: `https://api.biconnect.click/api/v1/public/whatsapp/webhook`.
   - Verify webhook HMAC signature secret matches production vault configuration.

---

## 5. Zero-Outbound Preflight Safety Rules

To protect account reputation and avoid automated spam penalties during recovery, BiConnect enforces the following mandatory safety rules:

1. **Rule 1 — Zero Unsolicited Live Messages:**  
   Under no circumstances may automated scripts, cron jobs, or mass notifications be triggered against customer phone numbers.
2. **Rule 2 — Single Allowlisted Tester Number Only:**  
   Live testing is strictly restricted to authorized tester `+62 895-6183-14660`. Inbound messages from any other number must receive safe fallback responses or be ignored without outbound triggers.
3. **Rule 3 — Inbound-First Trigger Protocol:**  
   All outbound traffic must be reactive to an explicit inbound message sent from the tester handset. Never initiate an unsolicited template push during recovery verification.
4. **Rule 4 — Hardware & Financial Isolation:**  
   `STOP_SALE=true` remains enforced. Ruijie live write actions remain disabled. Payment links remain synthetic or sandboxed.
5. **Rule 5 — Fail-Closed Emergency Halt:**  
   If an outbound message returns HTTP 4xx or Meta Error 131031, the outbox worker must immediately trip its circuit breaker, write `/var/lib/biconnect/api-co-id-pilot.stop`, and cease all transmission attempts.

---

## 6. Authoritative Operator Verification Runbook

Follow these sequential steps to transition from engineering readiness to live pilot validation:

```
[Phase A: Meta & Provider Portal Checks]
       |
       v
[Status = CONNECTED & Good Quality?]
  ├── NO  --> Do NOT proceed. Follow Meta appeal escalation (Section 7).
  └── YES --> Proceed to Phase B.
       |
       v
[Phase B: Production VPS Preparation]
  ├── Verify release candidate M26 is deployed.
  ├── Verify emergency stop file is in place.
  └── Allowlist tester handset +62 895-6183-14660.
       |
       v
[Phase C: Authorized Live Pilot Execution]
  └── Follow docs/BICONNECT_API_CO_ID_LIVE_PILOT_PLAN.md (WA01 -> WA10).
```

### Step-by-Step Operator Action Checklist:
- [ ] Log in to `https://business.facebook.com/wa/manage/home/`.
- [ ] Confirm Business Account Appeal shows status: `Approved`.
- [ ] Confirm Phone Number `+62 851-2111-4667` displays status: `CONNECTED`.
- [ ] Confirm API.CO.ID channel status displays: `Active`.
- [ ] Review and approve the controlled single-message pilot plan in [`BICONNECT_API_CO_ID_LIVE_PILOT_PLAN.md`](file:///c:/Users/CYBORG/BiConnect/docs/BICONNECT_API_CO_ID_LIVE_PILOT_PLAN.md).
- [ ] Issue formal operator execution authorization.

---

## 7. Escalation Path (If Error 131031 Persists)

If Meta Business Suite shows the portfolio is approved but the phone number remains `RESTRICTED` (Error 131031):
1. **Open Direct Ticket with API.CO.ID Support:**
   - Partner Support Email: `support@api.co.id`
   - Subject: `BiConnect WABA 938285798175147 - Phone Number Restriction Sync Post-Appeal`
   - Body template:
     ```
     Halo Tim Support API.CO.ID,
     
     Akun Meta Business Portfolio BiConnect telah disetujui bandingnya per 23 November 2026.
     Namun nomor WhatsApp +62 851-2111-4667 (Phone ID: cmvua5domzxbljk9gl7u598tx / Meta ID: 632034683334775)
     masih mengalami restriksi Error 131031 pada Cloud API edge.
     
     Mohon bantuannya untuk melakukan sinkronisasi status (re-fetch certificate & refresh status) 
     pada backend BSP API.CO.ID ke Meta Cloud API.
     
     Terima kasih,
     BiConnect DevOps & Operations Team
     ```
2. **Submit Direct Meta Developer Support Ticket:**
   - Navigate to Meta Developer Support: `https://developers.facebook.com/support/`
   - Reference WABA ID `938285798175147` and Phone Number ID `632034683334775`.
   - Attach screenshot of approved business appeal.
