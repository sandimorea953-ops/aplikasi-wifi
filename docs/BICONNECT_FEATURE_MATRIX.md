# BiConnect — Feature & Capability Matrix (v1.0.0-RC1)

**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  
**Verified On:** 2026-11-02  
**Target:** Production Pre-Flight Audit & Formal Contract Verification  

---

## 1. Core Services Matrix (8 Customer Services)

| Service ID | Service Name | Command / Trigger | Current Implementation Status | Safety Boundary / Operational Notes |
|---|---|---|---|---|
| **1** | Beli Paket Baru (Katalog) | `1`, `Katalog`, `Beli` | **PASS (Stateful FSM)** | Menampilkan 8 paket resmi. Pilihan paket membuka detail dan pembelian simulasi. |
| **2** | Cek Kuota & Masa Aktif | `2`, `Cek Kuota`, `Status` | **PASS (MOCK Data)** | Membaca sisa kuota voucher aktif (e.g. 4.850 MB / 5.120 MB). Tidak ada query live Ruijie. |
| **3** | Informasi Perangkat Terhubung | `3`, `Perangkat`, `Device` | **PASS (MOCK Data)** | Menampilkan daftar MAC dengan masking aman (`02:00:***:12:34`). |
| **4** | Riwayat Transaksi | `4`, `Riwayat`, `History` | **PASS (PostgreSQL DB)** | Menampilkan riwayat transaksi riil dari database PostgreSQL. |
| **5** | Permintaan Unbind MAC | `5`, `Unbind`, `Ganti HP` | **PASS (MOCK Ticket)** | Menerbitkan tiket unbind (`UNBIND-REF-*`). **Zero Ruijie write executed**. |
| **6** | Beli Lagi (Repurchase) | `6`, `Beli Lagi`, `Ulang` | **PASS (Stateful FSM)** | Mengambil paket terakhir pelanggan dan memicu alur perpanjangan 1-klik. |
| **7** | Bantuan & FAQ | `7`, `Bantuan`, `Help` | **PASS (Static Knowledge)** | Memberikan 5 panduan troubleshooting hotspot, area jangkauan, dan kontak CS. |
| **8** | Hubungi Admin / CS | `8`, `Admin`, `CS` | **PASS (Static Contact)** | Menampilkan jalur eskalasi resmi operator tanpa mengekspos endpoint internal. |

---

## 2. Canonical 8-Package Official Catalog Contract

Seluruh paket diverifikasi secara otomatis melalui unit test [`backend/tests/test_packages_contract.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_packages_contract.py) dan wajib memenuhi kontrak bisnis berikut:

| # | Kode Paket | Kuota | Masa Aktif | Batas Perangkat | Harga Resmi (IDR) | Status Implementasi | Catatan Operasional |
|---|---|---|---|---|---|---|---|
| 1 | `8JAM_2GB` | 2 GB (2.048 MB) | 8 Jam (480 mnt) | 1 HP | **Rp6.000** | Production-Ready | Paket transit / harian pendek |
| 2 | `1HARI_5GB` | 5 GB (5.120 MB) | 1 Hari (1.440 mnt) | 1 HP | **Rp11.000** | **Production-Ready** | **Harga resmi final Rp11.000** |
| 3 | `3HARI_12GB` | 12 GB (12.288 MB)| 3 Hari (4.320 mnt) | 1 HP | **Rp22.000** | Production-Ready | Paket short-stay / weekend |
| 4 | `7HARI_25GB` | 25 GB (25.600 MB)| 7 Hari (10.080 mnt)| 1 HP | **Rp40.000** | Production-Ready | Paket mingguan hemat |
| 5 | `14HARI_50GB` | 50 GB (51.200 MB)| 14 Hari (20.160 mnt)| 1 HP | **Rp65.000** | Production-Ready | Paket kuota besar 2 minggu |
| 6 | `30HARI_80GB` | 80 GB (81.920 MB)| 30 Hari (43.200 mnt)| 1 HP | **Rp100.000** | Production-Ready | Paket bulanan single-device |
| 7 | `30HARI_140GB_2HP`| 140 GB (143.360 MB)| 30 Hari (43.200 mnt)| 2 HP | **Rp150.000** | **MOCK ONLY** | Kuota bersama; butuh profil Ruijie multi-MAC |
| 8 | `30HARI_190GB_3HP`| 190 GB (194.560 MB)| 30 Hari (43.200 mnt)| 3 HP | **Rp200.000** | **MOCK ONLY** | Kuota bersama; butuh profil Ruijie multi-MAC |

*Pengujian otomatis menjamin build/CI akan FAIL jika salah satu kuota, durasi, harga, atau batas perangkat di atas berubah.*

---

## 3. Provider Integration & Safety Classification

| Komponen Integrasi | Mekanisme & Route | Status Verifikasi | Batas Pengaman / Guardrail |
|---|---|---|---|
| **WhatsApp Inbound** | POST `/webhooks/api-co-id/native` (alias `/webhook/...`) | **PASS (Verified Live & Offline)** | HMAC-SHA256 fail-closed; 9 pesan inbound live terverifikasi pada HP penguji. |
| **WhatsApp Outbound** | API.CO.ID REST Dispatcher | **PASS (Verified Live & Offline)** | 9 pesan outbound live terverifikasi diterima di HP penguji. |
| **WhatsApp Interactive** | Native List & Reply Buttons | **READY (Offline / Text Fallback)** | Skema native teruji offline; fallback teks bernomor aktif otomatis. |
| **Payment Gateway** | DOKU QRIS Sandbox / Simulator | **PASS (Sandbox / Mock)** | Validasi signature kriptografis aktif; fail-closed behavior terverifikasi. |
| **Payment Gateway** | Midtrans Gateway | **DISABLED (Safe Non-Prod)** | `MIDTRANS_ENABLED=false` terisolasi penuh untuk mencegah biaya riil. |
| **Network Management** | Ruijie Cloud Open API | **MOCK ONLY (Live Blocked)** | Mode `mock`; proteksi `RuijieLiveDisabled` mencegah penulisan live ke gateway. |
| **Admin Operations** | 16 WhatsApp Admin Commands | **PASS (Read-Only Mock)** | Terbatas pada nomor admin resmi; nomor pelanggan biasa ditolak seketika. |
| **WhatsApp Bridge** | Baileys Socket Bridge (`whatsapp-bot/bridge`) | **ISOLATED / EXCLUDED FROM PROD** | Khusus harness testing offline; **dikeluarkan dari stack produksi** guna mencegah dual-worker/duplikasi balasan. |

---

## 4. Ringkasan Kesiapan Evaluasi

- **Katalog Kontrak:** 100% PASS (Memenuhi 8 paket resmi kanonikal).
- **Offline Automated Tests:** 100% PASS (Fastgate 75/75, Navigation 7/7, Contract 3/3, UAT Scenarios 10/10, Frontend 40/40).
- **Sandbox Integration Tests:** 100% PASS (DOKU mock fail-closed, Midtrans safe-disabled, Ruijie mock guard).
- **Aktivasi Produksi:** Tertunda menunggu kredensial produksi Ruijie Cloud dan akun merchant live dari klien.
