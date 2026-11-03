# BICONNECT — STATUS DETAIL INTEGRASI SISTEM (INTEGRATION STATUS)

**Tanggal:** 2026-11-02  
**Repositori:** `C:\Users\CYBORG\BiConnect`  
**Status Audit:** Diverifikasi berdasarkan kode sumber aktual dan hasil uji runtime.

---

## 1. MATRIKS INTEGRASI EKSTERNAL

| Komponen Integrasi | Status Saat Ini | Transport / Mode | Pengaman Aktif (Guard) | Prasyarat Menuju LIVE |
|---|---|---|---|---|
| **WhatsApp API.CO.ID (Inbound)** | **READY (CAPTURE & PILOT)** | HTTPS Loopback (8792) via Cloudflare Tunnel | Tanda tangan HMAC-SHA256, Rate Limiter, Gerbang Karantina Fail-Closed | Sampel webhook live tertandatangani pertama dari penguji terotorisasi |
| **WhatsApp API.CO.ID (Outbound)** | **MOCK / SIMULATION** | Dummy In-Memory Transport | `api_co_id_mode='MOCK'`, `api_co_id_native_enabled=False` | Izin tertulis operator dan verifikasi nomor tester terdaftar |
| **Ruijie Cloud (Monitoring / Status)** | **READ-ONLY READY** | HTTPS Mock Transport (`httpx.MockTransport`) | `RuijieLiveDisabled`, `RuijieReadOnlyProductionDisabled` | Uji coba live token dengan secret yang telah diterima pada 24 Okt 2026 |
| **Ruijie Cloud (Provisioning / Voucher)** | **MOCK ONLY** | `MockVoucherProvisioner` di DB lokal | `ruijie_mode='mock'`, `ruijie_production_enabled=False` | Otorisasi tertulis resmi vendor & penyediaan ID user-group multi-device |
| **Midtrans QRIS** | **SANDBOX READY** | HTTPS Sandbox Gateway | Validasi Signature Key, SHA-256 Event Fingerprint, Pemblokiran `mock_only` (409) | Kredensial Midtrans Production & aktivasi merchant QRIS |
| **DOKU Gateway** | **MOCK ONLY** | In-Memory Local Intent | Isolasi simulator lokal, tidak ada network I/O | Hanya digunakan sebagai fallback mock dan pengujian paket internal |
| **PostgreSQL & Alembic** | **PRODUCTION READY (LOCAL)** | Loopback PostgreSQL 5432 (`psycopg`) | Transaction Read-Only pada preflight, Advisory Lock pada FSM bot | Konfigurasi instance database produksi yang memiliki backup terotomatisasi |
| **Cloudflare Tunnel** | **READY (ISOLATED)** | Quick Tunnel ephemeral (`*.trycloudflare.com`) | Safe probe preflight, isolasi rute publik (seluruh rute non-webhook 404) | Domain berpemilik (*managed domain*) dengan sertifikat Cloudflare berbayar |

---

## 2. DETAIL SETIAP INTEGRASI

### 2.1 WhatsApp Provider (API.CO.ID)
- **File Implementasi:**
  - `backend/app/integrations/whatsapp/api_co_id_native_webhook.py`
  - `backend/app/integrations/whatsapp/api_co_id_provider_fixture.py`
  - `backend/app/integrations/whatsapp/api_co_id_native_pilot.py`
  - `backend/scripts/m10_capture_session.py`
  - `backend/scripts/run_api_co_id_native_webhook.py`
- **Fitur Selesai:**
  1. Penerimaan webhook HTTP terisolasi pada port `8792` melalui endpoint `POST /webhooks/api-co-id/native`.
  2. Verifikasi tanda tangan HMAC-SHA256 melalui header `X-Webhook-Signature` dengan fail-closed (HTTP 403 jika tanda tangan salah).
  3. Proteksi *rate limiting* host-shared (`invalid-signature` maks 30 req/menit, `authenticated` maks 30 req/menit).
  4. Penyimpanan persisten terenkripsi pada SQLite inbox (`api-co-id-native-webhook.sqlite`) menggunakan cipher Fernet (kunci dari `api_co_id_queue_key`).
  5. Daur hidup sesi CAPTURE otomatis: auto-archive file stop dan permit kedaluwarsa, readiness probe sebelum status dinyatakan aktif, dan pembersihan port otomatis saat sesi selesai.
  6. Adapter `ApiCoIdNativeWebhookAdapter` memisahkan namespace `data.raw.id` (inbound WAMID) dari `data.message_id` (internal CRM ID), serta mengekstrak `data.raw.context.id` sebagai relasi pesan interaktif.
- **Batasan Keamanan (Guardrails):**
  - Outbound response nyata tetap dinonaktifkan (`api_co_id_mode='MOCK'`).
  - Sesi dibatasi maksimal 18 menit 20 detik (1.100 detik) atau maksimal 10 sampel webhook terisolasi.
  - Fail-closed envelope gate: payload yang belum terbukti dari vendor langsung dikarantina (`status='QUARANTINED'`), tidak diteruskan ke antrean pengirim.

---

### 2.2 Ruijie Cloud Open API
- **File Implementasi:**
  - `backend/app/integrations/ruijie_open_api/client.py`
  - `backend/app/services/ruijie_service.py`
  - `backend/app/integrations/ruijie_open_api/network_readers.py`
  - `backend/app/domain/packages.py`
- **Status Kredensial:**
  - Kredensial resmi (APPID, SECRET KEY, dan Dokumentasi API) telah **DITERIMA** pada 24 Oktober 2026.
  - Kredensial berstatus **RECEIVED / NOT YET LIVE-VALIDATED**.
  - Sesuai instruksi proyek, secret tidak pernah ditampilkan dalam kode atau output terminal.
- **Fitur Selesai:**
  1. Pembaca monitoring perangkat jaringan (`NetworkDevice`) dan keberadaan klien (`NetworkClient`) secara READ-ONLY.
  2. Penyamaran MAC address (`raw[:2] + ':**:**:**:' + raw[-4:-2] + ':' + raw[-2:]`).
  3. Pemetaan status perangkat (`ONLINE`, `OFFLINE`, `UNKNOWN`).
  4. Pengaman transport `RuijieLiveDisabled`: Memastikan client Ruijie menolak inisialisasi tanpa mock transport sebelum otorisasi resmi dibuka.
- **Katalog 8 Paket & Multi-Device:**
  - Paket 1-6 (2 GB s/d 80 GB) dirancang untuk 1 perangkat (single device / 1 HP).
  - Paket 7 (140 GB, Rp150.000, 2 HP) dan Paket 8 (190 GB, Rp200.000, 3 HP) bertanda `mock_only=True`. Keduanya ditolak oleh Midtrans Sandbox dengan HTTP 409 untuk mencegah mismatch akun Ruijie nyata sebelum Ruijie Cloud menyediakan ID user group multi-device resmi.

---

### 2.3 Midtrans QRIS Sandbox
- **File Implementasi:**
  - `backend/app/integrations/midtrans.py`
  - `backend/app/api/payments.py`
  - `backend/app/services/payments.py`
- **Fitur Selesai:**
  1. Inisiasi pembayaran QRIS melalui endpoint `/orders/{order_id}/qris`.
  2. Validasi notifikasi webhook Midtrans (`/payments/midtrans/webhook`) menggunakan tanda tangan SHA-512 `signature_key = SHA512(order_id + status_code + gross_amount + server_key)`.
  3. Idempotensi transaksi: setiap event dicatat dengan fingerprint SHA-256 di tabel `payment_events`. Pemanggilan callback berulang tidak membuat voucher baru atau merusak state order.
  4. Isolasi Sandbox: Nilai Server Key tersimpan aman di `.env` sebagai SecretStr dan disamarkan di seluruh log.

---

### 2.4 PostgreSQL & Alembic Migrations
- **File Implementasi:**
  - `backend/alembic/versions/` (14 file migrasi)
  - `backend/app/db/models.py`
  - `backend/app/db/session.py`
- **Status Database:**
  - Koneksi aktif pada `localhost:5432` dengan driver `psycopg`.
  - Revisi Alembic saat ini: **`0014` (HEAD)**.
  - Tabel-tabel utama terverifikasi: `orders`, `payments`, `payment_events`, `bot_conversations`, `voucher_purchases`, `voucher_inventory_mock`, `hotspot_credentials`, `mock_hotspot_vouchers`.
  - Serialisasi transaksi FSM percakapan menggunakan PostgreSQL session advisory lock (`pg_advisory_lock`), mencegah race condition saat pelanggan berinteraksi secara paralel.

---

### 2.5 Cloudflare Tunnel
- **File Implementasi:**
  - `backend/scripts/run_native_webhook_https.py`
  - `backend/scripts/native_webhook_ops.py`
- **Fitur Selesai:**
  1. Pembuatan tunnel HTTPS sementara (*Quick Tunnel*) berbasis biner `cloudflared`.
  2. Safe probe loopback: Memeriksa `http://127.0.0.1:8792` terlebih dahulu sebelum mengizinkan proses cloudflared berjalan.
  3. Isolasi rute publik: URL tunnel publik diverifikasi hanya merespons `POST /webhooks/api-co-id/native` (dengan validasi HMAC), dan mengembalikan HTTP 404 pada seluruh rute sensitif (`/docs`, `/admin`, `/orders`, `/health`, dll).
  4. Penghentian tertib (*clean shutdown*): Mematikan proses child cloudflared dan menghapus status sesi saat durasi izin berakhir atau operator meminta penghentian.

