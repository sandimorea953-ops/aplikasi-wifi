# BiConnect — Final System Architecture (v1.0.0-RC1)

**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  
**Revision:** 1.0.0-RC1  
**Date:** 2026-11-02  
**Target Environment:** Dockerized Linux Production Stack / Enterprise Node  

---

## 1. High-Level Architecture Overview

BiConnect adalah platform otomatisasi pengiriman voucher Wi-Fi dan intelijen jaringan terintegrasi berbasis WhatsApp untuk jaringan perhotelan, kampus, dan publik yang ditenagai oleh Ruijie Cloud.

```
                           +---------------------------+
                           |   WhatsApp User Client    |
                           +-------------+-------------+
                                         |
                                         | Inbound / Outbound WhatsApp (E.164)
                                         v
                           +---------------------------+
                           |  API.CO.ID WhatsApp API   |
                           +-------------+-------------+
                                         |
                                         | HTTPS POST Webhook (HMAC-SHA256)
                                         | /webhooks/api-co-id/native (or /webhook/...)
                                         v
+-----------------------------------------------------------------------------------+
| Reverse Proxy (Caddy / Nginx)                                                     |
| TLS 1.3 Termination • HSTS • Security Headers • Rate Limiting (15-30 r/s)       |
| Route /admin* -> Static Admin SPA | Route / -> Static Public Portal               |
| Reverse Proxy /api/*, /webhooks/*, /payments/* -> Backend Port 8000               |
+----------------------------------------+------------------------------------------+
                                         |
                                         | HTTP (Port 8000, Non-Root appuser)
                                         v
+-----------------------------------------------------------------------------------+
| BiConnect FastAPI Application Server                                              |
|                                                                                   |
|  +------------------------+  +------------------------+  +---------------------+  |
|  | Webhook Ingestion Gate |  | CustomerSessionRouter  |  | Admin Auth Limiter  |  |
|  |  * HMAC-SHA256 Check   |  |  * Stateful FSM Engine |  |  * Bcrypt Hashing   |  |
|  |  * Envelope Filter     |  |  * 11 Navigation States|  |  * Brute-Force Gate |  |
|  |  * Replay Idempotency  |  |  * Breadcrumb Resolver |  |  * 16 Admin Cmds    |  |
|  +-----------+------------+  +-----------+------------+  +----------+----------+  |
|              |                           |                          |             |
|              +---------------------------+--------------------------+             |
|                                          |                                        |
|  +---------------------------------------v-------------------------------------+  |
|  | Core Integration & Business Logic Layer                                     |  |
|  |  * Order & Voucher Engine (Canonical 8 Packages: 2GB/8jam s/d 190GB/30hari) |  |
|  |  * Safe-Guardrail Payment Broker (DOKU Sandbox / Mock / Midtrans Disabled)   |  |
|  |  * Ruijie Cloud Open API Gateway (Safe Mock Enforced • Live Write Guard)     |  |
|  |  * Persistent Volume Mount /app/.private (Encrypted SQLite Inbox & Queue)   |  |
|  +---------------------------------------+-------------------------------------+  |
+------------------------------------------|----------------------------------------+
                                           |
                                           | PostgreSQL Protocol (Port 5432)
                                           v
+-----------------------------------------------------------------------------------+
| PostgreSQL 17 Database Engine (Alembic Revision 0014)                             |
|  * Jaringan internal terisolasi (biconnect_internal_network, internal: true)       |
|  * orders, vouchers, customers, payment_transactions, admin_audit_log             |
|  * Persistent Volume biconnect_postgres_prod_data                                 |
+-----------------------------------------------------------------------------------+
```

---

## 2. Pemisahan Komponen: API.CO.ID vs Baileys Bridge

- **Produksi (API.CO.ID):**
  - Arsitektur produksi BiConnect menggunakan integrasi resmi API.CO.ID (Webhook + REST API).
  - Webhook dilayani secara kanonikal pada `/webhooks/api-co-id/native` (dengan alias `/webhook/api-co-id/native`).
  - Tidak ada soket WhatsApp aktif yang berjalan di server produksi.
- **Harness Riset (Baileys Bridge):**
  - Modul `whatsapp-bot/bridge` (berbasis Baileys) merupakan harness lokal offline untuk simulasi soket WhatsApp Web.
  - Modul ini **secara tegas tidak dimasukkan dalam deployment produksi** (`deploy/docker-compose.prod.yaml`) guna mencegah dual-worker/duplikasi balasan pada nomor pengirim bisnis yang sama.

---

## 3. Stateful Customer FSM Router (`CustomerSessionRouter`)

BiConnect mengelola alur percakapan pelanggan melalui Finite State Machine (FSM) 11 state yang terisolasi:

```
[MENU] (Layanan 1-8)
  |-- [1] --> [CATALOG] (Katalog 8 Paket)
  |             |-- [1] --> [PACKAGE_DETAIL: 8JAM_2GB (Rp6.000)]
  |             |-- [2] --> [PACKAGE_DETAIL: 1HARI_5GB (Rp11.000)]
  |             |-- [3] --> [PACKAGE_DETAIL: 3HARI_12GB (Rp22.000)]
  |             |-- [4] --> [PACKAGE_DETAIL: 7HARI_25GB (Rp40.000)]
  |             |-- [5] --> [PACKAGE_DETAIL: 14HARI_50GB (Rp65.000)]  <-- Bebas Konflik
  |             |-- [6] --> [PACKAGE_DETAIL: 30HARI_80GB (Rp100.000)]
  |             |-- [7] --> [PACKAGE_DETAIL: 30HARI_140GB_2HP (Rp150.000)]
  |             |-- [8] --> [PACKAGE_DETAIL: 30HARI_190GB_3HP (Rp200.000)]
  |-- [2] --> [QUOTA] (Cek Kuota & Masa Aktif)
  |-- [3] --> [DEVICES] (Perangkat Terhubung)
  |-- [4] --> [HISTORY] (Riwayat Transaksi)
  |-- [5] --> [UNBIND] (Permintaan Unbind MAC)
  |-- [6] --> [REPURCHASE] (Beli Lagi Paket Terakhir)
  |-- [7] --> [SUPPORT] (Bantuan & FAQ)
  |-- [8] --> [ADMIN_CONTACT] (Kontak Operator)
```

**Aturan Resolusi Navigasi:**
1. Masukan angka `5` saat berada di `CATALOG` **selalu** membuka detail paket `14HARI_50GB` (50 GB / 14 Hari / Rp65.000).
2. Masukan angka `5` saat berada di `MENU` membuka formulir pengajuan Unbind MAC.
3. Kata kunci `Kembali` menavigasi mundur 1 tingkat hirarki; `Menu` atau `Halo` selalu mereset state kembali ke `MENU`.

---

## 4. Skema Database & Migrasi Alembic
- **Engine Database:** PostgreSQL 17 dengan driver `psycopg` (v3).
- **Status Migrasi:** Revisi `0014 (head)` terverifikasi aktif.
- **Tabel Inti:** `orders`, `vouchers`, `customer_sessions`, `audit_logs`, `idempotency_records`.
- **Integritas Relasi:** 12 transaksi order historis dan 9 voucher mock terverifikasi utuh tanpa data corrupt.
