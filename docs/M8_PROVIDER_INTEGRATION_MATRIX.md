# M8 - Provider integration matrix

Tanggal audit: 28 Oktober 2026. Tidak ada operational provider API call, token request, charge, template submission atau real message. Browsing hanya dokumentasi publik; manual Ruijie lokal dan kode existing dipakai sebagai evidence.

| Provider/capability | Lokal/kontrak | External state | Capability yang diblokir |
| --- | --- | --- | --- |
| DOKU local simulator | Signed notification, amount/reference checks, replay, atomic fulfillment, cancellation/failure/reconciliation | VERIFIED LOCALLY via tests | Bukan pembayaran merchant nyata |
| DOKU Checkout Sandbox | Request/signature foundation existing, non-SNAP | Access flag false; ClientID/SecretKey lokal tidak tersedia | Sandbox server validation dan QRIS merchant entitlement |
| DOKU QRIS SNAP | Struktur produk terpisah, disabled/fail-closed | Access flag false; credential lokal tidak lengkap | Token/SNAP request, QRIS channel |
| Midtrans Sandbox QRIS | Existing Sandbox-only adapter, stable identifiers, signature/status verification, mocks | Enabled false, ServerKey lokal tidak tersedia | Bounded Sandbox network test tidak dijalankan |
| Payment Production | Tidak diaktifkan | BLOCKED | Charges/refund/merchant rollout |
| Meta fake Cloud | GET verification, signature/dedup, text/interactive/template-button, template send/status, opt-in/out | VERIFIED LOCALLY; Meta test flag false/secret belum tersedia pada config utama | Real WABA/phone/token/subscription dan outbound |
| Ruijie read-only | Saved manual, reader normalization, GET allowlist, plan-first gate, cache/RBAC/shared audit | Credentials received per evidence lama, NOT_LIVE_VALIDATED; modeMOCK | Token, LIVE read smoke dan semua mutasi |
| Ruijie provisioning/session management | Mock adapters existing | BLOCKED | Create/reset/kick/unbind/config |

## Credential/config names existing (tanpa nilai)

- Payment: `BICONNECT_MIDTRANS_ENABLED`, `BICONNECT_MIDTRANS_MODE`, `BICONNECT_MIDTRANS_SERVER_KEY`, `BICONNECT_MIDTRANS_TIMEOUT_SECONDS`.
- DOKU: `BICONNECT_DOKU_MOCK_ENABLED`, `BICONNECT_DOKU_MOCK_WEBHOOK_SECRET`; `BICONNECT_DOKU_CHECKOUT_CLIENT_ID`, `BICONNECT_DOKU_CHECKOUT_SECRET_KEY`, `BICONNECT_DOKU_CHECKOUT_ACCESS_CONFIRMED`; `BICONNECT_DOKU_SNAP_CLIENT_ID`, `BICONNECT_DOKU_SNAP_CLIENT_SECRET`, `BICONNECT_DOKU_SNAP_PRIVATE_KEY`, `BICONNECT_DOKU_SNAP_MERCHANT_ID`, `BICONNECT_DOKU_SNAP_ACCESS_CONFIRMED`.
- Meta existing test receiver: `BICONNECT_META_WEBHOOK_TEST_ENABLED`, `BICONNECT_META_APP_SECRET`, `BICONNECT_META_VERIFY_TOKEN`. Tidak ada runtime loader token produksi/WABA/PhoneID yang diaktifkan. Jangan mengarang env variable yang seolah-olah sudah mengaktifkan real sender.
- Ruijie: `BICONNECT_RUIJIE_OPEN_API_APP_ID`, `BICONNECT_RUIJIE_OPEN_API_SECRET`, `BICONNECT_RUIJIE_OPEN_API_EXPECTED_TENANT_ID`, `BICONNECT_RUIJIE_OPEN_API_GROUP_ID`, `BICONNECT_RUIJIE_OPEN_API_TRANSPORT_MODE`, `BICONNECT_RUIJIE_OPEN_API_APPROVAL_REFERENCE`. Flag/reference saja tidak menerbitkan permit LIVE.
- Local security: `BICONNECT_DATABASE_URL`, `BICONNECT_ORDER_API_KEY`, `BICONNECT_BOT_SIMULATOR_KEY`, `BICONNECT_BOT_ENCRYPTION_KEY`, `BICONNECT_BOT_OWNERSHIP_SECRET`, `BICONNECT_RUIJIE_MOCK_ENCRYPTION_KEY`, `BICONNECT_ADMIN_USERNAME`, `BICONNECT_ADMIN_PASSWORD_HASH`.

## Payment contract audit

[Midtrans QRIS reference](https://docs.midtrans.com/reference/qris) mendokumentasikan Sandbox charge path dan payment_type qris dengan transaction_details/order_id/gross_amount serta response/status QRIS. Existing adapter memakai Sandbox host tetap dan reconciliation setelah hasil POST ambigu; API/status dari provider divalidasi, capture bukan bukti QRIS settlement. Status refund/chargeback tidak diproses sebagai sukses: unsupported/terminal contradiction memerlukan reconciliation. Tidak ada fitur auto-refund yang diklaim tersedia.

[DOKU Checkout integration](https://developers.doku.com/accept-payments/doku-checkout/integration-guide) memerlukan produk/credential Sandbox yang sesuai. Checkout bukan Direct QRIS SNAP; signature antarproduk tidak dipertukarkan. DOKU mock SUCCESS bukan bukti Midtrans/DOKU merchant settlement. Harga selalu snapshot backend dan simulasi bukan pendapatan nyata. Tidak ada credential/approval lokal yang memenuhi syarat bounded real Sandbox validation pada sesi ini; tidak membuat transaksi untuk mencoba menebak akses.

## Meta template dan submission runbook (DRAFT ONLY)

`deploy/meta_template_drafts.json` berisi dua definisi operator, **bukan request API siap-submit**:

1. `biconnect_voucher_expiry_notice_24h`: nonpromotional notice; kandidat utility, tetap review Meta.
2. `biconnect_voucher_expiry_24h`: ajakan beli kode cadangan + BUY/NOT_NOW; kandidat marketing. Tidak dipaksakan utility.

[Messaging Policy](https://whatsappbusiness.com/policy/) mensyaratkan consent/opt-out dan approved template untuk business initiation/di luar service window24jam. [Pricing](https://whatsappbusiness.com/products/platform-pricing/) memisahkan market/category dan delivered message; tidak mengarang tarif. Existing `mock_*` names bukan template approved.

Setelah persetujuan operator untuk submission: pilih business/WABA yang benar di WhatsApp Manager -> Message templates -> Create; isi nama, bahasa Indonesia, candidate category sesuai isi; salin BODY dengan variable package dan expiry WIB, tanpa code/password; tambahkan dua quick-reply hanya untuk offer; review consent dan sample sintetis; submit setelah approval operator; catat template ID, language, category yang ditetapkan vendor, status, tanggal dan evidence. Jika menu/permission akun berbeda, gunakan dokumentasi resmi yang berlaku untuk akun tersebut; jangan bypass approval. Tidak ada langkah tersebut dijalankan otomatis.

Sebelum LIVE diperlukan: ownership WABA/phone ID, display name/business verification, system-user token lifecycle/permissions, verify token/app secret custody, HTTPS callback/subscription, supported API version, template status, messaging limits/cost, opt-in records dan opt-out enforcement. Dynamic reply payload tetap HMAC context owner+expiry, bukan label tombol. Signature/input/status fixture lolos tidak membuktikan real subscription.

## Ruijie semantic gaps dan pertanyaan yang tepat

Rujuk packet existing `RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md`, kasus CS261024-0020/0021; jangan mengulang permohonan credential. Saved V2.0.3 mendokumentasikan voucher GET `/service/api/open/auth/voucher/getList/{groupId}` dan nested `voucherData.code/list/count`. Existing UUID/status/profile/quota/time fields tetap dipisahkan dari code SecretStr yang dikecualikan. Current clients bukan voucher ownership/usage evidence.

Vendor harus mengonfirmasi: tenant/group permission, paging start/pageSize/count/partial, quota vs usedQuota units termasuk zero/unlimited, activation trigger EG310GH-P-E, expiryTime format/timezone/unit, status lifecycle, usedTime/timePeriod semantics, current/max client limits/profile compatibility, CPU/memory/flow/port/PoE/history/app-stat exact schemas/methods, token/refresh/expiry, quota accounting/reset/429/24h restriction. Informasi50requests/second dan5.000/day tetap vendor-stated evidence lama, bukan hasil live verification. No broad POST history query ditambahkan. Kick/unbind tidak dianggap tersedia hanya karena management API lain terdokumentasi.
