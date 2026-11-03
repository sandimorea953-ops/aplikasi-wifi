# Praktik lokal BiConnect — BICONNECT_DEMO

Mode ini memakai FastAPI, PostgreSQL nyata, simulator WhatsApp dan dashboard yang sudah ada. Pembayaran DOKU, voucher Ruijie dan pengiriman tetap **MOCK**. Tidak ada voucher Wi-Fi aktif, transfer uang atau pesan WhatsApp nyata. Bisnis tetap **voucher-only**: pelanggan tidak membuat username/password atau melakukan renewal akun legacy.

## Persyaratan dan recovery database

Windows 11, Python virtualenv existing `backend/.venv`, Node 24+, dependency frontend existing, Docker Desktop dan Compose PostgreSQL development. Tidak ada instalasi sistem otomatis. Jalankan Docker Desktop melalui Start Menu jika engine berhenti, lalu dari root workspace:

```powershell
docker compose up -d postgres
docker compose exec -T postgres pg_isready -U biconnect_dev -d biconnect_dev
```

Jangan menjalankan `down -v`, menghapus volume atau mencetak `docker compose config` yang dapat memuat password. Credential database tetap pada konfigurasi privat existing. Jika engine/database tidak tersedia, demo PostgreSQL diblokir; unittest SQLite sementara bukan bukti PostgreSQL berhasil.

## Satu perintah untuk mulai

Dari `C:\Users\CYBORG\BiConnect`:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-BiConnect-Demo.ps1
```

ExecutionPolicy di atas hanya untuk proses tersebut, tidak mengubah policy komputer. Terminal tetap terbuka. Profil pertama meminta nama admin, password admin dua kali, serta kunci operator simulator dua kali. Pilih dan simpan sendiri; tidak ada akun/password default atau secret yang dicetak. Password admin 12–128 ASCII tanpa spasi, kunci operator 32–128 karakter huruf/angka/underscore/minus. Tidak perlu mengirimnya ke chat. Restart menggunakan profil tersimpan tanpa meminta identitas baru.

- Simulator: **http://127.0.0.1:5186**
- Dashboard: **http://127.0.0.1:5184**
- Health: **http://127.0.0.1:8012/health**
- Swagger: **http://127.0.0.1:8012/docs**

Masuk simulator dengan kunci operator yang dipilih. Masuk admin dengan nama/password yang dipilih. Semua listener loopback. Tidak ada API.CO.ID worker, tunnel, pairing atau sender nyata dimulai. Port yang sudah digunakan menyebabkan startup ditolak; proses existing tidak dihentikan. Untuk port alternatif gunakan parameter `-BackendPort`, `-SimulatorPort`, `-AdminPort`.

## Coba alur pelanggan

1. Buat percakapan pelanggan simulasi baru pada simulator.
2. Kirim **Halo**, lalu **Paket**. Katalog wajib M9 terdiri dari **delapan paket** pada tabel berikut. Seluruhnya dapat dipesan dalam DEMO; profil 140/190 GB tetap MOCK/BLOCKED untuk aktivasi jaringan nyata.
3. Pilih angka sesuai katalog yang sedang tampil. **2** tetap 14HARI_50GB; **6** tetap 8JAM_2GB. Periksa ringkasan, ketik **Beli** bila ingin melihatnya lagi, lalu **konfirmasi**. Angka atau Beli sendiri bukan persetujuan pembayaran.
4. Gunakan kontrol **pembayaran simulasi berhasil** pada simulator. Ini notifikasi DOKU MOCK, bukan pembayaran bank. Tidak ada tombol admin untuk menandai pembayaran nyata PAID.
5. Worker fulfillment MOCK milik launcher mengambil order terverifikasi secara otomatis. Tunggu status **MOCK_DELIVERED**; stok dipakai bila tersedia, fallback Ruijie MOCK bila stok aman dikonfirmasi kosong.
6. Buka informasi voucher simulasi melalui kontrol pelanggan yang berwenang. Jangan menyalin kode voucher ke laporan/log. Detail admin tidak mengembalikan kode/password.
7. Dashboard → Pesanan/Pembayaran/Voucher/Inventory menampilkan database schema DEMO yang sama. Overview memisahkan nominal simulasi dari pendapatan nyata; pendapatan nyata tidak bertambah.
8. Periksa ledger inventory, status provisioning dan delivery. Bantuan kuota/perangkat hanya memakai data MOCK yang diberi label; bukan pembacaan Ruijie LIVE.

| Nomor katalog existing | Kode | Kuota | Masa aktif | Harga | Maksimum perangkat |
| --- | --- | --- | --- | --- | --- |
| 1 | 30HARI_80GB | 80 GB | 30 hari | Rp100.000 | 1 |
| 2 | 14HARI_50GB | 50 GB | 14 hari | Rp65.000 | 1 |
| 3 | 7HARI_25GB | 25 GB | 7 hari | Rp40.000 | 1 |
| 4 | 3HARI_12GB | 12 GB | 3 hari | Rp22.000 | 1 |
| 5 | 1HARI_5GB | 5 GB | 1 hari | Rp11.000 | 1 |
| 6 | 8JAM_2GB | 2 GB | 8 jam | Rp6.000 | 1 |
| 7 | 30HARI_140GB_2HP | 140 GB | 30 hari | Rp150.000 | 2, kuota bersama, MOCK ONLY |
| 8 | 30HARI_190GB_3HP | 190 GB | 30 hari | Rp200.000 | 3, kuota bersama, MOCK ONLY |

Semua paket 5 Mbps. Nomor menu utama berbeda konteks dengan nomor katalog paket; ketik Paket sebelum memilih angka paket. Urutan katalog sengaja dipertahankan dari pilot LIVE, bukan diurutkan ulang menurut harga. Batas2/3 adalah kontrak simulasi, bukan bukti konfigurasi Ruijie LIVE. userGroupId/authProfileId dua paket tersebut belum terverifikasi dan tidak diisi dengan ID buatan.

### Percakapan M9

Parser lokal deterministik mengenali Halo min, Mau beli wifi, Harga, `Ada paket 50gb?`, `Saya mau beli yang 14 hari`, Status, Riwayat, Kuota, Bantuan, Hubungi Admin, Kembali dan Batal. Permintaan 30 hari ambigu karena ada tiga paket; bot menampilkan katalog, tidak menebak. Perpanjang diarahkan ke **voucher baru**, tanpa menimpa voucher lama. Pembayaran saya sudah berhasil tidak mengubah status pembayaran.

Pilihan PACKAGE/CONFIRM kedaluwarsa setelah 10 menit tanpa aktivitas; order/pembayaran yang sudah tercatat tetap tersimpan. Gunakan `Riwayat 1`, `Riwayat 2` untuk pagination milik sesi. Payload tombol reminder bertanda tangan tetap utuh dan diverifikasi mekanisme existing; parser bahasa tidak mengubahnya. Nomor WhatsApp atau mengetahui kode voucher saja bukan bukti kepemilikan.

`Test-BiConnect-E2E.ps1` sekarang mencakup alur semua delapan paket dan pengujian 1/5/20/50 pelanggan dengan fake transport, bukan benchmark throughput production. `verify_demo_runtime.py` menjalankan delapan order lewat HTTP nyata, worker MOCK, admin dan restart dengan replay pembayaran setelah restart. Semua kode voucher hanya diungkap melalui endpoint pelanggan berwenang; laporan hanya mencantumkan UUID voucher internal.

## Stop dan restart

Ctrl+C pada terminal launcher, atau dari terminal kedua:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Stop-BiConnect-Demo.ps1
```

Tunggu `BICONNECT_DEMO STOPPED`. Stop hanya menulis marker kooperatif milik sesi; tidak membunuh proses lain. Data, key, audit dan checkpoint tidak dihapus. Jalankan perintah start yang sama untuk restart. Percakapan, order dan voucher tetap tersimpan; request duplikat tidak menerbitkan voucher lagi.

Untuk sesi terbatas tambahkan `-RunSeconds 120`. Launcher menutup backend, worker MOCK, scheduler dan Vite miliknya, tetapi tidak menghentikan PostgreSQL/Docker milik development. Stop tidak berarti menghapus schema/database.

## Isolasi dan penyimpanan

Profil privat: `backend/.private/biconnect-demo/profile.env`; jangan unggah atau cetak. Password admin disimpan sebagai hash; kunci enkripsi terpisah dibuat sekali untuk profil baru. Database tetap memakai credential lokal existing, dengan schema unik **biconnect_demo_...** dan search_path yang tidak memasukkan `public`. Migrasi Alembic dijalankan hanya pada schema DEMO milik profil, bukan schema development utama atau production. Profil dan schema retained pada kegagalan migrasi agar dapat dianalisis tanpa reset.

Nilai admin `data_mode=operational` berarti dashboard membaca baris persisten, bukan fixture UI. Ini tidak membuat data DEMO menjadi production: seluruh scope schema dan provenance provider tetap MOCK. Readiness/settings menampilkan provider MOCK/SANDBOX disabled sesuai konfigurasi. Tidak ada akses LIVE melalui mode ini.

Schema UAT `biconnect_demo_...` dan folder `biconnect-demo-uat-...` berbeda dari profil praktik default. Kredensial sintetis UAT tidak dijadikan akun default pengguna. Parameter `-DemoProfile` hanya untuk profil privat terisolasi yang sengaja dipilih; jangan menunjuk konfigurasi production.

## Pengujian yang tersedia

E2E bisnis melalui API existing, schema PostgreSQL sementara dan fake provider:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Test-BiConnect-E2E.ps1
```

Rehearsal launcher DEMO nyata termasuk restart dan duplicate payment (membuat profil/schema UAT terpisah, bukan data praktik default):

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\verify_demo_runtime.py
```

Acceptance lengkap backend/PostgreSQL/frontend/browser:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_full_acceptance.py
```

Log dan ringkasan disimpan dalam `backend/test-output/` yang diabaikan Git. Detail pelaksanaan aktual terbaru ada pada laporan lanjutan final completion. Test counts antar-suite dapat tumpang tindih; jangan menjumlahkannya sembarangan.

## Persiapan LIVE_PILOT — tetap nonaktif

Gunakan adapter API.CO.ID existing dan scope menu polling M8.8 hanya setelah sesi baru disetujui: satu nomor yang consent-nya terverifikasi, expiry baru, budget cukup, lock/checkpoint/audit sehat dan tidak ada worker lain. Izin lama sudah kedaluwarsa dan tidak dipakai ulang. Baca `API_CO_ID_POLLING_LIVE_PILOT.md` untuk boundary dan stop-file. Jangan menjalankan worker `--approve-send` sebagai bagian startup DEMO.

Rencana setelah izin baru: Halo → Paket → angka, tiga balasan maksimum bila budget disetujui tiga; validasi provider acceptance terpisah dari screenshot HP. Tidak ada auto-retry ambiguous send. Nomor dan credential tidak dimasukkan ke dokumentasi. Ruijie LIVE, merchant Sandbox/production, refund, data kuota nyata dan deployment masing-masing tetap memerlukan kontrak/entitlement, credential dan otorisasi terpisah.
# M10: navigasi native dalam DEMO

Panduan tambahan: [Menu interaktif M10](M10_NATIVE_INTERACTIVE.md). Panel Chat memakai list dan reply button dari kontrak server yang sama dengan adapter native MOCK. Pilih Daftar Menu → Paket Internet → paket → Beli Paket → Konfirmasi. Pembayaran/pengiriman tetap hanya melalui kontrol operator MOCK. Perintah teks lama tetap tersedia. Native API.CO.ID LIVE belum diverifikasi dan tidak diaktifkan.

