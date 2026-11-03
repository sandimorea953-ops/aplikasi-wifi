# BICONNECT — PANDUAN PENGUJIAN LIVE PILOT (LIVE PILOT RUNBOOK)

**Versi:** 1.0  
**Tanggal:** 2026-11-02  
**Target Pengguna:** Operator Sistem, QA Engineer, DevOps Engineer  
**Tujuan:** Menjalankan sesi pengujian inbound webhook API.CO.ID secara aman, terkontrol, dan terisolasi tanpa risiko pengiriman pesan massal atau pelanggaran data.

---

## 1. PRASYARAT DAN CHECKLIST KESELAMATAN

Sebelum memulai satu sesi pilot, operator wajib memastikan seluruh poin di bawah terpenuhi:

- [ ] **Izin Penguji (Tester Consent):** Nomor penguji telah memberikan izin eksplisit tertulis untuk menerima/mengirim pesan uji hari ini. Nomor tester terdaftar di `.env` (`BICONNECT_API_CO_ID_TEST_RECIPIENT`).
- [ ] **Nomor Bisnis Terdaftar:** Nomor WhatsApp Bisnis adalah `085121114667` (`BICONNECT_API_CO_ID_SENDER_E164`).
- [ ] **Mode Ruijie Aman:** Nilai `ruijie_mode` bernilai `mock` dan `ruijie_production_enabled` bernilai `false`.
- [ ] **Webhook CRM Nonaktif:** Webhook pada portal API.CO.ID berstatus Disabled sebelum sesi dimulai.
- [ ] **Port 8792 Bebas:** Port 8792 tidak sedang digunakan oleh proses lain.
- [ ] **Batas Waktu Sesi:** Satu sesi pilot dibatasi maksimal 18 menit 20 detik (1.100 detik) atau maksimal 10 sampel webhook.

---

## 2. LANGKAH-LANGKAH OPERASIONAL

### LANGKAH 1 — Pra-Pemeriksaan Sistem (Preflight Verification)
Buka terminal PowerShell di direktori `C:\Users\CYBORG\BiConnect`, lalu jalankan:

```powershell
& "backend\.venv\Scripts\python.exe" "backend\scripts\biconnect_verify.py"
```

**Kriteria Lolos:**
- `OFFLINE READINESS: PASS`
- `SANDBOX READINESS: PASS`
- `Fastgate Tests Pass: True (75 tests)`
- `Alembic Revision: 0014`
- `Ruijie LIVE Guard: True (RuijieLiveDisabled enforced)`

Jika terdapat error konfigurasi atau database mati, jangan lanjutkan ke Langkah 2.

---

### LANGKAH 2 — Menjalankan CAPTURE Receiver Lokal (Port 8792)
Jalankan skrip penerima inbound pada terminal pertama:

```powershell
& "backend\.venv\Scripts\python.exe" "backend\scripts\m10_capture_session.py" start
```

**Interaksi Operator:**
Sistem akan meminta konfirmasi izin penguji:
```text
Jika Anda mengonfirmasi izin penguji yang berlaku untuk sesi ini, ketik IZINKAN CAPTURE:
```
Ketik persis: `IZINKAN CAPTURE` dan tekan Enter.

**Hasil Sukses yang Diharapkan:**
```json
{
  "status": "CAPTURE_RECEIVER_READY",
  "port": 8792,
  "approval_id": "OPERATOR_AUTHORIZED_CAPTURE_20261102T..._...",
  "readiness_verified": true,
  "probe_endpoint": "POST /webhooks/api-co-id/native (403 signature check passed)",
  "consent_type": "OPERATOR_ATTESTATION_NOT_PROVIDER_VERIFICATION",
  "mode": "CAPTURE",
  "outbound": 0,
  "max_samples": 10,
  "duration_seconds": 1100,
  "stop_file": "C:\\Users\\CYBORG\\BiConnect\\backend\\.private\\api-co-id-native-webhook.stop",
  "permit_path": "C:\\Users\\CYBORG\\BiConnect\\backend\\.private\\m10-capture-current-permit.json",
  "next": "KEEP_THIS_TERMINAL_OPEN; CHECK_CLOUDFLARE_TUNNEL_HTTPS; THEN_ENABLE_ONLY_NEW_WEBHOOK_IN_CRM"
}
```
> **PENTING:** Biarkan terminal ini tetap terbuka selama sesi berlangsung. Jangan tekan `Ctrl+C` sebelum sesi selesai.

---

### LANGKAH 3 — Mengaktifkan Cloudflare HTTPS Tunnel
Buka terminal PowerShell kedua untuk membuat URL HTTPS publik ephemeral:

```powershell
& "backend\.venv\Scripts\python.exe" "backend\scripts\native_webhook_ops.py" standby
```
Atau jika menggunakan runner HTTPS berizin:
```powershell
& "backend\.venv\Scripts\python.exe" "backend\scripts\run_native_webhook_https.py" --approve-public-session --approval backend\.private\m10-capture-current-permit.json --session-dir backend\.private\native-webhook-operator
```

**Verifikasi Tunnel:**
1. Tunnel akan mencetak URL publik bertipe `https://<subdomain>.trycloudflare.com`.
2. URL endpoint webhook yang harus didaftarkan di portal CRM adalah:
   `https://<subdomain>.trycloudflare.com/webhooks/api-co-id/native`
3. Seluruh rute lain (`/admin`, `/orders`, `/docs`) otomatis mengembalikan HTTP 404 (Route Isolation Verified).

---

### LANGKAH 4 — Mengaktifkan Webhook di Portal API.CO.ID
1. Masuk ke dashboard API.CO.ID (menu Webhook Settings).
2. Masukkan URL endpoint dari Langkah 3.
3. Masukkan Signing Secret yang sesuai dengan `BICONNECT_API_CO_ID_WEBHOOK_SECRET`.
4. Pilih event: `message.received`.
5. Aktifkan (Enable) webhook tersebut.

---

### LANGKAH 5 — Pelaksanaan Uji Sampel Inbound
1. Penguji terdaftar mengirim satu pesan WhatsApp ke nomor bisnis `085121114667`:
   - Kirim: `Halo` atau `Menu`
2. Server pada port 8792 akan menerima request, memverifikasi tanda tangan HMAC, dan mencatatnya ke database SQLite lokal terenkripsi:
   - Status respons ke API.CO.ID: `HTTP 200 OK`
   - Konten: `{"status": "QUARANTINED", "duplicate": false, "processing_enabled": false}`
   - Outbound WhatsApp: **0 (TIDAK ADA PESAN KELUAR OTOMATIS PADA MODE CAPTURE)**.

---

### LANGKAH 6 — Memeriksa Laporan Bentuk Data (Shape Report)
Buka terminal PowerShell ketiga untuk melihat laporan struktur payload yang telah ditangkap tanpa membocorkan data pribadi (PII):

```powershell
& "backend\.venv\Scripts\python.exe" "backend\scripts\m10_capture_session.py" report
```

**Contoh Output:**
```json
{
  "captured_samples_inspected": 1,
  "known_field_paths": [
    "data.channel",
    "data.customer_phone",
    "data.direction",
    "data.message_id",
    "data.raw.from",
    "data.raw.id",
    "data.raw.text.body",
    "data.raw.timestamp",
    "event_type"
  ],
  "values_included": false,
  "verified_contract": false
}
```

---

### LANGKAH 7 — Prosedur Penutupan Sesi (Clean Shutdown)
Setelah pengujian selesai (atau batas waktu 18 menit habis):

1. **Nonaktifkan Webhook di CRM:** Segera ubah status webhook di portal API.CO.ID menjadi **Disabled**.
2. **Kirim Perintah Stop Lokal:**
   ```powershell
   & "backend\.venv\Scripts\python.exe" "backend\scripts\m10_capture_session.py" stop
   ```
3. **Tutup Proses Tunnel:** Hentikan proses cloudflared di terminal kedua (`Ctrl+C`).
4. **Periksa Pelepasan Port:**
   Pastikan port 8792 tidak lagi digunakan:
   ```powershell
   Get-NetTCPConnection -LocalPort 8792 -ErrorAction SilentlyContinue
   ```
   (Output harus kosong).

---

## 3. PROSEDUR DARURAT (EMERGENCY PROCEDURES)

Jika terjadi anomali (misal: webhook menerima banjir request, tanda tangan tidak valid berulang, atau tunnel tidak merespons):

1. **Emergency Stop Lokal:**
   ```powershell
   & "backend\.venv\Scripts\python.exe" "backend\scripts\native_webhook_ops.py" emergency-stop
   ```
   Perintah ini akan menulis file marker penghenti darurat.
2. **Matikan Port Paksa (Bila Uvicorn Tergantung):**
   ```powershell
   Get-Process -Name python | Where-Object { $_.CommandLine -like "*run_api_co_id_native_webhook.py*" } | Stop-Process -Force
   ```
3. **Nonaktifkan di Provider:** Matikan endpoint langsung dari portal API.CO.ID.

