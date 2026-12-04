# BICONNECT — PANDUAN PENGGUNA ADMIN (DASHBOARD)
## Admin Operations & Network Intelligence Guide

---

## 1. Akses & Keamanan Dashboard

- **URL Dashboard:** `https://admin.biconnect.click`
- **Port Nginx Internal:** `127.0.0.1:8793`
- **Keamanan:**
  - Dilindungi Cloudflare Access / Authenticated Origin.
  - Token-based administrative session dengan auto-expiry.
  - Rate-limited login endpoint dengan exponential lockout setelah 5x kesalahan.
  - Zero password logging di log sistem.

---

## 2. Navigasi Fitur Dashboard

```mermaid
flowchart LR
    DASH[Admin Dashboard] --> OV[Overview & Telemetry]
    DASH --> ORD[Order Management]
    DASH --> VOUCH[Voucher Inventory]
    DASH --> UNB[Unbind Tickets]
    DASH --> OUT[Durable Outbox Queue]
    DASH --> SEC[Security & Kill-Switch]
```

### 2.1 Ringkasan Operasional (Overview & Telemetry)
- **Status Layanan:** Menampilkan kesehatan `biconnect-backend`, `biconnect-worker`, `nginx`, dan `cloudflared`.
- **Worker Heartbeat:** Menampilkan status terakhir worker (`OK`, `DEGRADED`, `ERROR`), waktu tick terakhir, dan jumlah consecutive errors.
- **Ringkasan Pendapatan:** Total omzet harian, mingguan, dan bulanan terverifikasi dari DOKU QRIS.
- **Metrik Voucher:** Jumlah voucher aktif, terpakai, terkena FUP, dan expired.

### 2.2 Manajemen Pesanan (Order Management)
- **Daftar Pesanan:** Menampilkan ID pesanan (`ORD-***`), nomor pelanggan tersamar (`628956***4660`), paket yang dibeli, nominal (Rp), status pembayaran (`PENDING`, `PAID`), dan status voucher (`FULFILLED`).
- **Rekonsiliasi Manual:** Tombol verifikasi terhadap gateway DOKU jika terdapat delay notifikasi webhook.

### 2.3 Inventori & Sinkronisasi Voucher (Ruijie Cloud)
- **Monitoring Stok:** Jumlah voucher yang tersedia di setiap pool paket (2GB, 5GB, 12GB, 25GB, 50GB, 80GB, 140GB, 190GB).
- **Sinkronisasi Ruijie:** Memeriksa kesesuaian antara database lokal `customer_vault.sqlite` dan Ruijie Cloud Hotspot Open API.
- **Audit Kode Voucher:** Menampilkan status voucher terenkripsi tanpa menampilkan plaintext credential di browser.

### 2.4 Antrean Tiket Lepas Perangkat (Unbind Tickets)
- **Daftar Tiket:** Menampilkan tiket permintaan pelepasan MAC address dari pelanggan.
- **Aksi Operator:**
  - **Start / Klaim Tiket:** Mengunci tiket agar tidak dikerjakan dua operator sekaligus.
  - **Verify & Execute Unbind:** Memanggil API Ruijie Cloud untuk melepaskan MAC binding secara instan.
  - **Tolak Tiket:** Memberikan alasan jika terdeteksi indikasi penyalahgunaan.

### 2.5 Monitoring Durable Outbox (Message Queue)
- **Metrik Antrean:** Menampilkan jumlah pesan dalam status `PENDING`, `PROCESSING`, `SENT`, `FAILED`, dan `DEAD_LETTER`.
- **Poison Message Inspection:** Memeriksa pesan yang gagal terkirim beserta deskripsi error dari provider (misal: nomor WhatsApp tidak valid atau rate limit).
- **Tombol Re-Queue / Retry:** Mengirim ulang pesan yang gagal setelah perbaikan koneksi provider.

---

## 3. Prosedur Darurat & Kill-Switch (Emergency Controls)

### 3.1 Mengaktifkan Emergency Stop (WhatsApp / Penjualan)
Jika terjadi anomali pada provider WhatsApp (misal Meta lockout) atau payment gateway:
1. Masuk ke tab **Emergency Controls**.
2. Klik tombol **ACTIVATE EMERGENCY STOP**.
3. Sistem akan membuat file `/var/lib/biconnect/api-co-id-pilot.stop`.
4. Bot WhatsApp dan gateway webhook seketika membalas HTTP 503 circuit-breaker dan menghentikan seluruh pengiriman outbound.

### 3.2 Mematikan Emergency Stop (Resume Normal Operations)
1. Pastikan kendala provider telah terselesaikan secara tuntas.
2. Klik tombol **DEACTIVATE EMERGENCY STOP** (memerlukan konfirmasi password admin).
3. Sistem menghapus file `/var/lib/biconnect/api-co-id-pilot.stop`.
4. Layanan kembali beroperasi normal secara otomatis.

---

## 4. Log Audit & Kepatuhan Keamanan
- Semua aksi admin (login, claim unbind ticket, trigger retry, toggle emergency stop) dicatat dalam tabel `admin_audit_logs`.
- Riwayat log tidak dapat dihapus melalui antarmuka web (append-only ledger).
