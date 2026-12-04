# BICONNECT — FINAL OPERATOR APPROVAL CHECKLIST & SIGN-OFF GATES

**Document ID:** BICONNECT-CHECKLIST-OPS-001  
**Target Release:** Controlled Real-World UAT (1-Voucher Pilot)  
**System Status:** `READY_FOR_OPERATOR_CONTROLLED_UAT`  
**Security Level:** Operator Execution Authority  

---

## 1. PURPOSE & MANDATORY SIGN-OFF POLICY

Before executing any real-money payment or live Ruijie voucher allocation, the System Operator must physically inspect, verify, and check off each of the 5 gates below.

If any gate cannot be verified, the test must remain in **UAT-A (Sandbox Simulation)** mode.

---

## 2. THE 5 OPERATIONAL GATES

```mermaid
flowchart LR
    G1["GATE 1: Real Voucher Export"] --> G2["GATE 2: Tester Allowlist"]
    G2 --> G3["GATE 3: DOKU Production KYC"]
    G3 --> G4["GATE 4: DNS & Cloudflare Tunnel"]
    G4 --> G5["GATE 5: Ruijie Hardware Online"]
    G5 --> GO{"GO / NO-GO<br/>DECISION"}
```

---

### GATE 1: RUIJIE REAL VOUCHER INGESTION GATE
*Objective: Guarantee that exactly 1 valid, unused voucher is available in the local encrypted vault.*

- [ ] **1.1 Voucher Export:** Operator logged into Ruijie Cloud Web Console (`Group: 8141116`) and exported 1 test voucher for profile `1HARI_5GB`.
- [ ] **1.2 Status Verification:** Confirmed on Ruijie Console that the exported voucher is in `UNUSED` status with 0 bytes used and no bound MAC address.
- [ ] **1.3 Preflight Validation:** Ran CLI preflight and verified clean exit:
  ```powershell
  backend\.venv\Scripts\python.exe backend/scripts/inventory_cli.py --environment production preflight --file scratch/pilot_voucher_1hari_5gb.csv
  ```
- [ ] **1.4 Encrypted Ingestion:** Imported voucher into local inventory with operator audit signature:
  ```powershell
  backend\.venv\Scripts\python.exe backend/scripts/inventory_cli.py --environment production import --file scratch/pilot_voucher_1hari_5gb.csv --operator "[OPERATOR_NAME]"
  ```
- [ ] **1.5 Inventory Audit:** Confirmed `1HARI_5GB` displays `Available: 1`, `Allocated: 0`, `Redeemed: 0`.

*Gate 1 Verification Signature:*  
Operator Name: _____________________ Date: _______________ Status: [ ] PASS / [ ] FAIL

---

### GATE 2: TESTER WHATSAPP ALLOWLIST & SESSION GATE
*Objective: Prevent unintended public interaction and ensure WhatsApp connection stability.*

- [ ] **2.1 Read-Only Session Check:** Verified API.CO.ID session status without re-pairing QR:
  ```text
  GET https://chat.api.co.id/api/v1/public/session/status
  Response: HTTP 200, session: biconnect_prod, provider_connected: True
  ```
- [ ] **2.2 Dedicated Tester Number:** Confirmed test phone number is allowlisted:
  - Phone: `62895618314660` (or designated operator phone).
- [ ] **2.3 Confinement Lock:** Confirmed that messages from non-allowlisted numbers receive safe maintenance responses and cannot initiate orders during the pilot.

*Gate 2 Verification Signature:*  
Operator Name: _____________________ Date: _______________ Status: [ ] PASS / [ ] FAIL

---

### GATE 3: DOKU PRODUCTION GATEWAY & MERCHANT KYC GATE
*Objective: Validate live payment acceptance capability with real money.*

- [ ] **3.1 Merchant KYC Approval:** Confirmed DOKU production merchant account is active and verified on DOKU Back Office.
- [ ] **3.2 Production Credentials:** Confirmed `.private/doku_api.env` contains genuine production Client ID and Secret Key.
- [ ] **3.3 Explicit Production Switch:** Confirmed operator explicitly passes `DOKU_MODE=production` for the pilot run (sandbox remains the fail-closed default in code).
- [ ] **3.4 Authorized Transaction Amount:** Confirmed pilot transaction amount is set to exactly **Rp11.000** (Indonesian Rupiah) matching canonical package `1HARI_5GB`.

*Gate 3 Verification Signature:*  
Operator Name: _____________________ Date: _______________ Status: [ ] PASS / [ ] FAIL

---

### GATE 4: PUBLIC DOMAIN, DNS & TUNNEL GATE
*Objective: Guarantee secure webhook delivery without exposing local ports.*

- [ ] **4.1 Cloudflare Named Tunnel:** Tunnel `biconnect-prod` active and forwarding HTTPS traffic to port `8792`.
- [ ] **4.2 DNS Resolution:** Verified `api.biconnect.click` resolves to Cloudflare edge IPs:
  ```powershell
  Resolve-DnsName -Name api.biconnect.click
  ```
- [ ] **4.3 TLS 1.3 Termination:** Confirmed valid SSL/TLS certificate on `https://api.biconnect.click`.
- [ ] **4.4 Webhook Endpoint Reachability:** Confirmed DOKU notification URL `https://api.biconnect.click/api/v1/payments/doku/notify` returns expected signature challenge.

*Gate 4 Verification Signature:*  
Operator Name: _____________________ Date: _______________ Status: [ ] PASS / [ ] FAIL

---

### GATE 5: RUIJIE HARDWARE & CAPTIVE PORTAL GATE
*Objective: Ensure physical hotspot equipment is operational for captive portal login.*

- [ ] **5.1 Hardware Status:** Ruijie Reyee EG310GH-P-E gateway powered on, WAN link active, LAN link connected to Access Point.
- [ ] **5.2 SSID Broadcast:** SSID `BiConnect-WiFi` is broadcasting and visible to mobile devices.
- [ ] **5.3 Captive Portal Redirection:** Connecting to SSID automatically triggers HTTP redirect to Ruijie portal login page.
- [ ] **5.4 Speed & Quota Profile:** Confirmed gateway has profile `1HARI_5GB` configured with 5 Mbps speed limit, 5,120 MB data quota, and 24 hours (1,440 min) expiration.

*Gate 5 Verification Signature:*  
Operator Name: _____________________ Date: _______________ Status: [ ] PASS / [ ] FAIL

---

## 3. FORMAL GO / NO-GO OPERATIONAL DECISION

```text
================================================================================
PILOT AUTHORIZATION SIGN-OFF:

[ ] GO    - All 5 Gates PASSED. Proceed with Controlled UAT-B (1-Voucher Pilot).
[ ] NO-GO - One or more Gates FAILED. Keep system in UAT-A (Sandbox Simulation).

Lead Operator Signature  : ____________________________________
Date & Timestamp (WIB)   : ____________________________________
Authorized Test Phone    : ____________________________________
Authorized Voucher Code  : ____________________________________
Approved Payment Amount  : Rp 11.000
================================================================================
```
