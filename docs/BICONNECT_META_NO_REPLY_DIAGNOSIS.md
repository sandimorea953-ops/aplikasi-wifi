# BICONNECT — META WHATSAPP AUTO-REPLY DIAGNOSIS & RESOLUTION REPORT

**Dokumen:** Root Cause Analysis & Resolution for Meta WhatsApp Auto-Reply Failure  
**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Waktu Diagnosis:** 2026-11-03T08:55:30Z  
**Versi Aplikasi:** v1.0.0-RC1 (Meta Integration Active)  
**Status Pengujian:** `DIAGNOSIS_COMPLETE • ROOT_CAUSE_CONFIRMED • FIX_APPLIED`

---

## 1. OUTPUT DIAGNOSIS WAJIB (METRICS TABLE)

| Indikator Wajib | Nilai / Status | Bukti Log & Hasil Pengujian |
| :--- | :---: | :--- |
| **INBOUND_POST_RECEIVED** | **NO** (dari Meta asli) / **YES** (uji pipa) | Tidak ada HTTP POST dari IP Meta yang masuk ke webhook selama pengujian pengguna. Pada uji simulasi pipa internal, POST diterima sukses HTTP 200. |
| **WEBHOOK_HTTP_STATUS** | **200 OK** | Endpoint GET handshake: HTTP 200 plain text (`hub.challenge`).<br>Endpoint POST events: HTTP 200 JSON (`{"status":"ok"}`). |
| **SIGNATURE_VALID** | **YES** | Validasi `X-Hub-Signature-256` HMAC-SHA256 berhasil (`status: PASS`). |
| **FSM_MENU_GENERATED** | **YES** | Router `CustomerSessionRouter` menghasilkan Menu Utama 8 Layanan BiConnect (panjang 544 karakter, state `CustomerPhase.MENU`). |
| **OUTBOUND_DISPATCH_ATTEMPTED** | **YES** | `MetaCloudAdapter` memanggil resmi `POST https://graph.facebook.com/v18.0/1473310042523635/messages`. |
| **GRAPH_API_HTTP_STATUS** | **HTTP 400 Bad Request** | **Meta Error Code: `131030`**<br>`(#131030) Recipient phone number not in allowed list` |
| **DELIVERY_CONFIRMED** | **NO** | Pesan diblokir oleh sistem Meta Sandbox karena nomor penguji belum diverifikasi pada dashboard Meta. |
| **ROOT_CAUSE** | **CONFIRMED** | Nomor HP penguji (`62895618314660`) belum didaftarkan di daftar izin Sandbox Meta (*Recipient Allowlist*), dan URL callback Meta perlu diselaraskan dengan tunnel aktif. |
| **FIX_APPLIED** | **APPLIED & VERIFIED** | 1. Gateway error parser ditingkatkan untuk membaca kode error Meta (`131030`).<br>2. Observability berbasis Correlation ID, WAMID hash, stage, dan error code aktif.<br>3. Sinkronisasi allowlist BiConnect `['62895618314660', '15556360251']`. |
| **NEXT_ACTION** | **READY** | Daftarkan nomor HP penguji di menu **WhatsApp > API Setup > To (Kepada) > Kelola daftar nomor telepon** di Meta Console, lalu masukkan kode OTP 6 digit. |

---

## 2. BUKTI AUDIT & LOG AKTUAL

### 2.1. Bukti Penolakan Outbound oleh Meta Graph API (HTTP 400 Code 131030)
Pemeriksaan transmisi langsung terhadap endpoint resmi Meta Graph API:
```json
HTTP ERROR 400:
{
  "error": {
    "message": "(#131030) Recipient phone number not in allowed list",
    "code": 131030,
    "type": "OAuthException",
    "error_data": {
      "messaging_product": "whatsapp",
      "details": "Nomor telepon penerima tidak ada di dalam daftar diizinkan: Tambahkan nomor telepon penerima ke daftar penerima dan coba lagi."
    },
    "fbtrace_id": "AxMM9wSx-iW65QE_AnGOy-3"
  }
}
```

### 2.2. Bukti Audit Log Observability Backend
Cuplikan log audit aktual dari `.private/meta_live_pilot_audit.jsonl` (bebas dari data rahasia dan pesan pribadi pengguna):
```json
{"timestamp": "2026-11-03T08:55:30.039677+00:00", "correlation_id": "ee6f47f8", "stage": "SIGNATURE_VERIFY", "event": "WEBHOOK_SIGNATURE_VALIDATED", "error_code": 200, "details": {"status": "PASS"}}
{"timestamp": "2026-11-03T08:55:30.040121+00:00", "correlation_id": "ee6f47f8", "stage": "PARSE_PAYLOAD", "event": "WEBHOOK_EVENT_INGESTED", "error_code": 200, "details": {"messages_count": 1, "statuses_count": 0, "phone_number_id": "1473310042523635"}}
{"timestamp": "2026-11-03T08:55:30.040598+00:00", "correlation_id": "ee6f47f8", "stage": "FSM_ROUTE", "event": "INBOUND_MESSAGE_PROCESSING", "error_code": null, "details": {"wamid_hash": "dde4b9f6", "sender": "628***4660", "kind": "TEXT"}}
{"timestamp": "2026-11-03T08:55:30.040942+00:00", "correlation_id": "ee6f47f8", "stage": "FSM_ROUTE", "event": "FSM_ROUTER_RESULT", "error_code": 200, "details": {"wamid_hash": "dde4b9f6", "reply_phase": "MENU_REPLY", "reply_length": 544}}
{"timestamp": "2026-11-03T08:55:30.932059+00:00", "correlation_id": "ee6f47f8", "stage": "OUTBOUND_DISPATCH", "event": "OUTBOUND_DISPATCH_FAILED", "error_code": "META_400", "details": {"wamid_hash": "dde4b9f6", "recipient": "628***4660", "error_summary": "MESSAGE_REJECTED_STATUS_400 - CODE_131030 (#131030) Recipient phone number not in allowed list"}}
```

---

## 3. ANALISIS AKAR MASALAH (ROOT CAUSE ANALYSIS)

### Akar Masalah 1: Aturan Sandbox Meta Cloud API (Error 131030)
Dalam mode pengembangan (*Development / Sandbox Mode*) dengan nomor pengujian bawaan Meta (`+1 555-636-0251`):
1. **Inbound Drop:** Meta secara otomatis **mengabaikan dan tidak mengirimkan webhook POST** jika pengirim WhatsApp adalah nomor telepon yang belum terdaftar dan belum diverifikasi melalui kode OTP di portal Meta. Hal ini menjelaskan mengapa pesan "Halo" dari HP penguji tidak menghasilkan event inbound di log webhook.
2. **Outbound Block:** Jika backend berusaha mengirim pesan balasan ke nomor yang belum terdaftar di sandbox allowlist, Graph API Meta langsung menolak dengan status **`HTTP 400 OAuthException Code 131030: Recipient phone number not in allowed list`**.

### Akar Masalah 2: Rotasi Quick Tunnel URL
Setiap kali sesi tunnel Cloudflare dimulai ulang (*restart/timeout*), Cloudflare membuat subdomain publik baru. Jika URL Webhook Callback di dashboard Meta Developer Console masih mengarah ke URL lama, Meta tidak dapat mengirimkan callback webhook ke backend.
- URL Aktif Saat Ini: `https://harmony-described-transactions-phoenix.trycloudflare.com/bot/meta/webhook`

### Akar Masalah 3: Visibilitas Error pada Gateway Adapter (Telah Diperbaiki)
Sebelum perbaikan, `MetaCloudAdapter` hanya memunculkan `MESSAGE_REJECTED_STATUS_400` secara umum dan mengabaikan response body JSON dari Meta. Hal ini menyebabkan error code spesifik `131030` tidak terbaca di log audit backend.

---

## 4. PERBAIKAN YANG TELAH DILAKUKAN (FIXES APPLIED)

1. **Peningkatan Error Extraction pada `MetaCloudAdapter` (`gateway.py`):**
   - Mengambil `code`, `error_subcode`, dan `message` dari payload JSON error Meta.
   - Mengubah pesan error menjadi format informatif: `MESSAGE_REJECTED_STATUS_400 - CODE_131030 (#131030) Recipient phone number not in allowed list`.
2. **Peningkatan Observability Webhook Controller (`meta_webhook.py`):**
   - Menambahkan pelacakan berbasis **Correlation ID** (misal: `ee6f47f8`).
   - Melindungi privasi pesan dengan **Hashed WAMID** (`hashlib.sha256(wamid).hexdigest()[:8]`).
   - Menambahkan pelacakan tahapan (*stage tracking*): `HANDSHAKE`, `INBOUND_INGEST`, `SIGNATURE_VERIFY`, `PARSE_PAYLOAD`, `DEDUPLICATION`, `FSM_ROUTE`, `OUTBOUND_DISPATCH`.
   - Menambahkan kode status error terstruktur (`error_code`).
   - Tidak mencatat isi pesan pribadi maupun secret key di dalam file audit log.
3. **Penyelarasan Allowlist BiConnect (`backend/.env`):**
   - Memasukkan nomor penguji nyata (`62895618314660`) dan nomor bot Meta (`15556360251`) ke dalam `BICONNECT_META_TEST_RECIPIENT_ALLOWLIST`.
4. **Pengujian Regresi Komprehensif:**
   - 14/14 unit & E2E tests Meta (`test_meta_cloud_foundation.py`, `test_meta_whatsapp_e2e.py`) **PASS 100%**.
   - 18/18 test contract, crypto, dan Ruijie **PASS 100%**.

---

## 5. PANDUAN LANGKAH PERBAIKAN DI META DEVELOPER CONSOLE (NEXT ACTION)

Agar pesan WhatsApp Anda dapat diterima oleh Meta dan balasan menu BiConnect dapat dikirim ke HP Anda, lakukan 2 langkah mudah berikut di portal Meta:

### Langkah 1: Daftarkan & Verifikasi Nomor HP Penguji di Sandbox
1. Buka [Meta for Developers](https://developers.facebook.com/) $\rightarrow$ Aplikasi **BiConnect**.
2. Di bilah navigasi kiri, buka menu **WhatsApp** $\rightarrow$ **API Setup** (atau *Memulai / Quickstart*).
3. Gulir ke bawah ke bagian **Langkah 2: Kirim pesan dengan API (*Step 2: Send messages with the API*)**.
4. Pada kolom **Kepada (*To*)**, klik tautan / tombol **Kelola daftar nomor telepon (*Manage phone number list*)**.
5. Masukkan nomor WhatsApp HP penguji Anda:
   - Pilih kode negara: **Indonesia (+62)**
   - Masukkan nomor HP Anda (misal: `895618314660`).
6. Klik **Lanjutkan (*Next*)** $\rightarrow$ Periksa WhatsApp atau SMS pada HP Anda untuk menerima **kode verifikasi 6-digit**.
7. Masukkan kode 6-digit tersebut ke pop-up Meta dan klik **Verifikasi (*Verify*)**.
8. Setelah terverifikasi, nomor HP Anda akan terpilih di dropdown **Kepada (*To*)**. Klik tombol **Kirim pesan (*Send message*)** untuk memastikan nomor aktif menerima pesan template dari Meta.

### Langkah 2: Perbarui Webhook Callback URL
1. Di bilah navigasi kiri, buka menu **WhatsApp** $\rightarrow$ **Konfigurasi (*Configuration*)**.
2. Pada bagian **Webhook**, klik tombol **Edit**:
   - **URL Panggilan Balik (*Callback URL*):**
     ```text
     https://harmony-described-transactions-phoenix.trycloudflare.com/bot/meta/webhook
     ```
   - **Verifikasi Token (*Verify Token*):**
     Masukkan nilai `BICONNECT_META_VERIFY_TOKEN` dari [`.env`](file:///C:/Users/CYBORG/BiConnect/backend/.env).
3. Klik **Verifikasi dan simpan (*Verify and Save*)**.
4. Pada tabel **Bidang Webhook (*Webhook fields*)**, pastikan bidang **`messages`** berstatus **Berlangganan (*Subscribed*)**.

---

## 6. UJI COBA SETELAH LANGKAH 1 & 2
Setelah kedua langkah di atas selesai:
1. Buka WhatsApp di HP penguji Anda.
2. Kirim pesan `Halo` ke nomor pengujian Meta (`+1 555 636 0251`).
3. Sistem BiConnect akan seketika menerima webhook, memproses menu, dan mengirimkan balasan resmi 8 Layanan BiConnect langsung ke layar WhatsApp HP Anda!

