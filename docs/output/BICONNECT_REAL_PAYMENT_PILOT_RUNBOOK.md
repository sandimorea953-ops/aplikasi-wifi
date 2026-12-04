# BICONNECT — REAL PAYMENT PILOT RUNBOOK (UAT-B)

**Document ID:** BICONNECT-RUNBOOK-UAT-B-001  
**Target Environment:** DOKU Production & Ruijie Cloud Physical Hardware  
**Scope:** **Single Controlled Transaction (1 Real Voucher Pilot)**  
**Target Package:** `1HARI_5GB`  
**Official Real Payment Amount:** **Rp11.000** (Indonesian Rupiah)  
**Security Classification:** Strict Operator Supervised Execution  

---

## 1. PRE-CONDITIONS & SAFETY GATES BEFORE RUNNING UAT-B

> [!CAUTION]
> **DO NOT PROCEED WITH UAT-B** unless all 5 safety gates in [`BICONNECT_FINAL_OPERATOR_APPROVAL_CHECKLIST.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_FINAL_OPERATOR_APPROVAL_CHECKLIST.md) have been formally signed off by the system operator.

### Mandatory Pre-requisites:
1. **Operator Approval:** Formal authorization for spending exactly Rp11.000 of real money.
2. **One Pre-Exported Real Voucher:** 1 unused `1HARI_5GB` voucher exported from Ruijie Cloud Web Console.
3. **Tester WhatsApp Allowlist:** Only 1 designated phone number authorized (e.g. `62895618314660`).
4. **Physical Gateway Ready:** Ruijie Reyee EG310GH-P-E powered on, connected to WAN, broadcasting SSID `BiConnect-WiFi`.
5. **DOKU Production Active:** Operator KYC approved on DOKU Back Office and production credentials available in `.private/doku_api.env`.

---

## 2. ARCHITECTURE OF UAT-B (REAL-WORLD PILOT)

```mermaid
sequenceDiagram
    autonumber
    actor OP as Authorized Tester (62895618314660)
    participant BOT as BiConnect Bot Service
    participant DOKU as DOKU Production Gateway
    participant INV as Local Encrypted Vault (AES-256)
    participant GW as Ruijie EG310GH-P-E Gateway

    Note over OP,GW: FASE 1: TRANSAKSI WHATSAPP & PEMBAYARAN NYATA
    OP->>BOT: Kirim "Menu"
    BOT-->>OP: Balas Katalog 8 Paket WiFi
    OP->>BOT: Pilih Paket "1HARI_5GB" (Rp11.000)
    BOT->>DOKU: Request Live Dynamic QRIS (Amount: 11000)
    DOKU-->>BOT: Live Invoice INV-ORD-PRD-... & QRIS String
    BOT-->>OP: Kirim Gambar QRIS & Detail Tagihan Rp11.000
    OP->>DOKU: Scan QRIS via Mobile Banking (Bayar Rp11.000 Nyata)
    DOKU->>BOT: Live Webhook Payment SUCCESS (HMAC-SHA256 Verified)
    
    Note over BOT,INV: FASE 2: ALOKASI VOUCHER ASLI DARI INVENTORY
    BOT->>INV: Alokasikan 1 voucher asli paket 1HARI_5GB
    INV-->>BOT: Voucher terdekripsi (Username / Password)
    BOT-->>OP: Kirim Kredensial Hotspot & Panduan Login

    Note over OP,GW: FASE 3: UJI FISIK CAPTIVE PORTAL HOTSPOT
    OP->>GW: Hubungkan Smartphone ke SSID "BiConnect-WiFi"
    GW-->>OP: Redirect ke Captive Portal Ruijie
    OP->>GW: Masukkan Kode Voucher
    GW->>GW: Validasi Kuota 5GB & Durasi 24 Jam
    GW-->>OP: Akses Internet Aktif (5 Mbps)
    
    Note over OP,DOKU: FASE 4: AUDIT REKONSILIASI KEUANGAN
    OP->>BOT: Kirim "Riwayat" / "Status"
    BOT-->>OP: Tampilkan Kuota Aktif & Riwayat Terbayar
    OP->>DOKU: Cek Settlement pada DOKU Back Office
```

---

## 3. STEP-BY-STEP OPERATOR EXECUTION PROTOCOL

### Phase 1: Real Voucher Import (Preflight & Ingestion)
1. Operator exports 1 voucher for package `1HARI_5GB` from Ruijie Cloud Console (`Group: 8141116`).
2. Save the CSV file to `scratch/pilot_voucher_1hari_5gb.csv`.
3. Run preflight check:
   ```powershell
   backend\.venv\Scripts\python.exe backend/scripts/inventory_cli.py --environment production preflight --file scratch/pilot_voucher_1hari_5gb.csv
   ```
   *Verify:* Output indicates `Valid: 1, Errors: 0, Package: 1HARI_5GB`.
4. Import and encrypt the voucher into the production inventory:
   ```powershell
   backend\.venv\Scripts\python.exe backend/scripts/inventory_cli.py --environment production import --file scratch/pilot_voucher_1hari_5gb.csv --operator "OPERATOR_PILOT"
   ```
5. Confirm inventory shows `Avail: 1`:
   ```powershell
   backend\.venv\Scripts\python.exe backend/scripts/inventory_cli.py --environment production summary
   ```

---

### Phase 2: Start Production Services in Controlled Mode
1. Ensure Cloudflare Named Tunnel is connected:
   ```powershell
   cloudflared tunnel run biconnect-prod
   ```
2. Start the backend service with production flags and tester allowlist:
   ```powershell
   $env:DOKU_MODE="production"
   $env:TESTER_ALLOWLIST="62895618314660"
   backend\.venv\Scripts\python.exe backend/scripts/run_production_pilot.py
   ```

---

### Phase 3: Execute Real Customer Purchase
1. From allowlisted phone (`62895618314660`), send WhatsApp message: `Menu`.
2. Bot replies with the official WiFi catalog.
3. Reply with package code: `1HARI_5GB`.
4. Bot generates invoice `INV-ORD-PRD-...` for **Rp11.000** with dynamic QRIS.
5. Open mobile banking or e-wallet (BCA, Mandiri, GoPay, OVO, Dana, etc.).
6. Scan QRIS and complete payment of exactly **Rp11.000**.
7. Within 3-5 seconds of payment, bot receives DOKU webhook and replies:
   ```text
   PEMBAYARAN DITERIMA! (Rp11.000)
   Invoice: INV-ORD-PRD-XXXXX
   Paket: 1 Hari (5 GB)
   Kode Voucher: [VOUCHER_CODE]
   
   Silakan hubungkan perangkat Anda ke WiFi 'BiConnect-WiFi' dan masukkan kode di atas.
   ```

---

### Phase 4: Physical Hotspot Captive Portal Login
1. On the test smartphone, open Wi-Fi settings and connect to `BiConnect-WiFi`.
2. The browser automatically opens the Ruijie Captive Portal.
3. Enter the voucher code received from WhatsApp.
4. Click **Login** / **Connect**.
5. **Verify Internet Access:**
   - Open a speed test (e.g. `fast.com` or `speedtest.net`).
   - Confirm download/upload speed adheres to the 5 Mbps profile limit.
   - Confirm internet browsing functions normally.
6. **Verify Cloud Telemetry:**
   - Log in to Ruijie Cloud Web Console (`https://cloud.ruijie.com`).
   - Navigate to `Monitoring -> Online Clients`.
   - Verify test phone MAC address appears with status `Authorized` and profile `1HARI_5GB`.

---

### Phase 5: Financial Settlement & Outbox Audit
1. In WhatsApp, send: `Status`.
   - Verify bot reports active voucher, 5 GB quota, and 24 hours expiry.
2. In WhatsApp, send: `Riwayat`.
   - Verify transaction `INV-ORD-PRD-...` is listed as `PAID` with amount `Rp11.000`.
3. In DOKU Merchant Back Office (`https://bo.doku.com`):
   - Locate the transaction under `Transactions -> Settlement`.
   - Confirm gross amount is `IDR 11.000`.
   - Confirm transaction status is `SUCCESS`.
   - Note net settlement amount after MDR fee.

---

## 4. INCIDENT CONTINGENCY & ROLLBACK SOP

### Scenario A: Payment Succeeded but Voucher Delivery Failed
If DOKU payment succeeds but no voucher is delivered (e.g. inventory empty):
1. The system automatically places the order in `PAID_AWAITING_STOCK`.
2. An alert notification is queued in the admin outbox.
3. Operator can either:
   - Ingest an additional voucher to auto-fulfill:
     ```powershell
     backend\.venv\Scripts\python.exe backend/scripts/inventory_cli.py --environment production import --file scratch/emergency_voucher.csv
     ```
   - Or initiate a formal 6-phase refund via the refund procedure:
     ```powershell
     backend\.venv\Scripts\python.exe -c "
     from app.services.voucher_fulfillment import VoucherFulfillmentService
     # Execute refund through hardened state machine
     "
     ```

### Scenario B: Emergency Stop-Sale Procedure
To immediately suspend sales if hardware anomalies occur:
```powershell
backend\.venv\Scripts\python.exe backend/scripts/admin_stock_command.py --stop-sale "Operator Emergency Pause"
```
*Effect:* WhatsApp bot immediately replies to all purchase requests:
> *"Layanan pembelian paket WiFi saat ini sedang dalam pemeliharaan terjadwal. Silakan hubungi layanan bantuan atau coba kembali beberapa saat lagi."*
