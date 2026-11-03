# Milestone 12 — Pemulihan Sesi Voucher Tanpa Reset Kuota (MOCK)

Fitur ini merupakan bagian arsitektur voucher BiConnect yang sudah ada: `BotAccount` + `BotOwnership` + `BotOrder` + `MockHotspotVoucher` + antrean renewal Milestone11. Tidak ada proyek, repository, server pembayaran, atau identitas akun baru. Recovery tidak memanggil service create_order, pembayaran, provisioning, reset, atau delivery kredensial.

## Temuan audit dan pemisahan operasi

| Operasi | Ruang lingkup | Implementasi milestone ini |
|---|---|---|
| Reset Voucher | Inisialisasi ulang hak pakai/counter. Reset kuota/masa aktif dilaporkan pada kasus operasional pengguna; semantik persis firmware/endpoint belum diverifikasi. | **Dilarang dalam recovery**. Tidak ada method/endpoint/fallback reset. |
| Kick Offline | Memutus sesi online tertentu; identitas voucher dan binding berbeda dari sesi tersebut. | MOCK hanya mengubah online=false dan revision. Binding tetap. |
| Unbind MAC | Melepaskan ikatan perangkat terhadap voucher/akun yang sama, bukan membuat voucher baru. | Langkah terpisah, hanya pemilik terverifikasi, sesi sudah offline, konfirmasi eksplisit dan cooldown. |
| Hapus autentikasi lokal gateway | Menghapus entry/cache/registered-user pada gateway; berbeda dari Delete pada daftar Online Clients. Pengaruh sinkronisasi/accounting bergantung produk/firmware. | Tidak diimplementasikan/diautomasi. Harus dikonfirmasi Ruijie; bukan fallback recovery. |

User guide keluarga RG-EG membahas Online Clients/Kick off, idle timeout, dan bind MAC. Itu bukan konfirmasi Open API atau jaminan pelestarian counter pada firmware EG310GH-P-E aktual. Halaman produk/manual model tersedia, tetapi firmware perangkat tidak dibaca. Pengikatan perangkat ke akun Cloud juga berbeda dari MAC binding voucher; jangan melakukan unbind perangkat gateway/project.

## Verifikasi dokumentasi resmi — 26 Oktober 2026

1. [RG-EG family Configuration Guide ReyeeOS 2.300/280/260](https://reyee.ruijie.com/en-global/support/documents/slide_rg-eg-series-routers-reyeeos-2-300-280-260-configuration-guide/) menjelaskan Kick off/Online Clients dan Idle Client Timeout pada keluarga EG. Default yang disebut guide bukan hasil pemeriksaan konfigurasi BiConnect; nilai aktual tetap belum diketahui.
2. [GTAC: mengganti perangkat dengan voucher sama](https://community.ruijie.com/forum.php?mod=viewthread&tid=2073) menjelaskan pelepasan bound MAC melalui voucher list. Posting dukungan lama bukan kontrak Open API atau bukti efek accounting firmware sekarang.
3. [GTAC: expired voucher masih terhubung](https://community.ruijie.com/forum.php?mod=viewthread&tid=2810) menyebut pemeriksaan versi EG dan User Offline Detection. Milestone ini hanya menambahkan checklist, tidak melakukan upgrade/mengubah konfigurasi.
4. [Manual EG310GH-P-E](https://www.ruijie.com/en-global/resources/preview/77217/) adalah referensi model, bukan API schema atau bukti versi terpasang.
5. [Ruijie Cloud Document Center](https://cloud.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c), yang ditunjuk [jawaban resmi GTAC](https://community.ruijienetworks.com/forum.php?mod=viewthread&tid=7006), membutuhkan JavaScript dan tidak menampilkan dokumen API pada akses audit ini.

**Hasil:** endpoint Open API resmi read-session, kick/offline dan unbind MAC, scope/izin tenant BiConnect, dukungan firmware EG310GH-P-E dan pelestarian counter **BELUM TERKONFIRMASI**. Tidak menyimpulkan fitur tidak didukung; statusnya UNVERIFIED. Tidak menyalin endpoint GitHub tidak resmi, endpoint internal browser, SSH/CLI, atau mengirim request ke Cloud/gateway asli. Adapter production selalu menolak sampai persyaratan vendor/lab dipenuhi.

## Model dan adapter dalam arsitektur voucher

Migrasi additive **0006** menambahkan:

- `voucher_session_mock`: satu fixture per account/voucher; FK ke voucher lama dan entitlement Order aktif. Snapshot menyimpan total/used bytes sebagai BIGINT, aktivasi/expiry, paket, status voucher, device MAC, bound MAC, session ID, online, status/jejak trafik, identity flag dan revision.
- `session_recovery_requests`: request key unik per account, actor percakapan, fingerprint payload, action, outcome, status dan waktu. Request yang diterima/rejected setelah ownership dipersistenkan untuk idempotency dan budget.
- `session_recovery_audit`: audit aplikasi append-only, actor/voucher/request, action/result dan digest protected fields sebelum/sesudah. Tidak menyimpan raw input, password, Fernet key, token, atau MAC dalam audit.

`SessionRecoveryMock` adalah adapter pure tanpa jaringan. `SessionRecoveryProductionDisabled` mempunyai read_session/kick_offline/unbind_mac yang selalu menolak; flag environment tidak dapat mengaktifkan transport asli. Tidak ada method reset. API hidup pada subaplikasi `/bot` yang sama, memakai autentikasi dan advisory lock per-schema Milestone11, bukan service recovery terpisah.

Recovery tidak menyentuh order, payment, job, voucher credential/ciphertext, profile userGroupId, durasi, kecepatan5Mbps, batas1perangkat, atau antrean renewal. Saat entitlement berubah akibat renewal yang sah, snapshot recovery lama ditandai tidak sesuai dan recovery diarahkan ke admin, **bukan diinisialisasi ulang/di-reset**. Reconciliation allocation nyata adalah pekerjaan berikutnya.

## Data yang benar-benar MOCK

Fixture dibuat eksplisit sekali oleh operator yang juga memiliki capability dan ownership voucher. Bukan data contoh diam-diam sebagai hasil Cloud. Data awal normal: aktivasi45menit sebelum fixture dibuat, expiry sesuai durasi snapshot order, kuota terpakai25%, MAC lokal sintetis berawalan02, session ID sim-UUID, last traffic30menit lalu. EXPIRED/DEPLETED/DISABLED/identitas-tidak-pasti adalah skenario fixture yang ditandai. Semua UI menampilkan MOCK/bukan data Ruijie.

Skenario: STUCK, ACTIVE_TRAFFIC, BOUND_OFFLINE, UNKNOWN_TRAFFIC, IDENTITY_UNCERTAIN, EXPIRED, DEPLETED, DISABLED. Pembuatan fixture kedua untuk account yang sama ditolak409, sehingga tombol simulasi tidak menjadi jalan reset counter/tanggal. Tidak ada endpoint update fixture untuk mengubah kuota, paket atau waktu.

GET pemeriksaan tidak membuat fixture, voucher, atau order. Pemeriksaan mencakup voucher status, perangkat/MAC, session ID, binding, online, used/remaining/total bytes, aktivasi dan expiry. Ketika akun aktif mengirim trafik, trafik tidak diketahui/terlalu baru, identitas sesi tidak pasti, voucher expired/depleted/disabled, entitlement berubah, atau snapshot stale, backend menolak mutasi dan mengarahkan ke pemeriksaan admin.

## Ownership dan pengamanan

- Operator Bearer lokal dan `X-Bot-Session` capability tetap wajib, development hanya loopback; environment production ditolak.
- Voucher harus terkait order akun baru yang memiliki DOKU mock SUCCESS + paid_at + event SUCCESS terverifikasi serta grant BotOwnership untuk percakapan saat ini. Mengetahui username/kode/UUID voucher, nomor WhatsApp, label pelanggan, atau token sesi orang lain yang salah tidak memberi akses. Respons target hilang/tidak berhak sama-sama404; penolakan dicatat tanpa membocorkan metadata voucher ke pemohon.
- Pemilik dari percakapan/nomor lain memakai formulir kunci ownership Milestone11. Tidak perlu membeli/perpanjang paket untuk memperoleh bantuan pada akun yang sudah dimilikinya. Tidak ada password hotspot yang diungkap.
- Aksi memerlukan konfirmasi True dan expected_session_id + expected_revision. Recheck dilakukan di backend saat eksekusi agar tidak memutus sesi/perangkat baru akibat snapshot lama.
- Kick dan Unbind punya endpoint/konfirmasi berbeda. Unbind tidak otomatis mengikuti kick dan ditolak saat online. Tahap ini memakai verifikasi pemilik; **persetujuan admin bukan checkbox pelanggan dan belum diaktifkan**.
- Cooldown60detik antarpercobaan dan maksimum3 request unik/24jam **per account**, bukan per nomor/sesi. Percobaan yang ditolak karena kondisi/cooldown ikut mengonsumsi budget. Mengganti identitas tidak melewati pembatasan. UI menampilkan sisa dan countdown; keputusan server tetap menentukan.
- Pemeriksaan snapshot dibatasi30/menit per account. Operator limiter Milestone11 tetap berlaku untuk kegagalan autentikasi.
- Request key scoped account + payload fingerprint (termasuk actor/action/revision/session). Replay identik mengembalikan receipt lama, tidak memutus lagi dan tidak menambah budget. Key sama dengan payload/actor/action berbeda ditolak409.
- Receipt gagal tetap merupakan hasil idempoten. Setelah cooldown, retry yang disengaja memakai key baru dan pemeriksaan baru, masih dibatasi budget. Retry jaringan memakai key dan payload asli. Receipt replay bukan pernyataan kondisi sesi terkini; GET untuk kondisi sekarang.
- Invariant guard membandingkan semua protected fields adapter. Output yang mencoba mereset used quota, mengubah total/durasi/expiry/paket/identitas sesi, atau gagal ditolak tanpa menyimpan perubahan. Hanya online, bound_mac dan revision yang boleh ditulis. Digest audit membuktikan accounting snapshot tetap sama.

Audit tidak bisa diedit melalui API; perlindungan append-only tingkat role database/WORM untuk production masih diperlukan. SQLite hanya mutex satu proses untuk pengujian; PostgreSQL memakai lock persisten lintas request/proses mengikuti bot. Semantik exactly-once untuk gateway nyata belum diklaim.

## Endpoint dan konfigurasi

Prefix `/bot/sessions/{session_id}` (operator + capability):

| Method | Path lanjutan | Fungsi |
|---|---|---|
| GET | /recovery/vouchers | Daftar voucher milik percakapan, maksimum50, tanpa password |
| GET | /vouchers/{voucher_id}/recovery | Snapshot, budget/cooldown, checklist |
| POST | /vouchers/{voucher_id}/recovery/mock-scenario | Fixture sekali, body scenario |
| POST | /vouchers/{voucher_id}/recovery/kick-offline | Pemutusan sesi mock tersangkut |
| POST | /vouchers/{voucher_id}/recovery/unbind-mac | Unbind terpisah setelah offline |

Body action: request_key (1–80 ASCII huruf/angka/_/-), expected_revision (integer>=1), expected_session_id (sim-UUID), confirm:true. Input extra ditolak. Tidak menerima price, quota, expiry, package, reset, atau admin_approved dari klien.

`GET /admin/voucher-recovery?page=1&page_size=10` memerlukan dedicated admin auth. Mengembalikan audit paginated (page_size1–50), jumlah fixture dan checklist saja. Tidak mengirim password, ciphertext, secret, atau protected digest. Semua respons no-store. Tidak ada POST admin recovery.

Environment baru `BICONNECT_SESSION_RECOVERY_MOCK_ENABLED=false` default. Selain flag opt-in, Ruijie harus mode mock dan production flagfalse. Launcher bot lokal memaksa recovery mocktrue dan productionfalse untuk prosesnya; tidak menimpa .env lama atau gateway. Placeholder ditambahkan ke backend/.env.example.

## Simulator dan rancangan Dashboard Admin

Panel **Voucher sedang digunakan?** terhubung backend; daftar hanya voucher yang berhak diakses. Ada bantuan chat `voucher sedang digunakan` / `login ulang` / `pemulihan sesi`, inspection, skenario eksplisit, checkbox Kick, checkbox Unbind terpisah, countdown dan handoff. Perintah chat tidak langsung memutus sesi. Jika sesi mengirim trafik, UI menonaktifkan kick dan backend juga menolak direct API.

Halaman Voucher Hotspot admin kini memiliki **Review pemulihan sesi voucher**: audit/result, indikator invariant, jumlah fixture, checklist read-only, tombol Kick/Unbind berupa rancangan yang disabled. Tidak ada tombol Reset Voucher atau aksi persetujuan palsu. Autentikasi dan status admin read-only Milestone10 tetap berlaku.

Checklist gateway seluruh nilainya null/BELUM_DIVERIFIKASI:

1. Model dan versi firmware/build EG310GH-P-E yang benar-benar terpasang.
2. Idle Client Timeout: nilai sekarang, cakupan dan apakah trafik/accounting heartbeat dianggap aktif.
3. User Offline Detection: status dan dukungan firmware.
4. MAC binding: level akun/voucher, max device1, binding perangkat yang benar, random/private MAC dan konsistensi cloud-gateway.
5. Seamless authentication/auto-login: sumber otorisasi dan TTL sehingga sesi tidak langsung pulih/terikat otomatis.

Tidak ada penyetelan/upgrade otomatis maupun rekomendasi nilai yang diklaim sudah benar untuk gateway BiConnect.

## Menjalankan dan menguji lokal

Dari root workspace:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py
```

Buka http://127.0.0.1:5176, login operator, buat order → SUCCESS mock → proses voucher. Buka panel recovery, pilih fixture STUCK, periksa used/total/expiry, centang konfirmasi Kick, lalu Kick Offline MOCK. Binding tetap; tunggu cooldown60detik sebelum meminta Unbind MAC dengan checkbox terpisah. Jangan kirim request berulang saat cooldown karena budget terbatas. Untuk data ACTIVE_TRAFFIC gunakan akun fixture baru; tidak ada reseed/reset.

Untuk rancangan admin, gunakan launcher admin Milestone10 dalam sesi backend terpisah setelah menghentikan launcher bot pada port8000, lalu frontend admin5174. Jangan menjalankan dua backend pada port yang sama. Audit mock tersimpan pada database development yang sama, tetapi admin tidak memerlukan flag recovery untuk membaca review.

```powershell
# dari backend
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
# dari whatsapp-bot dan admin-dashboard masing-masing
npm run typecheck
npm run lint
npm run test:unit
npm run build
npm test
npm run check:bundle
```

Backend tests memakai SQLite/schema PostgreSQL acak terisolasi. Browser bot menjalankan FastAPI + PostgreSQL test, bukan chat statis; admin browser memakai fixture read-only DEMO. Tidak menggunakan akun pelanggan asli.

Verifier migrasi aman tanpa seed: dari root `backend\.venv\Scripts\python.exe backend\scripts\verify_recovery_migration.py`. Ini memeriksa columns, FK, unique/check constraints, indexes dan jumlah record lama sebelum/sesudah migrasi. Tidak menghapus database/volume. Script verifier bot Milestone11 disesuaikan agar tetap bekerja pada head terbaru.

## Alternatif manual yang lebih aman sebelum production

Mulai dari verifikasi pemilik/order dan pemeriksaan read-only. Catat voucher/account ID (bukan password), paket, counter used/remaining, aktivasi, expiry, MAC/session, gateway, firmware dan waktu pengamatan. Bandingkan cloud dengan Online Clients gateway; hentikan jika ada trafik aktif, data tidak konsisten, atau pemilik tidak pasti.

Untuk sesi benar-benar idle dan pemilik terverifikasi, admin dapat mengevaluasi tindakan **Kick off pada sesi Online Clients yang spesifik** sesuai manual firmware yang sesuai dan persetujuan operasional. Label Delete pada Online Clients bisa berarti kick, tetapi jangan menyamakannya dengan Delete registered account/voucher. Pastikan counter/expiry sebelum-sesudah tetap; login kembali memakai voucher yang sama, tidak reset/recreate/perpanjang.

Jika binding masih menghalangi, evaluasi **Unbind MAC voucher yang spesifik** secara terpisah setelah verifikasi; itu bukan unbind gateway dari akun Cloud/project. Karena efek accounting model/firmware aktual belum dibuktikan, konfirmasi vendor/lab terlebih dahulu sebelum menjadikannya prosedur otomatis. Jangan hapus autentikasi lokal/cache/account, restart gateway, factory reset, reset voucher, atau ubah limit sebagai jalan pintas. Bila data tetap tidak sinkron, minta diagnosis resmi Ruijie menggunakan metadata tersanitasi, tanpa mengirim secret/password. Tidak ada tindakan manual tersebut dijalankan oleh implementasi milestone ini.

## Gerbang aktivasi production

Wajib diperoleh dari Ruijie: dokumen Open API resmi sesuai region/tenant, method/path/body/schema/scope masing-masing read-session/kick/unbind; model/firmware matrix EG310GH-P-E; definisi counter/timezone/activation/expiry/seamless/MAC binding, sumber trafik terbaru dan pemetaan account-voucher-device-session. Jangan mengambil endpoint internal UI atau SDK tidak resmi sebagai pengganti izin.

Wajib uji lab dengan voucher khusus: counter terpakai dan total, activation/expiry absolut dan paket tidak berubah untuk kick/unbind; satu perangkat aktif tidak terputus otomatis; cache dan Cloud berkonsiliasi; late/replayed request tidak menendang sesi baru. Tambahkan freshness/TOCTOU guards, idempotency/reconciliation pada timeout vendor, least-privilege auth, persetujuan admin yang diaudit, step-up verification, rate limit terdistribusi, audit database immutable dan pemantauan. Baru setelah review/otorisasi terpisah boleh merancang adapter production. Kode saat ini tetap **ProductionDisabled**.

## Hasil verifikasi aktual — 26 Oktober 2026

- PostgreSQL development benar-benar digunakan. Migrasi **0006 (head)** berhasil; tiga tabel recovery, columns, FK, unique/check constraints dan indexes terverifikasi. Jumlah record tabel lama sebelum/sesudah tetap; tidak ada fixture di-seed pada database utama. Verifier bot Milestone11 juga lulus pada head baru.
- Backend: **202 lulus, 0 gagal, 0 skipped**, mencakup 176 regresi lama (Midtrans, DOKU, Ruijie mock, bot dan admin) serta 26 tes recovery baru SQLite/PostgreSQL.
- Empat request paralel dengan key sama memanggil kick tepat sekali dan menghasilkan satu request persisten. Key konflik ditolak; renewal yang mengubah alokasi tidak mereset snapshot recovery. Semua record order/payment/voucher/job/credential-delivery/account dibandingkan sebelum/sesudah operasi dan tetap sama. Counter total/used/remaining, activation, expiry dan package tetap.
- Simulator: **3 unit + 14 browser end-to-end lulus**, desktop/smartphone, FastAPI + schema PostgreSQL terisolasi. Tes baru membuktikan quota/time tampilan tetap setelah kick, unbind terpisah/cooldown, sesi aktif tidak dapat dikick, serta handoff lokal. Integrasi backend menguji unbind setelah cooldown dengan waktu uji terkontrol, bukan mematikan guard production.
- Dashboard admin: **4 unit + 33 browser test lulus**, termasuk review recovery read-only di desktop/tablet/smartphone. Typecheck, lint dan production build kedua frontend lulus.
- Bundle admin dan bot masing-masing4 artefak teks lulus scanner. Audit17file source/config tidak menemukan pola credential yang dikenal; local secret files tidak dibaca untuk scan. Pengujian respons/audit/log memastikan tidak ada password ciphertext, token percakapan atau kunci enkripsi yang bocor.
- Tidak mengubah website publik; tidak menjalankan ulang tes website karena tidak ada komponen terkait yang berubah. Tidak ada deployment atau Git push.
- Keterbatasan lingkungan dokumentasi: Document Center resmi memerlukan JavaScript, halaman wiki regional sempat502, dan tidak ada kontrak Open API/izin firmware merchant yang terverifikasi. Referensi GUI/family manual tidak diperlakukan sebagai izin endpoint production.

## File baru dan perubahan

Baru: `backend/app/integrations/session_recovery.py`, `backend/app/services/session_recovery.py`, `backend/app/api/session_recovery.py`, `backend/alembic/versions/0006_voucher_session_recovery.py`, `backend/tests/test_session_recovery.py`, `backend/scripts/verify_recovery_migration.py`, `whatsapp-bot/src/SessionRecovery.tsx`, `docs/SESSION_RECOVERY.md`.

Diubah: backend models, Settings/.env.example, main mount router, bot help command, admin read-only router, launcher/test-runner bot untuk opt-in mock, verifier migrasi bot agar kompatibel head terbaru; frontend bot App/protocol/styles/browser tests; frontend admin App/styles/browser fixtures+tests; docs DEVELOPMENT/RUIJIE_PROVISIONING/ADMIN_DASHBOARD dan README bot. Tidak ada dependency baru, perubahan katalog harga/profile, integrasi pembayaran, credential voucher lama, atau website publik.

Voucher lama yang belum mempunyai binding BotAccount/BotOrder dan ownership terverifikasi tidak dapat diambil alih dengan memasukkan kode. Jalur itu sengaja menuju pemeriksaan admin; onboarding/migrasi kepemilikan akun lama perlu dirancang tersendiri.
