# Milestone 8 — DOKU: simulator lokal dan fondasi Sandbox

Kelanjutan Milestone 9: [voucher Ruijie mock terenkripsi](RUIJIE_PROVISIONING.md).
Endpoint DOKU `/provision` lama tetap reference-only dan kompatibel. Route baru
`/ruijie/mock/orders/{id}/voucher` dapat melengkapi job yang sama dengan kredensial
simulasi terenkripsi, tanpa akun nyata atau password pada respons status.

## Mulai dengan satu perintah

Dari `C:\Users\CYBORG\BiConnect` di PowerShell:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\demo_doku_mock.py
```

Prasyarat: virtual environment dan requirements backend yang sudah tersedia.
Perintah ini menjalankan Uvicorn pada port loopback sementara, membuat database
SQLite **sementara yang terisolasi**, dan menyiapkan key acak khusus simulasi
di memori. Tidak perlu kredensial DOKU atau PostgreSQL untuk demo ini.
Tidak ada file `.env` yang diubah, kunci dicetak, atau request ke gateway luar.

Demo membuat order `7HARI_25GB`, intent berharga Rp40.000 dari snapshot order,
notifikasi SUCCESS dengan autentikasi simulator, replay notifikasi, dan dua
permintaan provisioning mock dengan ID hasil yang sama. Order PAID hanya ada
di database demo. Nomor `081234567890` adalah fixture demo, bukan kontak bisnis.
Uvicorn dihentikan dan database sementara dihapus sesudahnya. Hasil provisioning
diawali `NOT-A-REAL-VOUCHER-`; tidak ada username/password/voucher hotspot nyata.

## Temuan audit dan arsitektur

Fondasi sebelumnya memiliki katalog enam paket, order dengan snapshot integer
rupiah, API key dan scope order, SQLAlchemy/PostgreSQL, migrasi `0002`, serta
Midtrans dengan row lock, event persisten, dan rekonsiliasi server-ke-server.
Adapter Ruijie asli belum memiliki operasi tulis. Sebelum perubahan, 73 tes
backend lama masih lulus. Tidak ada kredensial DOKU terkonfirmasi untuk digunakan.

Provider baru diisolasi dari Midtrans:

| Provider/batas | Peran | Kesiapan |
| --- | --- | --- |
| `midtrans_sandbox` | Integrasi sebelumnya, adapter/format notifikasi sendiri | Dipertahankan; tes lama tetap berjalan |
| `doku_mock` | Simulator lokal dengan skema dan HMAC khusus BiConnect | Implementasi lengkap untuk pengembangan/test, default nonaktif |
| `CheckoutSandboxClient` | Persiapan request Checkout non-SNAP dan primitive verifikasi signature | Tidak memiliki transport jaringan aktif |
| `SnapQrisSandboxClient` | Batas QRIS SNAP terpisah; primitive signature request B2B keluar | Token exchange, transport, dan notifikasi belum diaktifkan |

`/doku` adalah subaplikasi FastAPI dengan state database/konfigurasi backend yang
sama. Dokumentasi utama dan OpenAPI order tetap kompatibel; dokumen DOKU ada di
`/doku/docs`. Tidak ada selector yang otomatis mengganti Midtrans ke DOKU.
Row lock order dan pemeriksaan provider mencegah pembuatan intent provider lain
untuk order yang sudah memilih provider. Perubahan kecil pada service Midtrans
hanya menambahkan pemeriksaan tersebut; format/signature/adapter Midtrans utuh.
Untuk mengganti provider atau menangani pembayaran lintas provider yang sudah
ada, dibutuhkan proses rekonsiliasi tersendiri, bukan retry otomatis.

## DOKU Checkout berbeda dari Direct QRIS SNAP

Referensi resmi diperiksa pada implementasi ini:

- [Checkout integration guide](https://developers.doku.com/accept-payments/doku-checkout/integration-guide)
  dan [backend integration](https://developers.doku.com/accept-payments/doku-checkout/integration-guide/backend-integration).
- [Direct QRIS SNAP](https://developers.doku.com/accept-payments/direct-api/snap/integration-guide/qris).
- [Notification overview](https://developers.doku.com/get-started-with-doku-api/notification),
  [best practice](https://developers.doku.com/get-started-with-doku-api/notification/best-practice),
  serta [contoh SNAP](https://developers.doku.com/get-started-with-doku-api/notification/http-notification-sample-for-snap).

Checkout menyiapkan hosted payment URL melalui Sandbox
`POST https://api-sandbox.doku.com/checkout/v1/payment`. Request dasar memuat
`order.amount` integer IDR, `order.invoice_number`, serta opsi
`payment.payment_due_date`. Header non-SNAP memakai `Client-Id`, `Request-Id`,
`Request-Timestamp`, dan `Signature`. Persiapan request ini belum berarti metode
QRIS merchant sudah aktif. Kerangka memakai invoice alfanumerik/strip maksimal
30 karakter sebagai batas konservatif lintas channel, tanpa mengarang channel
yang telah diberikan kepada merchant.

Verifikasi **Checkout non-SNAP** memakai digest Base64(SHA256(body)) dan canonical
berbaris `Client-Id`, `Request-Id`, `Request-Timestamp`, `Request-Target`, `Digest`,
tanpa newline penutup, lalu HMAC-SHA256 Base64 dengan prefix `HMACSHA256=`.
Target saat verifikasi ditetapkan backend, bukan dipercaya dari header pengirim.
Primitive ini memeriksa signature, client ID, target, dan body; bukan pengganti
rekonsiliasi, validasi transaksi, atau proteksi replay pada implementasi nyata.

**Penting untuk Checkout nyata:** dokumentasi menyatakan `transaction.status`
`FAILED` perlu diabaikan karena pelanggan bisa mencoba metode lain di hosted
checkout. Jangan memetakan kegagalan percobaan Checkout menjadi order FAILED.
Status FAILED pada simulator di bawah adalah skenario terminal simulator,
bukan implementasi semantik notifikasi Checkout nyata.

QRIS SNAP menggunakan kontrak yang berbeda: endpoint generate/query pada
`/snap-adapter/b2b/v1.0/qr/qr-mpm-generate` dan `qr-mpm-query`, persetujuan QRIS,
merchant mapping, key exchange dan token B2B. Primitive **request keluar** yang
disiapkan memakai HMAC-SHA512 Base64 atas method, endpoint, access token, SHA256
hex lowercase dari JSON minified, serta timestamp. Fungsi ini sengaja **bukan**
verifier notifikasi SNAP. Tidak ada penerapan otomatis formula Checkout atau
mock ke notifikasi SNAP. Kontrak notification QRIS, penerbitan token merchant,
format response dan signature yang disetujui perlu dikonfirmasi khusus produk
sebelum receiver SNAP boleh diproses.

## Endpoint

Order tetap dibuat menggunakan `POST /orders` dan `Idempotency-Key` seperti
sebelumnya. Katalog, harga, `/health`, `/packages`, `/orders`, `/docs`, serta
endpoint Midtrans `/payments/...` tetap tersedia.

| Endpoint baru | Otorisasi / hasil |
| --- | --- |
| `POST /doku/mock/orders/{order_id}/intent` | API key dan scope order; membuat/replay satu intent persisten |
| `GET /doku/mock/orders/{order_id}/intent` | API key dan scope; status intent, reference, nominal, label simulasi |
| `POST /doku/mock/notifications` | HMAC simulator khusus; tidak memerlukan/menerima API key sebagai bukti pembayaran |
| `POST /doku/mock/orders/{order_id}/provision` | API key dan scope; memproses satu job mock saja untuk payment SUCCESS |
| `POST /doku/sandbox/{product}/orders/{order_id}/intent` | API key, product `checkout` atau `qris-snap`; **503**, transport nyata nonaktif |
| `POST /doku/checkout/notifications` | Fail closed; konfigurasi tidak lengkap 503, signature salah saat configured 403, valid pun 503 karena processor nyata nonaktif |
| `POST /doku/qris-snap/notifications` | **503**, tidak mencoba menerima format signature produk lain |
| `GET /doku/docs`, `/doku/openapi.json` | Dokumentasi lokal |

Respons intent berisi `simulation: true`, provider `doku_mock`, peringatan
**bukan QRIS nyata**, payment/order ID, reference, nominal, dan status.
`payment_url` selalu null; tidak ada QR, URL DOKU, token, credential, atau password.
Default semua operasi simulator menghasilkan 503 sampai dikonfigurasi, dan
simulator tetap 503 dalam environment production meskipun flag diaktifkan.

## Konfigurasi lokal persisten (opsional, untuk Swagger)

Gunakan editor lokal untuk mengisi `backend/.env`, bukan chat atau source code.
Contoh nama variabel tersedia di `backend/.env.example`. Jangan overwrite `.env`
lama atau menyalin nilainya ke laporan. Untuk simulator:

| Variabel | Ketentuan |
| --- | --- |
| `BICONNECT_ENVIRONMENT` | `development` atau `test`; production menolak mock |
| `BICONNECT_DATABASE_URL` | Database development yang sudah dimigrasi |
| `BICONNECT_ORDER_API_KEY` | Key backend, seperti sebelumnya |
| `BICONNECT_DOKU_MOCK_ENABLED` | Default false; true hanya untuk pengembangan lokal |
| `BICONNECT_DOKU_MOCK_WEBHOOK_SECRET` | Secret acak lokal minimal 32 karakter, berbeda dari API key dan secret produk DOKU |
| `BICONNECT_DOKU_MODE` | Hanya `sandbox`; production tidak diterima |

Setelah konfigurasi lokal, dari folder backend:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Buka <http://127.0.0.1:8000/docs> untuk membuat order, lalu
<http://127.0.0.1:8000/doku/docs> untuk intent dan provisioning mock.
Notifikasi membutuhkan header HMAC yang dihitung di backend/tool lokal;
Swagger bukan alasan membagikan secret pada browser publik. Demo satu perintah
di atas otomatis menjalankan seluruh proses tersebut tanpa setup secret manual.

## Kontrak notifikasi simulator, bukan kontrak DOKU

Contoh body (ganti UUID/reference dengan hasil order/intent simulasi):

```json
{
  "simulation": true,
  "event_id": "event-simulasi-unik",
  "order_id": "UUID-ORDER-SIMULASI",
  "reference": "sim-doku-UUIDORDER-TANPA-STRIP",
  "amount_idr": 40000,
  "currency": "IDR",
  "status": "SUCCESS"
}
```

`X-BiConnect-Mock-Timestamp` adalah UNIX seconds. `X-BiConnect-Mock-Signature`
adalah HMAC-SHA256 hex dari string
`biconnect-doku-mock-v1\n<TIMESTAMP>\n<SHA256_HEX_RAW_BODY>` dengan secret mock.
Gunakan fungsi `mock_signature` hanya untuk generator lokal simulator.
Signature diverifikasi constant-time sebelum payload dipercaya; timestamp
ditolak jika selisih lebih dari 300 detik. Resign dengan timestamp baru saat
retry terlambat, tetap gunakan event ID dan isi semantik yang sama.
Header/signature resmi DOKU tidak diterima sebagai autentikasi simulator.

Body maksimal 16 KiB. JSON duplikat key, field tambahan, nominal float/bool,
currency selain IDR, serta status tak dikenal ditolak. `event_id` maksimal
128 karakter ASCII alfanumerik/strip/underscore. Reference harus sama dengan
intent tersimpan dan nominal harus sama dengan snapshot order dan payment.
Body/signature tidak dipantulkan pada respons validasi dan tidak dicatat di log.

| Status simulator | Perubahan order |
| --- | --- |
| PENDING | Tetap PENDING_PAYMENT |
| SUCCESS | PAID dan satu job provisioning mock |
| EXPIRED | EXPIRED, tanpa job |
| FAILED | FAILED, tanpa job |

State terminal tidak diregresikan atau dibangkitkan kembali. Replay identik
mendapat 200 `duplicate: true`; event ID sama dengan payload berbeda mendapat
409. Event berbeda yang sama-sama SUCCESS dapat dicatat, tetapi tidak mengganti
`paid_at` atau menambahkan job. Signature salah/stale mendapat 403; schema salah
400; order/payment tidak dikenal 404; reference/nominal/transisi konflik 409;
kegagalan database/provisioning mock dapat menghasilkan 503 untuk retry.

## Idempotency dan mock provisioning

Reference intent `sim-doku-<order UUID hex>` serta external ID simulasi stabil.
Unique constraint order/provider dan reference merchant dipertahankan. Row
order dikunci selama pembuatan intent atau penerimaan event. Update payment,
PAID, event unik, dan job mock disimpan dalam satu transaksi; rollback tidak
meninggalkan order PAID tanpa job atau event sukses tanpa pembayaran.

Tabel `doku_mock_events` memiliki event ID unik global. Fingerprint memuat
seluruh field semantik yang tervalidasi, bukan secret atau raw notifikasi.
Tabel `mock_provisioning_requests` memiliki unique order ID serta payment ID.
Empat webhook paralel identik atau empat event SUCCESS berbeda tetap hanya
membuat satu job.

Endpoint provision mengunci order yang sama dan memproses job hanya jika payment
`doku_mock` SUCCESS dan order PAID. Retry mempertahankan request ID. Adapter mock
adalah fungsi deterministik tanpa I/O; status job menjadi `MOCK_COMPLETED` dan
hasil `NOT-A-REAL-VOUCHER-...`. Order tetap **PAID**, bukan COMPLETED/PROVISIONING
nyata; tidak ada row `HotspotCredential` atau password yang dibuat.

Ini menjamin satu **row permintaan** mock dan hasil idempoten, bukan klaim
exactly-once pada gateway eksternal. Sebelum Ruijie nyata, diperlukan worker
outbox, pemilihan provider produksi, idempotency/reconciliation gateway, recovery
timeout/crash, penyimpanan kredensial terenkripsi, kontrol akses, dan audit.
Tidak ada consumer Redis atau pemanggil Ruijie nyata pada milestone ini.

## Migrasi, verifikasi, dan file

Migrasi `0003_doku_mock.py` hanya menambahkan dua tabel di atas beserta FK dan
constraint; tidak mengubah nilai row lama. Migrasi development lokal terverifikasi
sebagai **0003 (head)** dan `alembic check` bersih. Semua row aplikasi lama
dibandingkan sebelum/sesudah dan tetap sama. Tidak ada downgrade, reset volume,
penghapusan transaksi lama, atau koneksi ke database production.

Jalankan seluruh backend regression dari folder backend:

```powershell
.\.venv\Scripts\python.exe scripts/run_postgres_tests.py
```

Runner memakai PostgreSQL development dengan schema tes sementara, ditambah
tes SQLite dan crypto offline. Tanpa PostgreSQL, tes PG akan skipped pada
unittest biasa dan runner ketat tersebut akan gagal; jangan melaporkan skipped
sebagai PostgreSQL berhasil.

Hasil verifikasi: 106 tes backend lulus tanpa gagal/skipped, termasuk seluruh
73 tes lama. Cakupan baru meliputi success, expiry, failure, bad/stale signature,
wrong amount/reference/currency, unknown order, conflicting replay, provider
isolation, auth/scope, rollback event/outbox, retry provisioning, dan concurrency
intent/webhook/job pada PostgreSQL. Primitive Checkout dan SNAP diuji terpisah
tanpa request DOKU. Demo HTTP lokal berhasil dengan exit code 0; cleanup SQLite
Windows diperbaiki dengan pelepasan referensi migrasi/cursor dan garbage collection.
Regression frontend: 4 unit test dan 45 tes browser lulus; source website tidak
diubah. Peringatan deprecation TestClient HTTPX lama tetap ada.

File baru:

- `backend/app/integrations/doku/{__init__,mock,checkout,snap}.py`
- `backend/app/api/doku.py`, `backend/app/services/doku.py`,
  `backend/app/services/provider_selection.py`
- `backend/alembic/versions/0003_doku_mock.py`
- `backend/tests/test_doku.py`, `backend/tests/test_doku_crypto.py`
- `backend/scripts/demo_doku_mock.py`, `docs/DOKU_SANDBOX.md`

File diperbarui: `backend/app/core/config.py`, `backend/app/db/models.py`,
`backend/app/main.py`, `backend/app/services/payments.py`, `backend/.env.example`,
dan `docs/DEVELOPMENT.md`. Adapter/signature Midtrans, tes lama, katalog/harga,
frontend publik, dan adapter Ruijie asli dipertahankan.

## Syarat berpindah ke Sandbox DOKU sesungguhnya

1. Konfirmasi produk merchant: Checkout dan/atau Direct QRIS SNAP. Persetujuan
   satu produk tidak memberikan akses otomatis ke produk lain atau channel QRIS.
2. Dapatkan Client ID/Secret Key Checkout yang benar jika memilih Checkout.
   Konfirmasi status merchant dan metode yang diaktifkan melalui DOKU.
3. Untuk SNAP, konfirmasi merchant ID, client ID/secret, pasangan key dan key
   exchange, token B2B, channel, endpoint, dan kontrak notifikasi QRIS yang disetujui.
4. Isi secret lokal melalui environment dan simpan terpisah per produk. Variabel
   `DOKU_CHECKOUT_ACCESS_CONFIRMED`/`DOKU_SNAP_ACCESS_CONFIRMED` default false;
   set true hanya setelah benar-benar dikonfirmasi. **Flag ini belum mengaktifkan
   transport atau processor nyata dalam kode milestone ini.**
5. Implementasikan transport Sandbox dengan TLS, timeout, bounded retries,
   identifier stabil dan inquiry/reconciliation setelah respons ambigu. Validasi
   signature respons, invoice, merchant, amount, currency, dan identity provider.
   Tambahkan durable request/event IDs dan proteksi replay untuk produk nyata.
6. Tambahkan handler status khusus produk: Checkout FAILED adalah attempt failure,
   sedangkan status SNAP harus dipetakan dari kontrak SNAP, bukan simulator.
7. Uji resmi di Sandbox (termasuk duplicate, out-of-order, timeout dan refund)
   sebelum menghubungkan UI. URL notifikasi HTTPS dan access token flow yang
   dibutuhkan produk harus diuji, tanpa menonaktifkan verifikasi.

## Syarat aktivasi production

Mode production sengaja ditolak konfigurasi saat ini. Aktivasi memerlukan
pekerjaan/perubahan kode terpisah serta persetujuan eksplisit pemilik: approval
merchant/channel DOKU, kredensial production resmi terpisah, kontrak autentikasi
yang diuji, secret management/rotation, pemisahan DB dan akses, endpoint HTTPS,
rekonsiliasi/monitoring, kebijakan refund dan operasional, serta security review.
Provisioning Ruijie tetap membutuhkan persetujuan dan pengujian tersendiri.
Tidak ada push atau deployment backend pada pekerjaan ini, dan tidak ada tombol
pembayaran DOKU/QRIS yang diaktifkan pada website publik.


## M4 - customer purchase integration (MOCK only)

Current M4 is VOUCHER-ONLY: package -> confirmation -> signed DOKU mock -> inventory allocation or Ruijie mock fallback -> simulated voucher-code delivery. Customers never choose a username/password; account renewal is not a customer purchase feature. Legacy account creation/mutations return 410 by default; historical reads and explicit test-only regressions remain. Admin fulfillment metadata is read-only and excludes credentials and simulated revenue. No new migration, production provider or operational-data change. See [current M4 workflow and evidence](M4_CUSTOMER_PURCHASE.md).
