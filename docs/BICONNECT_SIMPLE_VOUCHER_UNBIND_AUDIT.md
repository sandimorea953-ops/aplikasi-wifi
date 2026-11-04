# BICONNECT — SIMPLE VOUCHER CODE UNBIND AUDIT & DATA CONSISTENCY REPORT

**Document ID**: `BICONNECT-DOC-UNBIND-02`  
**Date**: 4 November 2026  
**Status**: APPROVED & VERIFIED IN CODE & TESTS  
**Workspace**: `C:\Users\CYBORG\BiConnect`  
**Classification**: Technical Architecture, Security Audit, Data Consistency & QA Lead Acceptance  

---

## 1. RINGKASAN EKSEKUTIF

Fitur **Kelola Perangkat → Ganti HP / Lepas MAC** berbasis **Kode Voucher** telah melalui audit konsistensi data mendalam dan penguatan arsitektur. 

### Prinsip Utama yang Ditegakkan:
1. **Pemisahan Kredensial & Tanpa Hambatan Akun**: Pelanggan cukup memasukkan kode voucher yang valid tanpa OTP, PIN, login akun, atau pencocokan nomor WhatsApp pengirim. Kode voucher bertindak sebagai **kredensial pembawa (*bearer credential*)**.
2. **Ketiadaan Mutasi Prematur MAC Terikat (*Zero Premature Local MAC Mutation*)**: Pembuatan tiket unbind dengan status `UNBIND_REQUESTED` (alias `PENDING_OPERATOR`) **sama sekali tidak menghapus, mengosongkan, atau mengubah** data `bound_devices` pada database pelanggan (`customer_vault`).
3. **Ruijie Cloud Sebagai Sumber Kebenaran Tunggal (*Authoritative Source of Truth*)**: Ikatan perangkat lokal di sistem BiConnect mencerminkan status resmi jaringan Ruijie Cloud. Status lokal hanya diperbarui setelah verifikasi telemetri Ruijie Cloud mengonfirmasi bahwa MAC target telah terlepas.
4. **Pemisahan Tegas 3 Status Siklus Hidup Tiket**:
   - `UNBIND_REQUESTED`: Pelanggan telah mengajukan permintaan; tiket dicatat dalam antrean operator; MAC tetap terikat.
   - `UNBIND_PROCESSING`: Operator sedang meninjau dan mengeksekusi pelepasan MAC secara manual pada dashboard Ruijie Cloud.
   - `COMPLETED_VERIFIED`: Telemetri Ruijie Cloud mengonfirmasi MAC target telah terlepas; verifikasi dicatat dengan identitas operator dan timestamp; data MAC lokal disinkronkan.
   *(Jika verifikasi gagal di mana MAC masih terdeteksi aktif pada Ruijie, tiket ditahan pada status `PENDING_VERIFICATION` dan pesan sukses tidak dikirim).*
5. **Kejujuran Antarmuka Percakapan**: Sistem dilarang menyatakan `UNBIND_SUCCESS` atau "PERMINTAAN LEPAS MAC BERHASIL" hanya karena tiket dibuat. Header pesan WhatsApp secara jujur menampilkan `📋 TIKET PERMINTAAN LEPAS MAC DITERIMA` dengan status `MENUNGGU PROSES OPERATOR (UNBIND_REQUESTED)`.
6. **Rate Limiting Tahan Restart & Multi-Worker (*Durable Sliding Window*)**: Percobaan kode voucher dicatat pada tabel SQLite/PostgreSQL `voucher_attempt_logs`, mencegah *brute-force* lintas sesi percakapan dan lintas proses worker Uvicorn.
7. **Database-Level Concurrency Lock dengan TTL**: Mengamankan transaksi dari *race condition* multi-worker deployment dengan tabel `voucher_concurrency_locks` dan TTL otomatis 30 detik.
8. **Proteksi Jaringan Live**: Di environment produksi/live, kode voucher dummy/demo (`VC-DEMO-*`, `DEMO-*`) dilarang keras dan otomatis ditolak.

---

## 2. ARSITEKTUR KONSISTENSI DATA & SOURCE OF TRUTH

```
[PELANGGAN WHATSAPP]
        │
        ├── 1. Input Kode Voucher
        │      ├── Live Mode: Validasi voucher Ruijie sah (Tolak VC-DEMO-*)
        │      └── Durable Rate Limit: Max 5 gagal per 15 menit (voucher_attempt_logs)
        │
        ├── 2. Konfirmasi Pelepasan MAC
        │      ├── DB Concurrency Lock (voucher_concurrency_locks, TTL 30s)
        │      ├── Catat Tiket: status = UNBIND_REQUESTED (alias PENDING_OPERATOR)
        │      └── 🛑 LOCAL MAC TIDAK BERUBAH (bound_devices tetap utuh!)
        │
        ▼
[TIKET ANTREAN OPERATOR]
        │
        ├── 3. Operator Menjalankan Proses:
        │      └── status -> UNBIND_PROCESSING (operator_id & timestamp dicatat)
        │
        ├── 4. Operator Eksekusi Manual di Ruijie Cloud Dashboard
        │
        ├── 5. Sinkronisasi Telemetri Ruijie Cloud:
        │      ├── [GAGAL] Target MAC masih aktif di Ruijie:
        │      │     └── status -> PENDING_VERIFICATION (Pesan sukses TIDAK dikirim)
        │      │
        │      └── [SUKSES] Target MAC absen dari Ruijie:
        │            ├── status -> COMPLETED_VERIFIED (verified_at dicatat)
        │            └── SINKRONISASI DATABASE LOKAL (MAC dilepas dari bound_devices)
        │
        ▼
[SELESAI TERVERIFIKASI]
```

---

## 3. AUDIT FORMAL TIKET & OPERATOR VERIFICATION WORKFLOW

### 3.1. Definisi Status Tiket (`UnbindTicketStatus`)
Diimplementasikan pada [`backend/app/domain/customer_store.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/domain/customer_store.py):

| Status Tiket | Definisi Operasional | Mutasi MAC Lokal? | Notifikasi Pelanggan |
|:---|:---|:---:|:---|
| `UNBIND_REQUESTED` | Permintaan tiket dicatat di antrean | **TIDAK** (MAC tetap terikat) | "Tiket Permintaan Diterima (Menunggu Operator)" |
| `PENDING_OPERATOR` | Alias kompatibilitas mundur untuk `UNBIND_REQUESTED` | **TIDAK** | "Tiket Permintaan Diterima (Menunggu Operator)" |
| `UNBIND_PROCESSING` | Operator aktif meninjau & membuka dashboard Ruijie | **TIDAK** | Tiket dalam proses penanganan tim |
| `PENDING_VERIFICATION` | Telemetri Ruijie masih melaporkan MAC terikat | **TIDAK** | Tidak mengirim pesan sukses; tiket ditinjau ulang |
| `COMPLETED_VERIFIED` | Ruijie mengonfirmasi MAC target resmi terlepas | **YA** (Disinkronkan) | "Pelepasan MAC Berhasil Diverifikasi (HP Baru Dapat Login)" |
| `REJECTED` | Permintaan ditolak (fraud, masa aktif habis, dll) | **TIDAK** | Penolakan resmi dengan alasan |

### 3.2. Metodologi `operator_verify_and_complete_unbind`
Metode ini menerima `ruijie_telemetry_macs: list[str]` langsung dari hasil pembacaan telemetri gateway/cloud Ruijie:
1. Normalisasi format MAC target dan seluruh MAC telemetri Ruijie ke format *uppercase, stripped*.
2. Memeriksa apakah `target_mac in ruijie_telemetry_macs`.
3. Jika masih ada:
   - Status diubah ke `PENDING_VERIFICATION`.
   - `operator_id` dan log kegagalan dicatat pada kolom `notes`.
   - Mengembalikan `(False, error_msg, ticket_dict)`.
   - Data `customer_vouchers.bound_devices` **tetap utuh**.
4. Jika tidak ada (sudah terlepas):
   - Status diubah ke `COMPLETED_VERIFIED`.
   - Timestamp `verified_at` dan `resolved_at` dicatat secara atomik.
   - Sinkronisasi lokal dipanggil: `remove_bound_mac_from_voucher(voucher_code, mac_address)`.
   - Mengembalikan `(True, success_msg, ticket_dict)`.

---

## 4. AUDIT CONCURRENCY & RATE LIMITER DURABLE

### 4.1. Durable Rate Limiter Lintas Session & Worker Process
- **Tabel**: `voucher_attempt_logs (id, phone, voucher_code, attempt_time, success)`
- **Mekanisme**: Setiap kegagalan pencarian voucher dicatat secara persisten ke SQLite/PostgreSQL.
- **Kueri Jendela Geser**:
  ```sql
  SELECT COUNT(*) as cnt 
  FROM voucher_attempt_logs 
  WHERE phone = ? AND success = 0 AND attempt_time >= (strftime('%s','now') - 900);
  ```
- **Kelebihan**: Jika server me-restart atau berjalan dengan beberapa *worker processes* Uvicorn, penghitungan kuota percobaan (5x/15 menit) tetap akurat dan tidak dapat di-bypass dengan restart atau pengiriman pesan dari sesi lain.

### 4.2. Database Concurrency Lock dengan Auto-Expiry TTL
- **Tabel**: `voucher_concurrency_locks (voucher_code PRIMARY KEY, locked_by, locked_at, expires_at)`
- **Mekanisme**:
  1. Worker membersihkan kunci usang (`DELETE WHERE expires_at < now`).
  2. Worker melakukan `INSERT INTO voucher_concurrency_locks` dengan TTL 30 detik.
  3. Jika terjadi *conflict* (IntegrityError), worker lain yang mencoba memproses kode voucher yang sama secara bersamaan akan ditolak secara aman dengan pesan:  
     `UNBIND_CONCURRENCY_CONFLICT_REPLY` (HTTP 409).
  4. Kunci dibersihkan secara otomatis di blok `finally` atau kedaluwarsa via TTL jika terjadi *crash*.

---

## 5. VALIDASI KODE VOUCHER PADA JARINGAN LIVE

Di environment live (`BICONNECT_API_CO_ID_MODE=LIVE` atau `ENVIRONMENT=production`):
- Pengecekan dilakukan langsung terhadap tabel `customer_vouchers` hasil provisi transaksi DOKU/Ruijie yang sah.
- Seluruh kode berawalan `VC-DEMO-` atau `DEMO-` langsung ditolak dengan pesan:
  `❌ KODE DEMO TIDAK BERLAKU DI JARINGAN LIVE`
- Bot mencatat event audit `DEMO_VOUCHER_FORBIDDEN_IN_LIVE` (HTTP 403) dan mengurangi kuota percobaan nomor tersebut.

---

## 6. HASIL SUITE PENGUJIAN OTOMATIS

### 6.1. Suite Khusus: `test_simple_voucher_unbind.py` (14 / 14 PASS)

| No | Kasus Uji | Skenario Pengujian | Status |
|:---|:---|:---|:---:|
| 1 | `test_01_valid_voucher_single_mac_flow` | Validasi voucher 1 MAC, tiket `UNBIND_REQUESTED`, MAC lokal tidak berubah | **PASS** |
| 2 | `test_02_invalid_voucher_code_rejected` | Voucher tidak ditemukan ditolak dengan pencocokan exact match & counter | **PASS** |
| 3 | `test_03_expired_voucher_rejected` | Voucher kadaluwarsa ditolak; perangkat tidak dapat dilepas dari voucher mati | **PASS** |
| 4 | `test_04_voucher_without_bound_mac_notified` | Voucher dengan 0 MAC diinfokan langsung siap pakai di HP baru | **PASS** |
| 5 | `test_05_multi_device_voucher_device_selection` | Voucher multi-device (2 HP) menampilkan menu pilih perangkat termasker | **PASS** |
| 6 | `test_06_repeated_invalid_input_rate_limited` | 5x kesalahan input memicu pembekuan 15 menit sliding window | **PASS** |
| 7 | `test_07_idempotent_double_confirmation` | Konfirmasi ganda mengembalikan tiket yang sama tanpa duplikasi | **PASS** |
| 8 | `test_08_session_ttl_expiration` | Inaktivitas > 15 menit me-reset sesi ke MENU secara elegan | **PASS** |
| 9 | `test_09_ruijie_unbind_disabled_creates_operator_ticket` | Safe default: buat tiket jujur tanpa klaim unbind palsu di gateway | **PASS** |
| 10 | `test_10_regression_all_eight_packages_and_catalog_intact` | Integritas seluruh 8 paket kanonikal dan navigasi katalog aman | **PASS** |
| 11 | `test_11_operator_verification_workflow_success_and_failure` | Siklus lengkap: UNBIND_REQUESTED ➔ UNBIND_PROCESSING ➔ PENDING_VERIFICATION (gagal telemetri) ➔ COMPLETED_VERIFIED (sukses telemetri) | **PASS** |
| 12 | `test_12_durable_cross_process_rate_limiter` | Rate limiter durable SQLite terbukti aktif lintas instance worker berbeda | **PASS** |
| 13 | `test_13_database_concurrency_lock` | Kunci konkurensi database dengan TTL mencegah race condition multi-worker | **PASS** |
| 14 | `test_14_live_environment_forbids_demo_vouchers` | Penolakan tegas terhadap kode demo dummy pada mode live | **PASS** |

### 6.2. Master Comprehensive Regression Suite (146 / 146 PASS - 100% SUKSES)

```
==========================================================================================
TEST MODULE                            | TESTS  | PASS   | FAIL   | ERR   | STATUS
------------------------------------------------------------------------------------------
test_all_package_integrity             | 13     | 13     | 0      | 0     | PASS
test_package_integrity                 | 6      | 6      | 0      | 0     | PASS
test_payment_separation                | 1      | 1      | 0      | 0     | PASS
test_kelola_perangkat                  | 4      | 4      | 0      | 0     | PASS
test_simple_voucher_unbind             | 14     | 14     | 0      | 0     | PASS
test_universal_whatsapp                | 4      | 4      | 0      | 0     | PASS
test_reminders_and_templates           | 5      | 5      | 0      | 0     | PASS
test_reminder_worker_e2e               | 4      | 4      | 0      | 0     | PASS
test_repurchase_flow                   | 2      | 2      | 0      | 0     | PASS
test_packages_contract                 | 3      | 3      | 0      | 0     | PASS
test_biconnect_navigation              | 7      | 7      | 0      | 0     | PASS
test_api_co_id_webhook_endpoint        | 7      | 7      | 0      | 0     | PASS
test_whatsapp_interactive_end_to_end   | 15     | 15     | 0      | 0     | PASS
test_unlimited_whatsapp_mode           | 10     | 10     | 0      | 0     | PASS
test_ai_policy_engine                  | 5      | 5      | 0      | 0     | PASS
test_ruijie_gate                       | 19     | 19     | 0      | 0     | PASS
test_doku_crypto                       | 4      | 4      | 0      | 0     | PASS
test_data_contracts                    | 16     | 16     | 0      | 0     | PASS
test_foundation                        | 6      | 6      | 0      | 0     | PASS
test_meta_whatsapp_e2e                 | 1      | 1      | 0      | 0     | PASS
==========================================================================================
GRAND TOTAL: 146 TESTS RUN | 146 PASSED | 0 FAILED | 0 ERRORS | TIME: 28.31s
==========================================================================================
```

### 6.3. Acceptance 8 Paket Resmi (8 / 8 PASS)
Harness `simulate_api_co_id_package_acceptance.py` memvalidasi seluruh siklus 8 paket internet:
- `8JAM_2GB` (2 GB / 8 Jam / Rp6.000 / 1 HP): **PASS**
- `1HARI_5GB` (5 GB / 1 Hari / Rp11.000 / 1 HP): **PASS**
- `3HARI_12GB` (12 GB / 3 Hari / Rp22.000 / 1 HP): **PASS**
- `7HARI_25GB` (25 GB / 7 Hari / Rp40.000 / 1 HP): **PASS**
- `14HARI_50GB` (50 GB / 14 Hari / Rp65.000 / 1 HP): **PASS**
- `30HARI_80GB` (80 GB / 30 Hari / Rp100.000 / 1 HP): **PASS**
- `30HARI_140GB_2HP` (140 GB / 30 Hari / Rp150.000 / 2 HP - MOCK): **PASS**
- `30HARI_190GB_3HP` (190 GB / 30 Hari / Rp200.000 / 3 HP - MOCK): **PASS**

---

## 7. STATUS KESIAPAN LIVE (PRODUCTION READINESS)

1. **Jalur Webhook Aktif**:
   - URL Terverifikasi: `https://duo-participant-vernon-insurance.trycloudflare.com/webhooks/api-co-id/native`
   - Status Ingress: `ready`, mode: `PILOT`, limit: `UNLIMITED`
   - Reminder Scheduler: Berjalan aktif pada background loop.
2. **Kepatuhan Guardrail Operasional**:
   - `BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false` terpasang sebagai proteksi aman.
   - Gateway Ruijie tidak akan menerima perintah unbind tanpa otorisasi manual operator.
   - Database pelanggan mempertahankan integritas MAC terikat secara presisi sesuai kondisi nyata jaringan.
