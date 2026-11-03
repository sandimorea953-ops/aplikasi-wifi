# BiConnect — Release Notes: Version 1.0.0-RC1

**Release Tag:** `v1.0.0-RC1`  
**Release Date:** 2026-11-02  
**Target Verdict:** `RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING`  
**Git Branch:** `main`  

---

## 1. Ringkasan Rilis (Release Overview)

BiConnect Version 1.0.0-RC1 merupakan versi **Release Candidate (RC1)** yang lengkap, stabil, dan teruji secara menyeluruh. Seluruh arsitektur backend, FSM router WhatsApp, katalog 8 paket resmi, pengerasan keamanan, aset kontainerisasi, script pemulihan bencana, dan antarmuka operasional telah mencapai kesiapan produksi 100%.

Aktivasi produksi publik ditangguhkan secara terkontrol (*pending activation*) sampai kredensial produksi pihak ketiga (Ruijie Cloud dan Payment Gateway) serta pendaftaran DNS resmi disediakan oleh pemilik proyek.

---

## 2. Pembaruan Kritis & Pencapaian Utama

### 2.1 Audit & Penegakan Kontrak Katalog 8 Paket Resmi
- Mengintegrasikan pengujian kontrak otomatis [`backend/tests/test_packages_contract.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_packages_contract.py) yang memastikan kedelapan paket kanonikal tidak dapat diubah tanpa memicu test failure:
  1. `8JAM_2GB`: 2 GB / 8 Jam / Rp6.000 / 1 HP
  2. `1HARI_5GB`: 5 GB / 1 Hari / **Rp11.000** / 1 HP
  3. `3HARI_12GB`: 12 GB / 3 Hari / Rp22.000 / 1 HP
  4. `7HARI_25GB`: 25 GB / 7 Hari / Rp40.000 / 1 HP
  5. `14HARI_50GB`: 50 GB / 14 Hari / Rp65.000 / 1 HP
  6. `30HARI_80GB`: 80 GB / 30 Hari / Rp100.000 / 1 HP
  7. `30HARI_140GB_2HP`: 140 GB / 30 Hari / Rp150.000 / 2 HP (MOCK ONLY)
  8. `30HARI_190GB_3HP`: 190 GB / 30 Hari / Rp200.000 / 3 HP (MOCK ONLY)
- Seluruh dokumen dan skema frontend disinkronkan secara ketat dengan kontrak ini.

### 2.2 Resolusi Bug Navigasi Angka FSM (`CustomerSessionRouter`)
- Menggantikan flat routing dengan FSM 11 state kontekstual.
- Menuntaskan anomali navigasi di mana opsi `5` di katalog sebelumnya memicu unbind MAC. Sekarang opsi `5` di katalog membuka paket `14HARI_50GB` (50 GB / 14 Hari / Rp65.000), sedangkan opsi `5` di menu utama membuka formulir Unbind MAC.
- Navigasi breadcrumb (`Kembali` untuk mundur 1 tingkat, `Menu` / `Halo` untuk reset) teruji 100%.

### 2.3 Rute Webhook Kanonikal & Kompatibilitas Alias
- Endpoint webhook FastAPI dikonfigurasi untuk melayani rute kanonikal:
  - `POST /webhooks/api-co-id/native`
  - Dan alias: `POST /webhook/api-co-id/native`
- Menjamin tidak ada kegagalan routing 404 jika vendor memanggil bentuk jamak atau tunggal.
- Reverse proxy Caddy dan Nginx dikonfigurasi mencakup kedua rute tersebut.

### 2.4 Verifikasi Runtime Kontainer & Persistensi Data
- Docker image `biconnect-backend:rc1` berhasil dibangun dan diuji runtime pada Docker Engine 29.9.2.
- Kontainer diverifikasi berjalan sebagai user non-root `appuser` (UID 10001) dan merespons healthcheck `/health` dengan HTTP 200.
- Volume persisten `biconnect_backend_private_data` memetakan `/app/.private` untuk menjamin antrian SQLite tidak hilang saat restart.
- Modul Baileys bridge (`whatsapp-bot/bridge`) secara tegas **dikeluarkan dari konfigurasi produksi** untuk mencegah balasan ganda pada nomor bisnis API.CO.ID.

### 2.5 Otomatisasi Disaster Recovery Teruji Biner
- Skrip backup & restore (`backup.ps1`, `restore.ps1`, `backup.sh`, `restore.sh`) diperbarui menggunakan metode streaming biner aman `docker cp`.
- Uji simulasi restore pada database terisolasi berhasil memulihkan 39 tabel publik dan 12 transaksi tanpa merusak integritas database utama.

---

## 3. Hasil Pengujian Keseluruhan (186+ Tests PASS)

- **Package Contract Tests:** 3/3 PASS (Fail-closed jika parameter paket berubah).
- **Navigation FSM Tests:** 7/7 PASS (Respon navigasi 0.002s).
- **Fastgate Suite:** 75/75 PASS.
- **Preflight System Check:** 13/13 PASS.
- **Integrated Offline UAT:** 10/10 PASS (Skenario A - J).
- **Sandbox Integration UAT:** 4/4 PASS.
- **Frontend Suites (3 repos):** 40/40 PASS; 0 bocoran secret pada bundle scan.
- **Deployment Dry-Run Audit:** 13/13 PASS (`DEPLOYMENT_DRY_RUN_PASS`).

---

## 4. Batasan & Syarat Menuju Production Activation

1. **Kredensial Ruijie Cloud:** Menunggu otorisasi tertulis properti dan App ID / Secret resmi.
2. **Kredensial Payment Gateway:** Menunggu persetujuan akun merchant live DOKU / Midtrans.
3. **Penyediaan DNS & SSL:** Menunggu A-Record domain publik ke server produksi.
