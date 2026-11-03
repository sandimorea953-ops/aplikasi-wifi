# Milestone 12 utama — Pembelian Voucher dan Inventory (MOCK)

## Hasil audit sebelum perbaikan

Milestone12 utama **belum selesai**. Head0006 hanya menambahkan recovery; belum ada tabel inventory/alokasi voucher. Simulator dan service bot tetap meminta username, membuat BotAccount/BotOrder NEW, serta menawarkan renewal akun. Ini bukan hanya masalah frontend.

Perubahan ini mengaktifkan alur pelanggan baru:

**Pilih paket → Konfirmasi → Order lama + DOKU Mock → SUCCESS terverifikasi → Ambil inventory paket sesuai → Jika stok kosong buat voucher Ruijie Mock → Delivery simulasi.**

Tidak ada input username atau penggantian harga dari klien. Satu pembelian mendapat satu voucher, tanpa memperpanjang/mengganti paket voucher lama. Harga dan enam userGroupId tetap katalog backend.

## Arsitektur dan kompatibilitas

- UI memakai POST `/bot/voucher-sessions`, yang menetapkan purchase_flow=VOUCHER. Bot state langsung CONFIRM setelah memilih paket.
- VoucherPurchase adalah sumber data order/sequence/stage/alokasi; VoucherInventory adalah sumber stok. Tidak ada pencarian account_for(username) atau pemilihan username dalam alur baru.
- API `/bot/sessions` tetap historis LEGACY; pembuatan dan mutasi ditolak 410 secara default sejak koreksi M4. Hanya fixture environment=test dengan flag khusus yang dapat menjalankannya; pembacaan data lama tetap mengikuti autentikasi existing. Simulator baru tidak memakainya. Tabel dan bukti ownership lama tidak dihapus atau direinterpretasi sebagai stok.
- Inti recovery `app/services/session_recovery.py`, adapter dan route recovery yang sudah teruji **tidak diubah**. Adapter kompatibilitas alokasi membuat referensi UUID teknis pada BotAccount/BotOrder/BotOwnership agar join recovery lama tetap bekerja. Field username di record teknis dihasilkan server dari UUID, bukan identitas pelanggan atau akun Ruijie baru. BotOrder kind NEW hanya detail penyimpanan legacy ini; snapshot/customer UI menampilkan Pembelian voucher/VOUCHER_PURCHASE.
- Ownership voucher baru memakai ID voucher dan kunci HMAC domain voucher, bukan username/nomor/code voucher. Bukti voucher Milestone11 yang valid tetap dapat diverifikasi melalui ID+key lama tanpa memasukkan username. Voucher legacy tanpa pemetaan ownership tetap menuju admin.
- Tidak ada migrasi destruktif yang menghapus tabel akun; ini migrasi **alur bisnis** dan entry point baru dengan jembatan kompatibilitas recovery. Menghapus jembatan/dropping tabel lama memerlukan migrasi recovery tersendiri; sengaja tidak dilakukan sesuai batas tugas.

## Migrasi database 0007

Tiga tabel baru:

1. `voucher_stock_batches`: request key batch unik dan fingerprint (kode paket, quantity).
2. `voucher_inventory_mock`: kode terenkripsi, HMAC fingerprint unik, snapshot profile, status AVAILABLE/ALLOCATED/DISABLED, allocated_order_id unik, allocated_at, batch dan waktu dibuat.
3. `voucher_purchases`: conversation+sequence unik, order_id unik, inventory_id unik, stage dan sumber alokasi.

Kolom additive `bot_conversations.purchase_flow` default LEGACY menjaga percakapan lama. `bot_messages.checkout_context_ciphertext` nullable menyimpan paket+sequence saat konfirmasi secara terenkripsi. Retry message yang gagal setelah order tersimpan tetap memakai konteks semula, walaupun pelanggan telah memilih paket lain. Data chat/status/code lama tidak ditulis ulang. Tidak menggunakan create_all atau menghapus volume/database.

Constraint menjaga code fingerprint unik, satu stok per order, satu order per alokasi, profile5Mbps/1perangkat/positive quota-duration, serta konsistensi status ALLOCATED dengan order/timestamp. Semua stok baru adalah MOCK yang belum diterbitkan. **Voucher lama yang sudah diberikan tidak otomatis diimpor sebagai AVAILABLE** karena bisa masih mempunyai kuota/masa aktif/sesi.

## Alokasi, konkurensi dan retry

1. Order dibuat memakai create_order lama: harga/kuota/durasi/group berasal dari katalog backend. Idempotency key stabil per conversation/sequence; context message persisten membuat crash retry tidak bergeser ke paket baru.
2. Intent dan notifikasi menggunakan service DOKU mock Milestone8, bukan payment service baru. Tidak ada stok diambil sebelum PAID + SUCCESS + paid_at + event verifikasi. Klaim teks pelanggan tidak menandai pembayaran.
3. Setelah paid, allocator memeriksa profile order/job dan memilih FIFO stok AVAILABLE paket yang tepat dengan row lock FOR UPDATE SKIP LOCKED. Transisi bot tetap memakai advisory lock PostgreSQL lintas proses/per schema, seperti bot/recovery lama.
4. Jika stok tidak ada, MockVoucherProvisioner membuat kode cryptographic enam karakter a-z/0-9. Code collision diperiksa melalui HMAC unik dan dicoba ulang terbatas. Tidak ada transport Ruijie asli.
5. Profile, enkripsi dan fingerprint kode diperiksa. Stok invalid ditolak tanpa mengambil stok lain diam-diam atau mengubah paket.
6. Stock allocation, purchase binding, voucher metadata, job completion, UUID ownership bridge dan credential delivery outbox dibuat **atomik dalam satu commit**. Kegagalan sebelum commit tidak meninggalkan stok terambil sebagian.
7. Delivery memakai service/recipient mock lama. Retry setelah delivery gagal memakai alokasi yang sama, tidak membuat voucher atau mengambil stok lain. Notification bot outbox unik per order; retry tidak menggandakan pengiriman.

Mock creation tidak mempunyai efek eksternal sebelum commit. Exactly-once ke gateway nyata tidak diklaim; production memerlukan API/idempotency/reconciliation resmi dan tetap dinonaktifkan.

## Enkripsi dan pengungkapan terbatas

Kode voucher disimpan Fernet memakai ruijie_mock_encryption_key yang sudah ada; field password_ciphertext pada metadata voucher menyimpan salinan terenkripsi yang sama untuk kompatibilitas delivery. Kode tidak disimpan plaintext sebagai username atau riwayat chat. Fingerprint memakai HMAC (bukan hash telanjang kode enam karakter yang dapat ditebak offline). Nama metadata internal mock-stock-UUID bukan kode voucher.

Respons inventory hanya jumlah stok, bukan kode/ciphertext/fingerprint. Snapshot pelanggan tidak mengirim username akun atau kode. Pengiriman chat hanya menyatakan ID voucher MOCK siap.

UI menyediakan **Tampilkan kode voucher MOCK** dan **Tampilkan kunci kepemilikan voucher** sebagai tindakan privat terpisah. GET kode memerlukan operator+capability sesi, grant ownership, alokasi dan credential delivery selesai. Dekripsi + validasi format/HMAC dilakukan server-side; respons no-store. Kode/kunci hanya di memori UI dan dihapus saat identitas berubah/logout/refresh; tidak masuk log atau chat persisten. Kode ini bukan akses Wi-Fi aktif.

Mengetahui kode voucher saja tidak mengizinkan mengambil kode/key/riwayat orang lain atau melakukan recovery. Klaim ownership dari percakapan lain memakai UUID voucher + recovery key privat; tidak perlu membeli atau membuat username terlebih dahulu. Lima kegagalan verifikasi dibatasi seperti Milestone11.

## Endpoint baru

Semua tetap di FastAPI lokal, prefiks `/bot`:

| Method | Path | Fungsi |
|---|---|---|
| POST | /voucher-sessions | Entry point VOUCHER baru, label simulasi, tidak menerima username |
| GET | /inventory | Ringkasan AVAILABLE/ALLOCATED per paket, operator saja |
| POST | /inventory/mock-stock | Kontrol operator: package_code, quantity1–10, request_key; batch idempoten |
| POST | /sessions/{id}/claim-voucher | voucher_id + key privat, tanpa username |
| GET | /sessions/{id}/vouchers/{vid}/ownership-key | Pembuat voucher yang berhak, key privat |
| GET | /sessions/{id}/vouchers/{vid}/mock-code | Pemilik voucher terverifikasi setelah delivery mock |

Endpoint messages/status/simulate-payment/process lama melakukan dispatch berdasarkan purchase_flow. Operator/session auth, no-store, larangan production dan protokol signature DOKU tetap. Endpoint verifikasi username/perpanjangan akun menolak sesi VOUCHER; hanya tersedia untuk kompatibilitas sesi LEGACY. Tidak ada parameter price/paid/admin_approved/ciphertext yang diterima dari klien.

Tidak menambahkan environment credential baru. Semua key lokal tetap environment/.env.bot.local yang di-ignore, production Ruijie dan DOKU tidak diaktifkan.

## Simulator terbaru

- Pilih salah satu enam paket langsung menampilkan ringkasan dan tombol Konfirmasi.
- Status menampilkan ID voucher, jenis Pembelian voucher, sumber INVENTORY/RUIJIE_MOCK_CREATED, payment dan tahap delivery. Tidak menampilkan Username akun, Kepemilikan akun MOCK, NEW, atau alur renewal akun.
- Panel Inventory khusus operator dapat membaca jumlah nyata backend dan mengisi satu stok mock dengan batch request key. Tidak ada stok contoh seolah-olah nyata.
- Panel Kepemilikan voucher menerima ID + key privat, bukan username, dan membuka kode hanya atas permintaan.
- Panel recovery tetap memakai guard kuota/expiry yang sudah diuji. Dropdown menampilkan ID voucher, tidak bergantung username teknis. Tombol **Periksa ulang sesi MOCK** kini memberi status **Pemeriksaan selesai: sesi Offline/Online** dari respons GET terbaru. Notice dibersihkan sebelum pemeriksaan dan saat voucher berubah, sehingga tidak menampilkan sukses lama ketika GET gagal. Ini hanya perubahan feedback UI, tidak mengubah kuota/masa aktif.

## Menjalankan lokal

Dari `C:\Users\CYBORG\BiConnect`:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py
```

Launcher menerapkan migrasi terbaru, memakai key lokal yang sudah tersimpan, menolak production/non-loopback, dan memulai FastAPI8000 + Vite5176. Masukkan kunci operator yang Anda buat sebelumnya; jangan kirim ke chat. Jika belum pernah setup, ikuti prompt tersembunyi. Pastikan tidak ada backend lama memakai port8000. Buka **http://127.0.0.1:5176** lalu **Mulai percakapan baru**; percakapan baru menggunakan VOUCHER. Jangan memakai tab server/frontend lama yang belum direstart.

Uji fallback: biarkan stok paket kosong, pilih paket → konfirmasi → SUCCESS → Alokasi/retry. Uji stok: pilih paket di panel operator Inventory → Isi1stok MOCK → lakukan pembelian paket yang sama → sumber harus INVENTORY. Pemulihan login ulang hanya untuk voucher dengan ownership terverifikasi.

Untuk migrasi/verifikasi tanpa membuat stok: `backend\.venv\Scripts\python.exe backend\scripts\verify_voucher_inventory.py` dari root. Script hanya menerapkan migration additive dan memeriksa tabel/kolom/constraints/index serta jumlah record lama, tidak seed stok atau mengubah voucher lama.

## Batas produksi

Tidak ada kode Open API production, perubahan gateway, pembayaran nyata, WhatsApp nyata, deployment, atau perubahan website publik. Stock lifecycle/expiry vendor, worker, persetujuan admin, rotasi enkripsi, rekonsiliasi produksi dan pembersihan legacy merupakan pekerjaan berikutnya. Seluruh nama dan kode dalam alur ini MOCK, bukan credential Ruijie merchant asli.

## Hasil aktual setelah implementasi — 26 Oktober 2026

- Migrasi **0007 (head)** diterapkan pada PostgreSQL development nyata. Tiga tabel baru, dua kolom additive, FK, unique/check constraints dan indexes diverifikasi; jumlah record lama tidak berubah. Tidak ada stok di-seed pada database utama atau voucher aktif lama di-recycle sebagai stok.
- Backend: **230 lulus, 0 gagal, 0 skipped** (202 regresi lama tetap, 28 tes baru SQLite/PostgreSQL). Seluruh Midtrans, DOKU, Ruijie mock, bot legacy, admin dan core recovery lama lulus.
- Tes baru mencakup enam paket, jalur stok/fallback, pembayaran terminal, dedup order/payment/message, empat proses paralel satu order, dua pembeli satu stok, batch idempotency, code collision, invalid encryption/profile, delivery retry, ownership berdasarkan voucherID dan crash sesudah order commit yang tetap memakai konteks konfirmasi lama.
- Simulator: **3 unit + 20 browser end-to-end lulus** di desktop/smartphone, memakai FastAPI + PostgreSQL schema terisolasi. Browser membuktikan tidak ada permintaan username, stok dipakai, fallback berjalan, kepemilikan dari identitas berbeda tanpa order baru, core recovery tetap menjaga kuota/expiry, notice Offline muncul, dan sesi LEGACY tidak disamarkan sebagai pembelian voucher.
- Admin: **4 unit + 33 browser lulus**. Website publik: **4 unit + 45 browser lulus**, catalog consistency enam paket lulus. Source admin/website publik tidak diubah; build/test artifacts lokal saja, tanpa deployment.
- Typecheck, lint, production build semua frontend lulus. Audit bundle simulator/admin masing-masing4 artefak teks, website15 artefak teks lulus scanner. Scan12file source/config yang terkait perubahan tidak menemukan pola secret yang dikenal; file secret lokal tidak dibaca untuk scan. Tidak ada dependency baru.
- Pengujian browser menemukan benturan React key dua panel saat berpindah sesi; diperbaiki dengan namespace key terpisah. Tidak memakai selector first() untuk menutupi duplikasi; tes memeriksa tepat satu formulir. Diagnostik sementara sudah dihapus.
- Tidak ada panggilan produksi, voucher aktif/gateway nyata, perubahan katalog, pengiriman WhatsApp, Git push atau deployment.

## Manifest perubahan

Baru:

- `backend/app/api/voucher_purchase.py`
- `backend/app/services/voucher_purchase.py`
- `backend/alembic/versions/0007_voucher_inventory.py`
- `backend/scripts/verify_voucher_inventory.py`
- `backend/tests/test_voucher_purchase.py`
- `whatsapp-bot/src/VoucherOwnership.tsx`
- `docs/VOUCHER_PURCHASE.md`

Diubah:

- `backend/app/db/models.py`: inventory/batch/purchase dan kolom flow/context additive.
- `backend/app/services/bot.py`: dispatch VOUCHER, snapshot dan context konfirmasi persisten; legacy tetap.
- `backend/app/api/bot.py`: payment binding voucher/legacy, penolakan alur username/renewal untuk sesi voucher, label legacy deprecated.
- `backend/app/main.py`: mount router voucher dalam subaplikasi bot yang sama.
- `backend/scripts/run_bot_e2e.py`, `whatsapp-bot/scripts/test-e2e.mjs`: forward argumen tes untuk diagnosis terbatas tanpa secret pada argv.
- `whatsapp-bot/src/App.tsx`, `protocol.ts`, `styles.css`: entry point voucher, ownership/stock UI, status order tanpa username/NEW/renewal, guard sesi legacy dan perbaikan React key.
- `whatsapp-bot/src/SessionRecovery.tsx`: hanya label ID voucher dan feedback pemeriksaan Online/Offline; aturan core dan kuota tidak diubah.
- `whatsapp-bot/tests/simulator.spec.ts`: browser tests mengikuti alur voucher baru dan menambah pengujian inventory/legacy guard/notice.
- `docs/DEVELOPMENT.md`, `docs/WHATSAPP_SIMULATOR.md`, `whatsapp-bot/README.md`: petunjuk alur aktif terbaru.

Tidak diubah: `backend/app/services/session_recovery.py`, `backend/app/integrations/session_recovery.py`, `backend/app/api/session_recovery.py`, seluruh source Midtrans/DOKU/provider production, konfigurasi gateway, website publik dan source dashboard admin. Katalog enam paket tidak berubah. File .env/.env.bot.local yang sudah ada tidak ditimpa.


## Milestone 12.1 - Inventory reliability

Lihat [INVENTORY_RELIABILITY.md](INVENTORY_RELIABILITY.md) untuk locking NOWAIT, ledger revision0008, fallback terverifikasi, batas riwayat lama, dan panel inventory read-only di Voucher Hotspot admin.


## Milestone 13.1 - Delapan paket dan monitoring voucher

Panduan terkini: [MULTI_DEVICE_MONITORING.md](MULTI_DEVICE_MONITORING.md). Dua paket multi-HP hanya MOCK dengan ID cloud belum diketahui; migrasi0009/0010. Monitoring IP/MAC hanya admin terautentikasi, fixture berlabel dan tanpa polling/persistensi tracking; korelasi Ruijie live belum terbukti.
