# BiConnect M7 - Laporan engineering final

Tanggal: **28 Oktober 2026**, Asia/Jakarta. Mode OFFLINE/MOCK. Angka500 dari M4-M6 diperlakukan sebagai baseline historis dan regresi dijalankan kembali.

## A. Status modul

| Modul | Status | Bukti/cakupan |
| --- | --- | --- |
| M7.1 Customer self-service | PASS_OFFLINE | Owned lookup, multi-voucher selection, usage/expiry/status/devices, support |
| M7.2 Admin network intelligence | PASS_OFFLINE | Enam belas read-only commands, scope/cache, typed mock snapshots, admin fake webhook |
| M7.3 Alerts/support | PASS_OFFLINE | Transition/stock/stale/daily dedup, case reference, persistent fake jobs |
| M7.4 H-1 scheduler | PASS_OFFLINE | Consent, verified-fake lifecycle, eligibility/window, restart/concurrency/failure |
| M7.5 Repurchase | PASS_OFFLINE | HMAC context BUY/NOT_NOW, no order until confirmation, voucher baru UNUSED |
| M7.6 Unified integration | PASS_OFFLINE | Simulator/fake Meta menggunakan business service yang sama, backend/browser regression |
| Ruijie/Meta production | BLOCKED | Entitlement, contracts, approval dan operational authorization belum diverifikasi |

PASS_OFFLINE berarti simulasi yang dapat dijalankan, bukan bukti voucher Wi-Fi aktif, jaringan nyata atau persetujuan vendor. M4-M6 tidak dibangun ulang.

## B. Pelanggan

Menu sepuluh layanan terhubung ke purchase/history/redelivery existing. Tambahan lookup voucher owned, quota progress jika valid, expiry WIB, current/max device counts, preferences, reminders dan support case. Payload nomor telepon atau ID order/voucher saja tidak memberikan akses. Banyak voucher dimiliki dan dipilih terpisah. Default baru delivered adalah UNUSED dalam simulasi, tanpa activation/expiry rekaan.

HTTP operator capability + session tetap wajib. Fake Meta sender mapping dilindungi signature, message-ID/fingerprint dedup dan scope fixture. Account-based entry tetap default410; tidak ada username selection/renewal pelanggan. UUID account bridge lama dipertahankan hanya untuk kompatibilitas ownership/recovery, bukan lifecycle voucher.

## C. Admin

Dashboard Network Intelligence menampilkan device status, freshness, CPU/RAM, WAN/LAN, verified-unit traffic, stock/order issues, notifications/failures dan audit. Bagian fixture membuat data sintetis hanya atas aksi operator dengan tenant/network scope server yang cocok; tidak otomatis mengisi angka demo sebagai operasional.

Command GATEWAY/AP/SWITCH, clients, traffic/top cumulative rank, CPU_RAM, WAN_LAN, PORT_POE, event evidence, inventory, voucher observations, problem orders, daily summary dan help menggunakan snapshot/cache yang sama. Admin fake WhatsApp memerlukan Basic auth server-role administrator **dan** signed fixture webhook; customer channel tidak dapat mengganti payload untuk memperoleh role ini. Mutasi di luar allowlist ditolak. Per-command limit30/menit, scope/cache checks, audit dan local/mock guards berlaku. Shared Basic ini tidak menerbitkan permit LIVE.

## D. Usage dan kontrak

Typed Usage mengadopsi provenance existing dan source wajibMOCK. Quota/used hanya dihitung jika unit fixture verified, fresh dan complete. Null/UNKNOWN bukan0; quota0 tanpa semantik explicit bukan otomatis habis; unlimited ditampilkan Tidak dibatasi hanya jika verified flag sesuai fixture. Used > total menghasilkan anomali dan remaining null. Stale/partial status tidak diklaim sebagai data terkini.

Activation/expiry harus aware UTC, verified-fake, konsisten dan terkait voucher. Tidak menghitung expiry dari payment/purchase. Waktu pelanggan WIB. Current/max clients terpisah; tidak mengekspos MAC/IP orang lain atau mengasosiasikan network clients dengan konsumsi voucher.

Manual lokal V2.0.3 ditinjau hanya sebagai dokumen. Voucher reader/parser memakai voucherData.code/list/count; raw code fields tidak ikut proyeksi. Path/metode existing tidak diperluas untuk POST query, provisioning atau mutations. CPU/ports/PoE/traffic/histories baru adalah **normalized offline fixture DTO**, bukan sertifikasi schema/permission LIVE. Detail pada [kontrak admin](M7_ADMIN_NETWORK_INTELLIGENCE.md).

## E. Reminder

Key durable type+voucher+verified-expiry mencegah duplicate job. Eligibility mencakup owner, consent, lifecycle/freshness/completeness, belum expired/depleted/anomaly. Target T-24h, tolerance15menit. Paket8jam dan24jam dikecualikan untuk H-1. Source belum diketahui tidak dipaksa eligible.

PostgreSQL advisory lock existing mencakup proses keputusan lintas-worker dan commit; DB unique constraint tetap menjadi integrity backstop. SENDING dipersist sebelum fake send. Crash/timeout ambigu tidak diulang otomatis. 429 memiliki cooldown, re-evaluation dan maksimal3attempt. Expiry/consent berubah membatalkan pending intent; source stale tidak dipakai untuk mengarang deadline. SENT dan DELIVERED terpisah; receipt diperlukan.

Scheduler CLI dapat tick tiap900detik tanpa pesan pelanggan setelah **operator secara eksplisit menjalankannya** di DB MOCK development yang sudah dimigrasi. Pada engineering ini hanya tick terisolasi yang dieksekusi, bukan daemon pada data operasional. Tidak ada infrastruktur cloud/worker baru.

## F. BUY dan NOT_NOW

Token button terikat job, owner dan expiry dengan HMAC, bukan label teks. BUY hanya membuka katalog existing; package+confirmation masih diperlukan. Duplicate BUY tidak membuat order atau meregresikan state order berikutnya. NOT_NOW mencatat pilihan, tidak membuat payment/allocation, dan bukan opt-out global. Pilihan berkonflik, signature/context palsu, owner berbeda atau context berubah/expired ditolak.

Recipient reminder Meta diambil dari encrypted authenticated channel binding; tes memeriksa tujuan test-alice, bukan identitas baru yang ditebak. Fake activation voucher lama dan pembelian voucher baru dipisahkan: kode baru delivered tetapUNUSED, lama tetapIN_USE. Tidak ada otomatis menggantikan/memperpanjang paket lama.

## G. Meta dan provider readiness

Dua candidate template fixture: operasional tanpa promosi/buttons dan offer dengan buy/not-now plus disclaimer kode terpisah. Fake adapter membentuk official-shaped template/body/quick_reply payload. Nama mock_* bukan template disetujui; flag template_available hanya simulasi.

Kebijakan primer Meta dibaca: opt-in/opt-out dan approved templates di luar window24jam; pricing bergantung market/category dan delivered message. Offer tidak dipaksakan utility. Direct developer categorization page terkena429; versi/entitlement/payload limits dan category approval belum disertifikasi. Tidak ada harga pesan yang dikarang. Referensi: [expiry/repurchase](M7_EXPIRY_AND_REPURCHASE.md).

Ruijie LIVE/token gates, GET allowlist, individual approvals/shared coordinator/cache/audit M3 tetap dipertahankan. Credential RECEIVED_NOT_LIVE_VALIDATED bukan izin akses; tidak mengulang aplikasi/vendor email. Tidak ada API Ruijie/Meta production, real DOKU/Midtrans payment, real WhatsApp atau perubahan gateway.

## H. File

**Baru (15):**

- `backend/app/domain/m7.py`
- `backend/app/services/self_service.py`
- `backend/app/services/notifications.py`
- `backend/app/services/network_intelligence.py`
- `backend/app/api/m7.py`
- `backend/alembic/versions/0014_m7_self_service.py`
- `backend/scripts/run_m7.py`
- `backend/tests/test_m7.py`
- `whatsapp-bot/src/SelfService.tsx`
- `admin-dashboard/src/components/NetworkIntelligence.tsx`
- Kelima dokumen `docs/M7_*.md`, termasuk laporan ini.

**Diubah (16):**

- Backend: `app/db/models.py`, `app/core/config.py`, `app/main.py`, `app/services/voucher_purchase.py`, `app/api/meta_fake.py`, `app/integrations/whatsapp/cloud.py`, `.env.example`, `tests/test_session_recovery.py` (clock fixture deterministik; service recovery tidak berubah).
- Admin: `src/App.tsx`, `src/lib/api.ts`, `src/lib/contracts.ts`, `unit/contracts.test.ts`, `tests/admin.spec.ts`.
- Simulator: `src/App.tsx`, `tests/simulator.spec.ts`.
- `docs/DEVELOPMENT.md`.

Midtrans, DOKU payment source, package catalogue/prices, Ruijie LIVE gate/allowlist, session-recovery service dan website publik source tidak diubah. Tidak ada repository baru, commit/push/deploy, perubahan DNS atau paid resources.

## I. Database

Alembic **0014** sesudah0013 menambahkan:

1. `voucher_telemetry_mock`: FK voucher, normalized payload, revision/time.
2. `notification_preferences_mock`: FK conversation, consent defaultfalse.
3. `notification_jobs_mock`: customer/voucher FK, unique dedup key/provider ref, schedule/expiry, attempts/status constraints, timestamps/failure/choice, encrypted message; indexes conversation/status/schedule.
4. `network_observations_mock`: unique snapshot key, normalized payload, observation time index.

Upgrade diuji pada isolated PostgreSQL `test_*` schemas dan temporary SQLite melalui migration harness existing. Foreign keys/unique constraints/indexes dicek dengan inspector. Tidak menerapkan0014 pada database operasional, tidak menjalankan production migration, tidak menghapus data lama atau volume. Downgrade tersedia tetapi **tidak diklaim telah diuji**. GUI operator membutuhkan0014 pada DB development yang dituju; launcher existing dapat memigrasikannya setelah operator memilih menjalankan.

## J. Bukti tes aktual

| Validasi aktual | Hasil |
| --- | --- |
| Full backend regression | **543 passed, 0 failed, 0 skipped; 386.768s** |
| M7 PostgreSQL acceptance | **21 passed, 0 failed, 0 skipped; 27.703s** |
| M7 temporary SQLite acceptance | **21 passed, 0 failed, 0 skipped; 18.199s** |
| Repetisi clock recovery deterministik | **8/8 passed; 4.836s** |
| Admin unit / browser | **28 / 63 passed**; browser36.8s |
| Simulator unit / browser | **3 / 26 passed**; browser58.4s |
| Public website unit / browser | **4 / 48 passed**; browser25.9s |
| Typecheck, lint, build, bundle audit | **PASS ketiga frontend** |
| Public catalogue consistency | **PASS** |
| Credential pattern scan | **25 source/config files**, nol match non-placeholder; satu placeholder existing dikecualikan |
| Documentation links / runner help | **PASS** |

Backend bertambah43tes terhadap baseline500 (21M7SQLite +21M7PostgreSQL +1template contract). Total frontend35unit/137browser passed. PostgreSQL benar-benar digunakan; migrasi0014, FK/unique/index serta parallel scheduler diuji dalam schema milik test. Tidak menganggap SQLite sebagai bukti row-lock PostgreSQL.

Perintah aktual: `backend/scripts/run_postgres_tests.py`, `backend/scripts/run_m7.py --postgres`, `backend/scripts/run_m7.py`, dan delapan repetisi targeted recovery test melalui unittest. Frontend tiap folder: npm run typecheck, lint, test:unit, build, check:bundle, test; website juga check:catalog. Browser admin memakai API fixtures; browser simulator memakai FastAPI lokal+isolated PostgreSQL, bukan API palsu yang menggantikan business service. API admin juga diuji terpisah pada database nyata terisolasi. Tidak mengklaim browser fixture sebagai bukti vendor LIVE.

Log lokal di-ignore: `backend/m7-acceptance-final.log`, `backend/m7-acceptance-postgres.log`, `backend/m7-acceptance-sqlite.log`, `admin-dashboard/m7-release-validation.log`, `whatsapp-bot/m7-release-validation.log`, `public-web/m7-validation.log`. Runner terfokus merupakan subset full backend suite, tidak dijumlahkan sebagai tes unik tambahan.

Coverage meliputi quota valid/unlimited/unknown/zero/anomaly, unused/expired/multi-owner, malformed/partial/stale/ambiguous timestamp, scope/cache isolation, GW/AP/Switch outage/recovery, CPU/flow units/zero, stock/daily dedup, ownership/admin denial, H-1 exclusions/consent, 429/template missing/timeout/restart, parallel schedulers, forged/replay/expired actions, payment+allocation regression, UNUSED-after-delivery, fake activation, dan fake Meta E2E.

Kegagalan awal yang diperbaiki: generic `voucher ` parser menangkap bantuan recovery; checkbox consent controlled belum segera berubah; locator label memilih parent text select yang berisi option. Satu tes cooldown lama bergantung wall-time dan gagal saat mesin sibuk; clock pada fixture dibekukan, lalu delapan repetisi lulus tanpa mengubah60detik cooldown atau limit. Recovery service tidak diubah, tes tidak dilemahkan. Full regression lama tetap mencakup Midtrans/DOKU, inventory, outbox dan Ruijie security gates.

## K. Reproduksi

Perintah pertama, tidak membutuhkan credential:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_m7.py
```

PostgreSQL concurrency/migration terisolasi:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_m7.py --postgres
```

GUI: launcher existing `run_bot_local.py --with-admin`, simulator5176/admin5174/backend8000 pada loopback. Pilih50GB -> konfirmasi -> SUCCESS mock -> allocate/deliver -> UNUSED -> kontrol fake activation mendekati H-1 -> consent operasional/offer -> scheduler -> SENT -> receipt -> BUY -> pilih paket+konfirmasi -> SUCCESS -> kode kedua UNUSED. Pilih kembali voucher lama untuk IN_USE. NOT_NOW diuji terpisah tanpa order baru.

Admin Network Intelligence: gunakan scope konfigurasi lokal untuk menyimpan fixture, baselineONLINE laluOFFLINE setelah interval; inspect command, alerts/stock, queue/failures/audit. Counter adalah MOCK/snapshot, bukan network LIVE. Jangan menjalankan dua backend pada8000. First-run GUI/daemon terhadap DB operasional tidak dilakukan selama engineering; browser memakai backend lokal + isolated schema.

## L. Readiness

CUSTOMER_OFFLINE_READINESS / ADMIN_OFFLINE_READINESS / NOTIFICATION_OFFLINE_READINESS: **PASS_OFFLINE**.

META_PROVIDER_READINESS: **PARTIAL** (verified reference shapes + fake transport/tests; no real template/permission approval).

RUIJIE_PROVIDER_READINESS: **BLOCKED** untuk LIVE; mock/reader/security foundation dipertahankan.

PRODUCTION_READINESS: **BLOCKED / NO-GO**. Tidak ada otomatisasi akun/gateway atau real outbound yang diaktifkan.

## M. Ketergantungan eksternal

- Ruijie: bukti entitlement/scope dan exact response units/status/timestamp/activation EG310GH-P-E; token/refresh/expiry; quota/reset/429/restriction24h; CPU/flow/ports/history permissions. Kasus existing CS261024-0020/0021 tetap rujukan, bukan permohonan credential baru.
- Meta: WABA/phone ownership, supported API version, permissions, subscription, approved template/category/language/buttons, opt-in/window/cost policies dan real callback validation.
- Operator: approved recipient/role mapping, retention/key custody, staging/release/rollback dan execution authorization spesifik. Basic admin MOCK bukan permit LIVE.

## N. Aksi operator minimum

1. Jalankan acceptance credential-free, review hasil/delta lokal.
2. Jika ingin GUI, pilih DBdevelopment, backup/key custody, terapkan0014 secara sadar atau gunakan launcher development existing; masukkan credential hanya melalui mekanisme lokal.
3. Demo hanya dengan fixture dan fake provider; daemon mock opsional memerlukan `--scheduler --watch` eksplisit.
4. Lengkapi bukti vendor/template/role pada daftar di atas, lalu review controlled staging dan otorisasi smoke test spesifik. Jangan membuka LIVE atau provisioning hanya karena tes offline lulus.

Tidak merekomendasikan milestone audit umum baru; langkah berikutnya adalah review bukti dan izin nyata yang masih dibutuhkan.
