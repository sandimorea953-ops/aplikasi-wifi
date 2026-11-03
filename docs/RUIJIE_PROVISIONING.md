# Milestone 9 — Persiapan provisioning voucher Ruijie

## Status dan audit

Implementasi ini **mock saja**: tidak mengirim request API Ruijie, mengubah
gateway, membuat akun aktif, atau mengirim kredensial melalui WhatsApp.
Midtrans dan DOKU tetap tersedia; katalog dan harga tidak diubah.

Hasil audit lokal:

- `app/integrations/ruijie.py` hanya berisi batas pembacaan yang belum memiliki
  transport. Tidak ada operasi create/update/delete aktif.
- URL API dan kredensial Ruijie belum dikonfigurasi. Tidak ada export konfigurasi
  perangkat, serial/project mapping, atau bukti konfigurasi aktif EG310GH-P-E
  di repository yang dapat diverifikasi.
- `EG310GH-P-E` disimpan sebagai **model target yang diharapkan**, bukan hasil
  discovery atau klaim perangkat sudah dikonfigurasi. Tidak ada pemeriksaan
  jaringan/API terhadap perangkat pada milestone ini.
- Order menyimpan snapshot group, kuota, durasi, batas perangkat dan kecepatan.
  Pembayaran `doku_mock` SUCCESS membuat order PAID serta satu
  `MockProvisioningRequest` dalam transaksi yang sama.
- Provisioner Milestone 8 hanya menghasilkan reference `NOT-A-REAL-VOUCHER-...`.
  Status `MOCK_COMPLETED` lama tidak berarti username/password sudah dibuat.
  Endpoint baru dapat melengkapi job tersebut secara idempoten.

## Profil keenam paket

| Kode paket | userGroupId | Kuota MB | Durasi menit | Kecepatan | Perangkat |
| --- | ---: | ---: | ---: | --- | ---: |
| 30HARI_80GB | 430305 | 81920 | 43200 | 5 Mbps | 1 |
| 14HARI_50GB | 430316 | 51200 | 20160 | 5 Mbps | 1 |
| 7HARI_25GB | 430317 | 25600 | 10080 | 5 Mbps | 1 |
| 3HARI_12GB | 484370 | 12288 | 4320 | 5 Mbps | 1 |
| 1HARI_5GB | 436676 | 5120 | 1440 | 5 Mbps | 1 |
| 8JAM_2GB | 430324 | 2048 | 480 | 5 Mbps | 1 |

Angka tersebut cocok dengan katalog lokal yang disetujui. Keberadaan dan aturan
group tersebut pada Ruijie Cloud/gateway **belum diverifikasi**. Ini adalah model
data internal, bukan payload API Ruijie yang diasumsikan. Sebelum production,
konfirmasi satuan quota, waktu mulai masa aktif, field API, dan penerapan limit
pada gateway sesuai dokumentasi resmi tenant/region dan konfigurasi perangkat.

## Arsitektur dan konsistensi

```mermaid
flowchart LR
    A[Notifikasi DOKU mock terautentikasi] --> B[Order PAID dan job unik]
    B --> C[Worker endpoint Ruijie mock]
    C --> D[Validasi snapshot profil]
    D --> E[Voucher simulasi terenkripsi]
    E --> F[Outbox pengiriman mock unik]
    F --> G[Mock recipient tanpa jaringan]
```

`services/ruijie_mock.py` mengunci row order yang sama dengan service pembayaran.
Order harus PAID, payment harus provider `doku_mock` berstatus SUCCESS dengan
nominal snapshot sesuai, dan job harus merujuk payment/order yang sama.
Menandai order PAID secara manual tanpa payment/job terverifikasi ditolak.
Payment Midtrans tidak otomatis dipakai pada jalur simulator ini.

Sebelum voucher baru, service memeriksa snapshot kode/group/kuota/durasi terhadap
katalog dan memastikan tepat 5 Mbps serta satu perangkat. Username berbentuk
`mock-<UUID-order-hex>` sehingga stabil dan unik. Password memakai generator
kriptografis `secrets.choice` yang sudah ada: tepat enam karakter `a-z0-9`.
Candidate memegang password sebagai `SecretStr` dan menyembunyikannya dari repr.

Dalam satu transaksi, service menyimpan:

1. Satu `MockHotspotVoucher`, dengan unique order ID, job ID, dan username.
2. Password yang sudah dienkripsi Fernet, bukan plaintext.
3. Satu `MockCredentialDelivery`, unik per voucher, hanya menyimpan reference.
4. Job yang sama dengan status `MOCK_COMPLETED`; tidak membuat job pengganti.

Replay memakai voucher yang sudah tersimpan; tidak membuat password baru.
Webhook duplikat tetap memakai job yang sama. Empat pemanggil paralel diserialkan
oleh lock PostgreSQL, ditambah unique constraint sebagai pengaman database.
Kegagalan sebelum commit me-rollback voucher, delivery, dan perubahan job.
Candidate yang belum committed belum pernah dikirim atau menjadi akun aktif.
Order tetap PAID, bukan COMPLETED/PROVISIONING layanan nyata.

## Endpoint dan konfigurasi

Subaplikasi `/ruijie` berbagi state database backend; dokumen tersedia di
`/ruijie/docs` dan `/ruijie/openapi.json`. Endpoint lama tidak dipindahkan.

| Endpoint | Perilaku |
| --- | --- |
| `POST /ruijie/mock/orders/{id}/voucher` | Buat/replay satu voucher simulasi dari payment/job yang valid |
| `GET /ruijie/mock/orders/{id}/voucher` | Metadata aman, tanpa password atau ciphertext |
| `POST /ruijie/mock/orders/{id}/delivery` | Pengiriman mock idempoten; tidak mengirim pesan sungguhan |

Semua endpoint memakai API key backend dan scope order. Akses scope lain
menghasilkan 404; key tidak ada/salah 401; order/job/profile tidak memenuhi syarat
409; kegagalan adapter, dekripsi, atau database 503. Retry tetap menggunakan
order yang sama. Status dan respons delivery tidak berisi plaintext password.

Konfigurasi lokal di `backend/.env`, tanpa menimpa file/kunci yang sudah ada:

| Variabel | Default / aturan |
| --- | --- |
| `BICONNECT_RUIJIE_MODE` | `mock` |
| `BICONNECT_RUIJIE_MOCK_ENABLED` | false; true hanya untuk development/test |
| `BICONNECT_RUIJIE_MOCK_ENCRYPTION_KEY` | Fernet key khusus mock, wajib untuk endpoint baru |
| `BICONNECT_RUIJIE_PRODUCTION_ENABLED` | false; bahkan true tidak mengaktifkan transport |
| `BICONNECT_RUIJIE_EXPECTED_GATEWAY_MODEL` | EG310GH-P-E; metadata target saja |

Contoh konfigurasi tidak mengandung key. Key mock harus berbeda dari
`BICONNECT_HOTSPOT_ENCRYPTION_KEY` production/future. Simulator ditolak dalam
environment production, mode production, atau saat flag production aktif.
Key yang kosong/tidak valid juga menghasilkan 503, tanpa fallback plaintext.

`integrations/ruijie_production.py` merupakan batas terpisah yang selalu
melempar `ProductionProvisioningDisabled`. Tidak ada HTTP client, endpoint
create voucher, atau mekanisme untuk mengaktifkannya hanya lewat environment.
Adapter pembacaan lama juga tetap nonaktif.

## Penyimpanan dan pengiriman kredensial

Password disimpan sebagai ciphertext terautentikasi Fernet pada tabel khusus
mock, terpisah dari `HotspotCredential` untuk alur nyata. Constraint panjang
ciphertext membantu menolak password plaintext enam karakter; constraint ini
bukan verifier kriptografi. Service selalu menggunakan enkripsi sebelum INSERT.
Kunci tidak disimpan dalam database, source, respons, atau log. Cadangkan kunci
secara aman. Jangan mengganti key dan membuat voucher ulang saat dekripsi gagal;
penggantian key perlu prosedur rotasi/migrasi ciphertext yang terencana.

Outbox hanya menyimpan voucher ID, status, dan receipt. Worker internal membaca
ciphertext dan mendekripsi hanya di memori, membungkus password sebagai SecretStr,
lalu meneruskannya ke mock recipient. Mock recipient tidak memiliki transport
WhatsApp/jaringan dan tidak mencatat password; receipt selalu
`MOCK-NOT-SENT-<delivery UUID>`. `MOCK_DELIVERED` hanya berarti simulasi consumer
selesai, bukan pesan benar-benar terkirim. Retry tidak mendekripsi/mengirim lagi
setelah receipt tersimpan. Tidak ada endpoint yang mengembalikan password.

Untuk pengiriman pelanggan nyata kelak: gunakan worker backend tepercaya,
secret management, autentikasi service-to-service dan otorisasi order, recipient
yang terikat pada customer serta verifikasi kepemilikan/izin saluran. Jangan
mengirim credential lewat query string, frontend publik, callback pembayaran,
log, atau respons status. Kanal pesan nyata harus dipilih dan disetujui pemilik;
evaluasi keamanan serta idempotency/acknowledgement kanal sebelum diaktifkan.
Tidak ada pengiriman pelanggan nyata yang dibuat pada milestone ini.

Lock dan unique row menjamin satu voucher **tersimpan** per order pada mock.
Ini tidak mengklaim exactly-once pada API eksternal: sebelum produksi diperlukan
idempotency/reconciliation gateway untuk crash/timeout setelah request terkirim,
serta idempotency delivery untuk crash setelah pesan diterima tetapi belum di-ack.

## Demo dan pengujian

Dari root workspace di PowerShell:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\demo_ruijie_mock.py
```

Demo menguji enam paket pada database SQLite sementara dengan key acak di memori.
Output hanya metadata mock dan status; password tidak dicetak. Tidak perlu
PostgreSQL atau kredensial Ruijie untuk demo ini. Fixture nomor pelanggan demo
bukan kontak bisnis. Database aplikasi dan `.env` tidak diubah; database demo
dibersihkan setelah selesai. Legacy `demo_doku_mock.py` tetap tersedia.

Regression lengkap dengan PostgreSQL development, dari folder backend:

```powershell
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
```

Tes mencakup seluruh enam group/kuota/durasi, format password dan secure RNG,
enkripsi/dekripsi, keunikan username, scope/auth, fail-closed production,
penolakan profile salah, PAID tanpa payment, setiap paket gagal lalu retry,
legacy job MOCK_COMPLETED, webhook replay, restart client, rollback commit,
kegagalan delivery dan wrong key, serta concurrency voucher/delivery pada
PostgreSQL. Seluruh tes lama Midtrans/DOKU tetap dijalankan.

Hasil akhir: **130 tes backend lulus, 0 gagal, 0 skipped**, termasuk seluruh
106 tes Milestone 8 dan tambahan 24 tes/varian Ruijie. Demo keenam paket lulus
dengan exit code 0 tanpa mencetak password. `pip check`, audit pola kredensial
pada source/contoh konfigurasi baru, serta `alembic check` lulus. Peringatan
deprecation Starlette TestClient HTTPX sebelumnya masih ada. Satu fixture unit
awal memakai nama field katalog `code` alih-alih snapshot `package_code`; fixture
dikoreksi, lalu seluruh suite terakhir dijalankan ulang dan lulus.

Migrasi `0004_ruijie_mock_vouchers.py` menambah dua tabel mock, tidak mengubah
data lama. Development sudah berada di `0004 (head)`, `alembic check` bersih,
dan row lama dibandingkan sebelum/sesudah: tetap sama. Tabel voucher memiliki
dua FK dan tiga unique constraint; delivery memiliki satu FK dan dua unique
constraint. Tidak ada downgrade, reset, atau perubahan volume.

File baru: API/service Ruijie mock, adapter mock dan production-disabled terpisah,
migrasi 0004, `test_ruijie_mock.py`, `test_ruijie_adapter.py`, demo script, dan
dokumen ini. File diperbarui: konfigurasi, model, application factory,
`.env.example`, `docs/DEVELOPMENT.md`, serta catatan lanjutan DOKU.

Daftar source baru:

- `backend/app/api/ruijie_mock.py`
- `backend/app/services/ruijie_mock.py`
- `backend/app/integrations/ruijie_mock.py`
- `backend/app/integrations/ruijie_production.py`
- `backend/alembic/versions/0004_ruijie_mock_vouchers.py`
- `backend/tests/test_ruijie_mock.py`
- `backend/tests/test_ruijie_adapter.py`
- `backend/scripts/demo_ruijie_mock.py`
- `docs/RUIJIE_PROVISIONING.md`

Daftar source yang diperbarui:

- `backend/app/core/config.py`
- `backend/app/db/models.py`
- `backend/app/main.py`
- `backend/.env.example`
- `docs/DEVELOPMENT.md`
- `docs/DOKU_SANDBOX.md`

## Persyaratan sebelum aktivasi production

- Persetujuan eksplisit pemilik untuk akses perangkat dan pembuatan voucher.
- Dokumentasi resmi Open API tenant/region: autentikasi, endpoint, rate limits,
  idempotency, error, dan mekanisme pencarian/rekonsiliasi akun.
- Identitas project/tenant/gateway yang benar, model/firmware aktual EG310GH-P-E,
  backup konfigurasi, dan verifikasi read-only dengan izin tersendiri terlebih dulu.
- Konfirmasi keenam userGroupId benar-benar ada, aktif dan mempunyai limit yang
  disetujui: kuota, masa aktif, 5 Mbps, serta maksimum satu perangkat.
- Uji format username/password, satuan quota/durasi, waktu aktivasi dan perilaku
  perubahan paket di lingkungan uji; jangan menganggap DTO mock adalah payload API.
- Kredensial resmi melalui secret storage, TLS, akses minimum, audit log yang
  disanitasi, rotasi key, monitoring dan prosedur recovery.
- Worker/outbox dan verifikasi pembayaran production yang dipisahkan dari
  `doku_mock`; payment simulasi tidak boleh menjadi otorisasi voucher nyata.
- Pengujian retry, timeout ambigu, concurrency, replay, delivery, pencabutan dan
  prosedur operasional tanpa menghasilkan akun ganda.

Seluruh daftar tersebut masih merupakan prasyarat, bukan fitur production yang
sudah aktif. Milestone ini tidak melakukan deployment, push, konfigurasi gateway,
API Ruijie nyata, atau aktivasi layanan hotspot.

## Milestone 12 — Pemulihan sesi voucher (MOCK)

Arsitektur voucher kini mencakup recovery sesi terpisah dari create/provision/renew: [SESSION_RECOVERY.md](SESSION_RECOVERY.md). Adapter SessionRecoveryMock hanya mengubah online/bound MAC/revision; quota, activation, expiry, paket dan credential tetap. ProductionDisabled selalu menolak; tidak ada reset atau hapus autentikasi lokal sebagai fallback. Integrasi memakai BotOwnership/order/voucher lama, bukan layanan terpisah.


## Milestone 13 - Ruijie Open API foundation

Lihat [RUIJIE_OPEN_API_INTEGRATION.md](RUIJIE_OPEN_API_INTEGRATION.md). Adapter/reader/token manager hanya fake transport; creator production hard-disabled, reconciliation dry-run tidak mengimpor stok, dan panel admin Ruijie Readiness read-only. Tidak ada koneksi live atau migrasi baru; head tetap0008.
