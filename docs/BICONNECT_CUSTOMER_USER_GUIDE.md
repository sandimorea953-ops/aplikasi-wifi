# BICONNECT — PANDUAN PENGGUNA PELANGGAN (WHATSAPP)
## Customer Self-Service & Hotspot Voucher User Guide

---

## 1. Pengenalan BiConnect

BiConnect adalah layanan penyedia voucher WiFi hotspot otomatis melalui WhatsApp. Anda dapat membeli voucher, mengecek sisa kuota dan masa aktif, mengelola perangkat terhubung, hingga melakukan pembelian ulang (repurchase) secara mandiri tanpa perlu mendatangi konter operator.

- **Nomor Layanan WhatsApp:** `+62 851-2111-4667` (Display resmi)
- **Metode Pembayaran:** QRIS (BCA, Mandiri, BRI, BNI, GoPay, OVO, Dana, ShopeePay, LinkAja via DOKU Sandbox/Production).
- **Kecepatan Standar:** 5 Mbps (Profil Kecepatan Resmi).
- **Arsitektur:** Voucher-Only (tanpa akun hotspot terpisah).

---

## 2. Navigasi 8 Menu Utama Pelanggan

Ketik salam apa saja (misal: `Halo`, `Hai`, `Hi`, `Hello`, `P`, `Ping`, `Tes`, `Test`, atau `Menu`) ke WhatsApp BiConnect untuk memunculkan menu interaktif resmi:

| Nomor | Nama Menu | Fungsi |
| :---: | :--- | :--- |
| **1** | **Beli Voucher WiFi** | Menampilkan katalog 8 paket resmi dan memulai pesanan dengan QRIS. |
| **2** | **Cek Kuota dan Masa Aktif** | Mengecek sisa kuota (MB/GB) dan sisa waktu aktif voucher Anda. |
| **3** | **Kelola Perangkat** | Melihat informasi perangkat terikat dan mengajukan pelepasan MAC address perangkat. |
| **4** | **Riwayat Pembelian** | Melihat riwayat transaksi pembelian voucher pelanggan sebelumnya. |
| **5** | **Beli Ulang (Repurchase)** | Fitur 1-klik untuk membeli kembali paket yang sama dari riwayat transaksi terakhir. |
| **6** | **Bantuan Admin** | Menghubungi bantuan operator jika mengalami kendala teknis atau transaksi. |
| **7** | **Informasi Jaringan** | Informasi SSID resmi, status pemeliharaan, dan panduan login portal. |
| **8** | **FAQ** | Pertanyaan umum seputar layanan, kuota, masa aktif, dan ketentuan penggunaan. |

---

## 3. Daftar 8 Paket Internet & Harga Resmi

Katalog paket resmi BiConnect adalah kanonikal dan terlindungi dari manipulasi harga:

| Kode Paket | Nama Paket | Kuota Utama | Masa Aktif | Batas Perangkat | Kecepatan | Harga Resmi (Rp) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `8JAM_2GB` | 2 GB / 8 Jam | 2 GB | 8 Jam (480 menit) | 1 Perangkat (HP) | 5 Mbps | **Rp 6.000** |
| `1HARI_5GB` | 5 GB / 1 Hari | 5 GB | 1 Hari (1.440 menit) | 1 Perangkat (HP) | 5 Mbps | **Rp 11.000** |
| `3HARI_12GB` | 12 GB / 3 Hari | 12 GB | 3 Hari (4.320 menit) | 1 Perangkat (HP) | 5 Mbps | **Rp 22.000** |
| `7HARI_25GB` | 25 GB / 7 Hari | 25 GB | 7 Hari (10.080 menit) | 1 Perangkat (HP) | 5 Mbps | **Rp 40.000** |
| `14HARI_50GB` | 50 GB / 14 Hari | 50 GB | 14 Hari (20.160 menit) | 1 Perangkat (HP) | 5 Mbps | **Rp 65.000** |
| `30HARI_80GB` | 80 GB / 30 Hari | 80 GB | 30 Hari (43.200 menit) | 1 Perangkat (HP) | 5 Mbps | **Rp 100.000** |
| `30HARI_140GB_2HP` | 140 GB / 30 Hari | 140 GB | 30 Hari (43.200 menit) | 2 Perangkat (HP) | 5 Mbps | **Rp 150.000** |
| `30HARI_190GB_3HP` | 190 GB / 30 Hari | 190 GB | 30 Hari (43.200 menit) | 3 Perangkat (HP) | 5 Mbps | **Rp 200.000** |

---

## 4. Langkah Membeli Voucher & Pembayaran QRIS

1. **Buka Menu:** Ketik `Halo` atau `1` untuk memilih `Beli Voucher WiFi`.
2. **Pilih Paket:** Pilih salah satu dari 8 paket resmi melalui Interactive List atau ketik kode paket.
3. **Konfirmasi Pesanan:** Bot menampilkan rincian: Kuota, Durasi, Batas Perangkat, dan Harga Rupiah. Klik `Beli Sekarang`.
4. **Bayar QRIS:** Bot menghasilkan order ID resmi dan tautan checkout pembayaran QRIS yang aman.
   - Buka aplikasi Mobile Banking atau E-Wallet pilihan Anda.
   - Pindai kode QRIS dan selesaikan pembayaran.
5. **Voucher Terbit Otomatis:** Setelah verifikasi callback pembayaran terotentikasi, bot secara otomatis mengirimkan:
   - **Kode Voucher:** Misal `VC-XXXXXXXXXXXX`
   - **Password Voucher:** 6 karakter alfanumerik acak (misal `k7x92m`)
   - **Masa Aktif & Kedaluwarsa:** Waktu kedaluwarsa sesuai paket.
   - **Batas Perangkat:** Maksimal perangkat bersamaan (1, 2, atau 3 HP).

---

## 5. Cara Login & Menghubungkan ke Hotspot WiFi

1. Aktifkan WiFi di perangkat Anda.
2. Hubungkan ke SSID resmi: **`BiConnect Hotspot`**.
3. Captive Portal login akan terbuka secara otomatis.
   - Jika tidak terbuka otomatis, akses alamat portal di browser: `http://login.biconnect.click` atau `http://1.1.1.1`.
4. Masukkan **Kode Voucher** dan **Password** yang Anda peroleh dari WhatsApp.
5. Klik **Login / Hubungkan**. Koneksi internet langsung aktif.

---

## 6. Kebijakan Smart FUP (Fair Usage Policy)

BiConnect menerapkan kebijakan Smart FUP yang transparan:
- **Status NORMAL:** Kecepatan penuh (5 Mbps) selama kuota utama masih tersedia.
- **Status FUP_ACTIVE:** Kuota utama telah habis namun masa aktif voucher belum berakhir. Batas kecepatan dan kuota tambahan diatur oleh gateway Ruijie Cloud sesuai profil jaringan.
- **Status QUOTA_EXHAUSTED / EXPIRED:** Masa aktif voucher telah berakhir. Koneksi internet berhenti dan pelanggan diarahkan untuk melakukan pembelian ulang voucher.
- **Status UNKNOWN:** Jika telemetri gateway belum terhubung atau data FUP eksternal belum diotorisasi, sistem menampilkan status `UNKNOWN` tanpa memalsukan informasi.

---

## 7. Multi-Device & Kelola Perangkat (Menu 3)

- **Paket Multi-Device:** Paket `30HARI_140GB_2HP` mendukung hingga 2 HP, dan `30HARI_190GB_3HP` mendukung hingga 3 HP secara bersamaan.
- **Pelepasan Perangkat (Unbind):**
  1. Pilih Menu `3` (**Kelola Perangkat**).
  2. Bot akan menampilkan daftar perangkat terikat dengan MAC address tersamarkan (masked) untuk privasi.
  3. Ikuti alur konfirmasi untuk melepas ikatan perangkat lama agar voucher dapat digunakan pada perangkat pengganti.
