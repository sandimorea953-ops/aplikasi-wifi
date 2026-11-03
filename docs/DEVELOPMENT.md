# Pengembangan BiConnect

API.CO.ID M8.3: [pilot readiness and tested local launcher](API_CO_ID_LIVE_PILOT_READINESS.md). Run `backend/scripts/run_api_co_id.py --mock-rehearsal` using the backend virtual environment. Public tunnel creation and real pilot sending require separate explicit operator approval; no website, payment or Ruijie LIVE activation is included.

> CURRENT COMPLETION (28 October2026): guarded backup/restore rehearsal and explicitly authorized local development migration to0014 have now PASSED. Earlier0013 blocker notes below are historical. Existing port8000 process still needs an operator interactive restart to load the new readiness route; no default admin credential was created. Use [final completion report](BICONNECT_FINAL_COMPLETION_REPORT.md) and [checkpoint](PROJECT_COMPLETION_STATE.md). Launcher with all local services: `.venv\Scripts\python.exe scripts\run_bot_local.py --with-admin --with-scheduler` from backend, after closing verified old project instances in their original terminals. No automatic migration or LIVE activation.

> CURRENT VENDOR EVIDENCE CORRECTION: APPID and SECRET KEY are reported received under CS261024-0020 (2026-10-24), CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED. Reported vendor wording: "50 concurrent requests per second", 5,000/day and a 24-hour restriction on reaching the daily limit. These are VENDOR_STATED via USER_REPORTED_EVIDENCE, not live measurements. CS261024-0021 provides only the reported EG310-family/manual statement. Specific scope, role, token contract and October 26 voucher/kick/unbind answers remain pending. Earlier absence-of-information notes are historical, not current issuance status. See [current evidence and plan](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md#14-vendor-evidence-reconciliation-and-next-technical-handoff-current). LIVE remains BLOCKED.


## Milestone 9 — Voucher Ruijie mock terenkripsi

Panduan: [RUIJIE_PROVISIONING.md](RUIJIE_PROVISIONING.md). Enam userGroupId
dipertahankan, profil tetap 5 Mbps dan satu perangkat. Model EG310GH-P-E adalah
target yang belum diverifikasi; tidak ada request atau perubahan gateway.
Route `/ruijie/mock/...` menyiapkan satu voucher terenkripsi dan satu outbox
pengiriman mock per order PAID yang berasal dari payment/job DOKU mock valid.
Password enam karakter `a-z0-9` tidak dikembalikan dalam endpoint status.
Production default nonaktif dan tetap diblokir meskipun flag keliru diaktifkan.

Demo aman dari root workspace:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\demo_ruijie_mock.py
```

Demo memakai database sementara dan tidak mencetak password. Migrasi development
`0004 (head)` telah diverifikasi dengan seluruh data lama tetap utuh. Integrasi
Midtrans, DOKU, serta mock provisioning reference-only Milestone 8 dipertahankan.
Hasil akhir: **130 tes backend lulus, 0 gagal, 0 skipped**; demo enam paket,
`alembic check`, `pip check`, dan audit source/contoh konfigurasi lulus.

## Milestone 8 — DOKU lokal dan fondasi Sandbox

Panduan terbaru: [DOKU_SANDBOX.md](DOKU_SANDBOX.md). Midtrans tetap tersedia;
DOKU ditambahkan sebagai modul terisolasi `/doku`, default nonaktif. Checkout
non-SNAP, Direct QRIS SNAP, serta autentikasi simulator tidak dipertukarkan.
Tidak ada transport DOKU atau provisioning Ruijie nyata yang diaktifkan.

Mulai demo aman dari root workspace:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\demo_doku_mock.py
```

Demo memakai database SQLite sementara, key mock acak di memori, dan HTTP
loopback, tanpa mengubah database aplikasi atau file `.env`. PostgreSQL
development sudah dimigrasi ke `0003 (head)` dengan row lama tetap utuh.
Hasil regression: 106 tes backend lulus (termasuk 73 tes lama), ditambah 4 unit
dan 45 tes browser frontend; tidak ada gagal/skipped pada run terverifikasi.
Lihat panduan DOKU untuk endpoint, konfigurasi, batas mock, serta persyaratan
merchant/credential sebelum Sandbox nyata atau production.

## Milestone 3: Midtrans QRIS Sandbox

### Arsitektur dan endpoint

Alur baru memakai tiga lapisan: `app/api/payments.py` untuk autentikasi dan
allowlist response; `app/services/payments.py` untuk reservasi, locking,
idempotency dan transisi; `app/integrations/midtrans.py` untuk HTTP Core API.
Modul pembayaran dipasang sebagai subaplikasi FastAPI `/payments` dengan state
database/konfigurasi backend yang sama. Ini mempertahankan kontrak OpenAPI API
order dan seluruh 25 tes sebelumnya tanpa mengubah file pengujian lama.
`/docs` tetap tersedia dan menautkan dokumentasi pembayaran `/payments/docs`;
schema pembayaran ada di `/payments/openapi.json`.

| Endpoint | Akses | Perilaku |
| --- | --- | --- |
| `POST /payments/orders/{order_id}/qris` | `X-API-Key`, scope order | Mulai atau replay satu transaksi QRIS untuk order pending; tidak memerlukan body |
| `GET /payments/orders/{order_id}/qris` | `X-API-Key`, scope order | Informasi pembayaran tersimpan; bukan refresh status dari Midtrans |
| `POST /payments/midtrans/webhook` | Signature Midtrans wajib | Verifikasi notifikasi dan status server-ke-server, lalu transaksi database atomik |

Respons pelanggan hanya memuat `id`, `order_id`, `amount_idr`, `status`, dan
`qr_code_url`. URL QR hanya disertakan saat status payment `PENDING`, dibatasi ke
HTTPS host Sandbox dan path QRIS yang dikenal; tidak menyertakan kredensial atau
query token. Body harga/status pada endpoint mulai pembayaran tidak dipakai.
Nominal selalu snapshot integer rupiah dari order di PostgreSQL.
Harga/order tidak pernah ditentukan callback frontend.

### Konfigurasi Sandbox

Tambahkan pengaturan berikut secara lokal ke `backend/.env` hanya ketika siap
melakukan pengujian Sandbox eksternal:

```dotenv
BICONNECT_MIDTRANS_ENABLED=false
BICONNECT_MIDTRANS_MODE=sandbox
# BICONNECT_MIDTRANS_SERVER_KEY=ISI_LOKAL_DARI_DASHBOARD_SANDBOX
BICONNECT_MIDTRANS_TIMEOUT_SECONDS=5
```

Server Key harus berasal dari dashboard **Sandbox**, berawalan `SB-Mid-server-`.
Simpan nilai sebenarnya hanya di file lokal yang diabaikan Git atau secret
environment. Jangan kirim ke chat, source code, browser, atau log.
Set `BICONNECT_MIDTRANS_ENABLED=true` lalu restart backend hanya jika kunci
Sandbox tersedia dan transaksi simulasi eksternal memang ingin dibuat.
Tanpa enable/key yang valid, mulai QRIS dan webhook mengembalikan 503.
Tidak ada fallback yang membuat order otomatis PAID atau menampilkan QR palsu.

Mode selain `sandbox` ditolak konfigurasi; base URL hardcoded ke host Sandbox
dan tidak dapat di-override menjadi Production. Redirect dan proxy environment
HTTP dinonaktifkan agar Basic Auth tidak diteruskan ke host lain.

Format resmi yang dipakai adapter:

- `POST https://api.sandbox.midtrans.com/v2/charge`, dengan `payment_type=qris`,
  `transaction_details.order_id`, `transaction_details.gross_amount` (integer),
  dan `qris.acquirer=gopay`. Respons divalidasi sebagai QRIS/IDR dan identitas
  transaksi/nominal dicocokkan dengan payment tersimpan.
- `GET https://api.sandbox.midtrans.com/v2/{merchant_order_id}/status` untuk
  rekonsiliasi dan verifikasi. Basic Auth memakai Server Key sebagai username
  dan password kosong; header tersebut tidak pernah dikembalikan ke pelanggan.
- QR URL memakai action `generate-qr-code`; jika status response tidak memuat
  action, adapter memakai pola v2 QRIS yang didokumentasikan untuk transaction ID.

Referensi resmi yang diperiksa:
[QRIS Core API](https://docs.midtrans.com/reference/qris),
[GET Status](https://docs.midtrans.com/reference/get-transaction-status),
[Authorization](https://docs.midtrans.com/docs/api-authorization-headers),
[Webhook](https://docs.midtrans.com/docs/https-notification-webhooks),
[status cycle](https://docs.midtrans.com/docs/transaction-status-cycle),
dan [duplicate order/error codes](https://docs.midtrans.com/reference/code-4xx).

### Idempotency, retry dan konsistensi

Satu payment `midtrans_sandbox` per order menggunakan merchant order ID stabil
`bc-<UUID-order-tanpa-strip>`. Reservasi payment berstatus `CREATED` di-commit
sebelum I/O eksternal. Request selanjutnya mengunci row order PostgreSQL dengan
`SELECT FOR UPDATE`, sehingga permintaan paralel tidak mengirim charge terpisah.
Lock ditahan selama panggilan provider yang dibatasi timeout; pola ini sesuai
volume awal, tetapi perlu worker/outbox sebelum peningkatan skala.

GET Status dilakukan sebelum charge. Jika belum ada (404), adapter mengirim
satu POST. Jika POST timeout/error atau duplikat 406, adapter mencoba GET Status,
bukan mengulang POST secara buta. GET boleh retry hingga tiga kali dengan jeda
0,05 dan 0,1 detik; timeout per request 5 detik secara default. Error upstream
disanitasi menjadi 503 tanpa body/error mentah provider. Setelah 503, retry order
yang sama: jangan membuat order atau ID pembayaran baru. Recovery timeout dan
kegagalan commit setelah charge diuji tanpa charge kedua. Tidak ada endpoint
cancel/reuse merchant ID atau attempt pembayaran baru setelah terminal.

Signature notifikasi diverifikasi secara constant-time menggunakan SHA-512 dari
gabungan `order_id + status_code + gross_amount + ServerKey`, mempertahankan
string nominal aslinya. Payload dibatasi 64 KiB; error parsing tidak memantulkan
signature/body. Sesudah autentikasi, backend memeriksa order/transaction ID,
nominal tepat (bukan float), IDR, dan payment type QRIS, lalu selalu memanggil
GET Status dengan kredensial backend. Ini penting karena `transaction_status`
sendiri bukan bagian signature. Status kiriman webhook bukan sumber keputusan.

Lock order juga menyerialkan webhook dan pembuatan QRIS. Hanya hasil pemeriksaan
provider yang lolos validasi dapat mengubah payment/order. Order, payment,
`paid_at`, dan event verifikasi disimpan dalam satu transaksi. Event memiliki
fingerprint unik per payment; webhook berulang tidak menggandakan payment/event
atau mengganti waktu pembayaran. Raw notifikasi, signature dan Server Key tidak
disimpan di event.

| Hasil GET Status QRIS terverifikasi | Payment | Order dari `PENDING_PAYMENT` |
| --- | --- | --- |
| pending | PENDING | PENDING_PAYMENT |
| settlement, status_code 200, fraud absent/accept | SETTLEMENT | PAID |
| expire | EXPIRED | EXPIRED |
| cancel | CANCELLED | CANCELLED |
| deny (termasuk fraud deny) | DENIED | FAILED |
| failure | FAILED | FAILED |

`capture` khusus kartu tidak diterima sebagai pembayaran QRIS (409).
Fraud challenge/deny pada settlement tidak boleh menjadi PAID (409).
Order paid tidak mundur menjadi pending/failed akibat notifikasi terlambat.
Jika GET Status justru mengonfirmasi status terminal yang bertentangan setelah
paid, webhook menghasilkan 409 untuk rekonsiliasi manual, bukan mengaku sukses.
Order terminal tidak otomatis dihidupkan kembali: settlement setelah terminal
ditolak 409 untuk rekonsiliasi manual. Refund, reversal, chargeback, penjadwalan
rekonsiliasi, serta penggantian kunci/provider bukan bagian milestone ini;
status di luar daftar ditolak tanpa memenuhi order.

Notifikasi sukses/duplikat mendapat HTTP 200; signature salah 403; payload salah
400; identitas/nominal/transisi bertentangan 409; payment tak dikenal 404;
verifikasi provider atau database gagal 503 agar dapat dicoba ulang. Jangan
mengirim response PAID lewat endpoint frontend. Belum ada worker provisioning.

### Migrasi dan pengujian aktual

Migrasi baru `0002_midtrans_qris.py` menambahkan merchant order ID unik, QR URL,
dan tabel `payment_events` dengan fingerprint unik per payment. External
transaction ID boleh null hanya selama reservasi yang belum direkonsiliasi;
constraint unik provider/external ID dan order/provider tetap dipertahankan.
Kolom baru nullable menjaga kompatibilitas row lama. Downgrade menolak payment
reservasi yang belum memiliki external ID; downgrade tidak dijalankan.

Dari folder `backend`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
```

Hasil aktual milestone ini:

- PostgreSQL development berhasil dimigrasi dari `0001` ke **`0002 (head)`**;
  `alembic check` bersih. Seluruh nilai row lama dibandingkan sebelum/sesudah
  migrasi dan tetap sama (1 customer, 1 order; payment/kredensial sebelumnya kosong).
  Constraint merchant order dan event unik telah diinspeksi pada PostgreSQL.
- **73 tes lulus, 0 gagal, 0 skipped**, mencakup 25 tes lama yang tidak diedit,
  unit adapter dengan HTTPX MockTransport, integrasi adapter/service/mock HTTP,
  serta transaksi PostgreSQL. SQLite sementara tetap menjadi bagian suite lokal.
- Empat permintaan QRIS paralel: satu payment, satu ID, satu mock charge.
  Empat webhook settlement paralel: satu event settlement, satu perubahan paid.
- Pengujian meliputi signature palsu, status tampering, scope API key, nominal
  snapshot, mismatch nominal/identitas/mata uang, terminal/capture/fraud, duplikasi,
  timeout, respons charge hilang, rollback commit, serta pemulihan tanpa charge baru.
- Uvicorn nyata: `/health`, `/packages`, `/docs`, `/payments/docs`, OpenAPI
  pembayaran, dan status order HTTP 200. POST QRIS HTTP 503 sesuai konfigurasi
  nonaktif; tidak ada panggilan ke Midtrans. API key tidak ditemukan di log Uvicorn.

**Server Key Sandbox belum tersedia.** Semua respons transaksi/settlement Midtrans
dalam tes adalah mock. Belum ada transaksi Sandbox eksternal, pemindaian QR,
pembayaran nyata, atau pengujian webhook dari dashboard Midtrans yang diklaim.
Local environment tetap nonaktif; tidak ada secret baru yang diminta/dicetak.
Peringatan deprecation Starlette TestClient HTTPX masih ada, tanpa kegagalan tes.

Untuk uji end-to-end Sandbox selanjutnya, isi kunci lokal, pastikan metode QRIS
aktif di dashboard Sandbox, dan jalankan pembuatan transaksi simulasi. Bila
mengonfigurasi URL notifikasi HTTPS, arahkan ke `/payments/midtrans/webhook`;
signature dan GET Status wajib tetap aktif. Milestone ini tidak membuat tunnel
atau membuka endpoint publik. Integrasi WhatsApp dan Ruijie tetap nonaktif;
tidak ada data/volume lama yang dihapus.

## Milestone 2.2: PostgreSQL nyata, 25 Oktober 2026

Status terbaru: **verifikasi berhasil**; hasil ini menggantikan hambatan runtime
Milestone 2.1 di bawah. PostgreSQL 17 berjalan pada container
`biconnect-postgres-1`, healthy, port `127.0.0.1:5432`, dan `pg_isready` menerima
koneksi. Docker CLI ditemukan di lokasi instalasi standar meskipun belum ada
di PATH terminal agen. Pemeriksaan Docker membutuhkan akses di luar sandbox;
koneksi backend ke PostgreSQL berhasil langsung.

Kredensial development dibaca dari `.env` Compose di root. `backend/.env` baru
dibuat tanpa menimpa file lama, dengan URL PostgreSQL yang password-nya di-encode
dan API key acak lokal. Isi rahasia tidak dicetak. Kedua `.env` dicakup aturan
`.gitignore`. Workspace belum memiliki metadata repository Git (`git status`
melaporkan bukan repository), sehingga tracking Git aktual belum dapat diperiksa;
jangan menambahkan file rahasia secara paksa saat repository diinisialisasi.

Hasil migrasi dan inspeksi PostgreSQL:

- Sebelum migrasi, schema `public` belum memiliki tabel. `alembic upgrade head`
  berhasil; revision aktual `0001 (head)`. `alembic check` tidak menemukan
  operasi upgrade baru atau perbedaan metadata.
- Tabel `customers`, `orders`, `payments`, `hotspot_credentials` dan
  `alembic_version` terverifikasi. Seluruh tabel aplikasi memiliki primary key UUID.
- Foreign key `orders.customer_id -> customers.id`, `payments.order_id -> orders.id`,
  serta `hotspot_credentials.order_id -> orders.id` terverifikasi.
- Unique constraint: nomor WhatsApp customer; scope/idempotency order;
  provider/external transaction dan order/provider pembayaran; order serta username
  kredensial. Check constraint: nilai order positif, enum status order,
  nominal pembayaran positif, serta panjang ciphertext kredensial.
- Katalog `pg_indexes` menampilkan 10 index pada empat tabel aplikasi: empat
  primary key dan enam index pendukung unique constraint, ditambah satu index
  primary key `alembic_version`. Tidak ada index foreign key tambahan yang diklaim.

Pengujian aktual: **25 lulus, 0 gagal, 0 skipped**. Sepuluh tes PostgreSQL yang
sebelumnya skipped kini benar-benar dijalankan pada schema uji terisolasi.
Tes mencakup rollback setelah kegagalan commit, retry setelah rollback,
konflik payload idempotency, autentikasi/scope, input tidak valid, enkripsi,
constraint duplikasi, dan kebocoran API key pada response/log yang ditangkap.
Schema sementara yang dibuat suite dibersihkan oleh suite; data aplikasi dan
volume yang sudah ada tidak dihapus.

Verifikasi tambahan melalui server Uvicorn nyata, memakai PostgreSQL:

- `/health`, `/packages`, `/docs`, dan `GET /orders/{id}`: HTTP 200.
- Empat HTTP POST order paralel dengan key sama: satu HTTP 201, tiga HTTP 200,
  seluruhnya ID sama, dan hitungan row PostgreSQL tepat satu.
- Key sama dengan paket berbeda: HTTP 409; input status `PAID`: HTTP 422.
- API key tidak ditemukan pada response yang diperiksa maupun stderr log Uvicorn.

Satu order sintetis berstatus `PENDING_PAYMENT` dari smoke test HTTP dipertahankan
di database development; tidak ada transaksi pembayaran atau akun hotspot dibuat.
Server Uvicorn sementara dihentikan setelah verifikasi; container PostgreSQL
tetap berjalan. Tidak ada perubahan kode aplikasi/migrasi yang diperlukan.
Peringatan deprecation TestClient HTTPX masih ada tetapi tidak menggagalkan tes.

Untuk mengulang seluruh tes dengan PostgreSQL tanpa mencetak atau menyalin URL
ke command line, dari folder `backend`:

```powershell
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
```

Runner memakai `BICONNECT_TEST_POSTGRES_URL` jika disetel, atau URL dari konfigurasi
backend development. Runner menolak konfigurasi production dan mengembalikan exit
code gagal bila ada skipped. Gunakan database development khusus tes: runner tidak
dapat menentukan apakah URL yang diberi label development benar-benar nonproduksi.

## Milestone 2.1: hasil audit runtime, 25 Oktober 2026

Status: **terhambat prasyarat lingkungan; verifikasi PostgreSQL belum selesai**.
Tidak ada instalasi sistem, migrasi pada database nyata, penghapusan data/volume,
operasi pembayaran, atau perubahan akun Ruijie yang dilakukan.

- `docker`, `psql`, dan `postgres` tidak ditemukan di PATH. Docker Desktop dan
  PostgreSQL tidak ditemukan di lokasi instalasi standar; service/proses terkait
  juga tidak ditemukan. Ini tidak menyingkirkan kemungkinan instalasi portabel
  pada lokasi lain yang belum dikonfigurasi di PATH.
- `wsl --list --quiet` melaporkan Windows Subsystem for Linux belum terpasang.
- Probe TCP `127.0.0.1:5432` timeout; tidak ada PostgreSQL lokal yang dapat
  diverifikasi. `backend/.env` belum ada dan URL tes PostgreSQL belum disetel.
- Audit Compose: PostgreSQL 17, port terikat localhost, password wajib melalui
  environment, named volume persisten, dan healthcheck tersedia. Compose belum
  dapat divalidasi menggunakan Docker CLI maupun dijalankan.
- Audit migrasi `0001`: empat tabel aplikasi, primary key UUID, foreign key
  customer/order, unique constraint idempotency, transaksi pembayaran, order
  kredensial, dan username tersedia. Tidak ada index eksplisit tambahan untuk
  foreign key; primary/unique constraint akan membentuk index pendukung pada
  PostgreSQL. Pembuatan objek/index tersebut belum diverifikasi pada runtime.
- Audit konfigurasi: URL database menggunakan `SecretStr`, engine menyembunyikan
  parameter SQL, error database API bersifat generik, dan migrasi menggunakan
  Alembic tanpa `create_all()`.

Hasil eksekusi terbaru: **25 tes ditemukan; 15 lulus, 0 gagal, 10 skipped**.
Semua skipped adalah tes PostgreSQL, termasuk concurrency. Tes yang berjalan
menggunakan SQLite sementara dan mencakup rollback order setelah kegagalan commit
yang diinjeksi, retry setelah rollback, HTTP 409 untuk key dengan payload berbeda,
serta tidak adanya API key header pada response dan log Python yang ditangkap.
Tes log ini mencakup request sukses dan error aplikasi; belum memverifikasi log
reverse proxy atau sistem deployment. Tes concurrency PostgreSQL kini memakai
barrier empat pemanggil dan memeriksa jumlah row order, tetapi belum dijalankan.
Peringatan deprecation Starlette TestClient HTTPX masih muncul.

### Prasyarat instalasi manual

Langkah berikut **hanya panduan dan belum dieksekusi**. Pemasangan sistem
memerlukan persetujuan pengguna.

1. Pastikan Windows dan virtualisasi memenuhi
   [persyaratan Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/).
2. Pasang/aktifkan WSL 2 mengikuti
   [panduan Microsoft](https://learn.microsoft.com/windows/wsl/install), termasuk
   restart bila diminta. Perintah awal yang didokumentasikan adalah `wsl --install`.
3. Pasang Docker Desktop dari situs resmi, pilih backend WSL 2/Linux containers,
   lalu jalankan Docker Desktop hingga engine siap.
4. Di terminal baru, veriksa `docker version`, `docker compose version`, dan
   `docker info`. Lanjutkan bagian PostgreSQL pengembangan di bawah hanya setelah
   client serta server Docker dapat diakses.
5. Tentukan password development lokal, jalankan Compose, isi `.env` lokal,
   jalankan Alembic, lalu set URL tes PostgreSQL ke database development.

Setelah runtime tersedia, verifikasi `alembic current` menunjukkan `0001`,
jalankan `alembic check`, inspeksi tabel/foreign key/unique constraint/index
melalui katalog PostgreSQL, dan jalankan seluruh unittest. Kriteria selesai
Milestone 2.1 belum terpenuhi sampai migrasi, inspeksi, dan concurrency PostgreSQL
benar-benar lulus. Jangan menandai skipped sebagai berhasil.

## Audit awal

Workspace berisi folder `backend`, `admin-dashboard`, `whatsapp-bot`, dan
`docs`. Selain `backend/.venv`, belum ada file aplikasi, `backend/main.py`,
atau instruksi `AGENTS.md` yang ditemukan. Tidak ada file lama yang dihapus.
Virtual environment yang sudah tersedia digunakan kembali.

## Menjalankan backend (PowerShell)

Dari `C:\Users\CYBORG\BiConnect`:

```powershell
Copy-Item backend/.env.example backend/.env
Set-Location backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Perintah salin hanya diperlukan saat `.env` belum ada. Isi kredensial hanya
di `.env` lokal. Variabel environment proses mengungguli isi file tersebut.
Dependensi dipatok pada versi yang tersedia di virtual environment saat audit.
Health, katalog, dan Swagger dapat dijalankan tanpa database. Endpoint order
memerlukan PostgreSQL yang sudah dimigrasi dan API key. Redis dan kredensial
Ruijie belum diperlukan.

- Health: <http://127.0.0.1:8000/health>, respons `{"status":"ok"}`.
- Swagger: <http://127.0.0.1:8000/docs>.
- OpenAPI: <http://127.0.0.1:8000/openapi.json>.
- Katalog: <http://127.0.0.1:8000/packages>.

`/health` memeriksa liveness aplikasi; belum memeriksa database atau layanan luar.

## Struktur

```text
backend/
  main.py                 # Entry point Uvicorn
  app/
    main.py               # Application factory
    api/routes.py         # Health dan katalog
    api/orders.py         # Endpoint order, autentikasi dan idempotency
    db/models.py          # Customer, Order, Payment, HotspotCredential
    db/session.py         # Engine dan session per request
    core/config.py        # pydantic-settings, SecretStr
    core/encryption.py    # Enkripsi password Fernet
    core/security.py      # Generator dan validasi password
    domain/packages.py    # Katalog immutable, harga integer rupiah
    integrations/ruijie.py # Kontrak pembacaan dan adapter nonaktif
  tests/test_foundation.py
  tests/test_orders.py
  alembic/versions/0001_order_foundation.py
```

## Pengujian

Dari folder `backend`:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Pengujian memeriksa health, Swagger/OpenAPI, seluruh nilai katalog, format
password dan pemakaian `secrets.choice`, masking konfigurasi rahasia, serta
adapter Ruijie yang nonaktif. Semua berjalan tanpa kredensial produksi.

Tes order memakai database SQLite dalam direktori sementara, dibuat melalui
`alembic upgrade head`, bukan `create_all()`. Tes tersebut bukan bukti
kompatibilitas runtime PostgreSQL.

Hasil verifikasi Milestone 2: 13 tes lulus, 8 tes PostgreSQL skipped;
`pip check` lulus; `/health` pada server Uvicorn nyata HTTP 200.
SQL migrasi untuk dialect PostgreSQL berhasil dikompilasi secara offline,
tanpa koneksi database. Masih ada peringatan deprecation Starlette terkait
TestClient HTTPX yang tidak menggagalkan tes.

## PostgreSQL pengembangan dan migrasi

Prasyarat: Docker Desktop dengan Linux containers/WSL2 dan Docker Compose v2,
atau PostgreSQL lokal. Saat Milestone 2 dikerjakan, executable Docker/PostgreSQL
dan service terkait tidak ditemukan. PostgreSQL belum dijalankan.

Dari root proyek, tentukan password pengembangan secara lokal (jangan memakai
kredensial produksi atau menyimpannya dalam source code):

```powershell
$env:BICONNECT_DEV_DB_PASSWORD = Read-Host 'Password database pengembangan' -MaskInput
docker compose up -d --wait postgres
```

Compose memakai user/database `biconnect_dev`, port `127.0.0.1:5432`, serta
named volume persisten. Jangan gunakan `docker compose down -v` pada database
yang datanya ingin dipertahankan. Perubahan password environment tidak mengganti
password role yang sudah ada pada volume lama. Jangan menghapus volume untuk
mengatasinya; gunakan kredensial semula atau prosedur perubahan password PostgreSQL.

Isi `backend/.env` lokal:

```dotenv
BICONNECT_DATABASE_URL=
# Isi DSN hanya dalam konfigurasi privat lokal; jangan salin credential ke dokumentasi.
BICONNECT_ORDER_API_KEY=ISI_DENGAN_SECRET_ACAK_MINIMAL_32_KARAKTER
# Opsional sekarang, diperlukan sebelum menyimpan kredensial hotspot:
# BICONNECT_HOTSPOT_ENCRYPTION_KEY=FERNET_KEY_LOKAL
```

Ganti placeholder; percent-encode password di URL. Buat API key dengan
`secrets.token_urlsafe(32)` dan kunci enkripsi dengan `Fernet.generate_key()`
secara lokal. Simpan kunci Fernet di secret storage dan cadangkan dengan aman;
kehilangan kunci berarti ciphertext tidak dapat didekripsi. Jangan commit atau
bagikan hasilnya. Tidak ada kunci default di aplikasi.

Dari folder `backend`:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Migrasi awal hanya menambahkan tabel baru. Jika nama tabel sudah dipakai sistem
lain, audit schema lebih dahulu; jangan menjalankan `stamp` atau menghapus tabel
untuk melewati konflik. `downgrade` menghapus tabel milestone ini dan bukan bagian
dari prosedur menjalankan aplikasi.

Untuk menjalankan tes PostgreSQL, set `BICONNECT_TEST_POSTGRES_URL` ke URL database
pengembangan dengan driver `postgresql+psycopg`, lalu jalankan perintah unittest
yang sama. Setiap tes membuat schema `test_<UUID>`, menjalankan migrasi, dan
menghapus schema miliknya setelah tes. Role membutuhkan izin `CREATE SCHEMA`.
Jangan arahkan variabel ini ke database produksi. Tanpa variabel tersebut,
seluruh tes PostgreSQL ditandai skipped, termasuk pengujian request bersamaan.

## Kontrak order

Kedua endpoint order ditujukan untuk pemanggil backend tepercaya (misalnya bot),
dengan header `X-API-Key`. Jangan menanam API key ini di aplikasi browser publik.
`/health`, `/packages`, dan `/docs` tetap dapat diakses tanpa autentikasi.

`POST /orders` memerlukan header `Idempotency-Key` (1–128 karakter ASCII huruf,
angka, `_`, atau `-`) dan body:

```json
{"whatsapp_number":"081234567890","package_code":"8JAM_2GB"}
```

Nomor diterima dalam format `08...`, `628...`, atau `+628...`, lalu dinormalisasi
ke `628...`. Validasi memeriksa bentuk nomor mobile Indonesia, bukan kepemilikan
nomor atau apakah nomor terdaftar di WhatsApp. Harga dan status input ditolak;
snapshot harga integer rupiah, kuota, durasi, group, perangkat, dan kecepatan
diambil dari katalog backend. Status awal selalu `PENDING_PAYMENT`.

Respons baru HTTP 201; replay payload yang sama HTTP 200 dengan ID order sama;
key sama untuk payload berbeda HTTP 409. Fingerprint menggunakan payload yang
sudah dinormalisasi. Key disimpan bersama order dan dicakup ke hash identitas API
key serta operasi `POST /orders:v1`. Unique constraint database melindungi request
bersamaan; tidak ada cache in-memory atau penghapusan key otomatis. Rotasi API key
mengubah scope: siapkan pemetaan principal stabil sebelum menerapkan rotasi key
pada sistem produksi.

`GET /orders/{UUID}` hanya menampilkan order dalam scope pemanggil, dengan
allowlist field ID, paket, harga, kuota, durasi, status, dan waktu dibuat.
Username, password, ciphertext, API key, dan nomor WhatsApp tidak dikembalikan.
Order tidak ditemukan/berbeda scope menghasilkan 404. Key salah/tidak ada
menghasilkan 401; konfigurasi autentikasi atau database belum tersedia menghasilkan
503. Detail error SQL tidak dikembalikan dan parameter SQL disembunyikan.

Status tersedia: `PENDING_PAYMENT`, `PAID`, `PROVISIONING`, `COMPLETED`, `FAILED`,
`CANCELLED`, `EXPIRED`. Belum ada endpoint perubahan status atau state machine
pembayaran. Endpoint publik tidak dapat menandai order sebagai `PAID`.

Constraint pembayaran membatasi `(provider, external_transaction_id)` dan satu
record per `(order_id, provider)`; percobaan pembayaran berulang perlu rancangan
attempt terpisah pada milestone pembayaran. Kredensial dibatasi satu per order
dan username unik. Gunakan `HotspotCredential.set_password(password, key)` untuk
validasi enam karakter dan enkripsi Fernet sebelum penyimpanan. Kolom ciphertext
memiliki constraint panjang untuk menolak password plaintext enam karakter;
constraint tersebut bukan verifikasi kriptografis ciphertext. Tidak ada endpoint
pembuatan kredensial pada milestone ini.

## Batas keamanan dan langkah berikutnya

Generator memakai RNG kriptografis `secrets` untuk tepat enam karakter `a-z0-9`.
Jangan mencatat password, token, header autentikasi, isi `.env`, atau konfigurasi
utuh dalam log. `SecretStr` membantu masking, tetapi bukan pengganti kebijakan log.

Integrasi Ruijie saat ini hanya kontrak pembacaan: pemanggilannya menghasilkan
`NotImplementedError`, tanpa request jaringan. Belum ada operasi tulis, endpoint
pembayaran, provisioning akun, maupun pengiriman pesan WhatsApp.

Sebelum mengaktifkan provisioning:

1. Jalankan migrasi dan seluruh tes PostgreSQL, termasuk concurrency, pada database
   pengembangan. Model order, payment, kredensial, dan snapshot paket sudah tersedia.
2. Terapkan verifikasi pembayaran di backend sesuai dokumentasi resmi Midtrans:
   autentikasi notifikasi, konfirmasi status server-ke-server, nominal, mata uang,
   identitas order, dan transisi status yang diizinkan. Jangan percaya status dari klien.
3. Idempotency order dan constraint duplikasi payment/kredensial sudah tersedia.
   Tambahkan idempotency event pembayaran dan worker. Gunakan transaksi database dan outbox
   untuk antrean Redis; retry tidak boleh membuat akun tambahan. Redis saja tidak cukup.
4. Konfirmasikan endpoint, autentikasi, region, pemetaan satu perangkat dan 5 Mbps,
   serta dukungan idempotency Ruijie melalui dokumentasi resmi dan lingkungan uji.
   Jika request timeout setelah terkirim, rekonsiliasi akun sebelum retry pembuatan.
5. Baru implementasikan worker provisioning untuk pembayaran terverifikasi.
   Uji webhook duplikat, permintaan bersamaan, nominal salah, replay, dan timeout.
   Integrasi WhatsApp menyusul setelah alur ini aman.

Verifikasi pembayaran, payment event/outbox, transisi status, dan worker provisioning
belum diimplementasikan. Tidak ada operasi Midtrans atau Ruijie pada milestone ini.

Referensi implementasi: [SQLAlchemy transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html),
[Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html),
dan [Fernet](https://cryptography.io/en/latest/fernet/).

## Milestone 10 — Dashboard admin lokal

Panduan terkini: [ADMIN_DASHBOARD.md](ADMIN_DASHBOARD.md). Dashboard read-only di `admin-dashboard`, API privat `/admin/*`, autentikasi admin terpisah dari API key bot. Jalankan dari root dengan `backend\.venv\Scripts\python.exe backend\scripts\run_admin_local.py`, lalu `npm run dev` dari `admin-dashboard`. Buka http://127.0.0.1:5174. Tidak ada deployment publik, transaksi nyata, perubahan data lama, atau aktivasi Ruijie.

## Milestone 11 — WhatsApp Bot Local Simulator

Panduan: [WHATSAPP_SIMULATOR.md](WHATSAPP_SIMULATOR.md). Jalankan dari root `backend\.venv\Scripts\python.exe backend\scripts\run_bot_local.py` untuk FastAPI + UI simulator http://127.0.0.1:5176. Memerlukan PostgreSQL development dan port8000/5176 bebas. Launcher meminta kunci operator lokal, membuat konfigurasi rahasia lokal yang di-ignore tanpa menimpa .env lama, serta menerapkan migrasi additive0005. Midtrans tetap, DOKU/Ruijie hanya mock, Meta outbound nonaktif. Tidak ada deployment/pesan/voucher/pembayaran nyata. Riwayat chat terenkripsi, ownership username diverifikasi terpisah, renewal antre dan tidak membuat akun duplikat.

## Milestone 12 — Login Ulang tanpa reset kuota

Panduan: [SESSION_RECOVERY.md](SESSION_RECOVERY.md). Panel recovery MOCK pada simulator WhatsApp dan review read-only di Voucher Hotspot admin. Migrasi additive0006; Kick Offline dan Unbind MAC terpisah, ownership + konfirmasi, session revision, cooldown60detik, batas3percobaan/account/24jam, audit. Quota/time/package tidak diubah. Gateway/firmware/Open API nyata tetap belum diverifikasi dan production nonaktif. Launcher bot Milestone11 tetap menjadi satu perintah lokal yang sama.

## Milestone 12 utama — Pembelian voucher, bukan akun

Audit menemukan inventory/alur voucher belum ada pada head0006. Implementasi terbaru memakai VOUCHER entry point dan migrasi additive0007: [VOUCHER_PURCHASE.md](VOUCHER_PURCHASE.md). Simulator kini Pilih paket → Konfirmasi → DOKU Mock → Inventory/fallback Ruijie Mock → Delivery; tidak meminta username. Data/API akun lama dipertahankan untuk kompatibilitas, tidak dipakai UI pelanggan baru. Recovery core tidak diubah; feedback Periksa ulang sesi menampilkan Online/Offline dari respons terbaru. Launcher lokal tetap `backend\.venv\Scripts\python.exe backend\scripts\run_bot_local.py` dan URL127.0.0.1:5176.


## Milestone 12.1 - Inventory reliability

Lihat [INVENTORY_RELIABILITY.md](INVENTORY_RELIABILITY.md) untuk locking NOWAIT, ledger revision0008, fallback terverifikasi, batas riwayat lama, dan panel inventory read-only di Voucher Hotspot admin.


## Milestone 13 - Ruijie Open API foundation

Lihat [RUIJIE_OPEN_API_INTEGRATION.md](RUIJIE_OPEN_API_INTEGRATION.md). Adapter/reader/token manager hanya fake transport; creator production hard-disabled, reconciliation dry-run tidak mengimpor stok, dan panel admin Ruijie Readiness read-only. Tidak ada koneksi live atau migrasi baru; head tetap0008.


## Milestone 13.1 - Delapan paket dan monitoring voucher

Panduan terkini: [MULTI_DEVICE_MONITORING.md](MULTI_DEVICE_MONITORING.md). Dua paket multi-HP hanya MOCK dengan ID cloud belum diketahui; migrasi0009/0010. Monitoring IP/MAC hanya admin terautentikasi, fixture berlabel dan tanpa polling/persistensi tracking; korelasi Ruijie live belum terbukti.


## Admin Real Data Integration - Milestone 2

Lihat [DATA_CONTRACTS.md](DATA_CONTRACTS.md). Kontrak v2 memiliki provenance, freshness, null-vs-zero, pagination completeness dan runtime validation. LIVE tetap dinonaktifkan, tidak ada migrasi baru atau perubahan Midtrans.


## M3A - offline transport readiness

Keep BICONNECT_RUIJIE_OPEN_API_TRANSPORT_MODE=MOCK and read-only authorization disabled. Environment flags cannot activate LIVE without a future trusted server permit. New admin network inventory routes return explicit fixtures. No database migration is required. See [architecture, evidence, configuration and activation checklist](RUIJIE_READ_ONLY_READINESS.md).


## M3B-PREFLIGHT - mock-only rehearsal

From workspace root: `.\backend\.venv\Scripts\python.exe .\backend\scripts\verify_ruijie_preflight.py`. This command ignores .env, accepts no LIVE switch and prints a sanitized MOCK report only. It never connects to Ruijie or the database. A PASS report is not authorization or live verification. See [audit, endpoint matrix, approvals and future smoke procedure](RUIJIE_READ_ONLY_READINESS.md). No migration or deployment is needed.


## M3B-GATE - OFFLINE ONLY

Offline gated command from root: `.\backend\.venv\Scripts\python.exe .\backend\scripts\verify_ruijie_gate.py --audit-log .\backend\m3b-gate-audit.log`. Use a protected local parent directory. This uses test-only settings and fixture identity, ignores .env, performs no database I/O and makes no network requests. It is separate from the compatible old preflight CLI. No LIVE switch or production issuer exists. Audit append/fsync/integrity failure denies the run. Do not share the JSONL audit file across worker processes; production shared-store design remains unimplemented. See [control matrix and blockers](RUIJIE_READ_ONLY_READINESS.md).


## M3B-PRODUCTION-BOUNDARY - OFFLINE ONLY

Revision 0011 is an offline coordination foundation, tested automatically in isolated owned test schemas. Do not apply it to an operational/production schema in this milestone. The existing verify_ruijie_gate.py command remains a database-free MOCK rehearsal. The backend PostgreSQL regression runner additionally tests shared row-lock coordination and audit rollback using development PostgreSQL. No new infrastructure or service is required. LIVE socket construction is now hard-disabled even with a legacy permit. Real approver/role/approval integration is absent and always denied; production readiness is PARTIAL. See [architecture, control matrix and blockers](RUIJIE_READ_ONLY_READINESS.md).


## M3B-OPERATIONAL-HARDENING - OFFLINE ONLY

Use the existing verify_ruijie_gate.py --audit-log command for a database-free MOCK rehearsal. Run backend scripts/run_postgres_tests.py for isolated migration 0012, privilege, Windows spawn concurrency and recovery tests. Tests require the existing development PostgreSQL role to create owned test schemas and transactional test roles; insufficient privileges must be reported, never worked around in production. Test roles/grants are rolled back; process-death tests touch only test data and terminate only their own DB connection. Do not run migration 0012 against operational/production data. Real individual identity, token cache and production role rollout remain BLOCKED. See [architecture, evidence, limitations and readiness matrix](RUIJIE_READ_ONLY_READINESS.md).


## M3B-IDENTITY-READINESS - OFFLINE ONLY

The existing gated MOCK rehearsal CLI remains unchanged. IndividualIdentity and FakeSharedTokenCache are service foundations restricted to test/MOCK, exercised by test_identity_readiness.py through the PostgreSQL runner. They expose no public auth/user-enrollment endpoint and create no default account. Do not manually enroll users in an operational DB or run migration 0013 there. The SQL recipe backend/sql/ruijie_offline_executor.sql is rendered by a strict test-only helper; transactional role tests roll back roles/grants. Production identity deployment and real token/key integration need separate policy and authorization. See [RBAC, privileges, cache contract and prerequisite decision](RUIJIE_READ_ONLY_READINESS.md).


## M3B-EXTERNAL-READINESS - documentation only

The [external authorization packet](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md) consolidates the proposed three read-only capabilities, candidate endpoint contracts, vendor questionnaire, privacy/retention decisions, accountable roles and readiness dependencies. It includes an English email DRAFT only; no email was sent. All vendor entitlement/contract assertions remain UNVERIFIED / PENDING_VENDOR, and named operator/production decisions remain pending. Existing code and the saved 419-test backend result were inspected; tests were not rerun and no permit, token, request or migration was executed in this documentation milestone.

Current decision: GO for operator review and document/permission collection only; NO-GO for API access, LIVE smoke execution, real tokens, permit issuance or rollout. The future checklist requires separate vendor evidence, operational readiness, an approved release and explicit execution authorization. Offline validation never implies permission. LIVE remains BLOCKED. No runtime, environment, operational data, Midtrans, provisioning or deployment changes.


## Vendor evidence reconciliation - current continuation

The operator reports credentials/manual delivery and limits in CS261024-0020, and EG310-family manual-based API support in CS261024-0021, both 2026-10-24. Source emails were not found in the reviewed repository; use USER_REPORTED_EVIDENCE / VENDOR_STATED, not verified endpoint access. Record receipt as CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED, not 'awaiting issuance'. The submitted Cloud email/country/contact and original Satuan Brimob Polda Riau application context are recorded in the packet; the BiConnect project, legal owner, operator and account role are not interchangeable. Temporary project-sharing access is not presumed active.

No runtime defect requiring a safe immediate code change was demonstrated. Existing 12-request fixture windows and one-hour mock cooldown handling do not implement a 5,000/day / 24-hour vendor restriction. Actual daily aggregation, reset, error/recovery and token semantics must be clarified before a targeted future delta. No configuration, code, credentials, database, migration, permit, test, email or network operation occurred in this documentation task.

See [section 14](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md#14-vendor-evidence-reconciliation-and-next-technical-handoff-current) for evidence/owner distinctions, per-operation smoke plan, work classification, GO/NO-GO and next contract-to-plan acceptance criteria. Section 9 is a follow-up on existing cases, not a duplicate initial application. Historical 419 backend / 25 unit / 54 browser passes and seven fake exchanges are not fresh test evidence. LIVE remains NO-GO until evidence, rollout and explicit operator approval are satisfied.


## M3B Contract-to-Plan Reconciliation - current decision

See [current contract-to-code audit and evidence matrix](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md#15-m3b-contract-to-plan-reconciliation-current-audit). The five unique minimum candidate paths occur in a saved local manual, but this is not live entitlement, exact schema certification or a current role/scope grant. Gateway/AP/Switch are separate planned operations on the same device endpoint. The new reader preserves observed_at=null; the legacy milliseconds interpretation of updateTime is not authority for a live timestamp.

Use the exact operator-reported vendor wording "50 concurrent requests per second"; do not assume an algorithm. 5,000/day and 24-hour restriction remain VENDOR_STATED via USER_REPORTED_EVIDENCE, pending original Gmail correspondence and reset/accounting clarifications. No Gmail access was attempted; credential receipt is not disputed and no reissuance is requested. Existing fixture 12/60, local token TTL, 60-second fake cache and one-hour mock cooldown are separate internal policies.

No concrete immediate code fix was justified for the blocked offline runtime. A configuration/daily-budget/token/schema delta is specified conditionally with acceptance criteria, awaiting exact evidence. No source/configuration, operational database, migration, test/rehearsal, permit, network, email or deployment action occurred. Historical 419 backend / 25 unit / 54 browser results are not fresh. Status PARTIAL; LIVE BLOCKED / NO-GO. Next action is a sanitized original-evidence bundle and review of only unanswered existing-case questions, not another open-ended security milestone.


## M4 - customer purchase integration (MOCK only)

Current M4 is VOUCHER-ONLY: package -> confirmation -> signed DOKU mock -> inventory allocation or Ruijie mock fallback -> simulated voucher-code delivery. Customers never choose a username/password; account renewal is not a customer purchase feature. Legacy account creation/mutations return 410 by default; historical reads and explicit test-only regressions remain. Admin fulfillment metadata is read-only and excludes credentials and simulated revenue. No new migration, production provider or operational-data change. See [current M4 workflow and evidence](M4_CUSTOMER_PURCHASE.md).


## M4-M6 - voucher operations and offline external adapters (2026-10-28)

Voucher-only remains authoritative. See [M5 operations](M5_VOUCHER_OPERATIONS.md), [M6 provider boundaries](M6_EXTERNAL_INTEGRATION_READINESS.md), and [consolidated report](M4_M5_M6_FINAL_ENGINEERING_REPORT.md).

From workspace root: ` .\backend\.venv\Scripts\python.exe .\backend\scripts\run_customer_purchase_e2e.py --sqlite --all` runs credential-free offline M4-M6 acceptance. Omit --sqlite for PostgreSQL isolated-schema coverage. Full regression: ` .\backend\.venv\Scripts\python.exe .\backend\scripts\run_postgres_tests.py`. Never use production database settings. No new migration; existing head 0013 is exercised only in test-owned resources in this work.

Existing local simulator launcher: ` .\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py`, UI http://127.0.0.1:5176. It may initialize/migrate the configured local development DB as described in its existing guide; review settings before invoking it. Admin launcher remains `backend/scripts/run_admin_local.py`; use one existing backend process/configuration for shared local views. npm validation in each frontend: typecheck, lint, test:unit, build, check:bundle, test. Public site also check:catalog. No deployment is part of these commands.

New customer routes: /bot/sessions/{id}/orders, order detail, /cancel and /redeliver. Admin: /admin/operations, /events, explicit MOCK actions and read-only /intents. Fake Meta: /bot/meta/fake-webhook (operator + signature + fake scope), while existing real receiver/sender remain disabled. Authentication/session expiry, role/capability checks, cooldown and retry limits are documented in M5. No secret is sent to a frontend bundle.

Unified optional launcher: `.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --with-admin` starts simulator5176 and admin5174 against one loopback FastAPI8000, prompting for individual local admin credentials without default accounts. It preserves the existing local development migration behavior; --help is side-effect-free and was verified. Do not start the separate admin launcher on port8000 at the same time.


## M7 - self-service, network intelligence, reminders and repurchase (2026-10-28)

Current implementation is MOCK/OFFLINE only. See [M7 report](M7_FINAL_ENGINEERING_REPORT.md), [self-service](M7_VOUCHER_SELF_SERVICE.md), [admin network](M7_ADMIN_NETWORK_INTELLIGENCE.md), [notifications](M7_NOTIFICATIONS.md), and [expiry/repurchase](M7_EXPIRY_AND_REPURCHASE.md).

First safe credential-free command from root:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_m7.py
```

Use --postgres for isolated schemas in the configured local development PostgreSQL. Full regression remains backend/scripts/run_postgres_tests.py. Alembic0014 adds four MOCK tables; it was tested in isolated resources only, not applied to operational data during engineering. Before a GUI run, explicitly migrate the intended local development DB (backend/.venv/Scripts/python.exe -m alembic upgrade head from backend), or use the existing local launcher which performs its documented development migration. Never target production.

Unified GUI: `.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --with-admin`. Simulator http://127.0.0.1:5176; admin http://127.0.0.1:5174; one loopback backend8000. Operator determines local credentials; no defaults. Do not run a second backend on8000. Customer panel has owned usage, fake activation controls, consent, reminders and BUY/NOT_NOW. Admin Network Intelligence has commands, explicitly synthetic snapshots, alerts, queue and audit.

`run_m7.py --scheduler --watch` is an explicit operator action that writes notification/mock observation metadata to the already-migrated local development DB every900seconds. It does NOT run migrations and was not run on operational resources during engineering. The isolated tests call the same scheduler function, including parallel execution and restart cases. No real WhatsApp or Ruijie traffic.

New configuration: BICONNECT_M7_MOCK_DAILY_BUDGET (default1000 accepted fake polls/rolling24h), BICONNECT_M7_MOCK_MIN_POLL_SECONDS (60), BICONNECT_M7_STOCK_ALERT_THRESHOLD (2). These are internal conservative policies; they do not certify vendor limits. Existing bot encryption/ownership, DOKU/Ruijie MOCK and admin settings remain required. Meta fake signed webhook needs existing Meta test settings. No credential belongs in frontend .env, documentation, chat or logs.

New routes under /bot/sessions/{id}: /vouchers, /vouchers/{voucher_id}/usage, /mock-usage, /vouchers/{voucher_id}/mock-activation, /notification-preferences, /notifications, /notifications/action and simulator receipt. Scheduler: /bot/mock-scheduler/tick. Admin: /admin/m7/overview, /network/mock-snapshot, /commands, /mock-scheduler/tick and /meta/fake-webhook. Every route requires existing server-side auth/capability boundaries; no frontend role claim grants access.

Troubleshooting:503 often means missing0014/config/invalid telemetry;404 ownership/session mismatch;401 expired session;409 stale snapshot/context or duplicate key conflict;429 cooldown/local budget. Refresh telemetry rather than inventing expiry. SENT needs receipt before DELIVERED. Ambiguous provider send is manual review, not blind resend. The first network snapshot is a baseline; no snapshot means UNKNOWN, not0 online clients. Old scope cache is never relabeled after a configured tenant/network change.
# M8 current local startup and acceptance (28 October 2026)

This section supersedes older statements that the local bot launcher automatically migrates the configured database. It no longer does so. Existing processes and operational data must remain under operator control.

From `C:\Users\CYBORG\BiConnect\backend`:

```powershell
.venv\Scripts\python.exe scripts\run_bot_local.py --check
.venv\Scripts\python.exe scripts\run_full_acceptance.py
```

`--check` validates MOCK configuration, free loopback ports, database connectivity and required revision/columns without prompts, writes or migrations. The full acceptance runner uses owned isolated PostgreSQL schemas and dynamic actual-runtime ports. It leaves the configured operational schema unchanged. `--sqlite-only` is explicitly PARTIAL and cannot certify PostgreSQL/runtime readiness. Dependencies must already be installed; Node >=22.12 and the local browser are required.

Observed main development schema:0013, requiredhead0014. Existing processes occupied8000/5174/5176. Do not kill them or migrate implicitly. After backup and operator-approved migration/restart, `scripts\run_bot_local.py --with-admin` can start backend first, then simulator5176/admin5174, checking protected `/bot/readiness`. The simulator refuses entry until that readiness check succeeds. `/health` alone is insufficient.

`BICONNECT_ADMIN_BACKEND` is an optional server-side loopback-only Vite proxy override for isolated tests, not a credential or public endpoint. Test runtime credentials remain ephemeral. Provider integration continues MOCK; no external calls are part of these commands.

See [M8 readiness](M8_FINAL_SYSTEM_READINESS.md), [UAT evidence](M8_FULL_UAT_REPORT.md), [provider configuration](M8_PROVIDER_INTEGRATION_MATRIX.md), [runbook](M8_STAGING_AND_GO_LIVE_RUNBOOK.md), and [actual blockers](M8_OPEN_BLOCKERS.md). Latest complete run:555 backend tests,35 frontend unit tests,139 ordinary browser tests plus2 actual-runtime browser tests passed. No operational migration/deployment was performed.



## Master continuation (28 October 2026)

Use [the consolidated operator runbook](BICONNECT_OPERATOR_RUNBOOK.md) for the one-command MOCK launcher with optional admin, encrypted WhatsApp bridge and scheduler. The launcher now owns a bounded MOCK fulfillment worker; its persistent scope excludes orders predating first activation. No automatic migration, pairing, real payment or Ruijie call. Main0014 and separate pilot p0001 remain unchanged. Bootstrap is explicit project-only installation, never a system install. Final evidence is in BICONNECT_FINAL_UAT_REPORT.md; provider gates remain in BICONNECT_PROVIDER_READINESS.md.
# API.CO.ID local adapter (30 October 2026)

See [API.CO.ID integration and private configuration](API_CO_ID_INTEGRATION.md).
The provider currently supports only an isolated offline signature/queue/chatbot/send rehearsal.
Run `python -m unittest discover -s tests -p test_api_co_id.py -v` from backend using its virtual environment.
No public webhook exists and LIVE is blocked; never tunnel the main application or publish the mock receiver.

## BICONNECT_DEMO hands-on continuation — 30 October 2026

Use [the hands-on guide](BICONNECT_HANDS_ON_GUIDE.md) for the tested PowerShell start/stop/E2E scripts. `Start-BiConnect-Demo.ps1` reuses the existing simulator, admin dashboard, fulfillment worker and scheduler with a persistent isolated PostgreSQL schema and private one-time operator/admin setup. It never starts API.CO.ID polling or other real senders. Main development schema remains unchanged; Alembic runs only inside the uniquely named demo schema. Earlier local-only provider notes above are historical: the completed bounded pilot and later offline menu changes are recorded in API_CO_ID_LIVE_PILOT_RESULT.md. No old live authorization is reusable.

M9 (31 October): catalog is eight packages, not six. See [M9 evidence and scope](M9_COMPLETE_WHATSAPP_AUTOMATION.md). Test-BiConnect-E2E.ps1 adds --m9 for all eight DEMO purchases and multi-customer tests. Contextual numbering preserves Paket→2→14HARI_50GB. Per-profile DEMO locks allow isolated UAT without competing with the default profile. Signed reminder payloads bypass language normalization and retain their existing verification. No production provider mode is enabled by these changes.

# M10 — native menu MOCK

Lihat [M10_NATIVE_INTERACTIVE.md](M10_NATIVE_INTERACTIVE.md) untuk kontrak list/button, endpoint autentikasi, praktik simulator dan blocker inbound provider. Tidak ada migrasi database baru; seluruh pengiriman native memakai fake transport. LIVE memerlukan kontrak inbound terverifikasi dan persetujuan baru, bukan izin M8.9.

