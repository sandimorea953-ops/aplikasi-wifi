# Milestone 13.1 - Paket multi-perangkat dan monitoring voucher

## Katalog final dan sumber konfigurasi

Spesifikasi dan harga dua paket baru diberikan secara eksplisit oleh pemilik dalam instruksi Milestone13.1. Ini menggantikan keputusan tahap penemuan sebelumnya yang belum memiliki data harga. Nilai ini menjadi konfigurasi bisnis MOCK, **bukan hasil pembacaan tenant Ruijie**.

| Kode | Harga IDR | Kuota MB | Masa aktif | Maksimum perangkat | userGroupId | authProfileId live |
|---|---:|---:|---|---:|---|---|
|30HARI_80GB|100000|81920|30hari|1|430305|UNKNOWN|
|14HARI_50GB|65000|51200|14hari|1|430316|UNKNOWN|
|7HARI_25GB|40000|25600|7hari|1|430317|UNKNOWN|
|3HARI_12GB|22000|12288|3hari|1|484370|UNKNOWN|
|1HARI_5GB|11000|5120|1hari|1|436676|UNKNOWN|
|8JAM_2GB|6000|2048|8jam|1|430324|UNKNOWN|
|30HARI_140GB_2HP|150000|143360|30hari|2|NULL - belum terverifikasi|UNKNOWN|
|30HARI_190GB_3HP|200000|194560|30hari|3|NULL - belum terverifikasi|UNKNOWN|

Nama tampilan baru: **140 GB · 2 HP · 30 Hari**, **190 GB · 3 HP · 30 Hari**. Keduanya kuota bersama per voucher, bukan kuota dikalikan jumlah perangkat. Durasi43200menit. Mock mewarisi profil5Mbps katalog; bandwidth cloud sebenarnya belum diverifikasi. Harga rupiah integer. Tidak menggunakan Duo/Family/Premium Family.

Keenam paket lama tetap dengan harga dan mapping yang sama. Tidak menambahkan OTP, KTP, verifikasi HP, registrasi MAC, atau permintaan username pelanggan. Alur baru tetap pilih paket -> konfirmasi -> DOKU MOCK -> inventory/fallback MOCK -> delivery simulasi.

Dua paket baru `mock_only=true`, user_group_id/auth_profile_id kosong, tanpa ID palsu/nilai0. Tidak ada profil atau voucher cloud yang dibuat. Midtrans ditolak untuk kedua paket sebelum reservasi/panggilan gateway; Midtrans paket lama tetap utuh. DOKU tetap MOCK. Website lokal menampilkan delapan paket tetapi dialog dua paket baru tidak menawarkan pemesanan WhatsApp nyata; diarahkan sebagai simulasi lokal. Tidak melakukan deployment atau sinkronisasi repository publikasi.

## Database dan inventory

- **0009**: user_group_id nullable pada snapshot orders, mock_hotspot_vouchers dan voucher_inventory_mock untuk identitas cloud yang belum diketahui; constraint MOCK mendukung max_devices1..3 dan tetap5Mbps. Profil dipastikan terhadap katalog oleh service, bukan hanya batas range database.
- Menambahkan `internet_package_catalog` sebagai mirror migration-managed delapan paket, code primary key. Katalog aplikasi tetap sumber validasi order; verifier membandingkan mirror dengan katalog.
- **0010**: normalisasi karakter pemisah nama tampilan hanya pada dua entri katalog baru. Tidak mengedit migrasi yang sudah diterapkan dan tidak mengubah transaksi/voucher lama.
- Tidak ada IP/MAC baru disimpan di database. Tidak membuat tabel tracking perangkat atau memperluas scope data recovery lama.
- Alokasi/fallback, lock paket/NOWAIT, unique allocation, job/outbox/idempotency serta ledger12.1 dipertahankan. Snapshot voucher/inventory menggunakan max_devices sesuai order/paket, bukan konstanta1.
- Verifier PostgreSQL development loopback memeriksa row count semua tabel lama serta metadata order/voucher/inventory sebelum/sesudah, nullable field, delapan mirror katalog dan head0010. Tidak membuat pesanan/pembayaran/voucher operasional.
- SQLite dipakai pada tes baru kosong; migrasi menolak rebuild SQLite berisi operational rows agar tidak merusak relasi/data lama. Development utama tetap PostgreSQL17.

Dari root PowerShell:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\verify_multi_device_migration.py
```

## Endpoint dan arsitektur monitoring

**GET /admin/vouchers/{voucher_id}/devices?mode=MOCK**

Response model `DeviceSnapshot`, service `voucher_devices.read_devices`, adapter `MockVoucherDeviceReader`, injectable dependency `get_device_reader`. Seluruh route admin memakai autentikasi/otorisasi Basic backend yang sudah ada; API key bot/customer tidak cukup. UUID invalid422, tidak dikenal404, modePRODUCTION503. Cache-Control no-store. Tidak ada endpoint monitoring baru pada website publik/bot, tidak ada endpoint write perangkat.

Backend memilih metadata voucher secara eksplisit, tidak memuat username/kode/password/ciphertext. Data client berasal dari fixture memori, diberi modeMOCK dan sourceMOCK_FIXTURE_NOT_LIVE_TELEMETRY. Default fixture membuat jumlah client sesuai max_devices voucher. IP contoh192.168.110.101..103 adalah sintetis, bukan informasi jaringan nyata. MAC sintetis memakai namespace lokal dari hash ID voucher; bukan hasil pembacaan gateway. Tidak menyimpan snapshot tersebut secara permanen.

Normalisasi IP dengan IPvAnyAddress; MAC uppercase colon-separated; status ONLINE/OFFLINE/UNKNOWN; timestamp harus timezone-aware dan dinormalisasi UTC. Hostname/gateway hanya ditampilkan jika disediakan. Tidak mengarang Android/iPhone atau jenis perangkat. Exception reader/duplikasi atau ambiguity MAC menghasilkan UNAVAILABLE dan tidak mengklaim perangkat terverifikasi. Tidak ada network I/O pada adapter MOCK. Reader Open API masa depan tetap harus memakai timeout bounded dari fondasi13 dan tetap hard-disabled saat ini.

### Korelasi

Tiga hitungan berbeda: network_client_count (client jaringan dalam fixture), bound_client_count (binding eksplisit), online_count (hanya client terkait voucher dengan bukti). Field association_evidence=MOCK_EXPLICIT_VOUCHER_LINK dan voucher UUID harus cocok untuk masuk daftar devices. Client yang hanya berbagi IP, hanya binding, tanpa bukti, atau milik voucher lain tidak dimasukkan. Tanpa relasi: ASSOCIATION_UNVERIFIED dan daftar kosong. Relasi fixture: ASSOCIATION_VERIFIED_MOCK, **bukan** VERIFIED_PRODUCTION.

Default fixture memiliki accounting/aktivasi/expiry tidak tersedia. Field tetap null, bukan diisi berdasarkan waktu order, jumlah trafik IP, atau asumsi kuota utuh. Fixture accounting terpisah dapat menyediakan kuota digunakan, aktivasi dan expiry; sisa kuota hanya dihitung bila unit MB fixture dinyatakan terverifikasi dan used<=total. Kuota/masa aktif/paket tersimpan tidak diubah oleh GET monitoring.

Perubahan IP saat reconnect muncul pada snapshot berikutnya melalui refresh manual, tanpa menciptakan voucher baru atau riwayat IP permanen. Monitoring tidak menegakkan limit perangkat pada gateway; limit nyata memerlukan profil cloud yang terverifikasi.

## Bukti dokumentasi Ruijie V2.0.3

Audit terhadap HTML resmi yang diberikan pengguna, update2026-05-27:

- Bagian **3.0 Client Information**, GET `/service/api/open/v1/dev/user/current-user`: contoh memuat `ip`, `mac`, `onlineTime`, `userName`, `linkedDevice`, `deviceName`, serta metadata client.
- Bagian **2.5.1 Client Online/Offline history**, POST `/logbizagent/logbiz/api/sta/sta_users`: contoh Client Record memuat **userIp**, mac, sn dan histori. Ini bukan izin mengaktifkan POST live.
- Pada bagian yang relevan tidak ditemukan hubungan voucher UUID/session ID yang cukup untuk memetakan client menjadi pengguna voucher tertentu. `userName` client presence tidak diasumsikan kode voucher; groupId dan IP tidak membuktikan kepemilikan.
- `bindMac` pada voucher/usergroup adalah flag, bukan bukti daftar MAC client terverifikasi. noOfDevice/maxClients/limitClients serta satuan rate/duration masih perlu konfirmasi tenant/support.

Dengan demikian: **field IP terdokumentasi; korelasi voucher-client live masih UNKNOWN/ASSOCIATION_UNVERIFIED**. Tidak melakukan GET live, token acquisition, POST create, reset, kick, unbind, perubahan jaringan atau gateway EG310GH-P-E. Session Recovery ProductionDisabled tetap dipertahankan.

## Dashboard lokal

Jalankan backend admin lokal setelah migrasi (hentikan backend lama melalui terminalnya bila port8000 sedang digunakan):

```powershell
backend\.venv\Scripts\python.exe backend\scripts\run_admin_local.py
```

Dari admin-dashboard jalankan `npm run dev`, buka http://127.0.0.1:5174, login admin lokal, pilih **Voucher Hotspot**, klik **Lihat Perangkat** pada voucher MOCK. Panel menampilkan ID singkat, paket, kapasitas, accounting tersedia/tidak tersedia, client terverifikasi MOCK, IP lokal, MAC disamarkan, status dan last_seen. Tombol **Refresh data perangkat** meminta snapshot baru; tidak ada polling otomatis. Voucher production tidak menawarkan tombol aktif.

Untuk menghasilkan voucher pengujian, gunakan launcher simulator yang sudah ada: `backend\.venv\Scripts\python.exe backend\scripts\run_bot_local.py`, http://127.0.0.1:5176. Jalankan satu launcher backend pada satu waktu. Pilih salah satu paket baru, konfirmasi, SUCCESS dan proses voucher. Seluruhnya simulasi. Voucher MOCK yang sudah ada juga dapat dibaca admin; tidak perlu membuat transaksi tambahan sekadar menguji tampilan.

## Hal yang masih memerlukan Ruijie Support

1. Dua userGroupId dan authProfileId yang benar untuk140GB/2HP dan190GB/3HP, beserta bukti tenant/network8141116 dan permission.
2. Validasi kuota bersama, satuan quota/usedQuota/timePeriod/usedTime, bandwidth5Mbps dan apakah rate berlaku per client atau per voucher.
3. Arti/penegakan noOfDevice/maxClients/limitClients serta bindMac pada EG310GH-P-E/firmware tenant.
4. Relasi resmi voucher UUID -> session/authentication identity -> client MAC/IP, termasuk reconnect, offline, shared quota dan snapshot freshness. IP/hostname/group saja tidak cukup.
5. Endpoint sesi resmi yang mempertahankan quota/expiry untuk kick/unbind; sampai ada bukti, production recovery tetap nonaktif.

## Hasil aktual - 26 Oktober 2026

- Backend regression **302 lulus, 0 gagal, 0 skipped**: seluruh280 tes sebelumnya ditambah22 tes multi-device/monitoring SQLite dan PostgreSQL. Seluruh Midtrans, DOKU, inventory, ledger, concurrency dan recovery MOCK tetap lulus. Suite khusus22 tes dijalankan ulang pada head0010 dan memeriksa nama Unicode persis sama dengan mirror database.
- Admin: typecheck, lint, production build, audit bundle lulus; **4 unit + 45 browser** lulus pada desktop/tablet/mobile.
- Simulator: typecheck, lint, production build lulus; **3 unit + 22 browser** lulus dengan PostgreSQL terisolasi. Tes multi-HP memeriksa status order backend, bukan label delivery pada history chat.
- Website publik lokal: typecheck, lint, production+SSR build, catalog consistency dan audit bundle lulus; **4 unit + 48 browser** lulus. Kedua paket baru tidak memiliki link pemesanan WhatsApp nyata dalam dialog.
- Migrasi aktual PostgreSQL development **0010 head** berhasil; delapan entri mirror benar, unknown cloud IDs NULL. Row count lama serta metadata order/voucher/inventory sebelum-sesudah tetap sama. Tidak membuat transaksi/voucher operasional baru.
- Field IP/userIp terdokumentasi, tetapi asosiasi voucher-client live belum terbukti. Pengujian IP/MAC dan reconnect hanya fixture; tidak diklaim sebagai telemetry Ruijie.
- Source dan bundle diperiksa tanpa membaca credential privat. Tidak ada deployment, pembayaran/WhatsApp/voucher nyata atau perubahan gateway/network.
- Peringatan deprecation httpx/TestClient yang sudah ada tidak menyebabkan kegagalan pengujian.

## Manifest file

Dibuat:

- `backend/alembic/versions/0009_multi_device_catalog.py`
- `backend/alembic/versions/0010_catalog_display_names.py`
- `backend/app/services/voucher_devices.py`
- `backend/scripts/verify_multi_device_migration.py`
- `backend/tests/test_multi_device.py`
- `docs/MULTI_DEVICE_MONITORING.md`

Diubah:

- `backend/app/domain/packages.py`
- `backend/app/db/models.py`
- `backend/app/services/ruijie_mock.py`
- `backend/app/services/voucher_purchase.py`
- `backend/app/services/bot.py`
- `backend/app/services/payments.py`
- `backend/app/api/ruijie_mock.py`
- `backend/app/api/admin.py`
- `backend/app/integrations/ruijie_open_api/fixtures.py`
- `backend/app/services/ruijie_readiness.py`
- `backend/scripts/verify_inventory_reliability.py`
- `backend/tests/test_foundation.py`
- `backend/tests/test_ruijie_adapter.py`
- `backend/tests/test_bot.py`
- `backend/tests/test_voucher_purchase.py`
- `backend/tests/test_ruijie_mock.py`
- `backend/tests/test_admin.py`
- `backend/tests/test_ruijie_open_api.py`
- `public-web/src/features/packages/catalog.json`
- `public-web/scripts/check-catalog.mjs`
- `public-web/src/features/packages/PackageCard.tsx`
- `public-web/src/features/packages/OrderDialog.tsx`
- `public-web/src/features/packages/PackagesPage.tsx`
- `public-web/src/features/home/HomePage.tsx`
- `public-web/src/content/pages.ts`
- `public-web/src/features/pages/InfoPages.tsx`
- `public-web/tests/website.spec.ts`
- `whatsapp-bot/src/protocol.ts`
- `whatsapp-bot/src/App.tsx`
- `whatsapp-bot/tests/simulator.spec.ts`
- `admin-dashboard/src/lib/types.ts`
- `admin-dashboard/src/App.tsx`
- `admin-dashboard/src/styles.css`
- `admin-dashboard/tests/admin.spec.ts`
- `docs/DEVELOPMENT.md`
- `docs/ADMIN_DASHBOARD.md`
- `docs/VOUCHER_PURCHASE.md`
- `docs/RUIJIE_OPEN_API_INTEGRATION.md`
