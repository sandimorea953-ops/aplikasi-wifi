# 12. OPERATOR QUICK START GUIDE — BICONNECT

**Date:** 2026-11-08  
**Target:** System Operator / QA Tester  
**Purpose:** Step-by-step instructions to run and test BiConnect WhatsApp voucher sales end-to-end.

---

## 1. Current Live Infrastructure Details

- **Active Tunnel Base URL:**  
  `https://lightning-certainly-worlds-live.trycloudflare.com`
- **Active WhatsApp Webhook URL:**  
  `https://lightning-certainly-worlds-live.trycloudflare.com/webhooks/api-co-id/native`
- **Active DOKU Notification URL:**  
  `https://lightning-certainly-worlds-live.trycloudflare.com/api/v1/payments/doku/notify`
- **Authorized WhatsApp Tester Phone:**  
  `62895618314660`
- **BiConnect Bot Sender Phone:**  
  `6285121114667`

---

## 2. Immediate Operator Action: Register Webhooks

### A. Update WhatsApp Webhook in API.CO.ID Dashboard
1. Open browser and log in to **API.CO.ID** (`https://app.api.co.id` / `https://chat.api.co.id`).
2. Go to **WhatsApp** → **Webhooks**.
3. Select webhook ID **`cmvxo1zx2t39jjk9geiifegm2`**.
4. Update the Webhook URL to:
   ```
   https://lightning-certainly-worlds-live.trycloudflare.com/webhooks/api-co-id/native
   ```
5. Events: ensure **`message.received`** is enabled.
6. Click **Simpan**.

### B. Update Notification URL in DOKU Sandbox Dashboard
1. Open browser and log in to **DOKU Sandbox Merchant** (`https://sandbox.doku.com`).
2. Go to **Settings / Integration** → **Notification URL**.
3. Update the Notification URL to:
   ```
   https://lightning-certainly-worlds-live.trycloudflare.com/api/v1/payments/doku/notify
   ```
4. Click **Simpan / Save**.

---

## 3. End-to-End Testing Procedure (WhatsApp Mobile Phone)

### Step 1: Open WhatsApp Chat
From the registered tester phone (`62895618314660`), send a message to the bot number (`6285121114667`):
> **Kirim:** `Menu`

### Step 2: Choose Service & Package
1. Bot replies with the **Menu Utama Layanan WiFi** (Interactive List).
2. Tap **Beli Voucher WiFi**.
3. Bot displays the catalog of **8 Paket Internet**.
4. Select a package (e.g., **5 GB / 1 Hari — Rp11.000**).
5. Bot displays package details.
6. Tap **Beli Sekarang**.

### Step 3: Confirm Order (Verify Payment Security)
1. Bot displays the invoice summary (`ORD-SBX-...`).
2. Tap **Konfirmasi**.
3. **VERIFY SECURITY BEHAVIOR:**
   - Bot displays **⏳ Status: Menunggu Pembayaran** with DOKU payment link.
   - **BOT DOES NOT ISSUE A VOUCHER AT THIS STAGE.** (Voucher count is 0).

### Step 4: Complete Sandbox Payment
1. Open the DOKU payment link provided by the bot in your browser.
2. Select payment method: **Virtual Account** (e.g. Bank BRI).
3. Note the Virtual Account number displayed on screen.
4. Go to DOKU Sandbox Dashboard → **Settings / Tools** → **Simulator**.
5. Select **Virtual Account** → enter the VA number → click **Simulate**.
6. The simulator will display **PAYMENT SUCCESS**.

### Step 5: Receive Voucher
- DOKU automatically dispatches the verified webhook to BiConnect.
- Alternatively, tap the **Cek Status** button on WhatsApp:
  BiConnect immediately checks status with DOKU, confirms the payment, marks the order **PAID**, and sends the official **VOUCHER MOCK** to your WhatsApp chat!
- You can now tap **Cek Kuota** on WhatsApp to view the remaining quota and expiration date.
