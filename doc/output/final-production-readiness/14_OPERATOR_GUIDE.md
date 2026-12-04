# 14. Operator Quick-Start & Acceptance Guide

## 1. Starting the BiConnect Server

### Step 1: Open Terminal in Workspace
```powershell
cd C:\Users\CYBORG\BiConnect
```

### Step 2: Start the Isolated Backend Listener
```powershell
backend\.venv\Scripts\python.exe backend/scripts/run_doku_uvicorn_isolated.py
```
*Port 8792 will be listening on `127.0.0.1:8792`.*

### Step 3: Start the Cloudflare Tunnel
In a second terminal window:
```powershell
backend\.venv\Scripts\python.exe backend/scripts/run_doku_webhook_server.py --port 8792 --run-seconds 86400
```
*Note the generated public HTTPS URL (e.g. `https://then-purple-cas-cholesterol.trycloudflare.com`).*

---

## 2. Configuring Webhooks

### 2.1 API.CO.ID Dashboard
1. Log in to [chat.api.co.id](https://chat.api.co.id).
2. Go to: **Settings -> Webhooks**.
3. Set Webhook URL to:
   `https://<YOUR_TUNNEL_DOMAIN>/webhooks/api-co-id/native`
4. Set Signing Secret: (Ensure it matches `API_CO_ID_WEBHOOK_SECRET` in `.env`).
5. Click **Save / Verify**.

### 2.2 DOKU Merchant Dashboard (Sandbox)
1. Log in to [sandbox.doku.com](https://sandbox.doku.com).
2. Go to: **Integration -> Notification URL**.
3. Set Payment Notification URL to:
   `https://<YOUR_TUNNEL_DOMAIN>/api/v1/payments/doku/notify`
4. Click **Save**.

---

## 3. End-to-End Customer Purchase Simulation (Step-by-Step)
1. Open WhatsApp on the test mobile phone (`62895618314660`).
2. Send message: `Menu`.
   - Bot replies with native List Menu of 8 services.
3. Select **Beli Voucher WiFi**.
   - Bot displays 8 internet packages.
4. Select **5 GB / 1 Hari** (or **2 GB / 8 Jam**).
   - Bot displays package details.
5. Click **Beli Sekarang**.
   - Bot displays order confirmation view.
6. Click **Konfirmasi**.
   - Bot generates official DOKU invoice (e.g. `ORD-SBX-20261108-...`) and displays the official DOKU Checkout URL / VA number.
7. Open the DOKU Simulator in a browser:
   - For BRI VA: Open DOKU BRI VA Simulator, enter VA number, click Pay.
   - For QRIS: Open DOKU QRIS Simulator, enter amount, simulate scan.
8. Return to WhatsApp and click **Cek Status Bayar** (or wait for the automatic webhook callback).
9. Bot delivers voucher:
   `✅ *PEMBAYARAN BERHASIL — VOUCHER MOCK (SANDBOX)*`
   - Voucher code: `VC-...`
   - Quota: `5 GB`
   - Masa berlaku: Expiration in WIB.
10. Click **Cek Kuota** to verify remaining quota.
11. Send `Menu` -> Select **Riwayat Pembelian** to confirm transaction is listed as `[SANDBOX] LUNAS`.
