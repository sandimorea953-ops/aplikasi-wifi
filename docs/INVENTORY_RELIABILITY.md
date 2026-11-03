# Milestone 12.1 - Inventory reliability dan audit (MOCK)

## Temuan dan batas transaksi

Allocator lama memakai `FOR UPDATE SKIP LOCKED LIMIT 1`. Hasil kosong tidak membuktikan stok habis: semua kandidat mungkin sedang dikunci. Lock simulator global hanya mengoordinasikan operasi aplikasi, bukan transaksi SQL lain. PostgreSQL development diverifikasi menggunakan READ COMMITTED.

Allocator sekarang memperoleh transaction advisory lock per schema/paket (`pg_try_advisory_xact_lock`), kemudian mengunci kandidat dengan `FOR UPDATE NOWAIT`. Import stok memakai koordinasi paket yang sama. Lock paket atau row yang sibuk menghasilkan STOCK_LOCKED, stage INVENTORY_DEFERRED dan HTTP503 + Retry-After2. Tidak ada fallback, job baru, atau voucher baru pada kondisi ini. Satu request mencoba sekali, tidak melakukan polling/wait tanpa batas; proses ulang order yang sama setelah lock dilepas. Lock transaksi otomatis dilepas saat commit/rollback. Lock simulator global yang sudah ada tetap dipertahankan untuk idempotency percakapan lintas commit.

Hanya hasil kandidat kosong DAN hitungan AVAILABLE nol di bawah koordinasi paket yang menghasilkan STOCK_EMPTY_CONFIRMED/FALLBACK_REQUESTED. Stok kedaluwarsa diperiksa dahulu, tidak boleh diterbitkan. Stok dengan profil/ciphertext tidak valid dikarantina menjadi DISABLED dan STOCK_INVALIDATED; request gagal aman, operator dapat memeriksa lalu retry. Kerusakan query/transaksi tidak dianggap bukti kosong. NOWAIT sengaja konservatif: kandidat terkunci menunda proses walau mungkin ada kandidat lain.

Semua penulis inventory aplikasi wajib mengikuti protokol lock paket ini. INSERT SQL manual yang belum commit tidak dapat terlihat pada READ COMMITTED; jangan menganggap advisory lock sebagai penghalang universal terhadap SQL yang tidak berkoordinasi. Operasi SQL manual/import di luar layanan harus dihentikan atau mengikuti protokol yang sama.

Factory yang dipakai hanya MockVoucherProvisioner lokal (kriptografi dalam proses), bukan transport jaringan. Allocation, voucher terenkripsi, ownership, job dan ledger sukses satu transaksi. Delivery berlangsung setelah commit dan memakai outbox/idempotency lama. Tidak ada panggilan jaringan eksternal dalam transaksi allocator. Sebelum production diperlukan worker/outbox dua tahap untuk I/O eksternal, rekonsiliasi hasil dan fencing; jangan mengganti adapter lokal dengan client HTTP di dalam transaksi ini. Production tetap nonaktif.

## Ledger dan migrasi

Revision0008 menambahkan tabel inventory_ledger dan expires_at nullable untuk stok belum dialokasikan. Tidak mengubah masa aktif voucher pelanggan. Tidak menghapus data atau memalsukan event/saldo historis.

Ledger berisi UUID event, waktu UTC, paket, inventory/order/job FK opsional, action, source MOCK, before_status/after_status, reason terkontrol, available_count nullable. Tidak berisi kode voucher, ciphertext, fingerprint kode, password, kunci, payload provider atau input pelanggan. AVAILABLE count0 dicatat pada keputusan empty/fallback, bukan ditebak dari stok sekarang. Event tidak dapat ditulis melalui API admin.

Event yang dihasilkan: STOCK_CREATED_MOCK, STOCK_IMPORTED (batch operator), STOCK_RESERVED, STOCK_ALLOCATED, STOCK_RELEASED (reservation dibatalkan akibat rollback), STOCK_EXPIRED, STOCK_INVALIDATED, STOCK_EMPTY_CONFIRMED, FALLBACK_REQUESTED, FALLBACK_COMPLETED, FALLBACK_FAILED, STOCK_LOCKED, ALLOCATION_FAILED. Reservation merupakan fase internal dalam transaksi alokasi, bukan lease yang dibiarkan terbuka lintas request. Event RESERVED/ALLOCATED hanya commit bersama alokasi; RELEASED mencatat pembatalan reservation bila transaksi gagal. Percobaan fallback yang gagal dicatat setelah rollback dengan snapshot keputusan yang sebelumnya sudah diperiksa; tidak menyimpan hasil kode gagal.

DISABLED mempertahankan kompatibilitas status inventory lama. EXPIRED/INVALID dibedakan lewat event alasan, bukan mengganti enum lama; stok lama DISABLED tanpa event tidak diasumsikan expired/invalid. Tidak ada job background expiry baru: expiry diperiksa oleh allocator. expires_at kosong berarti batas penyimpanan stok belum ditentukan, bukan masa aktif paket tanpa batas.

## Pemeriksaan lokal

Dari root PowerShell:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\verify_inventory_reliability.py
```

Verifier hanya menerima PostgreSQL loopback development, menjalankan Alembic head, memeriksa FK/index/kolom dan jumlah baris lama. Credential dibaca dari konfigurasi lokal, tidak dicetak.

Jalankan backend admin menggunakan panduan ADMIN_DASHBOARD.md (`backend\.venv\Scripts\python.exe backend\scripts\run_admin_local.py`), lalu `npm run dev` di admin-dashboard. Buka http://127.0.0.1:5174, login admin lokal, pilih **Voucher Hotspot**. Jangan jalankan dua launcher backend bersamaan pada port8000.

Panel Inventory voucher MOCK menampilkan available/allocated/disabled, expired/invalid yang tercatat, jumlah dibuat mock sejak ledger tersedia; filter paket dan pagination ledger. Referensi inventory/order/job aman ditampilkan. Status provisioning/delivery pada event adalah status terbaru saat dibaca, bukan snapshot status historis. Panel outbox dan voucher lama tetap tersedia. Dashboard seluruhnya read-only, autentikasi admin server-side tetap berlaku. Data production tidak digabung.

Endpoint baru: GET /admin/inventory?page=1&page_size=20&package=7HARI_25GB. Page size1..50; kode paket tervalidasi. Semua data dari database, tidak ada contoh yang dianggap data asli.

Simulator terbaru tetap `backend\.venv\Scripts\python.exe backend\scripts\run_bot_local.py`, http://127.0.0.1:5176. Alur voucher tidak meminta username. Panel stok operator dan proses order tetap MOCK.

## Pengujian

Dari backend: `.\.venv\Scripts\python.exe scripts/run_postgres_tests.py`. Runner menolak skipped dan memakai schema uji acak, bukan transaksi lama. Kasus meliputi row lock nyata dari koneksi lain, advisory lock paket, retry setelah rollback lock, dua pembeli satu stok, empat proses untuk satu order, empty/factory failure, rollback reservation/release, expiry/quarantine, webhook duplicate, encryption, ownership dan enam profil paket.

Frontend admin dan simulator: npm run typecheck, npm run lint, npm run test:unit, npm run build, npm test. Browser admin memakai fixture DEMO; browser simulator menggunakan backend nyata dengan PostgreSQL terisolasi dan transport MOCK. Website publik tidak diubah.

## Hasil aktual - 26 Oktober 2026

- PostgreSQL nyata, isolation READ COMMITTED, Alembic0008 berhasil. Ledger/expiry/FK/index terverifikasi. Jumlah baris lama tidak berubah; tidak seed data development operasional.
- Regression backend: **250 lulus, 0 gagal, 0 skipped**. Termasuk Midtrans, DOKU, Ruijie MOCK, bot, admin, recovery, enam paket, idempotency/concurrency. Tes khusus reliability **18 lulus**, dijalankan ulang setelah penyempurnaan timestamp keputusan fallback.
- Row lock eksternal: HTTP503, tidak memanggil factory, tidak ada voucher baru/fallback; setelah rollback lock, order memakai stok yang sama. Advisory lock paket sibuk juga menunda tanpa fallback.
- Dua order paralel/satu stok: satu INVENTORY, satu fallback; empat proses paralel/satu order: satu voucher. Duplicate webhook/job/delivery tetap idempoten. Factory failure dibedakan dari allocation-transaction failure; retry sukses tanpa alokasi ganda.
- Dashboard: typecheck, lint, build, audit bundle lulus; **4 unit + 39 browser** lulus (desktop/tablet/mobile, termasuk ledger berisi data dan overflow layout).
- Simulator: typecheck, lint, build lulus; **3 unit + 20 browser** lulus dengan PostgreSQL terisolasi.
- Audit source/bundle tidak menemukan pola credential yang dikenal. Tes API membuktikan plaintext kode, ciphertext dan fingerprint tidak dikembalikan oleh ledger.
- Website publik tidak diubah; suite website publik tidak dijalankan ulang karena tidak terkait perubahan ini. Tidak ada deployment, transaksi/payment provider nyata, WhatsApp nyata, akses Ruijie Production atau perubahan gateway.
- Peringatan deprecation testclient/httpx yang sudah ada tetap muncul; tidak menyebabkan tes gagal.

## File source dan dokumentasi yang dibuat/diubah

- `backend/app/db/models.py`
- `backend/alembic/versions/0008_inventory_ledger.py`
- `backend/app/services/inventory_audit.py`
- `backend/app/services/voucher_purchase.py`
- `backend/app/api/admin.py`
- `backend/tests/test_inventory_reliability.py`
- `backend/tests/test_voucher_purchase.py`
- `backend/tests/test_admin.py`
- `backend/scripts/verify_inventory_reliability.py`
- `admin-dashboard/src/App.tsx`
- `admin-dashboard/src/styles.css`
- `admin-dashboard/tests/admin.spec.ts`
- `docs/INVENTORY_RELIABILITY.md`
- `docs/DEVELOPMENT.md`
- `docs/ADMIN_DASHBOARD.md`
- `docs/VOUCHER_PURCHASE.md`


## Milestone 13 - Ruijie Open API foundation

Lihat [RUIJIE_OPEN_API_INTEGRATION.md](RUIJIE_OPEN_API_INTEGRATION.md). Adapter/reader/token manager hanya fake transport; creator production hard-disabled, reconciliation dry-run tidak mengimpor stok, dan panel admin Ruijie Readiness read-only. Tidak ada koneksi live atau migrasi baru; head tetap0008.
