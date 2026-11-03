# BICONNECT — API.CO.ID COEXISTENCE WEBHOOK PREPARATION REPORT

**Tanggal:** 2026-11-03T14:35:00Z  
**Target:** API.CO.ID Webhook Ingress & Coexistence Architecture  
**Komponen:** FastAPI port 8792, Cloudflare Quick Tunnel, CustomerSessionRouter  
**Status Kesiapan:** **READY_TO_ENABLE_WEBHOOK**  

---

## 1. Ringkasan Eksekutif

Audit komprehensif dan persiapan teknis telah diselesaikan untuk mengaktifkan bot WhatsApp BiConnect menggunakan nomor **`+62 851-2111-4667`** melalui provider **API.CO.ID** secara koeksisten dengan infrastruktur Meta yang sudah ada.

Endpoint resmi [`backend/app/api/api_co_id_webhook.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/api_co_id_webhook.py) telah diintegrasikan langsung ke dalam aplikasi utama FastAPI di port 8792. Seluruh alur mulai dari verifikasi HMAC-SHA256 (`X-Webhook-Signature`), parsing event `message.received`, perutean FSM `CustomerSessionRouter`, hingga isolasi outbound telah lulus verifikasi pengujian otomatis dan probe internet publik.

---

## 2. Parameter Status Hasil Audit

| Parameter | Nilai | Keterangan |
|---|---|---|
| `BACKEND_STATUS` | **RUNNING** | FastAPI port 8792 aktif di host lokal |
| `CURRENT_PUBLIC_HTTPS_URL` | `https://manchester-kruger-perfectly-sessions.trycloudflare.com` | Cloudflare Quick Tunnel aktif |
| `API_CO_ID_CREDENTIALS_VALID` | **YES** | HTTP 200 OK ke endpoint resmi `chat.api.co.id` |
| `WEBHOOK_SIGNATURE_READY` | **YES** | HMAC-SHA256 via `X-Webhook-Signature` teruji 100% |
| `INBOUND_ROUTER_READY` | **YES** | `message.received` terhubung ke `CustomerSessionRouter` |
| `OUTBOUND_ADAPTER_READY` | **YES** | Adapter `messages/send` API.CO.ID terkonfigurasi & terisolasi |
| `CORRECT_WEBHOOK_CALLBACK_URL` | `https://manchester-kruger-perfectly-sessions.trycloudflare.com/webhooks/api-co-id/native` | URL callback resmi yang harus didaftarkan |
| `STATUS_KESIAPAN` | **READY_TO_ENABLE_WEBHOOK** | Siap didaftarkan pada dashboard API.CO.ID |

---

## 3. Hasil Audit Endpoint & Kredensial API.CO.ID

1. **Pemeriksaan Akun & Nomor Pengirim:**
   - URL: `https://chat.api.co.id/api/v1/public/phone-numbers`
   - Status HTTP: **200 OK**
   - Phone Number ID: `cmvua5domzxbljk9gl7u598tx` (Sesuai konfigurasi)
   - Nomor WhatsApp: `+62 851-2111-4667` (Status: `connected`)
   - WABA ID API.CO.ID: `938285798175147` (Tervalidasi)
2. **Pemeriksaan Webhook Lama di CRM:**
   - URL: `https://chat.api.co.id/api/v1/public/webhooks`
   - Status HTTP: **200 OK**
   - Hook 1 ID: `cmvxo1zx2t39jjk9geiifegm2` (Status: **Disabled / `is_active: false`**)
   - Hook 2 ID: `cmvuwulte8cpyjk9g7ublj3x0` (Status: **Disabled / `is_active: false`**)
   - Kedua webhook lama **TIDAK DIAKTIFKAN** sesuai instruksi.

---

## 4. Pengujian Webhook Signature & FSM Router

Hasil pengujian otomatis via probe publik HTTPS tunnel:
1. `GET /webhooks/api-co-id/native`: **HTTP 200 OK** (Health check ready).
2. `POST` tanpa header `X-Webhook-Signature`: **HTTP 403 Forbidden** (Ditolak dengan aman).
3. `POST` dengan signature HMAC tidak valid: **HTTP 403 Forbidden** (Ditolak dengan aman).
4. `POST` event `message.delivered` (status receipt): **HTTP 200 OK** (`status: IGNORED`, tidak memicu balasan bot).
5. `POST` event `message.received` teks "Halo" dengan HMAC-SHA256 valid:
   - Status: **HTTP 200 OK**
   - Parsing: Ekstraksi `from: 62895618314660`, `wamid: PROBE_TEST_HALO_001`
   - FSM Result: `reply_phase: MENU_REPLY` (544 karakter Menu Utama 8 Layanan BiConnect)
   - Outbound State: `MOCK_DISPATCHED` (Disimulasikan tanpa pengiriman nyata)

Unit test regression: 7/7 tes di [`backend/tests/test_api_co_id_webhook_endpoint.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_api_co_id_webhook_endpoint.py) lolos dalam 0.16 detik.

---

## 5. Batasan Keamanan & Kebijakan Koeksistensi

1. **Satu Provider Aktif per Nomor:**
   - Nomor **`+62 851-2111-4667`** eksklusif dilayani oleh adapter **API.CO.ID**.
   - `sender_lease` host-exclusive mencegah tabrakan transport pengiriman.
2. **Meta Test Number Nonaktif:**
   - `BICONNECT_META_PROVIDER_MODE=MOCK` dikonfigurasi di `backend/.env`.
   - Outbound reply dari Meta Test Number (`+15556360251`) dibungkam (`OUTBOUND_DISABLED_META_STANDBY`).
3. **Perlindungan Zero Unprompted Real Sends:**
   - `BICONNECT_API_CO_ID_MODE=MOCK` tetap dipertahankan sampai operator memberikan instruksi pengiriman pesan nyata.
4. **Sandbox & Read-Only:**
   - DOKU Payment tetap pada mode `sandbox`.
   - Ruijie network provisioning write tetap dinonaktifkan (`ruijie_mode=mock`, `ruijie_production_enabled=False`).

