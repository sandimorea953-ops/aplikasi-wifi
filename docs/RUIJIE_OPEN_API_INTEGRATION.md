# Milestone 13 - Ruijie Cloud Open API foundation

## 1. API Reference Version dan bukti audit

Sumber utama: file pengguna `C:/Users/CYBORG/Downloads/Ruijie Cloud Document Center.html`, judul **Ruijie Cloud API Reference Manual V2.0.3**, update **2026-05-27**. File aktual bernama tanpa `(3)` dan ditemukan di Downloads. Isi HTML yang tersimpan memuat dokumen ter-render; teks memiliki beberapa pengulangan dan contoh yang tidak konsisten. Instruksi operasional berasal dari permintaan milestone pengguna, bukan konten HTML.

URL resmi: https://cloud.ruijienetworks.com/help/#/ArticleList?id=7e875942927f4e3fb3e5736c8502c03c . Akses browser teks hanya mengembalikan aplikasi yang membutuhkan JavaScript; audit field dilakukan terhadap HTML lokal. Tidak mengambil network traffic browser/private endpoint. Contoh token, kode voucher, email dan identitas tenant dokumen tidak disalin ke fixture/config.

**DOCUMENTED bukan VERIFIED_READ_ONLY atau VERIFIED_PRODUCTION. Tidak ada koneksi live, termasuk GET/token acquisition.** Semua transport HTTP yang tersedia menerima `httpx.MockTransport` saja. Flag tidak menciptakan persetujuan atau mengaktifkan socket transport. Milestone berakhir pada MOCK/DRY_RUN.

## 2. Endpoint Matrix

| Bagian manual | Method dan path | Parameter/envelope | Implementasi |
|---|---|---|---|
|2.1.1|POST `/service/api/oauth20/client/access_token`|Query `token` merupakan marker protokol tetap pada dokumen; JSON `appid`, `secret`; respons `code`, `msg`, `accessToken`|Token manager diuji fake; live hard-disabled|
|2.1.2|GET `/service/api/token/refresh`|Query appid/secret/access_token; respons accessToken|DOCUMENTED, tidak diimplementasikan karena menaruh seluruh credential dalam URL; cache menggunakan reacquisition2.1.1|
|2.1.3|GET `/service/api/org/account/info`|access_token; contoh defaultTenant/accountId|Reader pemeriksaan kandidat tenant fake; arti defaultTenant vs tenant aktif harus dikonfirmasi|
|2.2.1|GET `/service/api/group/single/tree`|access_token, depth=BUILDING; groups, groupId/name/timezone/type/subGroups|NetworkGroupReader, rekursif, fake|
|2.3.1|POST `/service/api/open/auth/voucher/create/{groupId}`|access_token; JSON quantity1..500, profile string, userGroupId int; voucherData.code/count/list|Simulator fixture; creator production hard-disabled|
|2.3.2|POST `/service/api/open/auth/voucher/customerCreate/{groupId}/{code}`|Path code; JSON groupId/profile/userGroupId; format xxxx-xxxx atau xxxx-xxxx-xxxx|DOCUMENTED, tidak dibuat adapter; bukan default dan raw code dalam URL berisiko|
|2.3.3|GET `/service/api/open/auth/voucher/getList/{groupId}`|access_token, start offset0, pageSize1..200; voucherData.code/count/list|VoucherReader dengan batas halaman/deduplikasi UUID|
|2.5.1|POST `/logbizagent/logbiz/api/sta/sta_users`|JSON groupId/pageSize/pageIndex/staType=currentUser atau onofflineUserHistory; mac/ssid/sn opsional|DOCUMENTED, tidak dikirim; POST tetap diblokir meskipun semantiknya pembacaan|
|2.7.1|GET `/service/api/intl/usergroup/list/{groupId}`|pageIndex dijelaskan sebagai offset, pageSize; data/count/maxAllowNum|UserGroupReader fake; perbedaan nama placeholder group_Id/groupId tidak mengubah path|
|3.0 Client Information|GET `/service/api/open/v1/dev/user/current-user`|group_id array[string], page_index array[string], page_size number; list/totalCount|SessionReader hanya client presence, bukan sesi voucher terverifikasi|

Endpoint resmi **Kick Offline, disconnect authenticated voucher, remove stale session, unbind voucher MAC tanpa reset tidak ditemukan** dalam dokumen ini: NOT DOCUMENTED. Kata UNBIND yang ditemukan berada pada status binding identitas akun cloud (phone/email/wechat), bukan operasi MAC voucher. Ada API account/reset pada2.4.4; bukan session recovery voucher dan tidak digunakan. Jangan menebak dukungan berdasarkan tombol dashboard Ruijie.

Tidak ada API reset, customized-create, account-create/update/delete, konfigurasi Wi-Fi/gateway, atau histori POST yang diaktifkan oleh client ini. GET path reader menggunakan allowlist dan group8141116; perubahan group tidak boleh dilakukan sebelum verifikasi ulang.

## 3. Authentication Flow

`RuijieTokenManager` terpisah dari reader. SecretStr untuk appid/secret/marker/accessToken; cache hanya memori proses, tidak diserialisasi. Lock thread mengendalikan akuisisi bersamaan; monotonic expiry dengan margin30detik. Manual menyebut masa token default30hari tanpa expiry field pada contoh. TTL lokal konservatif3600detik, dapat dibatasi60..2592000detik. Ini waktu cache lokal, bukan jaminan TTL tenant.

Token manager menggunakan2.1.1, tidak memakai user credentials/login API dan tidak memakai contoh accessToken dokumen. Nilai marker tetap pada2.1.1 harus diverifikasi dari dokumen resmi sebelum rencana live; `.env.example` tetap kosong. Marker fixture jelas sintetis dan bukan marker wire production. Jika HTTP401, GET menginvalidasi token lama dan mengakuisisi ulang satu kali. Kode API nonzero tidak diasumsikan expired: gagal tertutup sampai kode resmi tenant terkonfirmasi.

## 4. BiConnect Network Group dan gateway

Ekspektasi: cloud Asia `https://cloud-as.ruijienetworks.com`, network BiConnect, groupId8141116, timezone Asia/Jakarta, gateway Reyee EG310GH-P-E. Tenant ID belum diberikan/terverifikasi. Reader fixture memeriksa tree dan kandidat defaultTenant; ini bukan bukti hak akses tenant sebenarnya. Gateway dan firmware selalu UNKNOWN, bukan disimpulkan dari config. Tidak ada konfigurasi gateway yang dibaca live/diubah.

## 5. User Group Mapping

| Paket | Harga IDR | MB | Menit | userGroupId | authProfileId live |
|---|---:|---:|---:|---:|---|
|30HARI_80GB|100000|81920|43200|430305|UNKNOWN|
|14HARI_50GB|65000|51200|20160|430316|UNKNOWN|
|7HARI_25GB|40000|25600|10080|430317|UNKNOWN|
|3HARI_12GB|22000|12288|4320|484370|UNKNOWN|
|1HARI_5GB|11000|5120|1440|436676|UNKNOWN|
|8JAM_2GB|6000|2048|480|430324|UNKNOWN|

Semua tetap5Mbps dan maksimum1perangkat pada katalog BiConnect. Keenam userGroupId cocok dengan katalog lokal; belum dikonfirmasi pada cloud. authProfileId fixture dihasilkan dari namespace fixture, tidak dianggap mapping live dan tidak ditampilkan sebagai profil tenant. groupId, userGroupId dan authProfileId adalah identitas terpisah.

Prosedur pemetaan: konfirmasi tenant/network dahulu; baca seluruh halaman2.7.1; cocokkan id/userGroupName dengan paket; simpan authProfileId persis dari tenant, tanpa menggantinya dengan userGroupId; cocokkan seluruh entitlement dan izin sebelum approval. Tidak cukup hanya mencocokkan nama.

Manual mendeskripsikan quota usergroup dalam MB, sedangkan contoh memakai float. Normalisasi memakai Decimal, bukan float sebagai harga. Unit timePeriod/usedTime tidak didefinisikan cukup jelas pada tabel usergroup; contoh voucher timePeriod10080/1440 mendukung hipotesis menit, bukan bukti final untuk semua endpoint. Bandwidth5120 pada contoh tidak menetapkan kbps vs Ki-units. noOfDevice dideskripsikan ambigu sebagai current user number; jangan otomatis menyamakannya dengan maxClients/limitClients. Rate/duration/device semantics memerlukan konfirmasi support. Tidak ada konversi bandwidth/durasi diam-diam.

## 6. Voucher Inventory Mapping dan reconciliation

`ruijie_reconciliation` hanya mengembalikan temuan, action NONE, writes0, automatic_import=false. Tidak ada INSERT/UPDATE maupun ledger event buatan untuk dry-run.

Klasifikasi: NEW_UNVERIFIED_DO_NOT_IMPORT, IN_USE, EXPIRED, WRONG_USER_GROUP, WRONG_PROFILE, NOT_FOUND hanya pada scan remote lengkap, UNVERIFIED_INCOMPLETE_SCAN, UNVERIFIED_REMOTE_IDENTITY, UNVERIFIED_DO_NOT_IMPORT, LOCAL_NOT_AVAILABLE_DO_NOT_IMPORT, ALREADY_SOLD_NEVER_RESTOCK. UUID duplikat ditolak. REVIEW_CANDIDATE_ONLY masih memerlukan pemeriksaan manusia dan **bukan** perubahan AVAILABLE; perlu scope, profil, unit, expiry masa depan, usage0, clients0, MAC tidakbound, ownership stok dan profil entitlement yang jelas.

Inventory MOCK0008 tidak memiliki remote UUID/tenant/profile mapping terverifikasi. UUID lokal tidak boleh dianggap UUID Ruijie. Readiness memilih hanya id/package/status/allocated_order_id, tanpa code/ciphertext/fingerprint, maksimum500 referensi lokal. Batas scan ditandai, bukan bukti seluruh inventory sudah dibandingkan. Voucher pernah dialokasikan tidak pernah direstock otomatis.

Sebelum importer nyata diperlukan migrasi additive identitas tenant/group/remote UUID dengan unique constraint, profile mapping tervalidasi, kepemilikan stok, dan sumber inventory terpisah. Tidak ada kebutuhan migrasi pada milestone ini; head tetap0008. Locking/ledger/idempotency0008 tetap utuh dan alur pembelian MOCK tidak diganti.

## 7. Response Normalization

- code top-level wajib int0; nested voucherData.code juga0. Pesan server tidak diteruskan mentah.
- voucherData.list dipakai dari contoh resmi. count, UUID, status wajib; missing field lain tetap None/UNKNOWN.
- status1 UNUSED,2 IN_USE,3 EXPIRED; nilai lain UNKNOWN.
- Tabel menyebut codeNo/profileId/expiryTime/limitClients, contoh memakai voucherCode/maxClients serta tidak menyertakan profileId/userGroupId/expiryTime. Model mendukung kedua nama kode dan kedua field client; tidak mengarang field yang hilang atau menebak profil dari packageName.
- Tabel authProfileId menyebut Int, contoh UUID string. Nilai dipertahankan opaque; tidak dipaksa menjadi userGroupId.
- quota/usedQuota/timePeriod/usedTime/currentClients/bindMac bersifat opsional. bindMac boolean flag tidak membuktikan daftar MAC aktual. Tidak ada field session ID atau korelasi voucher UUID yang meyakinkan pada client presence.
- SecretStr, exclude=True dan repr=False menahan kode voucher dari serialization/repr model. Kode remote hanya memori fixture; tidak masuk database, log, CLI atau frontend. Aturan enam karakter MOCK lama tetap dipertahankan; bukan validasi universal kode voucher cloud.

## 8. Token Security dan configuration

Variabel baru semuanya prefix BICONNECT_RUIJIE_OPEN_API_: READONLY_ENABLED=false, APP_ID kosong, SECRET kosong, BOOTSTRAP_MARKER kosong, EXPECTED_TENANT_ID kosong, GROUP_ID8141116, GROUP_NAME BiConnect, REGION Asia/Jakarta, TIMEOUT_SECONDS5, TOKEN_TTL_SECONDS3600. Server key/token/password tidak dikembalikan admin. UI hanya boolean presence credential, tidak nilainya.

HTTP fake dipanggil langsung melalui MockTransport, tidak melewati logging INFO httpx.Client yang mencetak URL query. Error disanitasi, URL/body/exception transport mentah tidak dilog. Region hanya HTTPS host Asia yang disetujui. Redirect/non-2xx gagal; tidak mengikuti host asing. Sebelum live diperlukan audit log sink/reverse proxy/tracing agar access_token query (persyaratan dokumen) selalu direduksi, TLS validation dan pembatasan tenant eksplisit. Tidak memindahkan token ke Authorization header tanpa dukungan dokumentasi.

Seluruh GET live dan token POST tetap dinonaktifkan secara keras. Flag READONLY_ENABLED hanya niat konfigurasi masa depan, bukan izin maupun transport aktif. ProductionProvisioner dan SessionRecoveryProductionDisabled lama tidak diubah. Alias RuijieSessionRecoveryProductionDisabled menunjuk batas lama yang sama.

## 9. Idempotency Strategy

Alur jualan runtime tetap menggunakan order/payment unique constraints, job unique per order/payment, inventory unique allocation/purchase dan ledger transactional dari0008. Reader/dry-run tidak membuat job baru atau menghabiskan stok.

MockGenerateVoucherAdapter memiliki request-key cache **memori simulator saja**, lock concurrency dan konflik payload; bukan jaminan durable atau server-side idempotency Ruijie. POST create dikirim satu kali pada fixture. Timeout/hasil tidak lengkap meninggalkan outcome unknown: request sama tidak dikirim ulang; perlu reconciliation. Daftar fixture dapat menunjukkan voucher sudah dibuat walau POST timeout.

Sebelum create nyata: command/outbox persisten per kebutuhan fulfillment, stable request reference jika didukung, fencing dan state CREATE_OUTCOME_UNKNOWN; lepaskan transaksi inventory sebelum I/O; reconcile UUID/tenant/profile dan korelasi yang disetujui support. Jika korelasi tidak cukup, tahan job untuk admin, bukan repost otomatis. Tidak mengklaim server-side idempotency yang tidak disebut manual. Stok tersedia tidak membutuhkan create; lock/error menunda; stok kosong untuk provider production tetap tertunda karena creator hard-disabled. Ruijie MOCK lama tetap boleh memenuhi simulator sesuai0008.

## 10. API Error Handling

Timeout maksimal15detik (default5). GET dan akuisisi token maksimal2percobaan untuk transport/5xx. Create fixture tidak diretry. HTTP401 refresh satu kali;403 permission denied;429 retry maksimal satu hanya bila Retry-After numerik0..1detik, jika lebih lama/tanggal HTTP segera gagal RATE_LIMITED tanpa menunggu panjang. Batas throughput vendor tidak dinyatakan secara memadai pada bagian yang diaudit: butuh support. Nonzero API code menghasilkan API_REJECTED, schema invalid INCOMPLETE_RESPONSE, duplikasi UUID ditolak. Tidak mencetak msg/body provider.

## 11. Session Recovery Limitations

3.0 memberi MAC/IP/hostname/device/onlineTime/traffic, tetapi tidak mengikat voucher UUID dan session ID secara meyakinkan. Nama perangkat bukan identitas akun/voucher.2.5.1 adalah histori POST; tidak dimasukkan ke mode GET read-only. Kick/unbind/stale-session recovery: NOT DOCUMENTED. Recovery production tetap UNSUPPORTED/disabled, tidak pernah menggunakan account/reset sebagai pengganti. Seluruh recovery MOCK dan perlindungan ownership/quota/time tetap ada.

## 12. Read-only Verification Plan

Milestone terpisah memerlukan persetujuan eksplisit pengguna sebelum mengambil credential maupun mencoba GET/token live. Verifikasi app Open API (bukan login user), host Asia, tenant dan permission; dapatkan scope group8141116; verifikasi gateway/model/firmware read-only; baca seluruh usergroup dan voucher pages secara terbatas dengan redaction. Catat evidence timestamp/hash tanpa kode atau credential. Baru setelah bukti sah beri VERIFIED_READ_ONLY per kemampuan, bukan global. Histori POST tetap butuh tinjauan tersendiri. Saat ini tidak ada implementasi socket transport untuk menjalankan rencana ini.

## 13. Production Activation Checklist

- Persetujuan tertulis akses live dan aktivasi create, credential API resmi, scope minimal serta rotation/secret manager.
- Bukti tenant/network/gateway/firmware/permissions dan enam authProfileId live.
- Kesepakatan unit, format dan field respons; validasi encryption dan delivery policy format voucher cloud.
- Persistent remote UUID identity, ledger source production terpisah, command/outbox durable, recovery untuk unknown POST dan reconciliation manual.
- Tidak ada transaksi DB ditahan saat I/O eksternal; serialisasi keputusan stok dan lease/fencing teruji.
- Audit semua log/tracing/query redaction, timeout/rate/backoff, monitoring dan uji staging yang disetujui.
- Session recovery tetap disabled sampai API resmi preserving accounting tersedia; activation create tidak memberi izin reset/kick/unbind.

## 14. Known Gaps and Support Questions

1. Apakah defaultTenant merupakan tenant aktif untuk seluruh endpoint? Bagaimana scope group dipaksakan dan permission denied dikodekan?
2. Apa enam authProfileId sebenarnya; apakah userGroupId katalog sesuai entitlement voucher tenant ini?
3. Apa satuan timePeriod/usedTime, bandwidth, usedQuota, noOfDevice/maxClients dan arti expiryTime sebelum aktivasi?
4. Mengapa codeNo berbeda dari voucherCode dan field profile/usergroup/expiry hilang pada contoh list? Apakah tersedia identitas/correlation voucher lengkap?
5. API resmi untuk EG310GH-P-E read-session/kick/unbind tanpa reset quota/expiry? Perlu firmware/permission apa?
6. Apakah create mendukung request reference/server idempotency? Bagaimana reconcile hasil POST tidak diketahui dan konsistensi list?
7. Apa quota rate limit, Retry-After, kode expired token dan permission; pagination pageIndex offset vs page number mana yang berlaku pada tenant?
8. Konfirmasi marker token2.1.1 dan keharusan query access_token; apakah ada mekanisme resmi yang mengurangi kebocoran URL?

## Penggunaan lokal dan dashboard

Satu perintah PowerShell dari root, **tidak membaca .env/credential, database atau internet**:

```powershell
backend\.venv\Scripts\python.exe backend\scripts\verify_ruijie_dry_run.py
```

Perintah mencetak metadata readiness dan temuan fixture tanpa kode voucher. Admin: jalankan backend memakai panduan ADMIN_DASHBOARD.md, `npm run dev` dari admin-dashboard, buka http://127.0.0.1:5174 lalu pilih **Ruijie Readiness**. Endpoint baru **GET /admin/ruijie-readiness**, autentikasi admin server-side lama, no-store, tidak ada endpoint write/live probe. Semua label fixture IMPLEMENTED_MOCK, network/tenant/gateway/profil live UNKNOWN, recovery UNSUPPORTED/NOT_DOCUMENTED; VERIFIED_PRODUCTION tidak pernah diklaim.

## Manifest file

Dibuat:

- `backend/app/integrations/ruijie_open_api/__init__.py`
- `backend/app/integrations/ruijie_open_api/client.py`
- `backend/app/integrations/ruijie_open_api/models.py`
- `backend/app/integrations/ruijie_open_api/readers.py`
- `backend/app/integrations/ruijie_open_api/fixtures.py`
- `backend/app/services/ruijie_readiness.py`
- `backend/app/services/ruijie_reconciliation.py`
- `backend/scripts/verify_ruijie_dry_run.py`
- `backend/tests/test_ruijie_open_api.py`
- `docs/RUIJIE_OPEN_API_INTEGRATION.md`

Diubah:

- `backend/app/core/config.py`
- `backend/.env.example`
- `backend/app/api/admin.py`
- `backend/tests/test_admin.py`
- `admin-dashboard/src/App.tsx`
- `admin-dashboard/tests/admin.spec.ts`
- `docs/DEVELOPMENT.md`
- `docs/ADMIN_DASHBOARD.md`
- `docs/RUIJIE_PROVISIONING.md`
- `docs/INVENTORY_RELIABILITY.md`

Tidak ada perubahan source Midtrans, DOKU, allocator/ledger0008, recovery MOCK, website publik, UI WhatsApp, harga paket maupun konfigurasi gateway. Template DSN dokumentasi/.env.example memakai placeholder eksplisit, bukan password yang dapat dipakai.

Jika backend versi lama masih berjalan pada port8000, hentikan melalui terminal pemiliknya lalu jalankan ulang launcher admin lokal; jangan menjalankan dua backend pada port yang sama. Tidak ada proses pengguna yang dihentikan otomatis pada milestone ini.

Tambahan pertanyaan support: apakah token baru untuk app yang sama membatalkan token proses lain? Cache/lock saat ini hanya per proses; sebelum multiworker diperlukan kebijakan token dan koordinasi lintas proses yang terverifikasi.

## Hasil verifikasi aktual - 26 Oktober 2026

- Backend regression lengkap: **280 lulus, 0 gagal, 0 skipped** pada SQLite dan PostgreSQL nyata dalam schema uji terisolasi. Termasuk250 tes lama,28 tes Open API baru dan2 tes endpoint readiness SQLite/PostgreSQL. Midtrans, DOKU, inventory/ledger/concurrency, Ruijie MOCK, bot dan Session Recovery MOCK tetap lulus.
- Dashboard: typecheck, ESLint, production build, audit bundle lulus; **4 unit test + 42 browser test** lulus pada desktop/tablet/mobile. Tes browser memakai fixture DEMO berlabel, bukan API Ruijie live.
- WhatsApp Simulator tanpa perubahan source: **3 unit + 20 browser** lulus menggunakan backend PostgreSQL terisolasi dan transport MOCK. Tidak mengirim WhatsApp nyata.
- Dry-run CLI berhasil: enam profil, live_transport=false, production_create=false, writes0; tidak membuka database atau membaca local .env.
- Smoke projection terhadap PostgreSQL development aktual menggunakan transaksi REPEATABLE READ, READ ONLY: berhasil membaca metadata inventory, head0008; jumlah baris enam tabel orders/payments/mock_hotspot_vouchers/voucher_inventory_mock/inventory_ledger/mock_provisioning_requests tetap sama. Tidak membaca kolom kode/password/ciphertext/fingerprint.
- Audit pola credential pada20 file source/config example/dokumentasi serta bundle admin lulus. Placeholder eksplisit dikecualikan sebagai placeholder, bukan credential. Fixture memakai nilai sintetis berlabel; token/kode dihasilkan in-memory, tidak ditampilkan CLI/frontend.
- Tidak ada migrasi baru, perubahan transaksi lama, koneksi tenant Ruijie (GET maupun POST), voucher nyata, reset/kick/unbind, perubahan gateway, pembayaran nyata, WhatsApp nyata, push atau deployment.
- Website publik tidak diubah atau diuji ulang karena tidak terkait. Peringatan deprecation httpx/TestClient yang sudah ada muncul pada pengujian namun tidak menyebabkan kegagalan.


## Milestone 13.1 - Delapan paket dan monitoring voucher

Panduan terkini: [MULTI_DEVICE_MONITORING.md](MULTI_DEVICE_MONITORING.md). Dua paket multi-HP hanya MOCK dengan ID cloud belum diketahui; migrasi0009/0010. Monitoring IP/MAC hanya admin terautentikasi, fixture berlabel dan tanpa polling/persistensi tracking; korelasi Ruijie live belum terbukti.


## M3A - offline transport readiness

The legacy mock-only client remains intact. New read_only_policy.py, http_transport.py, read_only_client.py and network_readers.py prepare an isolated GET-only data channel and token-only authentication channel. Account metadata and client history remain BLOCKED. No live call or credential validation occurred. See [architecture, evidence, configuration and activation checklist](RUIJIE_READ_ONLY_READINESS.md).
