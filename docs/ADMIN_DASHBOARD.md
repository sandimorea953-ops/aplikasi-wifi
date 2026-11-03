# Dashboard Admin BiConnect (Milestone 10)

Dashboard lokal read-only: React + TypeScript + Vite, font lokal, Lucide, navy/biru/cyan. Tidak dipasang pada website pelanggan dan tidak melakukan deployment.

## Audit dan arsitektur

`admin-dashboard` sebelumnya kosong. Backend sudah mempunyai order, payment/event Midtrans dan DOKU, mock provisioning job, voucher terenkripsi, delivery outbox. Modul lama dipertahankan. Tidak ada migrasi atau perubahan model database untuk milestone ini.

Frontend mengakses `/api/admin` melalui proxy Vite menuju `http://127.0.0.1:8000/admin`. Endpoint admin dipasang sebagai subaplikasi FastAPI terpisah; dokumentasi publik `/docs` dan integrasi lama tetap tersedia. Semua query admin read-only dan respons memakai daftar field eksplisit. Nomor pelanggan, scope/idempotency key, signature, QR URL, password/ciphertext tidak dikirim.

Halaman: Overview (enam metrik dan grafik 14 hari WIB), Pesanan (pencarian/filter/pagination/detail), Pembayaran (status, referensi dan event verifikasi), Voucher Hotspot (mock/record production, job dan outbox), Paket Internet (enam paket read-only), Pengaturan (identitas layanan dan lingkungan).

Pendapatan nyata selalu Rp0 selama belum ada provider production terverifikasi yang didukung. Pembayaran sukses mock/sandbox dihitung terpisah, hanya bila paid_at dan event sukses terverifikasi tersimpan. Record namespace production bukan bukti voucher aktif. Riwayat detail adalah event tersimpan, bukan ledger lengkap seluruh transisi; tidak ada timestamp pengiriman yang dikarang.

## Jalankan lokal

Prasyarat: PostgreSQL development aktif, konfigurasi database lokal backend sudah benar, migrasi lama sampai `0004`, dependensi backend dan Node >=22.12 tersedia. Launcher tidak membuat data demo atau transaksi.

Terminal PowerShell pertama dari root workspace:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_admin_local.py
```

Masukkan nama pengguna sendiri dan password baru 12-128 karakter ASCII tanpa spasi melalui prompt tersembunyi, lalu konfirmasi. Launcher menaruh hash PBKDF2 di environment proses saja; tidak menulis password/hash ke disk dan tidak mencetaknya. Jangan kirim kredensial ke chat. Port backend 8000 harus bebas; hentikan proses backend lokal sebelumnya jika port dipakai. Launcher hanya menerima environment development, binding loopback, proxy headers nonaktif, access log nonaktif.

Terminal kedua:

```powershell
Set-Location C:\Users\CYBORG\BiConnect\admin-dashboard
npm ci
npm run dev
```

Buka **http://127.0.0.1:5174** lalu masuk memakai kredensial tadi. Database kosong menghasilkan empty state. Refresh halaman menghapus sesi frontend dan meminta login ulang. Logout menghapus kredensial dari memori aplikasi.

## Autentikasi dan konfigurasi

Dedicated HTTP Basic diterapkan server-side pada semua endpoint admin, terpisah dari X-API-Key bot. Password tersimpan sebagai hash PBKDF2-SHA256 (600.000 iterasi, salt acak), verifikasi constant-time. Frontend mengirim Authorization dari memori, tidak memakai localStorage/sessionStorage/cookie/URL. Basic bukan enkripsi; HTTP hanya untuk loopback lokal. Backend environment production menolak admin melalui HTTP. Sebelum production perlu TLS end-to-end, konfigurasi proxy tepercaya, SSO/MFA/session dan otorisasi per pengguna, pembatasan jaringan serta rate limit terdistribusi. Limiter lokal saat ini membatasi lima kegagalan per alamat selama 60 detik, satu proses.

Environment (contoh tanpa rahasia ada pada backend/.env.example):

- `BICONNECT_ADMIN_ENABLED=false` default fail closed.
- `BICONNECT_ADMIN_USERNAME` akun admin terpisah.
- `BICONNECT_ADMIN_PASSWORD_HASH` hash hasil helper `hash_admin_password`, bukan plaintext.
- `BICONNECT_ADMIN_DATA_MODE=operational`; `demo` hanya label untuk database uji terisolasi. Flag tidak otomatis memisahkan/mengisi database. Jangan gunakan label demo pada data operasional.
- `BICONNECT_ADMIN_ALLOWED_ORIGINS=[]` default tidak membuka CORS. Proxy lokal tidak memerlukannya. Jika diperlukan isi daftar JSON origin HTTP(S) eksplisit; wildcard ditolak. Origin bukan pengganti autentikasi.

Seluruh respons admin memakai Cache-Control no-store. Input filter/pagination tidak dipantulkan pada error validasi. Tidak ada credential build-time frontend. Jangan mengaktifkan logging Authorization/request body pada proxy atau layanan eksternal.

## Endpoint GET terautentikasi

- `/admin/me`, `/admin/settings`, `/admin/overview`
- `/admin/orders`: page, page_size (1-50), q (maks64), status enum order, package kode katalog, provider doku_mock/midtrans_sandbox.
- `/admin/orders/{order_id}`: detail metadata, pembayaran, riwayat event tersimpan (maks100 per payment).
- `/admin/payments`: page/page_size, q, provider, status PENDING/PAID/FAILED/EXPIRED/CANCELLED.
- `/admin/vouchers`: page/page_size, mode MOCK(default)/PRODUCTION. Production hanya metadata tabel kredensial, tanpa koneksi gateway atau pengakuan voucher aktif.
- `/admin/provisioning-jobs`, `/admin/deliveries`: page/page_size; namespace mock saja, termasuk job gagal/sebelum voucher ada.
- `/admin/packages`: katalog lama tanpa perubahan.

Tidak ada endpoint write, tombol PAID manual, retry worker, reveal password, atau pengiriman pesan. API admin tidak membuka Swagger/OpenAPI sendiri. API `/health`, `/packages`, `/orders`, `/docs`, `/payments`, `/doku`, `/ruijie` lama dipertahankan.

## Validasi

```powershell
# dari backend, test memakai schema PostgreSQL acak terisolasi; tidak mengubah transaksi lama
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
# dari admin-dashboard
npm run typecheck
npm run lint
npm run test:unit
npm run build
npm test
npm run check:bundle
```

Browser test memakai route fixture berlabel DEMO dan tidak membuat data operasional. Pengujian server nyata menggunakan SQLite dan PostgreSQL yang dimigrasikan, mencakup auth setiap endpoint, penolakan API key bot, HTTPS/loopback/CORS, limiter, pagination/filter, larangan write, metrik verifikasi, pembacaan paralel, dan allowlist metadata voucher/outbox. Hasil aktual dicatat setelah validasi selesai.

## Sebelum production

Selesaikan autentikasi individu + MFA, audit akses, sesi aman, rate limit bersama, backup/pemantauan, deployment admin privat dan CSP/TLS pada reverse proxy. Optimalkan query agregat/proyeksi dan uji beban untuk skala besar. Saat ini beberapa proyeksi melakukan query per record (page dibatasi50). Tambahkan ledger status append-only jika butuh riwayat lengkap. Integrasi pembayaran production, provisioning dan delivery nyata tetap memerlukan persetujuan serta milestone keamanan tersendiri.

## Hasil verifikasi aktual — 25 Oktober 2026

- Backend: **152 lulus, 0 gagal, 0 skipped**, termasuk seluruh 130 tes lama serta 22 tes admin SQLite/PostgreSQL. PostgreSQL development benar-benar digunakan dengan migrasi pada schema uji acak.
- Smoke test read-only database development sebenarnya: **13 GET lulus**, jumlah record order/payment/voucher/job/outbox sebelum dan sesudah sama. Jalankan ulang dengan `backend\.venv\Scripts\python.exe backend\scripts\verify_admin_readonly.py` dari root.
- Frontend: typecheck, ESLint, production build lulus; **4 unit test** dan **30 browser test** lulus di desktop, tablet, smartphone. Browser memakai fixture DEMO terpisah; tes bukan klaim pembayaran nyata atau browser end-to-end terhadap provider luar.
- Axe WCAG A/AA pada overview DEMO: tidak ada pelanggaran otomatis pada tiga viewport. Ini bukan audit aksesibilitas lengkap.
- `npm ci`: 195 paket terpasang, 0 vulnerabilities pada audit saat dijalankan. Ada peringatan deprecation ESLint 9 dari dependency terkunci; peningkatan major perlu audit kompatibilitas terpisah.
- Pemeriksaan bundle: tidak ada pola kredensial yang dikenal atau file privat/source map. Credential lokal tidak dibaca untuk pemindaian.
- Kesalahan query GROUP BY tanggal PostgreSQL dan encoding teks/kontras ditemukan lalu diperbaiki. Tidak ada perubahan database/model/migrasi, integrasi lama, website publik, harga paket, atau gateway. Tidak ada deployment.

## Tambahan Milestone 12 — Review pemulihan sesi

Voucher Hotspot menampilkan audit `/admin/voucher-recovery` dan checklist read-only EG310GH-P-E. Tombol Kick/Unbind masih rancangan disabled; tidak ada Reset atau POST admin recovery. Operasi MOCK hanya pada simulator dengan ownership terverifikasi, bukan halaman pelanggan publik. Lihat [SESSION_RECOVERY.md](SESSION_RECOVERY.md) untuk konfigurasi, invariants dan gerbang production.


## Milestone 12.1 - Inventory reliability

Lihat [INVENTORY_RELIABILITY.md](INVENTORY_RELIABILITY.md) untuk locking NOWAIT, ledger revision0008, fallback terverifikasi, batas riwayat lama, dan panel inventory read-only di Voucher Hotspot admin.


## Milestone 13 - Ruijie Open API foundation

Lihat [RUIJIE_OPEN_API_INTEGRATION.md](RUIJIE_OPEN_API_INTEGRATION.md). Adapter/reader/token manager hanya fake transport; creator production hard-disabled, reconciliation dry-run tidak mengimpor stok, dan panel admin Ruijie Readiness read-only. Tidak ada koneksi live atau migrasi baru; head tetap0008.


## Milestone 13.1 - Delapan paket dan monitoring voucher

Panduan terkini: [MULTI_DEVICE_MONITORING.md](MULTI_DEVICE_MONITORING.md). Dua paket multi-HP hanya MOCK dengan ID cloud belum diketahui; migrasi0009/0010. Monitoring IP/MAC hanya admin terautentikasi, fixture berlabel dan tanpa polling/persistensi tracking; korelasi Ruijie live belum terbukti.


## Admin Real Data Integration - Milestone 2

Lihat [DATA_CONTRACTS.md](DATA_CONTRACTS.md). Kontrak v2 memiliki provenance, freshness, null-vs-zero, pagination completeness dan runtime validation. LIVE tetap dinonaktifkan, tidak ada migrasi baru atau perubahan Midtrans.


## M3A - offline transport readiness

Readiness displays the inactive transport and capability matrix. GET /admin/network-devices and /admin/network-clients are separate from voucher monitoring. Current frontend contracts reject unsolicited LIVE snapshots. No association claim or mutation action is introduced. See [architecture, evidence, configuration and activation checklist](RUIJIE_READ_ONLY_READINESS.md).


## M4 - customer purchase integration (MOCK only)

Current M4 is VOUCHER-ONLY: package -> confirmation -> signed DOKU mock -> inventory allocation or Ruijie mock fallback -> simulated voucher-code delivery. Customers never choose a username/password; account renewal is not a customer purchase feature. Legacy account creation/mutations return 410 by default; historical reads and explicit test-only regressions remain. Admin fulfillment metadata is read-only and excludes credentials and simulated revenue. No new migration, production provider or operational-data change. See [current M4 workflow and evidence](M4_CUSTOMER_PURCHASE.md).


## M5-M6 - Operasi Voucher (lokal MOCK)

Halaman Operasi Voucher menampilkan rekonsiliasi dry-run, stage filter, pagination dan event audit terbaru. Akses baca tetap default. Aksi MOCK memerlukan konfirmasi tombol, login admin server-side dan tambahan kapabilitas simulator lokal; nilai hanya disimpan di memori. Tidak ada tombol PAID atau perubahan financial record. Lihat [M5](M5_VOUCHER_OPERATIONS.md) untuk routes, batas retry dan audit; [laporan](M4_M5_M6_FINAL_ENGINEERING_REPORT.md) untuk bukti tes. Bukan aktivasi admin production atau WhatsApp admin nyata.


## Master continuation: communications and MAC review

New local pages: **WhatsApp & Pelanggan** (authenticated connector health/queue and masked-by-omission internal simulator customer records) and **Permohonan MAC** (saved/current snapshots, ownership reference, approval/rejection, safe notes, audit and refresh). Requests/decisions persist encrypted in the existing outbox. Default is read-only; decisions additionally require the simulator key and explicit confirmation, and only invoke the existing MOCK recovery service. Active/unknown/stale sessions are not kicked automatically. There is no manual-PAID, production unbind/reset, voucher-code table or pairing control here. See BICONNECT_OPERATOR_RUNBOOK.md and BICONNECT_FINAL_UAT_REPORT.md.
# M10: menu admin interaktif read-only

Pada WhatsApp & Pelanggan tersedia Buka Menu Admin Interaktif, dilindungi autentikasi server dashboard. Menu tidak memberi otorisasi lewat nomor WhatsApp dan tidak mengaktifkan mutasi gateway. Lihat [kontrak dan batas LIVE M10](M10_NATIVE_INTERACTIVE.md). Catatan historis di bawah tetap berlaku untuk milestone masing-masing.

