# AUDIT ARSITEKTUR INTEGRASI WHATSAPP BICONNECT v1.0.0-RC1
## Pemetaan Integrasi API.CO.ID dan Rencana Migrasi ke WhatsApp Cloud API Resmi Meta

**Dokumen Versi:** 1.0.0  
**Tanggal Audit:** 2 November 2026  
**Peran:** Senior Software Engineer & Integration Architect  
**Status Audit:** READ-ONLY / NON-DESTRUCTIVE AUDIT COMPLETED  
**Ruang Lingkup Repositori:** `C:\Users\CYBORG\BiConnect`  

---

## DAFTAR ISI

1. [Ringkasan Eksekutif & Batasan Audit](#1-ringkasan-eksekutif--batasan-audit)
2. [Inventaris Modul WhatsApp Existing & Aliran Data](#2-inventaris-modul-whatsapp-existing--aliran-data)
3. [Pemetaan Hubungan dengan Subsistem Bisnis BiConnect](#3-pemetaan-hubungan-dengan-subsistem-bisnis-biconnect)
4. [Analisis Ketergantungan API.CO.ID vs Komponen Reusable](#4-analisis-ketergantungan-apicoid-vs-komponen-reusable)
5. [Audit Keamanan, Kriptografi, dan Integritas State](#5-audit-keamanan-kriptografi-dan-integritas-state)
6. [Rencana Migrasi Bertahap ke Meta WhatsApp Cloud API](#6-rencana-migrasi-bertahap-ke-meta-whatsapp-cloud-api)
7. [Matriks Risiko Teknis & Strategi Mitigasi](#7-matriks-risiko-teknis--strategi-mitigasi)
8. [Kriteria Keberterimaan (Acceptance Criteria) & Matriks Uji](#8-kriteria-keberterimaan-acceptance-criteria--matriks-uji)

---

## 1. RINGKASAN EKSEKUTIF & BATASAN AUDIT

### 1.1 Tujuan Audit
Audit ini bertujuan memetakan secara komprehensif implementasi perpesanan WhatsApp yang saat ini berjalan pada BiConnect v1.0.0-RC1 melalui penyedia pihak ketiga (**API.CO.ID**), mengidentifikasi aset arsitektur yang dapat digunakan kembali (*reusable core*), menganalisis kesenjangan teknis terhadap protokol resmi **Meta WhatsApp Cloud API**, serta merumuskan cetak biru (*blueprint*) migrasi bertahap tanpa menimbulkan gangguan layanan (*zero downtime*), tanpa mengubah alur percakapan pelanggan, dan tanpa risiko duplikasi pengiriman pesan (*dual-reply*).

### 1.2 Batasan Audit & Kepatuhan Keamanan
Audit ini dilaksanakan dengan prinsip ketat:
- **Read-Only / Non-Destructive**: Tidak ada perubahan pada kode aplikasi, skrip operasional, atau skema database PostgreSQL.
- **Isolasi Lingkungan**: Pembayaran produksi dan mutasi Ruijie Cloud LIVE tetap berada dalam kondisi **BLOCKED / MOCK ONLY**.
- **Perlindungan Kredensial**: Semua token, API key, signature secret, dan kunci enkripsi Fernet disamarkan (*redacted*) menggunakan format `[REDACTED]` atau hash SHA-256 terpotong.
- **Katalog Resmi Tidak Berubah**: Katalog 8 paket resmi BiConnect (termasuk harga Rp11.000 untuk 5 GB / 1 hari) dipertahankan sebagai kontrak kanonikal.

---

## 2. INVENTARIS MODUL WHATSAPP EXISTING & ALIRAN DATA

BiConnect memiliki arsitektur modular berlapis yang memisahkan antara layer transport (jaringan/provider), layer penyerapan webhook (ingress), layer normalisasi pesan (wire contract), dan layer mesin percakapan (conversation FSM).

```
               ┌────────────────────────────────────────────────────────┐
               │             WEBHOOK INGRESS & VALIDATION               │
               │  /webhooks/api-co-id/native (API.CO.ID HMAC SHA-256)   │
               │  /bot/meta/webhook          (Meta X-Hub-Sig-256)       │
               └───────────────────────────┬────────────────────────────┘
                                           │
                                           ▼
               ┌────────────────────────────────────────────────────────┐
               │           MESSAGE PARSER & NORMALIZATION               │
               │   ApiCoIdNativeWebhookAdapter / parse_meta_message     │
               │   -> Normalized Event: Inbound (TEXT, LIST, BUTTON)   │
               │   -> Deduplication: LocalQueue / WebhookInbox (SQLite) │
               └───────────────────────────┬────────────────────────────┘
                                           │
                                           ▼
               ┌────────────────────────────────────────────────────────┐
               │         STATEFUL CONVERSATION ROUTER (FSM)             │
               │   CustomerSessionRouter (MENU, CATALOG, DETAIL,        │
               │   PURCHASE, PAYMENT_MOCK, QUOTA, DEVICES, UNBIND, ...) │
               └───────────────────────────┬────────────────────────────┘
                                           │
                                           ▼
               ┌────────────────────────────────────────────────────────┐
               │           MUTUAL EXCLUSION & DISPATCH GATE             │
               │   channel_registry.py: sender_lease()                  │
               │   Ensures: ONE active transport (META_CLOUD/API_CO_ID) │
               └───────────────┬────────────────────────┬───────────────┘
                               │                        │
                               ▼                        ▼
               ┌────────────────────────┐      ┌────────────────────────┐
               │  ApiCoIdAdapter (REST) │      │ Meta Cloud API Adapter │
               │  POST /messages/send   │      │ POST /{v}/{id}/messages│
               └────────────────────────┘      └────────────────────────┘
```

### 2.1 Modul Pengirim Pesan (Outbound Senders)

| File | Kelas / Fungsi | Peran & Karakteristik | Status Saat Ini |
| :--- | :--- | :--- | :--- |
| `backend/app/integrations/whatsapp/api_co_id.py` | `ApiCoIdAdapter` | Mengirim pesan outbound ke endpoint API.CO.ID `https://chat.api.co.id/api/v1/public/messages/send`. Menggunakan HTTP Bearer auth, memvalidasi nomor telepon `628[0-9]{7,12}`, dan mengembalikan internal `message_id`. | Aktif (UAT & Pilot) |
| `backend/app/integrations/whatsapp/cloud.py` | `CloudApiOfflineAdapter` | Implementasi resmi payload Meta Graph API (`messaging_product: 'whatsapp'`). Mendukung pesan teks, tombol interaktif (`reply`), dan template pesan. Berjalan di atas `httpx.MockTransport`. | Teruji (Fastgate MOCK) |
| `backend/app/integrations/whatsapp/pilot.py` | `MetaPilotAdapter` | Adapter Meta Cloud terbatas dengan otorisasi berbasis permit, pembatasan penerima allowlist, dan integrasi dengan `sender_lease`. | Teruji (Staging Gate) |

### 2.2 Modul Penyerapan Webhook (Webhook Ingress)

| File | Route / Endpoint | Metode Autentikasi | Validasi Payload |
| :--- | :--- | :--- | :--- |
| `backend/app/integrations/whatsapp/api_co_id_native_webhook.py` | `POST /webhooks/api-co-id/native`<br>`POST /webhook/api-co-id/native` | Header signature HMAC-SHA256 hex dibandingkan dengan `api_co_id_webhook_secret`. | Menolak body > 64 KB; memvalidasi isolasi namespace ID (`message_id` != `raw.id`). |
| `backend/app/api/meta_pilot.py` | `GET /bot/meta/webhook`<br>`POST /bot/meta/webhook` | **GET**: Verifikasi `hub.mode=subscribe` dan perbandingan `hub.verify_token` via `hmac.compare_digest`.<br>**POST**: Validasi header `X-Hub-Signature-256: sha256=<hex>`. | Menolak body > 64 KB, batas waktu stream 5 detik, isolasi database dev/test khusus. |
| `backend/app/api/m7.py` | `POST /m7/meta/fake-webhook` | Validasi `valid_meta_signature()` menggunakan `meta_app_secret`. | Mengurai payload standar Meta WABA untuk 16 perintah admin jaringan. |

### 2.3 Parser dan Penormalan Pesan (Message Parsers & Models)

| File | Komponen | Kontrak Data & Fungsi |
| :--- | :--- | :--- |
| `backend/app/integrations/whatsapp/native_information.py` | `Inbound` | Model Pydantic v2 strict yang menormalkan semua input menjadi 3 jenis: `TEXT`, `LIST_REPLY`, dan `BUTTON_REPLY`. Wajib memiliki timestamp aware UTC. |
| `backend/app/integrations/whatsapp/api_co_id_native_webhook.py` | `parse_meta_message()` & `ApiCoIdNativeWebhookAdapter.normalize()` | Mengekstrak `data.raw.id` sebagai inbound WAMID (bukan ID internal CRM `data.message_id`). Mengekstrak `context.id` untuk memvalidasi korelasi pesan balasan interaktif. |
| `backend/app/domain/interactive_messages.py` | `ListMessage`, `ButtonMessage`, `CTAMessage` | Serializer Pydantic v2 yang menghasilkan format native WhatsApp interaktif Meta yang valid (maksimal 10 baris pada List, maksimal 3 tombol pada Reply Buttons, teks judul <= 24 karakter). |

### 2.4 Mesin Percakapan dan Navigasi State (Conversation FSM)

| File | Komponen | Cakupan FSM |
| :--- | :--- | :--- |
| `backend/scripts/biconnect_uat.py` | `CustomerSessionRouter` | Mesin percakapan stateful yang mengelola 11 state: `MENU`, `CATALOG`, `PACKAGE_DETAIL`, `PURCHASE`, `PAYMENT_MOCK`, `QUOTA`, `DEVICES`, `UNBIND`, `HISTORY`, `REPURCHASE`, dan `SUPPORT`. Mencegah ambiguitas angka 1..8 pada menu utama vs katalog paket. |
| `backend/app/services/bot.py` | `serialize()` & FSM Engine | Serialisasi transisi state menggunakan PostgreSQL advisory lock (`pg_advisory_lock`), memastikan idempotensi transaksi voucher dan pembayaran DOKU/Midtrans. |

### 2.5 Pengendalian Konkurensi Antar-Transport (Host-Local Exclusion)
Implementasi pada `backend/app/integrations/whatsapp/channel_registry.py` menyediakan fungsi `sender_lease()`:
- Berbasis tabel SQLite lokal `.private/whatsapp-transports.sqlite`.
- Mengunci resource pengirim berdasarkan hash SHA-256.
- Mencegah inisialisasi simultan antara `META_CLOUD` dan `API_CO_ID` pada host yang sama, menjamin tidak terjadi *dual-socket* atau *dual-worker* yang menyebabkan pengiriman balasan ganda ke nomor pengguna.

---

## 3. PEMETAAN HUBUNGAN DENGAN SUBSISTEM BISNIS BICONNECT

Integrasi WhatsApp bertindak sebagai antarmuka percakapan (*conversational interface*) untuk subsistem inti BiConnect:

```
                                  ┌───────────────────────────┐
                                  │   WhatsApp Inbound Event  │
                                  └─────────────┬─────────────┘
                                                │
                 ┌──────────────────────────────┼──────────────────────────────┐
                 ▼                              ▼                              ▼
    ┌──────────────────────────┐   ┌──────────────────────────┐   ┌──────────────────────────┐
    │     KATALOG 8 PAKET      │   │  ORDER & PEMBAYARAN MOCK │   │ VOUCHER & RUIJIE CLOUD   │
    │  app/domain/packages.py  │   │  app/services/doku.py    │   │  app/services/           │
    │  - 2 GB / 8 jam (6k)     │   │  app/services/           │   │  ruijie_mock.py          │
    │  - 5 GB / 1 hari (11k)   │   │  voucher_purchase.py     │   │  - Provisioning MOCK     │
    │  - 12 GB / 3 hari (22k)  │   │  - Order UUID creation   │   │  - Device binding MOCK   │
    │  - 25 GB / 7 hari (40k)  │   │  - QRIS / VA Simulation  │   │  - Unbind ticket sim     │
    │  - 50 GB / 14 hari (65k) │   │  - Payment webhook FSM   │   │  - Quota telemetry MOCK  │
    │  - 80 GB / 30 hari (100k)│   └──────────────────────────┘   └──────────────────────────┘
    │  - 140 GB / 2 HP (150k)* │
    │  - 190 GB / 3 HP (200k)* │
    └──────────────────────────┘
```

### 3.1 Integrasi Katalog Kanonikal 8 Paket
Katalog didefinisikan pada `backend/app/domain/packages.py` dengan 8 paket kanonikal:
1. `8JAM_2GB`: 2 GB / 8 jam / Rp6.000 / 1 HP
2. `1HARI_5GB`: 5 GB / 1 hari / **Rp11.000** / 1 HP *(Harga final resmi)*
3. `3HARI_12GB`: 12 GB / 3 hari / Rp22.000 / 1 HP
4. `7HARI_25GB`: 25 GB / 7 hari / Rp40.000 / 1 HP
5. `14HARI_50GB`: 50 GB / 14 hari / Rp65.000 / 1 HP
6. `30HARI_80GB`: 80 GB / 30 hari / Rp100.000 / 1 HP
7. `30HARI_140GB_2HP`: 140 GB / 30 hari / Rp150.000 / 2 HP (*MOCK ONLY*)
8. `30HARI_190GB_3HP`: 190 GB / 30 hari / Rp200.000 / 3 HP (*MOCK ONLY*)

*Status Keterkaitan WhatsApp:* FSM membaca langsung tuple `PACKAGES`. Penataan urutan paket dilakukan secara konsisten berdasarkan kuota terendah (`quota_mb`), sehingga penomoran 1..8 pada katalog WhatsApp selalu stabil di seluruh channel.

### 3.2 Pembelian Voucher dan Pembayaran
- **Alur Order**: Permintaan pembelian memicu pembentukan pesanan melalui `OrderCreate` di `backend/app/api/orders.py` dan FSM bot di `backend/app/services/bot.py`.
- **Simulasi Pembayaran**: Menggunakan adapter DOKU sandbox/mock (`create_mock_intent`, `mock_payment`). Setelah status pembayaran terkonfirmasi (`PAID`), webhook mengaktifkan pencetakan voucher.
- **Pengiriman Kode Voucher**: Kode voucher dikirimkan langsung melalui WhatsApp dalam format monospaced (`VC-5GB-XXXX`), disertai panduan login captive portal hotspot.

### 3.3 Operasi Voucher & Ruijie Cloud
- **Cek Kuota & Masa Aktif**: Mengambil data telemetri dari `backend/app/services/self_service.py`. Menampilkan sisa kuota (MB/GB) dan waktu kedaluwarsa dalam zona waktu WIB.
- **Informasi Perangkat (MAC Address)**: Menampilkan jumlah perangkat terhubung dan MAC address yang terikat pada voucher.
- **Pengajuan Unbind MAC**: Alur self-service yang membedakan secara tegas antara status *Kick Offline* (hanya memutuskan koneksi sementara) dan *Unbind MAC* (melepas ikatan perangkat agar voucher dapat dipakai di perangkat lain). Fitur ini beroperasi dalam mode aman (tiket simulasi).
- **Ruijie Guardrail**: Mutasi live ke Ruijie Cloud diblokir oleh guardrail `ruijie_mode == 'mock'`.

### 3.4 Modul Admin & Network Intelligence (M7)
- Modul `backend/app/services/network_intelligence.py` mendukung 16 perintah admin read-only:
  `RINGKASAN_JARINGAN`, `GATEWAY`, `ACCESS_POINTS`, `SWITCH`, `PENGGUNA_ONLINE`, `TRAFIK`, `TOP_TRAFFIC`, `CPU_RAM`, `WAN_LAN`, `PORT_POE`, `RIWAYAT_GANGGUAN`, `INVENTORY`, `VOUCHER_STATUS`, `PESANAN_BERMASALAH`, `LAPORAN_HARIAN`, `BANTUAN`.
- Pengaksesan via WhatsApp dilindungi oleh validasi nomor admin terdaftar, kuota rate-limit 30 perintah/menit, dan pencatatan audit log `M7_AUDIT`.

### 3.5 Notifikasi Pengingat Masa Aktif (H-1 Expiry Notification)
- Modul `backend/app/services/notifications.py` mengelola scheduler deterministik untuk mengirimkan pengingat masa aktif 24 jam sebelum voucher kedaluwarsa (`EXPIRY_H24`).
- **Kepatuhan Meta**: Sesuai kebijakan Meta 24-Hour Window, pesan di luar jendela percakapan wajib menggunakan Template Pesan Resmi (`mock_biconnect_expiry_offer` atau `mock_biconnect_expiry_notice`). Voucher dengan durasi <= 24 jam dikecualikan dari jadwal notifikasi H-1 untuk mencegah spam.

---

## 4. ANALISIS KETERGANTUNGAN API.CO.ID VS KOMPONEN REUSABLE

### 4.1 Ketergantungan Spesifik Penyedia (API.CO.ID Vendor-Locking)

| Area | Karakteristik API.CO.ID | Implikasi pada Kode |
| :--- | :--- | :--- |
| **Bentuk Envelope Webhook** | Struktur payload membungkus data pada root `{"event": "message.received", "data": {...}}`. Pesan asli Meta berada di `data.raw`. | Kode parser harus membaca `data.raw.id` dan `data.raw.context.id`. |
| **Namespace Identitas Pesan** | API.CO.ID menghasilkan ID internal CRM (`cmvzev...`) pada `data.message_id`, sedangkan WAMID Meta asli berada di `data.raw.id` (`wamid.HB...`). | Terdapat risiko *ID confusion* jika aplikasi menyamakan ID internal CRM dengan WAMID Meta. |
| **Endpoint Outbound** | Menggunakan REST endpoint non-Meta: `https://chat.api.co.id/api/v1/public/messages/send`. | Format payload HTTP JSON berbeda dengan struktur resmi Graph API Meta. |
| **Metode Autentikasi** | Header `Authorization: Bearer <API_CO_ID_TOKEN>` dan pengiriman ID nomor telepon via body `whatsapp_phone_number_id`. | Memerlukan mapping konfigurasi terpisah dari Meta System User Access Token. |
| **Signature Format** | Header signature HMAC-SHA256 berupa heksadesimal mentah tanpa prefix `sha256=`. | Berbeda dengan standar Meta yang menggunakan header `X-Hub-Signature-256: sha256=<hex>`. |

### 4.2 Komponen Inti yang Dapat Digunakan Kembali (Reusable Core)
BiConnect dirancang dengan modularitas tinggi, sehingga komponen berikut **100% bebas vendor (provider-agnostic)** dan tidak perlu diubah saat migrasi ke Meta Cloud API:

1. **Mesin Percakapan (`CustomerSessionRouter`)**:
   Logika FSM, navigasi nomor, penanganan perintah kembali/menu, dan pemetaan katalog tidak mengenal detail HTTP provider. Mesin hanya menerima model `Inbound` terstandarisasi.
2. **Katalog Kanonikal & Bisnis Layanan (`PACKAGES`)**:
   Seluruh definisi 8 paket, durasi, batasan kuota, profil kecepatan 5 Mbps, dan harga tetap utuh.
3. **Kontrak Pesan Interaktif (`interactive_messages.py`)**:
   Model Pydantic untuk List Message (`type: list`) dan Button Message (`type: button`) telah dirancang mengikuti skema wire Meta Cloud API v17.0+.
4. **Pencegahan Konkurensi (`channel_registry.py`)**:
   Mekanisme `sender_lease()` sudah mendukung mode `META_CLOUD` secara native.
5. **Enkripsi Data Sensitif & Penyimpanan Idempoten**:
   Enkripsi Fernet untuk payload outbox/inbox dan deduplikasi berbasis hash SHA-256 dapat langsung diterapkan pada event Meta Cloud API.

### 4.3 Tabel Komparasi Protokol: API.CO.ID vs Meta WhatsApp Cloud API

| Parameter Protokol | Integrasi API.CO.ID Saat Ini | Target Meta WhatsApp Cloud API Resmi |
| :--- | :--- | :--- |
| **Protokol Webhook** | HTTP POST webhook ke `/webhooks/api-co-id/native` | HTTP GET (Hub Challenge) + HTTP POST ke `/bot/meta/webhook` |
| **Verifikasi Handshake** | Tidak ada handshake GET (hanya tombol verify di dashboard CRM) | GET dengan query `hub.mode=subscribe`, `hub.verify_token`, dan `hub.challenge` |
| **Header Signature Webhook** | Header signature kustom (hex SHA256) | Header standar `X-Hub-Signature-256: sha256=<hex>` |
| **Struktur Inbound Payload** | `{"event":"message.received","data":{"message_id":"...", "raw":{...}}}` | `{"object":"whatsapp_business_account","entry":[{"changes":[{"value":{"messages":[...]}}]}]}` |
| **Struktur Outbound URL** | `POST https://chat.api.co.id/api/v1/public/messages/send` | `POST https://graph.facebook.com/{version}/{phone_number_id}/messages` |
| **ID Pesan Outbound** | String internal CRM (misal: `cmvzevd...`) | WAMID resmi Meta (misal: `wamid.HBgM...`) |
| **Jendela Percakapan (24h Window)**| Dikelola/ditoleransi parsial oleh CRM gateway | **Ditegakkan ketat oleh Meta**. Di luar 24 jam wajib menggunakan Template Pesan. |
| **Status Pengiriman (DLR)** | `sent`, `delivered`, `read` melalui event webhook terpisah | Array `statuses` resmi Meta (`sent`, `delivered`, `read`, `failed`) |

---

## 5. AUDIT KEAMANAN, KRIPTOGRAFI, DAN INTEGRITAS STATE

### 5.1 Verifikasi Signature Webhook
- **API.CO.ID**:
  Diverifikasi pada `api_co_id.py:verify_signature()` menggunakan perbandingan aman terhadap serangan waktu (*timing attack*): `hmac.compare_digest(hmac.new(secret, body, sha256).hexdigest(), signature)`.
- **Meta Cloud API**:
  Diverifikasi pada `backend/app/api/meta_pilot.py` dan `valid_meta_signature()` di `backend/app/integrations/whatsapp/__init__.py`. Signature diekstrak dari header `X-Hub-Signature-256`, memisahkan prefix `sha256=` dan mencocokkan digest HMAC dengan `meta_app_secret`.

### 5.2 Perlindungan Replay & Idempotensi Pesan
- Sistem menerapkan penyimpanan lokal terenkripsi SQLite (`LocalQueue`, `WebhookInbox`) dan PostgreSQL (`MetaInbox`, `PilotEvent`).
- Setiap pesan masuk diidentifikasi menggunakan kunci deduplikasi unik:
  $$\text{Deduplication Key} = \text{SHA256}(\text{WAMID})$$
- Transisi status pesan inbound dijamin atomik:
  $$\text{RECEIVED} \longrightarrow \text{PROCESSING} \longrightarrow \text{PROCESSED} \quad (\text{atau } \text{FAILED})$$
- Jika event yang sama dikirim ulang oleh provider (retry), sistem mendeteksi keberadaan kunci di database dan mengembalikan HTTP 200 tanpa mengeksekusi ulang FSM percakapan atau memicu balasan ganda.

### 5.3 Enkripsi PII dan Penyimpanan Kredensial
- **Enkripsi At-Rest**: Seluruh nomor telepon pelanggan, teks pesan, dan kredensial voucher dienkripsi menggunakan Fernet (`cryptography.fernet.Fernet`) dengan kunci simetris 256-bit (`BICONNECT_BOT_ENCRYPTION_KEY` / `BICONNECT_META_PILOT_ENCRYPTION_KEY`).
- **Penyimpanan Token**: Semua token sensitif dibungkus dalam tipe `pydantic.SecretStr` pada `backend/app/core/config.py`. Tidak ada token yang dicetak dalam log aplikasi (`hide_parameters=True`, `hide_input_in_errors=True`).

### 5.4 Autentikasi dan Otorisasi Perintah Admin
- Perintah admin M7 dilindungi oleh pemeriksaan ganda:
  1. Nomor WhatsApp pengirim harus terdaftar dalam daftar admin resmi.
  2. Rate limiting ketat: maksimal 30 perintah per menit per percakapan.
  3. Setiap eksekusi perintah dicatat dalam audit trail `BotOutbox` dengan status `AUTHORIZED_READ_ONLY`.

---

## 6. RENCANA MIGRASI BERTAHAP KE META WHATSAPP CLOUD API

Migrasi dirancang menggunakan strategi **Strangler Fig Pattern** dengan perantara antarmuka gateway terpadu (*Unified WhatsApp Gateway Interface*). Strategi ini memastikan tidak ada penghentian layanan mendadak dan meminimalkan risiko regresi.

```
                  Unified WhatsApp Gateway Interface
                    [ WhatsAppAdapterInterface ]
                                 ▲
                                 │
                 ┌───────────────┴───────────────┐
                 │                               │
       [ ApiCoIdAdapter ]             [ MetaCloudAdapter ]
      (Existing Provider)             (Target Provider)
                 │                               │
                 ▼                               ▼
       API.CO.ID Gateway               Meta Graph API v18.0+
```

### Tahap 1: Pembentukan Gateway Interface & Abstraksi Wire Contract
- **Tindakan**:
  Membuat interface abstrak `WhatsAppAdapterInterface` dengan metode kanonikal:
  - `send_text(recipient: str, text: str) -> str`
  - `send_interactive_list(recipient: str, message: ListMessage) -> str`
  - `send_interactive_buttons(recipient: str, message: ButtonMessage) -> str`
  - `send_template(recipient: str, template_name: str, language: str, components: list) -> str`
- **Output**: Membungkus `ApiCoIdAdapter` dan `CloudApiOfflineAdapter` ke dalam interface yang seragam.

### Tahap 2: Standardisasi Webhook Ingress Meta Resmi
- **Tindakan**:
  Mengaktifkan endpoint ingress `/bot/meta/webhook` untuk mendukung siklus hidup webhook Meta:
  1. Menangani verifikasi handshake GET (`hub.challenge`) secara permanen.
  2. Menerima payload POST Meta standar, memvalidasi `X-Hub-Signature-256`.
  3. Mengurai objek `entry[].changes[].value.messages[]` langsung ke model `Inbound`.
- **Output**: Endpoint siap diverifikasi secara resmi di Meta App Dashboard.

### Tahap 3: Implementasi Outbound Client Meta & Manajemen Template
- **Tindakan**:
  1. Mengimplementasikan `MetaCloudLiveAdapter` menggunakan `httpx.AsyncClient` yang mengirim request langsung ke `https://graph.facebook.com/v18.0/{meta_phone_number_id}/messages`.
  2. Menyiapkan template pesan resmi di Meta Business Manager untuk notifikasi kedaluwarsa H-1:
     - Nama Template: `biconnect_expiry_notice` (Kategori: UTILITY, Bahasa: Indonesian).
     - Nama Template: `biconnect_expiry_offer` (Kategori: UTILITY, Bahasa: Indonesian, dengan tombol aksi interaktif).
  3. Memastikan penanganan jendela percakapan 24 jam (*24-hour customer service window*): pesan bebas dikirim dalam sesi 24 jam; template pesan dikirim untuk inisiasi bisnis di luar jendela 24 jam.

### Tahap 4: Pengujian Staging & Shadow Pilot (Zero Dual-Reply)
- **Tindakan**:
  1. Melakukan pengujian pilot pada nomor penguji resmi menggunakan Meta Test Number / WABA sandbox.
  2. Mengaktifkan perlindungan `sender_lease()` dari `channel_registry.py` untuk mengunci pengirim:
     - Hanya SATU provider yang dapat mengirim pesan pada satu waktu untuk nomor pengirim tertentu.
     - Memastikan tidak ada worker API.CO.ID dan Meta yang aktif bersamaan pada host pengujian.
  3. Memverifikasi seluruh 11 state percakapan dan 8 paket internet melalui Meta Cloud API.

### Tahap 5: Cutover Produksi & Decommissioning API.CO.ID
- **Tindakan**:
  1. Memindahkan nomor bisnis utama ke Meta WhatsApp Cloud API resmi (WABA).
  2. Mengubah switch konfigurasi:
     ```env
     BICONNECT_WHATSAPP_PROVIDER=META_CLOUD
     BICONNECT_API_CO_ID_MODE=OFF
     ```
  3. Mematikan rute webhook API.CO.ID (`api_co_id_native_webhook_mode = 'OFF'`).
  4. Mengarsipkan antrean SQLite API.CO.ID lama secara aman.

---

## 7. MATRIKS RISIKO TEKNIS & STRATEGI MITIGASI

| Risiko Teknis | Tingkat Risiko | Dampak Potensial | Strategi Mitigasi Arsitektur |
| :--- | :---: | :--- | :--- |
| **Penutupan Jendela Percakapan 24 Jam Meta** | **TINGGI** | Pesan balasan bot atau notifikasi H-1 ditolak oleh Meta dengan error `#131047` (*Re-engagement message*). | 1. Semua balasan otomatis dari FSM hanya merespons pesan masuk pelanggan (selalu dalam jendela 24 jam).<br>2. Notifikasi H-1 wajib menggunakan Template Pesan kategori Utility yang telah disetujui Meta. |
| **Balasan Ganda (*Dual-Reply*)** | **TINGGI** | Pelanggan menerima dua pesan balasan identik dari API.CO.ID dan Meta Cloud API secara bersamaan. | Penegakan `channel_registry.py:sender_lease()` dengan kunci eksklusif host (`BICONNECT_REAL_TRANSPORT`), mematikan worker provider lama secara deterministik sebelum provider baru diaktifkan. |
| **Batasan Karakter Pesan Interaktif Meta** | **SEDANG** | Pesan interaktif ditolak oleh Meta API karena melebihi batas (Judul baris List > 24 karakter, Body > 1024 karakter, Judul Tombol > 20 karakter). | Pydantic model pada `interactive_messages.py` sudah menerapkan validator ketat (`min_length`, `max_length`). Validasi wire contract memotong atau menolak pesan sebelum keluar ke jaringan. |
| **Rate Limiting Meta Graph API** | **SEDANG** | Lonjakan pesan menyebabkan HTTP 429 dari Graph API (batas Tier 1: 1.000 percakapan/24 jam). | Menerapkan `LocalQueue` outbox dengan backoff eksponensial dan pembacaan header `Retry-After`. Notifikasi antrean diproses secara bertahap (*rate-throttled*). |
| **Keterlambatan Persetujuan Template Meta** | **RENDAH** | Template pesan notifikasi H-1 ditolak atau tertunda di dashboard Meta Review. | Menyiapkan template bertipe UTILITY murni tanpa unsur promosi atau pemasaran agresif, diajukan minimal 7 hari sebelum tanggal cutover. |

---

## 8. KRITERIA KEBERTERIMAAN (ACCEPTANCE CRITERIA) & MATRIKS UJI

Sebelum migrasi ke Meta WhatsApp Cloud API dinyatakan siap untuk lingkungan produksi (*production sign-off*), seluruh kriteria berikut wajib terpenuhi:

### 8.1 Matriks Uji Wajib (Verification Test Matrix)

| Kategori Pengujian | Komponen yang Diuji | Skenario Uji | Kriteria Kelulusan |
| :--- | :--- | :--- | :--- |
| **Webhook Handshake** | `GET /bot/meta/webhook` | Meta mengirim request validasi dengan query token dan challenge. | Status HTTP 200, mengembalikan nilai exact `hub.challenge`. Menolak token palsu dengan HTTP 403. |
| **Signature Validation** | `POST /bot/meta/webhook` | Mengirim payload webhook dengan signature valid, signature palsu, dan body kosong. | Payload valid diterima (HTTP 200); signature palsu ditolak (HTTP 403); body > 64 KB ditolak (HTTP 413). |
| **Deduplikasi Inbound** | Ingress & Deduplication Store | Mengirim webhook inbound yang sama sebanyak 3 kali berturut-turut. | Pesan pertama diproses; pesan kedua dan ketiga mengembalikan HTTP 200 tanpa memicu balasan atau mutasi database. |
| **Wire Contract Interaktif** | `ListMessage` & `ButtonMessage` | Serialisasi pesan katalog 8 paket dan tombol navigasi detail. | Payload 100% valid terhadap schema Meta Cloud API v18.0. Maksimal 10 baris pada List, 3 tombol pada Button. |
| **Integritas Navigasi FSM** | `CustomerSessionRouter` | Uji alur 11 state: `Halo` $\rightarrow$ `Pilih 1 (Katalog)` $\rightarrow$ `Pilih 5 (Paket 50 GB)` $\rightarrow$ `Kembali` $\rightarrow$ `Menu`. | State berpindah dengan benar ke `PACKAGE_DETAIL` untuk 50 GB (bukan `UNBIND_REPLY`). Tombol kembali mengembalikan ke state sebelumnya. |
| **Katalog Kanonikal** | `domain/packages.py` | Validasi harga dan spesifikasi 8 paket internet. | Paket 5 GB / 1 hari menampilkan harga **Rp11.000**. Paket 140 GB dan 190 GB ditandai profil MOCK ONLY. |
| **Isolasi Transaksi & Guardrail** | Payment & Ruijie Engine | Simulasi pembelian paket melalui WhatsApp hingga terbit kode voucher demo. | Tidak ada pemanggilan API Ruijie LIVE; tidak ada charge kartu kredit/QRIS nyata; voucher demo bertanda simulasi. |
| **Admin Authorization** | M7 Admin Commands | Pengiriman perintah admin dari nomor tidak berizin dan nomor berizin. | Nomor tidak berizin menerima penolakan/bantuan publik; nomor berizin menerima data ringkasan jaringan read-only. |

---

## 9. KESIMPULAN ARSITEKTURAL

1. **Kesiapan Fondasi BiConnect**: Arsitektur BiConnect v1.0.0-RC1 telah dirancang secara modular dan *future-proof*. Pemisahan yang bersih antara FSM percakapan, model data kanonikal, dan layer transport jaringan memungkinkan migrasi ke WhatsApp Cloud API resmi Meta dilakukan dengan lancar.
2. **Tanpa Rewrite Logika Bisnis**: Tidak ada logika bisnis inti (katalog 8 paket, pemesanan voucher, simulasi pembayaran, pengecekan kuota, atau perintah admin jaringan) yang perlu ditulis ulang. Perubahan hanya terkonsentrasi pada layer gateway/transport adapter (`WhatsAppAdapterInterface`).
3. **Keamanan & Keandalan Terjamin**: Mekanisme `sender_lease()`, validasi signature HMAC SHA-256, deduplikasi berbasis WAMID, dan enkripsi Fernet menjamin keamanan sistem selama maupun setelah proses migrasi.

---
*Dokumen ini diterbitkan sebagai laporan resmi arsitektur BiConnect dan menjadi acuan utama pelaksanaan migrasi WhatsApp Meta Cloud API.*

