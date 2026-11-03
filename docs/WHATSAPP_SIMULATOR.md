# WhatsApp Bot BiConnect — Milestone 11 (Local Simulator)

## Tampilan terbaru - UI/UX, 28 Oktober 2026

Gunakan implementasi voucher-only M4-M8. Catatan Milestone11 di bawah adalah riwayat, bukan instruksi mengaktifkan akun/renewal. Launcher terbaru **tidak bermigrasi otomatis**; schema development0014 sudah diverifikasi sebelumnya. Jangan ulang migrasi atau membuat credential default.

Navigasi: **Chat | Voucher Saya | Riwayat**. Chat default dengan quick actions Beli Voucher, Cek Kuota, Masa Aktif dan Bantuan WiFi. Draft, identitas dan conversation state dipertahankan saat navigasi; dropdown identitas menyimpan sesi hanya dalam memori.

Voucher Saya: card paket/status, remaining/used/expiry/perangkat dari backend. UNKNOWN menjadi **Belum tersedia**, bukan0; progress hanya untuk kuota valid. UNUSED: **Voucher belum digunakan**. Pilihan voucher menentukan ID panel kode/kepemilikan; kode/kunci disembunyikan ulang saat pilihan berubah. Claim lintas identitas tetap memerlukan bukti backend.

Riwayat: paket/harga/pembayaran/pengiriman dan tanggal server WIB; ID panjang/status teknis dipindahkan ke Detail. Kirim ulang ditawarkan setelah pembayaran sukses dan voucher_id tersedia, tetap diperiksa backend, serta mempertahankan voucher/idempotency existing. Expiry tidak berasal dari waktu pembelian.

Menu lainnya: Pengaturan Notifikasi, Bantuan WiFi, **Pengujian Operator (MOCK)**. Dua consent terpisah, tidak diubah navigasi; checkbox disinkronkan dengan backend dan dipulihkan bila penyimpanan ditolak. Consent generation/pending guards mencegah stale read menimpa pilihan baru; refresh latar belakang tidak menonaktifkan checkbox di tengah klik. Bantuan customer menyembunyikan pembuat fixture dan melipat detail sesi. Balasan kuota kedua tidak menarik pengguna kembali ke Chat setelah pindah halaman. Notifikasi teknis operator hanya ditampilkan pada panel asalnya.

Panel operator: pembayaran SUCCESS/FAILED/EXPIRED, fulfillment/retry, inventory, aktivasi/H-1, scheduler, receipt dan fixture pemulihan. Penggunaan25% memakai `mock-usage` existing, memerlukan kuota/lifecycle terverifikasi dan mempertahankan aktivasi/expiry. Pembukaan panel memeriksa ulang protected readiness. Semua endpoint tetap memeriksa Bearer operator, mode lokal MOCK dan session/ownership server-side. Hide/show bukan kontrol keamanan. Backend/schema/payment/scheduler orchestration tidak diubah.

Audit awal: tiga kolom, font8-11px, panel teknis selalu tampil dan toast menutupi input. Kini satu kolom dengan lebar baca terbatas, navigasi sticky di atas, tombol44px/input16px, card/grid adaptif dan feedback inline. Viewport375/625/768/1440 diuji. Screenshot privat: `backend/test-output/simulator-ux-before` dan `simulator-ux-after`; tidak merekam kode/kunci terbuka.

Setelah menutup instance BiConnect lama pada terminal asal:

```powershell
Set-Location C:\Users\CYBORG\BiConnect\backend
.venv\Scripts\python.exe scripts\run_bot_local.py --with-admin --with-scheduler
```

Buka http://127.0.0.1:5176 dan masukkan kunci operator lokal. Jangan kirim key ke chat. Tidak ada restart paksa, LIVE, WhatsApp nyata, deployment, commit/push pada perubahan UI ini. Hasil akhir dicatat di `PROJECT_COMPLETION_STATE.md`.

Bukti visual lokal: [sebelum mobile](../backend/test-output/simulator-ux-before/simulator-mobile.png), [sesudah Chat375](../backend/test-output/simulator-ux-after/ux-after-mobile-375-Chat.png), [Voucher1440](../backend/test-output/simulator-ux-after/ux-after-desktop-1440-Voucher-Saya.png), [Riwayat768](../backend/test-output/simulator-ux-after/ux-after-desktop-768-Riwayat.png). Screenshot menggunakan fixture milik tes, tidak membuka kode/kunci privat. Direktori di-ignore dan bukan aset publik.

Hasil aktual akhir: **7unit,44browser,4actual-runtime desktop/mobile,21backend PostgreSQL terkait lulus;0gagal/0skipped**. Typecheck/lint/build/bundle audit lulus. Browser44mencakup semua14skenario lama perviewport dan8skenario UX tambahan perviewport; actual-runtime4tetap menguji backend+kedua frontend nyata. Tidak mengklaim pengujian perangkat fisik atau LIVE; ukuran375/625/768/1440adalah viewport CSS/emulasi. Log akhir: `backend/simulator-ux-browser-complete.log`, `simulator-ux-runtime-confirmed.log`, `simulator-ux-backend-regression.log`, `simulator-ux-build.log`; ringkasan `backend/test-output/simulator-ux-summary.json`.

File frontend yang berubah: `src/App.tsx`, `styles.css`, `SelfService.tsx`, `VoucherHistory.tsx`, `SessionRecovery.tsx`, `VoucherOwnership.tsx`, baru `presentation.ts`; `tests/simulator.spec.ts`, baru `tests/navigation.ts` dan `tests/experience.spec.ts`; `unit/protocol.test.ts`, `uat/full-system.spec.ts`. Dokumentasi: file ini dan `PROJECT_COMPLETION_STATE.md`. Katalog/dependensi/backend tidak diubah. Cakupan tes lama dipertahankan; locator diperbarui mengikuti navigasi baru, timeout runtime tetap30detik, tanpa retry untuk menutupi masalah.

## Arsitektur dan batas lingkungan

`whatsapp-bot` sebelumnya kosong. Sekarang berisi React/TypeScript/Vite dan server Node/Vite lokal sebagai UI/proxy. Business logic ditempatkan di FastAPI agar memakai **service order, DOKU mock, provisioning job, voucher, dan delivery outbox Milestone 1–10**, bukan menduplikasi sistem pembayaran di Node. Tidak ada WhatsApp Web automation atau SDK tidak resmi.

Alur: browser → proxy `/api/bot` → FastAPI `/bot` → conversation engine persisten → service order lama → DOKU mock terautentikasi → job persisten → Ruijie mock → credential delivery outbox lama → notification outbox bot → riwayat simulator. Midtrans tetap tersedia tanpa perubahan; bot milestone ini hanya memilih DOKU mock. Tidak ada permintaan ke provider/gateway asli, Meta outbound, atau deployment.

Migrasi **0005** menambahkan delapan tabel: `bot_conversations`, `bot_mock_accounts`, `bot_mock_ownership`, `bot_mock_orders`, `bot_mock_renewals`, `bot_messages`, `bot_mock_outbox`, `meta_disabled_inbox`. Tidak mengubah atau mengisi tabel transaksi lama. Foreign key dan unique constraint melindungi username, pasangan conversation/message ID, conversation/order sequence, order binding, renewal order, outbox kind/reference, dan Meta message/status ID. Tidak menggunakan create_all.

## Mulai lokal — satu perintah pertama

Dari `C:\Users\CYBORG\BiConnect`:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py
```

Prasyarat: PostgreSQL development loopback berjalan, `backend/.env` berisi konfigurasi database lokal yang benar, virtual environment/dependensi backend tersedia, Node >=22.12 dan dependensi frontend tersedia (`npm ci` dari `whatsapp-bot` bila belum ada). Port **8000** dan **5176** harus bebas; hentikan backend lokal sebelumnya bila port 8000 dipakai. Launcher menolak production dan database non-loopback.

Pada pemakaian pertama, buat kunci operator sendiri melalui prompt tersembunyi, 32–128 karakter huruf/angka/underscore/minus. Launcher membuat **backend/.env.bot.local** secara exclusive-create; tidak menimpa `.env` atau file lokal yang sudah ada. File tersebut menyimpan key simulator, Fernet chat, dan ownership secret sebagai environment lokal; `.gitignore` mengecualikan `.env.*`. Jangan commit/cetak/kirim file ini. Kunci mock DOKU/Ruijie yang sudah dikonfigurasi dipertahankan; jika belum ada, dibuat khusus mock. Simpan file tersebut dengan ACL akun Windows yang tepat dan backup aman karena diperlukan untuk dekripsi/ownership setelah restart.

Launcher menerapkan migrasi additive lalu menjalankan FastAPI di **http://127.0.0.1:8000** dan simulator di **http://127.0.0.1:5176**. Login memakai kunci operator tadi. Access log backend/proxy headers dinonaktifkan. Ctrl+C menghentikan proses lokal. Tidak ada browser/login WhatsApp sungguhan.

Untuk setup dua terminal terpisah, gunakan konfigurasi lokal yang sama pada backend; `npm run dev` dari whatsapp-bot menjalankan frontend saja. Proxy default menuju backend 8000. Variabel server Vite `BICONNECT_SIMULATOR_BACKEND` hanya menerima http://127.0.0.1:PORT, terutama untuk pengujian terisolasi; bukan environment secret frontend.

## Percakapan dan pembayaran

1. Beri label misalnya Pelanggan A, klik **Mulai percakapan baru**.
2. Ketik `halo`, `paket`, nomor 1–6 atau kode paket.
3. Masukkan username. Ringkasan mengambil kode, harga, kuota, masa aktif dari katalog backend. Seluruh enam harga, 5 Mbps, satu perangkat dan userGroupId lama tetap.
4. Ketik `konfirmasi` atau gunakan tombolnya. `batal` sebelum konfirmasi tidak membuat order; setelah order tercatat, pembatalan chat tidak mengubah status pembayaran/order secara sepihak.
5. Pembayaran ditandai **SIMULASI — BUKAN PEMBAYARAN NYATA**. Tidak ada QRIS/payment URL nyata. Teks `sudah bayar`, screenshot, pesan tak dikenal, atau klaim pelanggan tidak menetapkan PAID.
6. Kontrol **khusus operator simulator** mengirim SUCCESS/FAILED/EXPIRED. Backend membangun notifikasi berisi reference, amount snapshot, currency, event ID; menandatangani dan memverifikasi dengan protokol DOKU mock Milestone 8, lalu memanggil process_mock_notification lama. Secret tidak sampai browser. Endpoint DOKU `/doku/mock/notifications` lama tetap memverifikasi signature dan nominal, tanpa perubahan.
7. Setelah PAID, klik **Proses / retry voucher & delivery mock**. Order tetap PAID sesuai model lama; stage proses bot menunjukkan provisioning/delivery secara terpisah. Tidak ada voucher asli.
8. `status` membaca backend. `admin` merekam handoff lokal, tidak mengirim WhatsApp. Pesan tak dikenal memberi petunjuk menu.

Stage yang terlihat: ORDER_CREATED, PENDING_PAYMENT, PAYMENT_VERIFIED, PROVISIONING, MOCK_VOUCHER_READY, MOCK_DELIVERED, PAYMENT_FAILED, PAYMENT_EXPIRED, PROVISIONING_FAILED, DELIVERY_FAILED, RENEWAL_QUEUED. Stage antara berlangsung dalam request sinkron dan dapat selesai sebelum refresh UI. Outbox menyimpan MOCK_QUEUED/MOCK_FAILED/MOCK_DELIVERED dan attempts. Retry tidak meregresikan status pembayaran.

## Username dan kepemilikan

Username kanonik huruf kecil: 4–20 karakter `[a-z][a-z0-9_]{3,19}`. Kata perintah menu mempunyai prioritas, jadi gunakan nama akun selain kata perintah. Repository memeriksa account mock dan username yang sudah tercatat di namespace voucher/kredensial database. **Ini bukan pemeriksaan ketersediaan atau kondisi Ruijie Cloud nyata.** Record namespace lain masuk handoff, bukan diambil alih. Tidak ada kuota/masa aktif nyata yang dikarang.

Nomor pengirim/label simulasi **bukan bukti kepemilikan**. Order memakai scope percakapan, binding account dan sequence persisten. Untuk kompatibilitas validasi service order lama, customer field internal memakai identifier numerik sintetis berformat nomor Indonesia, diturunkan dari UUID sesi. Itu bukan nomor pelanggan yang diverifikasi, tidak digunakan untuk autentikasi/ownership, dan tidak pernah menjadi tujuan pesan.

Akun baru: username direservasi saat konfirmasi; akun baru belum aktif sampai voucher mock siap setelah pembayaran terverifikasi. Voucher mock baru memakai username yang diminta dan password cryptographic 6 karakter a-z/0-9 dari generator lama. Akun lain tidak dapat mengklaim reservasi ini. Reservasi gagal/ditinggal tidak kedaluwarsa otomatis; release memerlukan desain admin berikutnya agar aman terhadap pembayaran terlambat.

Percakapan pembuat akun yang telah berhak dapat membuka **kunci kepemilikan pribadi** melalui endpoint terpisah. Kunci adalah HMAC 256-bit atas ID akun dengan secret khusus, **bukan password hotspot**, tidak tersimpan di chat, localStorage, URL, atau log. Untuk uji dari Pelanggan B/nomor berbeda: simpan kunci pribadi, mulai percakapan baru, pilih paket dan username lama, masukkan kunci pada formulir ownership (bukan input chat), lalu konfirmasi perpanjangan. Grant ownership persisten; lima kegagalan verifikasi dalam satu percakapan memblokir percobaan berikutnya. Bukti yang hilang memerlukan handoff; belum ada reset ownership otomatis atau integrasi identitas production.

## Antrean perpanjangan mock

Pembayaran perpanjangan tetap melalui order/intent/job lama. Setelah SUCCESS dan process, satu `BotRenewal` per order menjadi WAITING_MOCK. Tidak ada pembuatan akun atau password baru dan tidak ada penimpaan snapshot voucher lama.

**Simulasikan paket lama habis** adalah kontrol operator berlabel mock, bukan hasil query Ruijie. Kontrol ini memproses antrean FIFO, menghubungkan perpanjangan ke **voucher akun yang sudah ada**, menandai job mock selesai dan mengirim satu pemberitahuan lewat bot outbox. Username/account tetap satu, snapshot kuota/durasi/password voucher awal tetap utuh. Order baru adalah snapshot alokasi paket berikutnya, bukan kredensial akun baru. Event habis mempunyai ID persisten; retry event yang sama tidak mengambil antrean kedua. Satu akun baru menghasilkan satu voucher unik; order renewal memakai voucher yang sudah ada, bukan membuat akun duplikat. Model ini hanya simulasi aturan alokasi, belum mekanisme renewal production.

Aktivasi nyata harus menunggu aturan kuota/habis/expiry, status aktif, locking dan rekonsiliasi yang diverifikasi dari API Ruijie. Jangan mengaktifkan tombol mock ini pada akun asli.

## Keamanan API dan penyimpanan

- Simulator default nonaktif. Environment development/test dan akses development hanya loopback; production ditolak.
- Bearer operator minimal32 karakter diperlukan pada API simulator. Tiap sesi mendapat capability acak terpisah; hanya hash token disimpan. Header `X-Bot-Session` wajib untuk akses sesi. Mengetahui UUID/nomor saja tidak memberi akses. Tidak memakai API key bot/order atau admin frontend sebagai pengganti otorisasi.
- Token/kunci operator hanya di memori browser. Refresh/logout menghapus akses sesi browser, **bukan data server**. Tombol mulai ulang membuat sesi baru tanpa menghapus data lama. Simpan ownership key bila akan melanjutkan sebagai akun lama.
- Chat masuk/keluar dan payload outbox terenkripsi Fernet. API mengungkap teks chat hanya kepada capability sesi bersangkutan. Password voucher tetap terenkripsi oleh mekanisme Milestone9 dan **tidak pernah dikembalikan, bahkan pada simulator**. Notifikasi voucher hanya metadata/pemberitahuan mock. Tidak ada jalur reveal password atau Fernet key.
- Semua respons bot no-store; input validation generic tidak memantulkan key. Tidak membuka CORS wildcard. Proxy frontend lokal menghindari kebutuhan CORS terbuka.
- Message ID dedup + payload HMAC, order sequence idempotency key, DB unique constraints dan lock transisi melindungi replay/concurrency. PostgreSQL advisory lock berdasarkan schema bertahan selama commit internal service lama; simulator sengaja serial per schema lintas proses. SQLite memakai mutex proses untuk tes; bukan pilihan server multiworker.
- Reply dan notification outbox unik dan retryable. Pengiriman mock tidak punya efek jaringan. Semantik exactly-once ke provider eksternal belum diklaim; perlu rekonsiliasi/outbox worker production.

## Endpoint baru

Semua berawalan `/bot`:

| Method | Path | Akses/kegunaan |
|---|---|---|
| GET | /packages | Operator; enam paket lama |
| POST | /sessions | Operator; label, capability baru |
| GET | /sessions/{id} | Operator + capability; riwayat maksimum100 pesan terakhir, status |
| POST | /sessions/{id}/messages | Operator + capability; message_id dan text |
| POST | /sessions/{id}/simulate-payment | Operator + capability; status dan event_id, notifikasi DOKU mock bertanda tangan |
| POST | /sessions/{id}/process | Operator + capability; provisioning/delivery retry atau queue renewal |
| POST | /sessions/{id}/verify-ownership | Operator + capability; key privat, tidak masuk chat |
| GET | /sessions/{id}/ownership-key | Pembuat akun yang berhak; kunci recovery MOCK, bukan password |
| POST | /sessions/{id}/mock-exhaustion | Pemilik terverifikasi; simulation_exhausted=true dan event_id |
| GET/POST | /meta/webhook | Nonaktif default; hanya local test dengan config dan verifikasi Meta |

## Konfigurasi

`backend/.env.example` hanya placeholder. Variabel baru:

- BICONNECT_BOT_SIMULATOR_ENABLED (false)
- BICONNECT_BOT_SIMULATOR_KEY (Bearer operator lokal)
- BICONNECT_BOT_ENCRYPTION_KEY (Fernet chat/outbox)
- BICONNECT_BOT_OWNERSHIP_SECRET (secret independen HMAC ownership)
- BICONNECT_META_WEBHOOK_TEST_ENABLED (false)
- BICONNECT_META_APP_SECRET, BICONNECT_META_VERIFY_TOKEN (placeholder; tidak diperlukan simulator)

Mock lama memakai DOKU_MOCK_ENABLED/WEBHOOK_SECRET dan RUIJIE_MOCK_ENABLED/ENCRYPTION_KEY dengan prefix BICONNECT_. Jangan mengganti kunci enkripsi data lama. Launcher mempertahankan kunci mock lama bila sudah tersedia. Kehilangan/rotasi secret harus direncanakan; belum ada UI rotasi.

## Fondasi webhook resmi Meta

GET memeriksa hub.mode=subscribe dan hub.verify_token secara constant-time, lalu mengembalikan hub.challenge. POST memverifikasi **X-Hub-Signature-256**, HMAC SHA256 atas raw body dengan app secret, sebelum parsing payload. Payload dibatasi16KB; message ID dan status ID dipersistenkan dengan fingerprint, retry identik diterima dan konflik ditolak. Tidak memakai autentikasi DOKU untuk Meta. Konfigurasi tidak lengkap fail closed. Pengirim/status hanya disimpan sebagai identifier/fingerprint; raw body sensitif tidak disimpan plaintext.

Receiver lokal test menerima event sebagai RECEIVED_DISABLED dan **tidak menjalankan order maupun membalas ke Meta**. Adapter `MetaTransport.send` selalu menolak; tidak ada flag yang dapat mengaktifkan pengiriman nyata. Launcher juga memaksa webhook Meta test nonaktif. Sebelum production perlu account/phone binding, processor inbox+outbox, consent/template/customer-service-window sesuai kebijakan Meta, retry/backoff/dead-letter, delivery status reconciliation, access controls, HTTPS, secret rotation, pemantauan, serta verifikasi kepemilikan yang sesuai akun nyata. Belum production-ready.

Referensi resmi Meta yang diperiksa: [webhook verification](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/api-reference/webhooks/start/) dan [receiving messages](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/receivingMessages/). Situs dokumentasi SDK Meta ini diarsipkan; SDK tersebut tidak dipasang. Halaman Graph API terkini mengembalikan pembatasan akses/429 saat audit. Sebelum aktivasi nyata, verifikasi ulang [Graph API Webhooks](https://developers.facebook.com/docs/graph-api/webhooks/getting-started) dan [Cloud API Webhooks](https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/components) sesuai versi API yang diberikan merchant.

## Pengujian dan isolasi

```powershell
# dari backend: seluruh regresi, PostgreSQL schema acak terisolasi
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
# dari whatsapp-bot
npm run typecheck
npm run lint
npm run test:unit
npm run build
npm test
npm run check:bundle
```

`npm test` menjalankan FastAPI test di 127.0.0.1:8011 dengan credential acak in-memory dan schema PostgreSQL terisolasi yang dimigrasikan. Browser Edge/Chromium memakai UI Vite preview4176, bukan route fixture balasan chat. Runner berhenti/cleanup hanya schema miliknya setelah server selesai. Jangan menjalankan runner terhadap database production. Trace dimatikan agar request header capability/recovery key tidak terekam; screenshot test tidak memuat key/credential. Test dapat membuat akun/voucher mock dalam schema test saja.

Regresi admin dijalankan dari admin-dashboard (typecheck/lint/unit/build/npm test). Source admin dan website publik tidak diubah, sehingga tidak diperlukan regresi website publik pada milestone ini. Hasil aktual akhir dan manifest perubahan dicatat di bawah setelah validasi.

## Hasil aktual — 26 Oktober 2026

- Migrasi **0005 (head)** benar-benar diterapkan pada PostgreSQL development lokal. Delapan tabel baru, foreign key, unique constraint dan index diverifikasi. Jumlah record tabel lama sebelum/sesudah tetap sama; tidak ada data demo/akun yang di-seed pada database development utama.
- Seluruh regresi backend: **176 lulus, 0 gagal, 0 skipped**, mencakup 152 tes lama dan 24 tes bot baru (SQLite/PostgreSQL). Concurrency empat request paralel menghasilkan satu order, satu payment, satu job, satu voucher akun baru, satu credential delivery; notifikasi bot juga unik.
- Simulator frontend: typecheck, ESLint, production build lulus; **3 unit test lulus**.
- Simulator end-to-end: **10 browser test lulus**, desktop dan smartphone, menggunakan FastAPI + PostgreSQL schema terisolasi yang benar-benar berjalan. Meliputi pemesanan hingga delivery, penolakan PAID lewat teks, FAILED/EXPIRED, enam paket/menu/batal/handoff, login salah, dan ownership + renewal dari identitas lain. Tidak memakai route fixture balasan statis.
- Dashboard admin: typecheck, lint, build, **4 unit test + 30 browser test lulus**; source tidak diubah.
- Website publik tidak diubah; tes website tidak dijalankan ulang karena tidak ada komponen terkait yang berubah.
- `npm ci` simulator: 195 paket, 0 vulnerabilities pada saat pemasangan; peringatan deprecation ESLint9 tetap dari dependency terkunci. Tidak dilakukan upgrade major di milestone ini.
- Audit source/config/aset: **16 file teks** tanpa pola credential yang dikenal. Bundle simulator dan admin masing-masing 4 artefak teks lulus scanner; tidak ada .env/private key/source map. Password voucher, encryption key, dan ownership key tidak masuk history API/log test. Scanner pola bukan jaminan universal, sehingga peninjauan allowlist dan tests keamanan juga dijalankan.
- Perbaikan saat pengujian: literal colon pada query advisory lock PostgreSQL, selector browser status ganda, pemanggilan Python npm lintas shell Windows, dan pencegahan regresi stage/replay renewal. Semua hasil di atas berasal dari run akhir setelah perbaikan.
- Tidak ada panggilan WhatsApp nyata, DOKU production, perubahan akun/gateway Ruijie, deployment, force push, repository baru, atau perubahan harga/userGroupId.

## Manifest perubahan

Baru:

- `backend/app/api/bot.py` — auth operator/capability, endpoint simulator dan webhook Meta test.
- `backend/app/services/bot.py` — conversation state machine, repository username, ownership, dedup, outbox, status dan orkestrasi mock.
- `backend/app/integrations/whatsapp/__init__.py` — mock transport, Meta transport nonaktif, signature HMAC.
- `backend/alembic/versions/0005_whatsapp_simulator.py` — migration additive yang dibekukan eksplisit.
- `backend/tests/test_bot.py` — 24 tes baru SQLite/PostgreSQL.
- `backend/scripts/run_bot_local.py`, `run_bot_e2e.py`, `verify_bot_migration.py` — launcher, browser runner terisolasi, verifikasi migrasi tanpa seed.
- `whatsapp-bot/package.json`, `package-lock.json`, `tsconfig.json`, `vite.config.ts`, `eslint.config.js`, `playwright.config.ts`, `.gitignore`, `index.html`, `README.md`.
- `whatsapp-bot/src/App.tsx`, `main.tsx`, `protocol.ts`, `styles.css`; `public/favicon.svg`; `unit/protocol.test.ts`; `tests/simulator.spec.ts`; `scripts/test-e2e.mjs`, `check-bundle.mjs`.
- `docs/WHATSAPP_SIMULATOR.md`.

Diubah:

- `backend/app/db/models.py` — model additive bot/mock saja.
- `backend/app/core/config.py`, `backend/.env.example` — flags/placeholder tanpa secret.
- `backend/app/main.py` — mount subaplikasi /bot dan limiter terpisah, API lama tetap.
- `backend/app/services/ruijie_mock.py` — opsi username tervalidasi internal untuk akun baru bot; pemanggil lama tetap menggunakan perilaku lama.
- `docs/DEVELOPMENT.md` — tautan dan cara menjalankan milestone11.

Artefak lokal yang di-ignore: node_modules, dist, test-results, backend/bot-test-results.log. File .env.bot.local baru dibuat saat pengguna pertama kali menjalankan launcher; tidak dibuat oleh tes/commit. Tidak ada source website publik/dashboard yang diubah.

## Batas yang masih perlu diselesaikan sebelum production

Tidak ada hambatan credential untuk simulator. Pengujian pembayaran/WhatsApp/Ruijie nyata **belum dilakukan** dan tidak diizinkan di milestone ini. Meta receiver hanya mengamati test inbox; sender selalu nonaktif. Belum ada worker background otomatis (operator menjalankan process/retry mock), scheduler expiry/kuota Ruijie, pengiriman kredensial WhatsApp, recovery/rotasi ownership untuk pelanggan nyata, release reservasi username, retention/encryption-key rotation, serta provisioning reconciliation production. Rate limiter operator dan ownership lokal bukan distributed security service. Jangan menganggap sistem production-ready.

Pengamanan tambahan: limiter operator terpisah membatasi lima kegagalan autentikasi/alamat selama60detik; lima kegagalan ownership/sesi memerlukan handoff. Key operator, encryption, ownership dan mock-provider harus berbeda agar konfigurasi salah fail closed.

## Alur aktif Milestone 12

Panduan utama terbaru: [VOUCHER_PURCHASE.md](VOUCHER_PURCHASE.md). UI baru memakai voucher-sessions dan tidak meminta username. Percakapan/API LEGACY Milestone11 tetap untuk data lama/regresi, bukan jalur pelanggan baru. Ownership untuk bantuan sekarang dapat diverifikasi dengan ID voucher + key privat tanpa username/pembelian tambahan. Inti recovery Milestone12 tetap; UUID bridge teknis menjaga kompatibilitasnya.


## M4 - customer purchase integration (MOCK only)

Current M4 is VOUCHER-ONLY: package -> confirmation -> signed DOKU mock -> inventory allocation or Ruijie mock fallback -> simulated voucher-code delivery. Customers never choose a username/password; account renewal is not a customer purchase feature. Legacy account creation/mutations return 410 by default; historical reads and explicit test-only regressions remain. Admin fulfillment metadata is read-only and excludes credentials and simulated revenue. No new migration, production provider or operational-data change. See [current M4 workflow and evidence](M4_CUSTOMER_PURCHASE.md).


## M5-M6 - riwayat dan redelivery voucher

UI menyediakan Riwayat pembelian voucher, pembatalan unpaid dan Kirim ulang voucher MOCK. Semua berbasis purchase existing; tidak meminta username. Sesi memiliki TTL24jam, riwayat dibatasi kapabilitas sesi sendiri. Perintah riwayat/pembayaran/pengiriman dan menu tetap melalui service voucher_purchase. Fake Meta webhook memakai service yang sama; sender nyata tetap nonaktif. Lihat [M5](M5_VOUCHER_OPERATIONS.md) dan [M6](M6_EXTERNAL_INTEGRATION_READINESS.md).


## Master continuation: bridge and MAC workflow

The three primary tabs remain Chat / Voucher Saya / Riwayat. The numbered customer menu is state-aware so menu selection does not replace package selection numbers. Voucher-only chat adds Voucher Saya, Perangkat Saya, Status MAC, Ajukan Pelepasan MAC and Status Permintaan. Customer-owned requests reach the authenticated admin MAC queue; no username, renewal or direct real gateway mutation is introduced. The optional separate Node bridge defaults to MOCK and delegates to existing backend business APIs. Initial real TEST is information-only with explicit pairing, one opted-in recipient, TTL and durable reply budget; it grants no voucher ownership from a phone number. Read BICONNECT_OPERATOR_RUNBOOK.md before enabling a private test profile.
