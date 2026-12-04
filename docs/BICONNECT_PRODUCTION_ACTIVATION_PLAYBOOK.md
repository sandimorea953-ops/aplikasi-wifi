# BICONNECT — PRODUCTION LIVE ACTIVATION PLAYBOOK
## Operational Runbook: Transition from Production Safe-Mode to Full Public Launch

---

## 1. Executive Activation Overview

BiConnect is currently deployed and running in **Production Mock Safe-Mode** on the production VPS (`139.190.99.196`):
- Release: `v2026.11.19-m15.5-20261119T040306Z-f8fb279e88`
- Rollback Release: `v2026.11.15-m15.4-20261115T111935Z-1c0e8090b3`
- All services active (`biconnect-backend`, `biconnect-worker`, `nginx`, `cloudflared`).
- Full software, database, and infrastructure readiness verified (1,240 automated test cases PASS; 222 skips).
- **Public traffic and financial operations are safely gated** by:
  - `BICONNECT_STOP_SALE_ENABLED=true`
  - `BICONNECT_API_CO_ID_MODE=MOCK`
  - `BICONNECT_RUIJIE_MODE=mock`
  - `BICONNECT_DOKU_MODE=sandbox`
  - Emergency stop file: `/var/lib/biconnect/api-co-id-pilot.stop`

This playbook provides the step-by-step procedure for the human operator to resolve external third-party blockers and transition the system into live operation.

---

## 2. External Provider Resolution Procedures

```mermaid
flowchart TD
    subgraph OperatorActions [Human Operator Action Items]
        A[BLK-01: Meta WABA Review\nError 131031]
        B[BLK-02: Ruijie Cloud Credentials\nClient ID & Secret]
        C[BLK-03: DOKU Production Onboarding\nLive Merchant ID & Secret]
        D[BLK-04: API.CO.ID Key Rotation\nFresh Production Key]
    end

    subgraph StagedActivation [Controlled Staged Activation]
        T1[Stage 1: Internal Pilot\n1 Tester Handset]
        T2[Stage 2: Payment Sandbox Drill\n1 Real Sandbox QRIS]
        T3[Stage 3: Ruijie Hardware Sync\n1 Test Voucher Provisioned]
        T4[Stage 4: Public Launch\nStop-Sale Disabled]
    end

    A --> T1
    D --> T1
    B --> T3
    C --> T2
    T1 & T2 & T3 --> T4
```

### 2.1 BLK-01: Meta WABA Error 131031 (Business Account Locked)
- **Problem:** Meta Cloud API returned Error 131031 on outbound message dispatch.
- **Operator Action Steps:**
  1. Log in to [Meta Business Support Home](https://business.facebook.com/business-support-home/).
  2. Select WABA ID: `938285798175147` (Display Name: `BiConnect Hotspot`, Number: `+62 851-2111-4667`).
  3. Review the restriction reason (typically: Business verification required or Two-Factor Authentication enforcement on admin accounts).
  4. Complete business document upload or security compliance check.
  5. Click **Request Review**. Meta review typically resolves in 24–48 hours.
  6. Once approved, the WABA status changes from `RESTRICTED` to `CONNECTED`.

### 2.2 BLK-02: Ruijie Cloud Open API Credentials
- **Problem:** Ruijie Open API returned Code 5 (`Invalid Client`).
- **Operator Action Steps:**
  1. Log in to [Ruijie Cloud Portal](https://cloud-as.ruijienetworks.com).
  2. Navigate to: **Organization** -> **Integrations & Open API**.
  3. Generate a new API Application:
     - Name: `BiConnect Production Gateway`
     - Permissions: `Voucher Management`, `User & Device Telemetry`, `Kick Offline`.
  4. Copy `client_id` and `client_secret`.
  5. Store securely in `/opt/biconnect/shared/.private/ruijie_credentials.json` with permissions `0600 biconnect:biconnect`.

### 2.3 BLK-03: DOKU Production Merchant Onboarding
- **Problem:** Current integration uses Sandbox (`BRN-0263-1794073426178`).
- **Operator Action Steps:**
  1. Complete merchant KYB verification in DOKU Merchant Dashboard.
  2. Obtain Production `Client-Id` and `Shared Secret Key`.
  3. Set notification webhook URL in DOKU Dashboard to:
     `https://api.biconnect.click/payments/doku/notifications`
  4. Ensure QRIS payment method is activated.

### 2.4 BLK-04: API.CO.ID Master Key Rotation
- **Operator Action Steps:**
  1. Log in to API.CO.ID dashboard.
  2. Generate new API Key.
  3. Set permanent webhook callback to:
     `https://api.biconnect.click/webhooks/api-co-id/native`
  4. Execute secret installation script: `deploy/scripts/install_api_co_id_key.ps1`.

---

## 3. Staged Live Transition Runbook

### Stage 1: Single-Tester WhatsApp Pilot Activation
1. **Operator Authorization:** Ensure approval reference and consent reference are documented.
2. **Deactivate Emergency Stop for Pilot:**
   ```bash
   sudo python3 /opt/biconnect/current/deploy/scripts/activate_api_co_id_pilot.py \
       --approval-ref "M15.4-PILOT-AUTH" \
       --consent-ref "OPERATOR-CONSENT-4660" \
       --tester-phone "62895618314660" \
       --duration-minutes 30 \
       --max-replies 10
   ```
3. **Tester Verification:**
   - Send `Halo` from handset `628956***4660`.
   - Verify native interactive menu appears on handset.
   - Select Menu `1` (Beli Voucher).
   - Confirm outbox status updates to `DELIVERED` in database.

### Stage 2: Payment Gateway Transition
1. Update `/etc/biconnect/biconnect.env`:
   ```ini
   BICONNECT_DOKU_MODE=production
   BICONNECT_DOKU_CLIENT_ID=<PRODUCTION_CLIENT_ID>
   BICONNECT_DOKU_SECRET_KEY=<PRODUCTION_SECRET_KEY>
   BICONNECT_DOKU_CHECKOUT_ENABLED=true
   BICONNECT_DOKU_PRODUCTION_ENABLED=true
   ```
2. Restart backend:
   ```bash
   sudo systemctl restart biconnect-backend
   ```
3. Perform test transaction: Buy Rp 6.000 voucher with live banking app; verify QRIS settlement and instant voucher delivery.

### Stage 3: Ruijie Live Mode Activation
1. Update `/etc/biconnect/biconnect.env`:
   ```ini
   BICONNECT_RUIJIE_MODE=live
   ```
2. Restart backend and worker:
   ```bash
   sudo systemctl restart biconnect-backend biconnect-worker
   ```
3. Verify test voucher creation directly in Ruijie Cloud Console.

### Stage 4: Public Launch (Stop-Sale Disabled)
1. Switch sales gate in `/etc/biconnect/biconnect.env`:
   ```ini
   BICONNECT_STOP_SALE_ENABLED=false
   BICONNECT_API_CO_ID_MODE=LIVE
   BICONNECT_API_CO_ID_OUTBOUND_LIMIT_MODE=NORMAL
   ```
2. Remove emergency stop file:
   ```bash
   sudo rm -f /var/lib/biconnect/api-co-id-pilot.stop
   ```
3. Restart all services:
   ```bash
   sudo systemctl restart biconnect-backend biconnect-worker nginx
   ```
4. Verify `/health` and `/ready` return HTTP 200.
5. System is now **100% LIVE**!

---

## 4. Emergency Abort & Instant Rollback

If any unexpected error occurs during live operation:
1. **Instant Stop (1 Second):**
   ```bash
   sudo touch /var/lib/biconnect/api-co-id-pilot.stop
   ```
   Immediately halts all outbound WhatsApp broadcasts and blocks webhooks.
2. **Revert Configuration:**
   ```bash
   sudo cp /var/backups/biconnect/config/biconnect.env.pre-m15.4-deploy.bak /etc/biconnect/biconnect.env
   sudo systemctl restart biconnect-backend biconnect-worker
   ```
3. **Atomic Software Rollback (if code issue):**
   ```bash
   sudo /opt/biconnect/current/deploy/scripts/rollback.sh
   ```
