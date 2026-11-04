# BICONNECT — SIMPLE VOUCHER CODE UNBIND AUDIT REPORT

**Document ID**: `BICONNECT-DOC-UNBIND-01`  
**Date**: 4 November 2026  
**Status**: APPROVED & VERIFIED IN CODE  
**Workspace**: `C:\Users\CYBORG\BiConnect`  
**Classification**: Technical Architecture, Security Audit & Quality Assurance  

---

## 1. RINGKASAN EKSEKUTIF

Fitur **Kelola Perangkat → Ganti HP / Lepas MAC** telah diperbarui menjadi alur mandiri berbasis **Kode Voucher**. Pelanggan tidak lagi diwajibkan melakukan:
- ❌ Verifikasi kepemilikan nomor WhatsApp pengirim
- ❌ Verifikasi One-Time Password (OTP) via SMS/WhatsApp
- ❌ Pengisian PIN atau password tambahan
- ❌ Pendaftaran akun pelanggan

Alur baru memperlakukan kode voucher sebagai **kredensial pembawa (*bearer credential*)**. Pelanggan cukup mengirimkan kode voucher aktif untuk mengidentifikasi ikatan perangkat (MAC) yang ingin dilepas.

---

## 2. ARSITEKTUR ALUR PERCAKAPAN (END-TO-END FSM)

Alur pelepasan perangkat diimplementasikan pada [`CustomerSessionRouter`](file:///c:/Users/CYBORG/BiConnect/backend/app/services/customer_router.py) dengan transisi state machine yang bersih:

```
[MENU]
  │
  ├──► Pelanggan memilih "Kelola Perangkat" (menu_devices)
  │
[DEVICES]
  │
  ├──► Pelanggan memilih "Ganti HP / Unbind" (dev_unbind)
  │
[UNBIND (Input Voucher)]
  │
  ├──► Bot meminta: "Silakan masukkan Kode Voucher (contoh: VC-80GB-ABCD)"
  │
  ├──► Pelanggan mengirimkan kode voucher
  │     │
  │     ├── [Gagal] Tidak ditemukan / Format salah ──► Hitung percobaan, jika 5x ──► [RATE LIMITED]
  │     ├── [Gagal] Status tidak aktif (EXPIRED/USED) ──► Tolak dengan penjelasan status
  │     ├── [Gagal] Belum ada MAC terikat (0 HP) ──► Info voucher siap pakai di HP baru
  │     │
  │     ├── [Sukses] Terikat 1 MAC ──► [UNBIND_CONFIRM]
  │     └── [Sukses] Terikat >1 MAC (Multi-Device) ──► [UNBIND_SELECT_DEVICE]
  │
[UNBIND_SELECT_DEVICE]
  │
  ├──► Tampilkan daftar perangkat dengan MAC termasker (HP 1, HP 2)
  └──► Pelanggan memilih perangkat ──► [UNBIND_CONFIRM]
  │
[UNBIND_CONFIRM]
  │
  ├──► Tampilkan detail konfirmasi, peringatan kredensial pembawa & Token Tindakan
  ├──► Pelanggan menekan "Konfirmasi Lepas" (btn_confirm_unbind)
  │
[EKSEKUSI UNBIND & TIKET OPERATOR]
  │
  ├── Ruijie Live Unbind: DISABLED (BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false)
  ├── Buat tiket antrean operator (UNB-YYYYMMDD-XXXX) di customer_vault.sqlite
  └── Bot mengirimkan bukti tiket resmi dengan status MENUNGGU PELEPASAN OLEH OPERATOR
```

---

## 3. ANALISIS KEAMANAN & PENGAMAN MINIMAL

Implementasi mencakup seluruh guardrail keamanan yang disyaratkan:

### 3.1. Kredensial Pembawa (*Bearer Credential Risk & Mitigation*)
- **Karakteristik**: Kode voucher bertindak seperti kunci fisik. Siapa pun yang mengetahui kode voucher dapat meminta pelepasan ikatan MAC perangkat lama agar HP baru dapat terhubung.
- **Risiko**: Jika pelanggan membagikan kode voucher kepada pihak lain, pihak tersebut dapat mengambil alih sesi hotspot di HP miliknya.
- **Mitigasi**:
  1. Bot secara transparan menyertakan peringatan keamanan pada pesan konfirmasi:  
     `"⚠️ Peringatan: Kode voucher adalah kredensial pembawa. Pelepasan ini akan memutuskan sambungan perangkat lama agar HP baru dapat login."`
  2. Rate limit ketat membatasi tebakan kode voucher acak.
  3. Konfirmasi eksplisit wajib dilakukan sebelum tiket dicatat.

### 3.2. Rate Limiting Percobaan Kode Voucher
- Komponen: [`VoucherAttemptRateLimiter`](file:///c:/Users/CYBORG/BiConnect/backend/app/services/customer_router.py)
- Parameter:
  - Maksimal percobaan salah: **5 kali**
  - Jendela waktu (*sliding window*): **15 menit (900 detik)**
- Tindakan: Jika pelanggan salah memasukkan kode sebanyak 5 kali berturut-turut, fitur unbind untuk nomor WhatsApp tersebut dibekukan sementara selama 15 menit dengan pesan error HTTP 429 / `UNBIND_RATE_LIMITED_REPLY`.

### 3.3. Idempotency & Konfirmasi Ganda
- Jika pelanggan menekan tombol konfirmasi unbind berulang kali (akibat delay jaringan atau klik ganda), sistem memeriksa `self.last_unbind_req_id`.
- Permintaan kedua dan seterusnya mengembalikan pesan tiket asli yang sama tanpa membuat duplikasi baris di tabel `device_unbind_requests` dan tanpa mencatat duplikasi event outbound.

### 3.4. Lock per Voucher (*Concurrency Guard*)
- Komponen: `get_voucher_lock(voucher_code: str) -> threading.Lock`
- Mengamankan proses unbind dari *race condition* jika dua thread memproses pelepasan perangkat untuk kode voucher yang sama secara simultan.

### 3.5. Session TTL (Batas Masa Aktif Sesi)
- State `UNBIND`, `UNBIND_CONFIRM`, dan `UNBIND_SELECT_DEVICE` dilengkapi timestamp aktivitas `self.last_activity_time`.
- Jika sesi tidak aktif melebihi **15 menit (900 detik)**, router secara otomatis mengembalikan state pelanggan ke `MENU` dengan pesan notifikasi kedaluwarsa sesi (`SESSION_EXPIRED_REPLY`).

### 3.6. Masked MAC & Masked Voucher (Perlindungan Privasi Log)
- **Masked MAC**: Seluruh representasi MAC address disamarkan dengan pola:  
  `00:1A:2B:3C:D4:E5` ➔ `00:1A:***:D4:E5`
- **Masked Voucher**: Kode voucher disamarkan di seluruh log audit dan antarmuka pesan:  
  `VC-80GB-ABCD` ➔ `VC-80GB-***`
- **Audit Trail**: Disimpan secara terstruktur di `.private/api_co_id_live_audit.jsonl` tanpa pernah memuat kode voucher lengkap atau MAC terbuka.

### 3.7. Integritas Akuntansi Voucher (*Unchanged Accounting*)
Pelepasan perangkat hanya menghapus MAC terikat dari daftar `bound_devices`. Sistem **dilarang keras dan tidak mengubah**:
- Sisa kuota (`quota_remaining_mb`, `quota_bytes`)
- Kuota total paket (`quota_mb`)
- Masa aktif (`expires_at_iso`, `duration_minutes`)
- Batas bandwidth/kecepatan (`speed_mbps`)
- Pengaturan jaringan hotspot

---

## 4. STATUS GATEWAY RUIJIE CLOUD

Berdasarkan audit resmi dokumen **Ruijie Cloud API Reference Manual V2.0.3 (27 Mei 2026)**:
- Vendor Ruijie Cloud **belum menyediakan endpoint resmi OpenAPI untuk melepaskan MAC voucher** (`UNBIND_API_NOT_VERIFIED`).
- Parameter konfigurasi wajib dipertahankan:
  ```env
  BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false
  ```
- **Prinsip Kejujuran Telemetri**: Selama endpoint resmi vendor belum tersedia dan diotorisasi, bot **tidak boleh mengklaim unbind otomatis telah berhasil di Ruijie live**. Bot secara jujur menginformasikan:
  ```
  ✅ PERMINTAAN LEPAS MAC DITERIMA
  • Tiket: UNB-20261104-D4E5
  • Voucher: VC-80GB-***
  • MAC Perangkat: 00:1A:***:D4:E5
  • Status: MENUNGGU PELEPASAN OLEH OPERATOR

  ⚠️ Catatan: Ruijie Cloud belum menyediakan API pelepasan MAC otomatis. Permintaan Anda telah dicatat dalam antrean operator dan akan diproses manual tanpa mengubah kuota atau masa aktif voucher Anda.
  ```

---

## 5. HASIL VERIFIKASI & PENGUJIAN OTOMATIS

### 5.1. Rincian Suite Khusus: `test_simple_voucher_unbind.py` (10/10 PASS)

| No | Kasus Uji | Skenario | Hasil |
|:---|:---|:---|:---:|
| 1 | `test_01_valid_voucher_single_mac_flow` | Voucher valid 1 MAC ➔ Minta kode ➔ Konfirmasi ➔ Buat tiket | **PASS** |
| 2 | `test_02_invalid_voucher_code_rejected` | Voucher tidak ada ➔ Ditolak dengan sisa kesempatan | **PASS** |
| 3 | `test_03_expired_voucher_rejected` | Voucher habis masa aktif ➔ Ditolak dengan tanggal kadaluwarsa | **PASS** |
| 4 | `test_04_voucher_without_bound_mac_notified` | Voucher belum ada MAC ➔ Diinfokan siap pakai di HP baru | **PASS** |
| 5 | `test_05_multi_device_voucher_device_selection` | Voucher 2 HP ➔ Menu pilih perangkat ➔ Lepas HP yang dipilih | **PASS** |
| 6 | `test_06_repeated_invalid_input_rate_limited` | 5 kali input salah ➔ Terblokir rate limit 15 menit | **PASS** |
| 7 | `test_07_idempotent_double_confirmation` | Konfirmasi ganda ➔ Mengembalikan tiket sama tanpa duplikasi | **PASS** |
| 8 | `test_08_session_ttl_expiration` | Inaktivitas > 15 menit ➔ Reset ke Menu dengan pesan sesi habis | **PASS** |
| 9 | `test_09_ruijie_unbind_disabled_creates_operator_ticket` | Unbind Ruijie false ➔ Buat tiket antrean operator jujur | **PASS** |
| 10 | `test_10_regression_all_eight_packages_and_catalog_intact` | Katalog 8 paket dan navigasi pembelian tidak terganggu | **PASS** |

### 5.2. Master Comprehensive Regression Suite (142 / 142 PASS - 100% SUKSES)

Runner terpadu [`scratch/run_comprehensive_suite.py`](file:///c:/Users/CYBORG/BiConnect/scratch/run_comprehensive_suite.py) dijalankan melintasi seluruh 20 modul pengujian:

```
==========================================================================================
TEST MODULE                            | TESTS  | PASS   | FAIL   | ERR   | STATUS
------------------------------------------------------------------------------------------
test_all_package_integrity             | 13     | 13     | 0      | 0     | PASS
test_package_integrity                 | 6      | 6      | 0      | 0     | PASS
test_payment_separation                | 1      | 1      | 0      | 0     | PASS
test_kelola_perangkat                  | 4      | 4      | 0      | 0     | PASS
test_simple_voucher_unbind             | 10     | 10     | 0      | 0     | PASS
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
GRAND TOTAL: 142 TESTS RUN | 142 PASSED | 0 FAILED | 0 ERRORS | TIME: 29.13s
==========================================================================================
```

### 5.3. Acceptance 8 Paket Katalog Resmi (8 / 8 PASS - 100% SUKSES)
Harness simulasi [`simulate_api_co_id_package_acceptance.py`](file:///c:/Users/CYBORG/BiConnect/backend/scripts/simulate_api_co_id_package_acceptance.py) mengonfirmasi seluruh 8 paket internet tetap berfungsi sempurna:
- `8JAM_2GB` (2 GB / 8 Jam / Rp6.000 / 1 HP): **PASS**
- `1HARI_5GB` (5 GB / 1 Hari / Rp11.000 / 1 HP): **PASS**
- `3HARI_12GB` (12 GB / 3 Hari / Rp22.000 / 1 HP): **PASS**
- `7HARI_25GB` (25 GB / 7 Hari / Rp40.000 / 1 HP): **PASS**
- `14HARI_50GB` (50 GB / 14 Hari / Rp65.000 / 1 HP): **PASS**
- `30HARI_80GB` (80 GB / 30 Hari / Rp100.000 / 1 HP): **PASS**
- `30HARI_140GB_2HP` (140 GB / 30 Hari / Rp150.000 / 2 HP - MOCK): **PASS**
- `30HARI_190GB_3HP` (190 GB / 30 Hari / Rp200.000 / 3 HP - MOCK): **PASS**

---

## 6. KESIMPULAN & REKOMENDASI OPERATOR

1. **Alur Sederhana Siap Digunakan**: Pelanggan kini dapat langsung meminta pelepasan perangkat hanya dengan memasukkan kode voucher yang valid, tanpa hambatan login akun, OTP, atau pencocokan nomor WhatsApp.
2. **Kepatuhan Guardrail**: Seluruh ketentuan keamanan (Rate limit 5x/15m, Idempotensi, Masked MAC, Masked Voucher di Log, Lock per voucher, Session TTL 15m) telah aktif di source code.
3. **Pengelolaan Antrean Tiket**: Operator dapat memantau tabel `device_unbind_requests` pada SQLite/PostgreSQL melalui query `SELECT * FROM device_unbind_requests WHERE status = 'PENDING_OPERATOR'` untuk menindaklanjuti permintaan unbind pelanggan pada dashboard Ruijie Cloud manual sampai vendor menyediakan endpoint API resmi.
