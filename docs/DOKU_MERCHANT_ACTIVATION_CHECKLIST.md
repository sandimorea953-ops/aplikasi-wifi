# BICONNECT — DOKU LIVE MERCHANT ACTIVATION & GO-LIVE CHECKLIST

**Document Version:** 1.0.0-PROD  
**Target Audience:** Merchant Account Manager, DevOps Lead, Compliance Officer  
**Date:** 2026-11-07  
**Workspace:** `C:\Users\CYBORG\BiConnect`  

---

## 1. OVERVIEW & TRANSITION GATEWAY

This checklist governs the formal transition of BiConnect from the **DOKU Sandbox** (`https://api-sandbox.doku.com`) to the **Live Production Environment** (`https://api.doku.com`). Every checkpoint must be signed off prior to enabling real money transactions.

---

## 2. PRE-ACTIVATION CHECKLIST

### Phase 1: Legal & Merchant Onboarding (KYC)
- [ ] DOKU Merchant Agreement signed by authorized company representative.
- [ ] Company registration documents submitted:
  - [ ] NIB (Nomor Induk Berusaha) & OSS License
  - [ ] NPWP Perusahaan
  - [ ] Akta Pendirian & Perubahan Terakhir
  - [ ] KTP & NPWP Direktur Utama
  - [ ] Rekening Koran Bank atas nama Badan Usaha (matching settlement account).
- [ ] Business model approval obtained for Hotspot Internet Voucher vending.
- [ ] Settlement bank account verified for automated disbursements.

### Phase 2: Technical & Security Hardening
- [ ] **HTTPS / TLS 1.3 Enforcement:** All webhook endpoints run exclusively over valid, trusted SSL/TLS certificates (no self-signed certs).
- [ ] **Production Keys Generated:**
  - [ ] Production RSA-2048 private key generated in secure vault: `.private/doku_snap_live_private.key` (permission `0600`).
  - [ ] Corresponding public key uploaded to DOKU Production Dashboard.
- [ ] **Secret Management:** Production `DOKU_CHECKOUT_SECRET_KEY` and `DOKU_SNAP_CLIENT_SECRET` injected via environment secrets, never committed to Git.
- [ ] **Replay & DoS Protection:** Webhook request payload size capped at 64 KB (`read_bounded_body`).
- [ ] **Timing-Safe Verifications:** `hmac.compare_digest` verified on all HMAC-SHA256 and HMAC-SHA512 comparisons.
- [ ] **Exact Nominal Validation:** Automated rejection of mismatched amounts (`HTTP 409 Conflict`) verified active.
- [ ] **Strict Production Gate:** Verify `allow_simulated_payment` is completely disabled when `ENVIRONMENT=production`.

### Phase 3: DOKU Production Portal Configuration
- [ ] Log in to DOKU Production Dashboard (`https://dashboard.doku.com`).
- [ ] Register Notification URLs:
  - **Checkout / QRIS Webhook:** `https://hotspot.biconnect.id/api/v1/payments/doku/notify`
  - **SNAP Virtual Account Webhook:** `https://hotspot.biconnect.id/api/v1/payments/doku/snap-va/notify`
- [ ] Register Redirect / Finish URL: `https://hotspot.biconnect.id/portal`
- [ ] Configure IP Whitelisting (if enforced by DOKU policy).
- [ ] Ensure payment channels are active:
  - [ ] QRIS (Static & Dynamic)
  - [ ] Bank BRI Virtual Account (BRIVA)
  - [ ] Bank BJB Virtual Account (bjb VA)

### Phase 4: Production Switchover (Cutover Day)
- [ ] Update production `.env`:
  ```ini
  ENVIRONMENT=production
  BICONNECT_ENVIRONMENT=production
  DEBUG=false
  DOKU_MODE=production
  DOKU_SANDBOX_BASE_URL=https://api.doku.com
  DOKU_CHECKOUT_CLIENT_ID=PROD_MERCHANT_ID
  DOKU_CHECKOUT_SECRET_KEY=PROD_SECRET_KEY
  DOKU_SNAP_CLIENT_ID=PROD_SNAP_PARTNER_ID
  DOKU_SNAP_CLIENT_SECRET=PROD_SNAP_HMAC_SECRET
  DOKU_SNAP_PRIVATE_KEY_PATH=.private/doku_snap_live_private.key
  DOKU_MOCK_ENABLED=false
  ```
- [ ] Restart FastAPI Uvicorn service:
  ```powershell
  # Windows service restart or task restart
  Restart-Service biconnect-api
  ```
- [ ] Verify health check endpoint: `GET /health` returns `200 OK`.

### Phase 5: Real-Money Pilot Transaction Verification (Smoke Test)
- [ ] Execute real-money transaction #1:
  - Package: 2 GB / 8 Jam (Rp6.000).
  - Method: QRIS.
  - Payment: Scan using live mobile banking (e.g. BCA/BRImo/GoPay) for Rp6.000.
  - Verification:
    - [ ] Webhook successfully logged in `.private/api_co_id_live_audit.jsonl`.
    - [ ] Order in `.private/customer_vault.sqlite` marked `PAID`.
    - [ ] Voucher code delivered to WhatsApp.
    - [ ] Voucher code successfully logs into Ruijie Hotspot Portal.
    - [ ] Settlement appears in DOKU Production Dashboard.
- [ ] Execute real-money transaction #2:
  - Package: 12 GB / 3 Hari (Rp22.000).
  - Method: BRI Virtual Account (BRIVA).
  - Payment: Transfer Rp22.000 via live BRImo.
  - Verification:
    - [ ] Instant callback verified via SNAP HMAC-SHA512.
    - [ ] Order fulfilled and voucher issued.

---

## 3. INCIDENT RESPONSE & EMERGENCY ROLLBACK

If unexpected errors occur during live processing:

1. **Temporary Channel Suspension:**
   To suspend Virtual Account channels while keeping QRIS active, update `.env`:
   ```ini
   DOKU_BRI_VA_ENABLED=false
   DOKU_BJB_VA_ENABLED=false
   ```
2. **Emergency Maintenance Notice:**
   To redirect customers to CS:
   ```ini
   DOKU_CHECKOUT_ENABLED=false
   ```
3. **Audit Log Inspection:**
   Inspect live callback logs for cryptographic errors or discrepancies:
   ```powershell
   Get-Content -Path .private/api_co_id_live_audit.jsonl -Tail 50
   ```
