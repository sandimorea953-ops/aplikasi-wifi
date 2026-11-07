# BICONNECT — DOKU SANDBOX PRACTICE & OPERATOR RUNBOOK

**Document Version:** 1.0.0-PROD  
**Target Audience:** QA Engineers, System Operators, Support Leads  
**Date:** 2026-11-07  
**Workspace:** `C:\Users\CYBORG\BiConnect`  

---

## 1. OBJECTIVE

This runbook provides complete, step-by-step instructions for testing and practicing BiConnect payment flows using the **DOKU Sandbox Simulator**.

---

## 2. PRACTICE SCENARIO 1: QRIS PAYMENT (2 GB VOUCHER — Rp6.000)

### Step 1: Customer Initiates Purchase in WhatsApp
1. In WhatsApp, customer texts: `"Halo"` or `"Menu"`.
2. Tap **Beli Voucher WiFi** (or send `"1"`).
3. Select **2 GB / 8 Jam (Rp6.000)** (`pkg_8JAM_2GB`).
4. Tap **Beli Sekarang** (`btn_buy_now`).
5. **System Verification:**
   - Observe that the interactive options present QRIS payment only.
   - Virtual Account options are omitted because the transaction nominal (Rp6.000) is below the Rp10.000 VA threshold.
6. Tap **Konfirmasi** (`btn_confirm_pay`) or select **QRIS**.
7. Bot displays:
   - Status: `MENUNGGU PEMBAYARAN`
   - Order ID: `ORD-XXXXXX`
   - Nominal: `Rp6.000`

### Step 2: Simulate Payment on DOKU Sandbox Simulator
1. Open DOKU Payment Simulator: `https://sandbox.doku.com/simulator` (or scan the simulated QR code).
2. Select **QRIS Payment Simulator**.
3. Enter Invoice Number: `INV-ORD-XXXXXX` (matching Order ID).
4. Enter Amount: `6000`.
5. Click **Pay / Settle Payment**.

### Step 3: Authoritative Verification & Voucher Issuance
1. DOKU dispatches signed notification to `POST /api/v1/payments/doku/notify`.
2. BiConnect verifies HMAC-SHA256 signature and nominal `Rp6.000`.
3. Order transitions to `PAID` and `FULFILLED`.
4. In WhatsApp, tap **Cek Status Bayar** (or bot auto-delivers voucher):
   - Message received: `🎉 PEMBAYARAN BERHASIL!`
   - Voucher code displayed: `VC-2GB-XXXX`
   - Login instructions to connect to `BiConnect Hotspot`.

---

## 3. PRACTICE SCENARIO 2: BRI VIRTUAL ACCOUNT (12 GB VOUCHER — Rp22.000)

### Step 1: Customer Selects BRIVA in WhatsApp
1. Text `"Menu"`, then select **12 GB / 3 Hari (Rp22.000)** (`pkg_3HARI_12GB`).
2. Tap **Beli Sekarang** (`btn_buy_now`).
3. Tap **Bayar BRI VA** (`btn_pay_briva`).
4. Bot responds with channel-specific BRIVA instructions:
   - Bank: `Bank BRI (BRIVA)`
   - Nomor BRIVA: `999XXXXXXXXXX` (13 digits: prefix `999` + customer phone suffix)
   - Atas Nama: `BiConnect Hotspot`
   - Nominal: `Rp22.000`
   - Petunjuk transfer via aplikasi BRImo / ATM BRI.

### Step 2: Simulate BRIVA Payment
1. Open DOKU VA Simulator: `https://sandbox.doku.com/simulator/va`.
2. Select Bank: **Bank Rakyat Indonesia (BRI)**.
3. Input Virtual Account Number: `999XXXXXXXXXX`.
4. Input Amount: `22000`.
5. Click **Process Payment**.

### Step 3: Webhook Verification
1. DOKU delivers SNAP VA notification to `POST /api/v1/payments/doku/snap-va/notify`.
2. BiConnect verifies symmetric HMAC-SHA512 signature.
3. Order transitions to `PAID`, voucher is allocated in `.private/customer_vault.sqlite`.
4. Customer receives official 12 GB voucher code.

---

## 4. PRACTICE SCENARIO 3: BJB VIRTUAL ACCOUNT (25 GB VOUCHER — Rp40.000)

### Step 1: Customer Selects BJB VA in WhatsApp
1. Text `"Menu"`, select **25 GB / 7 Hari (Rp40.000)** (`pkg_7HARI_25GB`).
2. Tap **Beli Sekarang**, then tap **Bayar BJB VA** (`btn_pay_bjbva`).
3. Bot responds with bjb VA instructions:
   - Nomor VA: `888XXXXXXXXXX` (13 digits: prefix `888` + customer phone suffix)
   - Nominal: `Rp40.000`
   - Petunjuk transfer via aplikasi bjb DIGI / ATM BJB.

### Step 2: Simulate Payment & Verify Delivery
1. In simulator, select **Bank BJB**, input VA number and exact nominal `40000`.
2. Confirm payment.
3. BiConnect processes SNAP callback and issues 25 GB voucher code.

---

## 5. PRACTICE SCENARIO 4: NEGATIVE TEST — NOMINAL TAMPERING / UNDERPAYMENT

### Objective: Prove System Resists Underpayment Attacks
1. Customer stages a 50 GB voucher order (Nominal: **Rp65.000**).
2. Malicious user or simulated webhook attempts to send callback with amount **Rp50.000**.
3. **Observed System Reaction:**
   - Webhook processor calculates `amount_paid != order.price_idr` (50000 != 65000).
   - System logs: `SECURITY ALERT: Amount mismatch for order ORD-XXXX! Expected Rp65000, received Rp50000`.
   - Order status updated to `OrderStatus.FULFILLMENT_MISMATCH`.
   - Payment status set to `PaymentStatus.FAILED`.
   - Webhook returns `HTTP 409 Conflict`.
   - **Zero voucher code is issued.**

---

## 6. PRACTICE SCENARIO 5: NEGATIVE TEST — FORGED SIGNATURE

### Objective: Prove Rejection of Unauthenticated Callbacks
1. Attacker sends forged HTTP POST to `/api/v1/payments/doku/notify` with fake signature header:
   `Signature: HMACSHA256=FAKE_FORGED_SIGNATURE`
2. **Observed System Reaction:**
   - System computes authoritative HMAC-SHA256 digest using secret key.
   - `hmac.compare_digest` fails.
   - System logs: `REJECTED: Invalid DOKU Checkout HMAC-SHA256 signature`.
   - Endpoint returns `HTTP 403 Forbidden`.
   - Order remains strictly `UNPAID`.
