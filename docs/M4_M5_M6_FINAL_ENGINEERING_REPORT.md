# Laporan engineering BiConnect M4-M6

Tanggal: **28 Oktober 2026**, Asia/Jakarta. Lingkungan **OFFLINE / MOCK**. Tidak ada commit, push atau deployment.

## Ringkasan dan keputusan readiness

| Area | Status | Batas bukti |
| --- | --- | --- |
| M4_OFFLINE_READINESS | PASS_OFFLINE | Voucher-only, order/payment/stock/delivery E2E dan recovery |
| M5_OFFLINE_READINESS | PASS_OFFLINE | Owned history, redelivery, cancellation, admin actions, reconciliation/audit lokal |
| M6_INTEGRATION_READINESS | PARTIAL | Fake Cloud API integration/contract tests berfungsi; provider production dan kontrak/version entitlement belum diverifikasi |
| LIVE_PRODUCTION_READINESS | BLOCKED / NO-GO | Tidak ada izin LIVE, real token, transaksi nyata atau rollout |

M4 tidak dimulai ulang. Arsitektur FastAPI/PostgreSQL/SQLAlchemy/Alembic, React/Vite, katalog, idempotency, inventory/ledger, encrypted vouchers dan provider existing digunakan kembali. Tidak ada schema/model provider paralel. Tidak ada perubahan harga, website publik source, integrasi Midtrans atau gate Ruijie.

## Temuan audit dan implementasi

1. M4 voucher-only sudah berjalan. Legacy account mutation tetap default 410; historical storage, migration dan UUID bridge recovery dipertahankan. Customer tidak memilih username/password atau renewal.
2. M5 sebelumnya belum memiliki history API pelanggan dan redelivery terkontrol. Kini ditambahkan proyeksi typed, ownership berdasarkan kapabilitas sesi, TTL24jam, pagination, pembatalan unpaid, safe redelivery, retry/cooldown, audit dan rekonsiliasi.
3. Redelivery memakai inventory/voucher yang sama, stable event ID dan encrypted outbox metadata. Maksimum tiga attempts per order; concurrent repeated key menghasilkan satu send. Tidak menambah alokasi/job provisioning.
4. Admin mendapat halaman Operasi Voucher dengan default read-only, filter, pagination, issue report dan event audit. Aksi MOCK membutuhkan admin server-side + kapabilitas operator tambahan, konfirmasi dan idempotency key. Tidak ada tombol PAID atau perubahan nominal.
5. Fake Meta webhook memakai signature, operator auth, strict fixture tenant/identity dan persistent dedup. Sender fake dipetakan ke conversation voucher; service bisnis sama dengan browser simulator. Outbound text/buttons dan credential recipient berjalan hanya di MockTransport.
6. Current callback transport status tidak memengaruhi payment. Late sent/failed tidak menimpa delivered/read. 429 ditunda, attempt dibatasi; timeout/5xx ambigu memblokir retry otomatis.
7. Defect mock DOKU SQLite race: duplicate webhook identik kadang mendapat409 setelah unique-key race. Setelah rollback kini re-read committed event; identical fingerprint/payment ID diterima sebagai duplicate, conflict tetap409. Midtrans tidak berubah.
8. Replay webhook DOKU voucher yang baru diamati memiliki audit PAYMENT_REPLAY. Rekonsiliasi bounded recent audit scan membedakan bukti replay teramati dari UNKNOWN; tidak membuat histori jumlah percobaan lama.
9. Launcher existing memperoleh `--with-admin` untuk dua frontend pada satu backend lokal, tanpa default credential. `--help` diverifikasi tanpa membuat konfigurasi/migrasi operasional.

## Fitur dan endpoint

Lihat [M5](M5_VOUCHER_OPERATIONS.md) untuk kontrak rinci. Tambahan:

- Customer GET `/bot/sessions/{id}/orders`, GET `/{order_id}`, POST `/{order_id}/cancel`, POST `/{order_id}/redeliver`.
- Admin GET `/admin/operations`, GET `/admin/operations/events`, POST `/admin/operations/orders/{order_id}/actions`, POST `/admin/operations/intents`.
- Fake Cloud POST `/bot/meta/fake-webhook` (tidak menggantikan receiver production).
- Route lama health/packages/orders, payment providers, inventory/ledger, recovery dan monitoring tetap digunakan.

Riwayat tidak mengandung kode/ciphertext. Aktivasi/redeem, remaining quota dan expiry tetap UNKNOWN/null tanpa bukti provider. Semua operasi baru berlabel MOCK; pembayaran simulasi tidak menjadi pendapatan nyata. Admin read intents terpisah dari identitas pelanggan dan menolak perintah mutasi.

## Daftar perubahan file

**Dibuat:**

- `backend/app/services/voucher_operations.py`
- `backend/app/api/voucher_operations.py`
- `backend/app/api/meta_fake.py`
- `backend/app/integrations/whatsapp/cloud.py`
- `backend/tests/test_voucher_operations.py`
- `backend/tests/test_meta_cloud.py`
- `admin-dashboard/src/components/Operations.tsx`
- `whatsapp-bot/src/VoucherHistory.tsx`
- `docs/M5_VOUCHER_OPERATIONS.md`
- `docs/M6_EXTERNAL_INTEGRATION_READINESS.md`
- `docs/M4_M5_M6_FINAL_ENGINEERING_REPORT.md`

**Diubah:**

- Backend: `.env.example`, `app/main.py`, `app/api/bot.py`, `app/api/doku.py`, `app/services/doku.py`, `app/services/voucher_purchase.py`, `scripts/run_customer_purchase_e2e.py`, `scripts/run_bot_local.py`.
- Admin: `src/App.tsx`, `src/lib/api.ts`, `src/lib/contracts.ts`, `unit/contracts.test.ts`, `tests/admin.spec.ts`.
- Simulator: `src/App.tsx`, `tests/simulator.spec.ts`.
- Docs: `M4_CUSTOMER_PURCHASE.md`, `DEVELOPMENT.md`, `ADMIN_DASHBOARD.md`, `WHATSAPP_SIMULATOR.md`, `RUIJIE_READ_ONLY_READINESS.md`, `DATA_CONTRACTS.md`.

**Dipertahankan:** database models/migrations0013head, seluruh catalogue/profile, inventory allocator/ledger locking, ownership/session recovery, Midtrans Sandbox, DOKU real-product boundary, Ruijie read-only gates/token/coordination, Meta real-send denial, dan website publik source. Tidak ada repository Git pada root atau frontend/backend utama yang diperiksa; tidak ada Git initialization.

## Database dan durability

Tidak ada migrasi baru. Menggunakan VoucherPurchase, VoucherInventory, BotOutbox dan MetaInbox existing. Job/order/voucher constraints dan ledger tetap. Test harness menerapkan Alembic head0013 hanya pada schema UUID `test_*` miliknya/temporary SQLite lalu membersihkan resource test miliknya sendiri. Tidak menjalankan migrasi pada database operasional, drop database atau menghapus Docker volume.

Outbox OPS_AUDIT, REDELIVERY, ADMIN_ACTION, META_BIND, META_SEND dan META_REPLY memakai penyimpanan existing. Application audit append-only secara logis; DB owner masih dapat memodifikasinya. Tidak mengklaim audit bot memiliki DB privilege/hash-chain guarantee yang sama dengan coordinator Ruijie. Shared PostgreSQL serialization meliputi commit; SQLite concurrency bukan bukti multi-worker production. Fake recipient in-memory dedup bukan exactly-once provider production.

## Hasil pengujian aktual

| Pengujian aktual | Hasil |
| --- | --- |
| Full backend regression | **500 passed, 0 failed, 0 skipped; 329.718s** |
| Gabungan M4-M6 PostgreSQL terisolasi | **29 passed, 0 failed, 0 skipped; 28.995s** |
| Gabungan temporary SQLite | **29 passed, 0 failed, 0 skipped; 16.077s** |
| Race DOKU mock SQLite setelah fix | **8/8 passed; 7.248s** |
| Admin unit / browser | **27 / 60 passed**; browser39.6s |
| WhatsApp simulator unit / browser | **3 / 24 passed**; browser49.7s |
| Website publik unit / browser | **4 / 48 passed**; browser33.4s |
| Typecheck, lint, build, bundle audit | **PASS pada ketiga frontend** |
| Public catalogue consistency | **PASS** |
| Launcher --help | **PASS**, tanpa menjalankan server/migrasi |
| Credential pattern audit | **23 source/config files**, nol match non-placeholder; satu URL placeholder existing dikecualikan |
| Local documentation links | **9 dokumen**, semua tautan file valid |

Angka419/467 historis tidak digunakan sebagai hasil run saat ini. Rerun antara sempat menunjukkan race SQLite yang kemudian diperbaiki; angka500 di atas berasal dari source acceptance final dengan fix tersebut dan audit replay baru. Semua tes yang membutuhkan PostgreSQL benar-benar dijalankan, tanpa skipped. Total frontend:34 unit dan132 browser passed. Tidak menjumlahkan runner terfokus sebagai tes unik tambahan terhadap full backend suite.

Log lokal yang di-ignore:

- `backend/m456-complete-regression.log`: full backend acceptance final.
- `backend/m456-complete-sqlite.log`: gabungan M4-M6 temporary SQLite.
- `backend/m456-complete-postgres.log`: gabungan PostgreSQL.
- `backend/m456-race-retest.log`: delapan repetisi race DOKU mock SQLite.
- `admin-dashboard/m456-final-validation.log`.
- `whatsapp-bot/m456-release-validation.log`.
- `public-web/m456-validation.log`.

Browser simulator menggunakan FastAPI lokal + PostgreSQL terisolasi. Browser admin menggunakan API fixtures; backend admin API diverifikasi terpisah menggunakan persistence nyata dalam tes integrasi. Tidak mengklaim browser admin fixture sebagai LIVE backend/vendor proof. Public website hanya diregresikan, tidak diubah/deploy.

Error yang ditemukan dan diperbaiki: build awal terhalang sandbox esbuild (diulang dengan izin lokal); fixture mismatch inventory melanggar constraint (dibuat konsisten dengan invariant DB); fake credential recipient receipt tidak kompatibel (disesuaikan dengan contract existing); DOKU mock unique-key replay race (code fix, tanpa melemahkan test). Benturan class CSS ID riwayat dengan locator ownership juga diperbaiki tanpa melemahkan tes. Fragmen ciphertext fixture dari log diagnostik gagal telah disanitasi. Tidak ada signature test yang dinonaktifkan.

## Demonstrasi lokal

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --sqlite --all
```

Untuk locking/concurrency PostgreSQL:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --all
```

Journey: menu -> pilih paket -> konfirmasi -> order snapshot backend -> signed DOKU mock SUCCESS -> stock allocation atau mock fallback -> encrypted voucher -> mock credential recipient -> outbox confirmation -> protected history/redelivery. Test mencakup spoof/replay, unpaid, terminal payment, stock kosong, provisioning/delivery failure, concurrency, retry, admin permission, session expiry dan fake Meta text/interactive/status callbacks.

GUI opsional:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --with-admin
```

Simulator5176, admin5174, backend8000 pada127.0.0.1. Launcher meminta credential lokal; tidak ada akun default. Review konfigurasi development dahulu: launcher existing menjalankan migrasi development saat startup. Launcher GUI interaktif tidak dijalankan pada database operasional selama pekerjaan ini; jalur aplikasi diuji lewat harness/browser terisolasi.

## Security dan batas yang tersisa

Ruijie LIVE/socket/token tetap blocked; tidak ada create/reset/kick/unbind atau perubahan gateway. Midtrans production dan real DOKU payments tidak diaktifkan. Meta sender nyata disabled; fake adapter menolak real number dan non-MockTransport. Tidak ada operational data mutation, real WhatsApp, email vendor, domain/DNS change atau deployment. Browsing hanya sumber dokumentasi publik Meta, bukan panggilan API provider.

Riwayat sesi berbeda ditolak404; caller phone/order ID tidak membuktikan ownership. Secrets tidak ada pada kontrak frontend/response operasi; code delivery hanya recipient terotorisasi MOCK dan endpoint reveal existing yang dilindungi. Auth dan audit persistence failure menghentikan aksi; retry tidak mengganti voucher/paket. Credential scan dan frontend bundle audits dilaporkan sesuai cakupannya, bukan jaminan bahwa semua kemungkinan secret dunia telah terdeteksi.

## Ketergantungan eksternal dan aksi operator minimum

1. Review delta lokal dan hasil tes; simpan backup/key custody. Tidak perlu milestone audit umum baru untuk memakai simulator.
2. Untuk provider nyata, tetapkan operator/role, delivery/privacy/retention, approved deployment/release dan otorisasi operasi spesifik. Shared Basic + local capability bukan izin LIVE.
3. Meta: WABA/phone ownership, version/permissions/templates/window, approved webhook/channel, secret management dan hasil validasi resmi. Adapter live sender memerlukan pekerjaan rollout terotorisasi, tidak sekadar toggle environment.
4. DOKU/Midtrans: verifikasi produk/merchant Sandbox sah dan channel yang tepat; jangan membuat charge sebelum approval. Midtrans existing tidak membutuhkan penggantian akun hanya karena milestone ini.
5. Ruijie credential sudah RECEIVED_NOT_LIVE_VALIDATED; jangan ulangi aplikasi. Lengkapi bukti pada kasus CS261024-0020/0021: entitlement/scope, token/refresh/expiry, schema/pagination/units/status, quota/reset/429/24jam restriction. Tetap NO-GO untuk LIVE dan semua mutasi sampai bukti serta otorisasi eksekusi spesifik tersedia.

Rincian release/rollback/security gates: [M6](M6_EXTERNAL_INTEGRATION_READINESS.md). Kegagalan pengiriman bukan alasan reset quota, regenerasi voucher, atau mengubah pembayaran manual.
