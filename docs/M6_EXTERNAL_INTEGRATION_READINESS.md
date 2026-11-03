# M6 - External integration readiness (OFFLINE ONLY)

Tanggal: 28 Oktober 2026. Implementasi offline berfungsi; LIVE/production tetap **BLOCKED / NO-GO**.

## Audit dan komponen yang digunakan kembali

- M4 `voucher_purchase.py`: order snapshot dari katalog, signed DOKU mock, inventory-first allocator, ledger, fallback mock, encrypted voucher dan delivery existing.
- Midtrans Sandbox: adapter, status verification, signature, idempotency dan regression tetap dipertahankan tanpa perubahan source integrasinya.
- DOKU mock dan disabled real product boundary tetap terpisah. DOKU Checkout tidak disamakan dengan Direct QRIS SNAP.
- Ruijie transport/plan-first authorization, individual approvals, PostgreSQL coordination, token/cache fake dan read-only reconciliation existing dipertahankan. Unknown tetap null; current network client tidak dihubungkan ke voucher tanpa bukti.
- Tidak ada provider abstraction besar yang menggantikan komponen tersebut. Tambahan berfokus pada operasi voucher dan contract adapter WhatsApp fake.

## WhatsApp Cloud API

`app/integrations/whatsapp/cloud.py` menyediakan `CloudApiOfflineAdapter`, `CloudProblem`, dan recipient `FakeCloudVoucherRecipient`. Adapter membentuk text dan interactive reply buttons dengan kontrak Cloud API. Transport wajib **exact httpx.MockTransport**; tidak ada socket factory, real token path, proxy environment, atau redirect. Tujuan hanya `test-*` dan phone-number ID `offline-phone`; versi `v0.0` adalah label fixture, bukan versi Graph API yang dinyatakan valid.

`MetaTransport.send` existing tetap menolak outbound nyata. Credential produksi tidak dibaca oleh adapter fake. Token fixture bernama eksplisit non-real dan bukan credential vendor. Response/error dinormalisasi; body upstream, auth header dan token tidak dikembalikan. Timeout/5xx/hasil ambigu tidak di-retry otomatis. 401/403 ditandai authorization failure, 429 menggunakan bounded Retry-After (1..3600 detik). Durable META_SEND membatasi tiga attempt, menyimpan cooldown dan status UNKNOWN untuk hasil ambigu; UNKNOWN memerlukan rekonsiliasi.

`POST /bot/meta/fake-webhook` memakai Bearer operator simulator **dan** signature `X-Hub-Signature-256`, local environment, mode mock, serta konfigurasi Meta test existing. Ini endpoint fake terpisah, bukan webhook produksi. Terima envelope WABA/messages dengan text, button_reply/list_reply dan status sent/delivered/read/failed. Payload dibatasi dan tenant phone ID fixture diperiksa. Nomor pelanggan nyata ditolak oleh fake endpoint.

Binding sender fake -> conversation memakai HMAC dan encrypted existing outbox `META_BIND`; sender mentah tidak disimpan sebagai identitas pelanggan. Business message ID di-hash untuk dedup service `bot.message`; flow selalu VOUCHER. Persistent `MetaInbox` menolak replay message ID dengan payload berbeda. Bot service sama dengan simulator, bukan salinan state machine. Kode voucher tidak dimasukkan ke routine reply/history.

`META_REPLY` mencatat referensi provider yang di-HMAC. Status callback hanya mengubah transport snapshot dan tidak dapat mengubah pembayaran/alokasi. Status delivered/read tidak diregresikan oleh sent/failed yang terlambat. Fake voucher recipient mempertahankan receipt MOCK existing, mengirim kode privat hanya ke fake adapter, dan memakai stable delivery ID. Cache recipient fake in-memory bukan jaminan exactly-once lintas restart pada provider nyata.

Webhook `/bot/meta/webhook` existing tetap receiver nonaktif; GET challenge dan validasi signature existing dipertahankan. Tidak otomatis menghubungkan webhook nyata ke business flow. Tidak ada template approval, real customer mapping atau production sending yang diklaim telah diuji.

## Bukti kontrak dan keterbatasan

Referensi primer yang dibaca pada pekerjaan ini:

- [Meta official Postman collection](https://www.postman.com/meta/whatsapp-business-platform/overview).
- [Send Text Message](https://www.postman.com/meta/whatsapp-business-platform/request/8gvd47s/send-text-message): bentuk endpoint version/phone-number/messages.
- [Meta Webhooks collection](https://www.postman.com/meta/whatsapp-business-platform/folder/lboq68h/webhooks): subscription/callback foundation.
- [Meta-hosted interactive examples](https://whatsapp.github.io/WhatsApp-Nodejs-SDK/api-reference/messages/interactive/): reply buttons; SDK tersebut berstatus archived, bukan library baru yang dipasang.

Direct developers.facebook.com docs tidak dapat diambil oleh tool pada sesi ini. Tidak ada permintaan ke endpoint Graph API/Ruijie/payment; browsing hanya halaman dokumentasi publik. Exact active API version, current webhook schema/version entitlements, error classification, customer service window/templates, messaging/rate policies dan delivery guarantees tetap harus divalidasi pada akun/operator yang sah sebelum rollout. Fixture adalah bukti kompatibilitas offline, bukan sertifikasi vendor.

## Pemisahan lingkungan

| Komponen | Offline | Sandbox/LIVE |
| --- | --- | --- |
| WhatsApp | MockTransport / fake Cloud HTTP, test-* identities | Real sender hard-disabled |
| DOKU | Signed local simulator | Credential/entitlement produk tetap diperlukan |
| Midtrans | Existing Sandbox + mocks | Production tidak diaktifkan; tidak ada charge saat tes |
| Ruijie | Existing mock, read-only fixtures dan gates | LIVE socket blocked; mutasi tetap disabled |
| Admin ops | Local Basic + tambahan operator capability untuk mutasi MOCK | Bukan izin production atau LIVE permit |

`.env.example` existing tetap placeholder. Flag simulator/Meta test saja tidak mengaktifkan LIVE. Jangan meletakkan secret pada frontend, response, dokumentasi atau repository. `140GB/190GB` tetap mock_only dengan profil cloud belum terverifikasi.

## Release gate dan tindakan operator minimum

1. Review hasil offline dan backup/key custody lokal. Jangan menjalankan cleanup test pada schema operasional.
2. Validasi identitas/role operator dan kebijakan delivery/privacy/retention. Shared read-only Basic + kapabilitas lokal bukan desain production identity end-to-end.
3. Meta: kepemilikan WABA/phone ID, versi/permission, app subscription, secret custody, approved templates/customer window, status/error contracts, webhook HTTPS dan delivery reconciliation. Perlu implementasi/approval produksi terpisah sebelum real sender bisa aktif.
4. Payment: sandbox merchant/channel sah, credential terpisah, signed server-side verification dan reconciliation. Tidak memerlukan akun Midtrans baru bila Sandbox existing sah. QRIS merchant DOKU tetap bergantung approval produk yang tepat.
5. Ruijie: credential **RECEIVED_NOT_LIVE_VALIDATED**, kasus CS261024-0020/0021. Jangan mengajukan ulang credential. Konfirmasi bukti entitlement, operasi tenant/network/devices/clients, scope, token/expiry/refresh, pagination/units dan arti batas vendor 50 concurrent requests/second, 5,000/day, serta restriction 24 jam. Tidak mengarang quota/reset semantics.
6. Hanya setelah bukti vendor dan otorisasi operator spesifik tersedia: review release, staging fake-only, database runtime privileges, secret management, observability dan rollback. Tidak ada GO LIVE otomatis dari hasil mock.

## Operasi lokal, rollback, dan troubleshooting

Panduan [DEVELOPMENT.md](DEVELOPMENT.md) dan [M5](M5_VOUCHER_OPERATIONS.md) memakai launcher existing dan test runner terisolasi. `/health`, `/packages`, readiness/admin views existing tetap diagnostik utama. Jangan menambahkan log body webhook, kode voucher atau Authorization.

Untuk rollback lokal: hentikan proses, nonaktifkan simulator/test webhook, kembalikan source melalui mekanisme versioning operator; jangan drop data atau reset voucher. Tidak ada migrasi baru pada delta M4-M6 ini. Simpan database dan key enkripsi bersama backup sesuai kebijakan yang disetujui; mengembalikan source tidak membatalkan pembayaran/order yang sudah tercatat. Hasil ambigu diperiksa manual, bukan mengulang POST provider.

429 -> tunggu cooldown; 401/404 sesi -> periksa kapabilitas/expiry/ownership; 409 -> key berkonflik/terminal/limit; 503 -> config/provider/audit tidak tersedia, baca event aman. Jangan mengubah PAID secara manual atau mengganti paket/kode sebagai solusi delivery gagal.

Tes aktual dan blocker ada di [laporan gabungan](M4_M5_M6_FINAL_ENGINEERING_REPORT.md).
