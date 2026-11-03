# BICONNECT — LAPORAN KESIAPAN PRODUKSI (PRODUCTION READINESS)

**Tanggal:** 2026-11-02  
**Status Keseluruhan:** **OFFLINE & SANDBOX VERIFIED — LIVE BLOCKED AS DESIGNED**  
**Klasifikasi:** Dokumen Evaluasi Arsitektur & Keamanan Menjelang Go-Live

---

## 1. PENILAIAN TINGKAT KESIAPAN (READINESS SCORECARD)

| Area Kesiapan | Status | Penilaian | Catatan Utama |
|---|---|---|---|
| **Arsitektur & Konsep Produk** | **100% READY** | `PRODUCTION_READY` | Murni Voucher-Only, 8 paket katalog final, FSM percakapan bebas username. |
| **Keamanan & Kriptografi** | **100% READY** | `PRODUCTION_READY` | Fernet queue encryption, HMAC-SHA256 signature verification, zero secret leakage. |
| **Database & Migrasi** | **100% READY** | `PRODUCTION_READY` | PostgreSQL diuji pada revisi Alembic 0014, tabel & trigger audit append-only aktif. |
| **Webhook Adapter API.CO.ID** | **95% READY** | `PILOT_READY` | Mendukung text & interactive (list/button), pemisahan WAMID; menunggu verifikasi sampel live pertama. |
| **Pengujian Otomatis (QA)** | **100% READY** | `PRODUCTION_READY` | 75/75 fastgate tests pass; 535 unit tests pass, 0 error, 0 failure. |
| **Midtrans Pembayaran** | **90% READY** | `SANDBOX_READY` | Inisiasi QRIS dan verifikasi webhook idempoten; siap migrasi ke kredensial produksi. |
| **Ruijie Cloud Monitoring** | **85% READY** | `READ_ONLY_READY` | Monitoring status & device presensi siap; live credentials diterima (24 Okt 2026). |
| **Ruijie Cloud Provisioning** | **BLOCKED** | `PENDING_VENDOR_AUTH` | Pembuatan voucher live diblokir fail-closed (`RuijieLiveDisabled`) sampai otorisasi tertulis resmi. |
| **Infrastruktur Webhook Publik** | **80% READY** | `PILOT_READY` | Cloudflare Quick Tunnel ephemeral siap untuk uji coba; memerlukan managed domain untuk produksi permanen. |

---

## 2. RISIKO TERSISA & FAKTOR PEMBLOKIR (REMAINING RISKS & BLOCKERS)

### Blocker 1: Otorisasi Tertulis Ruijie Cloud (LIVE Provisioning)
- **Status:** **BLOCKED BY DESIGN**
- **Penjelasan:** Kredensial Ruijie Cloud (APPID & SECRET KEY) telah diterima pada 24 Oktober 2026, tetapi penggunaannya untuk mutasi pengguna/voucher pada perangkat fisik belum divalidasi live di lapangan.
- **Dampak:** Sistem saat ini menggunakan `MockVoucherProvisioner` di database lokal. Kredensial hotspot yang diterbitkan belum dapat membuka portal WiFi fisik sebelum otorisasi LIVE aktif.
- **Tindakan Pencegahan:** Kode sumber dilindungi oleh `RuijieLiveDisabled`. Inisialisasi client tanpa mock transport sengaja digagalkan agar tidak terjadi token exchange atau perubahan konfigurasi perangkat jaringan tanpa persetujuan.

### Blocker 2: User-Group Multi-Device untuk Paket 7 & 8
- **Status:** **MOCK_ONLY ACTIVE**
- **Penjelasan:** Paket 7 (140 GB, 30 hari, Rp150.000, 2 HP) dan Paket 8 (190 GB, 30 hari, Rp200.000, 3 HP) belum memiliki pemetaan `user_group_id` multi-device yang terkonfirmasi pada Ruijie Cloud AP controller.
- **Dampak:** Jika dipaksakan diproses via gateway live, dapat terjadi kegagalan pembatasan kuota multi-klien pada gateway Ruijie.
- **Tindakan Pencegahan:** Kedua paket bertanda `mock_only=True` pada `PACKAGES`. Service pembayaran (`initiate_qris`) secara otomatis menolak pembelian paket ini via Midtrans dengan HTTP 409 (`Package supports DOKU MOCK only`).

### Blocker 3: Domain Berpemilik (Managed Domain) untuk Webhook HTTPS
- **Status:** **EPHEMERAL PILOT ONLY**
- **Penjelasan:** Pengujian live pilot menggunakan Cloudflare Quick Tunnel (`*.trycloudflare.com`) yang menghasilkan URL acak dan bersifat sementara.
- **Dampak:** Setiap kali tunnel di-restart, URL webhook di portal API.CO.ID harus diperbarui secara manual.
- **Rekomendasi Go-Live:** Sediakan managed domain (misal: `webhook.biconnect.id`) yang terpasang Cloudflare Named Tunnel permanen dengan SSL termination otomatis.

---

## 3. CHECKLIST KEAMANAN & PRIVASI DATA (SECURITY & PRIVACY CHECKLIST)

- [x] **Pencegahan Kebocoran Rahasia (Zero Secret Leak):** Seluruh API key, webhook secret, queue encryption key, dan token akses dibungkus dalam `SecretStr` Pydantic. Tidak ada string rahasia yang tercetak pada stdout, log, atau dokumen publik.
- [x] **Penyamaran Data Pelanggan (PII Masking):**
  - Nomor telepon disamarkan menjadi `628***4667`.
  - MAC address disamarkan menjadi `AA:**:**:**:EF:12`.
- [x] **Integritas Webhook & Rate Limiting:**
  - Header `X-Webhook-Signature` divalidasi via HMAC-SHA256 dengan waktu komparasi konstan (`hmac.compare_digest`).
  - Rate limiting host-shared mencegah banjir request: batas 30 request/menit untuk tanda tangan tidak valid, 30 request/menit untuk request terautentikasi.
- [x] **Enkripsi Data Inbound:**
  - Database SQLite webhook inbox (`api-co-id-native-webhook.sqlite`) mengenkripsi seluruh body payload menggunakan Fernet.
  - Retensi data otomatis: Fungsi `expire_captures()` meredaksi payload data mentah setelah 24 jam menjadi `{"expired": true}` namun tetap mempertahankan event ID dan log audit untuk audit jejak forensik.
- [x] **Isolasi Rute Publik:**
  - Saat receiver webhook publik berjalan, seluruh endpoint sensitif sistem (`/admin`, `/orders`, `/docs`, `/payments`) terisolasi dan mengembalikan respons HTTP 404 Not Found.
- [x] **Advisory Lock Transaksi:**
  - Transaksi pembuatan order dan pembaruan voucher dilindungi oleh PostgreSQL session advisory lock (`pg_advisory_lock`), mencegah race condition antar sesi percakapan WhatsApp.

---

## 4. KESIMPULAN REKOMENDASI GO-LIVE

Sistem BiConnect telah berada pada tingkat kematangan rekayasa perangkat lunak yang tinggi dan siap untuk:
1. Menjalankan pengujian pilot inbound terkontrol (*single tester pilot*) sesuai panduan di `docs/BICONNECT_LIVE_PILOT_RUNBOOK.md`.
2. Menghubungkan gateway pembayaran Midtrans Production setelah merchant account aktif.
3. Mengajukan pengujian otorisasi LIVE resmi kepada pihak Ruijie Networks menggunakan dokumen `docs/RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md`.

