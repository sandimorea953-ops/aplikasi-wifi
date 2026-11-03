# BICONNECT — PANDUAN OPERATOR SISTEM (OPERATOR GUIDE)

**Versi:** 1.0.0-RC1  
**Tanggal:** 2026-11-02  
**Target Pengguna:** Administrator Sistem, Operator WhatsApp, Teknisi Jaringan, SRE  
**Status:** RELEASE_CANDIDATE_READY — PRODUCTION_ACTIVATION_PENDING  

---

## 1. ANTARMUKA OPERASIONAL UTAMA (`biconnect.ps1`)

Seluruh rutinitas operasional dapat dijalankan melalui skrip CLI terpadu di root direktori:

```powershell
# 1. Menjalankan audit preflight sistem lengkap (13 kriteria lulus)
.\biconnect.ps1 preflight

# 2. Verifikasi menyeluruh database, fastgate, dan catalog guard
.\biconnect.ps1 verify

# 3. Menjalankan pengujian UAT terintegrasi
.\biconnect.ps1 uat -Mode offline    # 10 skenario lengkap offline
.\biconnect.ps1 uat -Mode sandbox    # Verifikasi mock DOKU & Ruijie guard

# 4. Memeriksa status port jaringan, worker, dan webhook
.\biconnect.ps1 status

# 5. Menghentikan seluruh proses worker, tunnel, dan uvicorn
.\biconnect.ps1 stop

# 6. Menampilkan ringkasan audit log dan metriks UAT terkini
.\biconnect.ps1 report

# 7. Memeriksa kesiapan aset deployment sebelum peluncuran
.\biconnect.ps1 deploy-check
```

---

## 2. 16 PERINTAH ADMIN WHATSAPP (READ-ONLY COMMANDS)

Operator atau Superadmin yang nomor WhatsApp resminya telah terdaftar di `BICONNECT_OFFICIAL_SENDER_PHONE` dapat menjalankan 16 perintah pemantauan langsung dari WhatsApp:

| Perintah | Deskripsi Tindakan | Output yang Dihasilkan |
|---|---|---|
| `!help` / `!bantuan` | Menampilkan panduan seluruh perintah admin | Daftar 16 perintah administrasi lengkap |
| `!status` | Ringkasan kesehatan backend, DB, dan API provider | Uptime, versi RC1, DB status, Alembic 0014 |
| `!vouchers` | Ringkasan inventaris voucher aktif | Total voucher aktif, terpakai, dan sisa |
| `!orders` | Daftar 5 transaksi pembelian terakhir | Order ID, status pembayaran, waktu transaksi |
| `!devices` | Pemantauan perangkat Wi-Fi aktif | Jumlah klien terhubung (MAC disamarkan) |
| `!stats` | Statistik penjualan & voucher hari ini | Total revenue, voucher diterbitkan hari ini |
| `!catalog` | Status katalog dan harga paket aktif | 8 paket resmi & verifikasi 5GB = Rp11.000 |
| `!quota <voucher_id>` | Cek sisa kuota voucher tertentu | Kuota terpakai, sisa MB, waktu kedaluwarsa |
| `!client <mac_address>`| Cek status perangkat di jaringan | Status IP dan AP klien (hanya baca) |
| `!unbind <ticket_id>` | Cek status tiket unbind MAC | Status persetujuan tiket unbind pelanggan |
| `!audit` | 5 log aktivitas keamanan terakhir | Event audit HMAC, order, dan peringatan |
| `!budget` | Status budget pesan outbound | Kuota pesan terpakai vs batas maksimum |
| `!guard` | Status pengaman vendor & payment | Konfirmasi Ruijie MOCK dan Midtrans DISABLED |
| `!ping` | Pemeriksaan latensi jaringan gateway | Respons waktu server (Pong ms) |
| `!version` | Informasi rilis & commit build | Versi v1.0.0-RC1, commit hash, timestamp |
| `!support` | Informasi eskalasi tiket pelanggan | Daftar kontak on-call dan jalur darurat |

*Catatan Keamanan: Perintah admin ditolak secara otomatis jika dikirim oleh nomor pelanggan biasa.*

---

## 3. NAVIGASI FINITE STATE MACHINE (FSM) PELANGGAN

BiConnect menggunakan router stateful `CustomerSessionRouter` dengan 11 status percakapan:

```
[MENU] (1-8)
  |-- [1] --> [CATALOG] (1-8)
  |             |-- [5] --> [PACKAGE_DETAIL: 50GB / 14 Hari / Rp65.000]
  |             |             `-- [Beli] --> [PURCHASE] --> [PAYMENT_MOCK]
  |-- [2] --> [QUOTA] (Cek Kuota & Masa Aktif)
  |-- [3] --> [DEVICES] (Perangkat Terhubung)
  |-- [4] --> [HISTORY] (Riwayat Transaksi)
  |-- [5] --> [UNBIND] (Permintaan Unbind MAC)
  |-- [6] --> [REPURCHASE] (Beli Lagi Paket Terakhir)
  |-- [7] --> [SUPPORT] (Bantuan & FAQ)
  |-- [8] --> [ADMIN_CONTACT] (Kontak Operator)
```

**Aturan Navigasi Penting:**
1. Mengirim `5` saat berada di `CATALOG` **selalu** membuka detail paket kelima (`14HARI_50GB`), bukan menu Unbind.
2. Mengirim `5` saat berada di `MENU` membuka menu Permintaan Unbind MAC.
3. Mengetik `Kembali` mengembalikan posisi satu tingkat ke atas.
4. Mengetik `Menu` atau `Halo` selalu mereset state kembali ke `MENU` utama.

---

## 4. PENANGANAN KENDALA OPERASIONAL (TROUBLESHOOTING)

### Masalah 1: Port Jaringan (8792 / 8000) Terkunci
- **Penyebab:** Worker sebelumnya berhenti tidak normal atau masih ada proses background.
- **Tindakan:** Jalankan perintah pelepasan aman:
  ```powershell
  .\biconnect.ps1 stop
  ```

### Masalah 2: Webhook API.CO.ID Gagal dengan HTTP 403
- **Penyebab:** Signing Secret di portal API.CO.ID tidak cocok dengan `API_CO_ID_WEBHOOK_SECRET`.
- **Tindakan:** Periksa dan samakan kembali string secret di portal API.CO.ID dan file `.env`. Jangan mengubah raw request body.

### Masalah 3: Pelanggan Mengeluh "Voucher Sedang Digunakan"
- **Penyebab:** Perangkat pelanggan berpindah access point atau restart tanpa deautentikasi normal.
- **Tindakan:**
  1. Lakukan **Kick Offline** melalui dashboard admin untuk membersihkan sesi tersangkut.
  2. Jangan memberikan voucher pengganti jika kuota voucher aktif masih mencukupi.

---

## 5. PROSEDUR PENCADANGAN & PEMULIHAN DATABASE

### 5.1 Pencadangan Database (Hot Backup)
Jalankan skrip pencadangan berkala dengan SHA256 integrity check:
```powershell
& deploy\scripts\backup.ps1 -RetentionDays 14
```
File arsip tersimpan di `deploy/backups/biconnect_dump_<dbname>_<timestamp>.sql.gz` disertai file `.sha256`.

### 5.2 Pemulihan Database (Disaster Recovery)
```powershell
& deploy\scripts\restore.ps1 -BackupFile deploy\backups\biconnect_dump_biconnect_prod_20261102_020000.sql.gz
```
Skrip akan memverifikasi checksum SHA256 secara otomatis, memutuskan sesi aktif, dan memulihkan struktur database secara utuh.
