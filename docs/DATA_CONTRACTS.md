# Admin Real Data Integration - Milestone 2

> CURRENT VENDOR EVIDENCE CORRECTION: APPID and SECRET KEY are reported received under CS261024-0020 (2026-10-24), CREDENTIALS_RECEIVED_NOT_LIVE_VALIDATED. Reported vendor wording: "50 concurrent requests per second", 5,000/day and a 24-hour restriction on reaching the daily limit. These are VENDOR_STATED via USER_REPORTED_EVIDENCE, not live measurements. CS261024-0021 provides only the reported EG310-family/manual statement. Specific scope, role, token contract and October 26 voucher/kick/unbind answers remain pending. Earlier absence-of-information notes are historical, not current issuance status. See [current evidence and plan](RUIJIE_EXTERNAL_AUTHORIZATION_PACKET.md#14-vendor-evidence-reconciliation-and-next-technical-handoff-current). LIVE remains BLOCKED.


## Status dan batas

Kontrak diperkuat pada27Oktober2026. Tidak ada live transport, aktivasi Ruijie, provisioning/reset/kick/unbind, perubahan Midtrans, deployment atau migrasi baru. Database operasional tetap pada migrasi sebelumnya; tes integrasi memakai schema uji terisolasi dan migrasi yang sudah ada, bukan meng-upgrade database operasional.

Audit awal menelusuri App/UI/devices/api/types, endpoint admin, service monitoring dan database projections, model/reader Ruijie, fixture fallback, serta tes yang sudah ada. Temuan utama: DTO perangkat hanya MOCK, count gagal bisa tersisa parsial, timestamp projection dipakai seolah observasi, field client/pagination hilang, serta TypeScript hanya melakukan assertion. Seluruhnya ditangani pada batas kontrak; tidak mengubah alur pembayaran, inventory fulfillment maupun recovery.

## Sumber data dan verifikasi

Enum DataSource: **MOCK**, **DATABASE**, **RUIJIE_READ_ONLY**. DATABASE menjelaskan asal penyimpanan, bukan bukti Production maupun bukti Ruijie aktif.

VerificationStatus terpisah: VERIFIED, UNVERIFIED, ASSOCIATION_UNVERIFIED, UNKNOWN. HTTP200 bukan bukti verifikasi. VERIFIED memerlukan evidence. Pada monitoring saat ini evidence yang diterima hanya MOCK_EXPLICIT_VOUCHER_LINK untuk UUID voucher yang cocok dan sourceMOCK; ini bukan bukti LIVE.

- Monitoring utama sourceMOCK, identity_sourceDATABASE, entitlement_sourceDATABASE. modeMOCK dan live_verifiedfalse bersifat literal pada response model.
- Proyeksi order/payment/voucher/inventory/job/delivery/recovery memakai sourceDATABASE dengan verifikasi provenance UNVERIFIED. Field bisnis payment.verified tetap memiliki makna verifikasi pembayaran tersimpan; tidak diubah menjadi verifikasi sumber Ruijie.
- Readiness sourceMOCK, karena menjalankan fixture; comparison inventory tetap membaca metadata database dan tidak mengimpor apa pun.
- me/settings adalah kontrak autentikasi/konfigurasi, packages adalah katalog aplikasi; tidak diberi label DATABASE palsu. Ketiganya tetap typed.
- Enum RUIJIE_READ_ONLY disiapkan pada common contract, tetapi tidak ada producer/route aktif yang mengizinkannya pada milestone ini. Frontend menolak klaim sumber tersebut, bukan mengganti respons menjadi MOCK.

## Kontrak backend

`app/domain/data_contracts.py`: Provenance, DataSource, VerificationStatus, Freshness dan Pagination/Completeness.

| Field | Semantik |
|---|---|
|source|Asal data, bukan lingkungan production|
|verification_status / evidence|Status bukti terpisah dari HTTP dan status pembayaran|
|observed_at|Waktu sumber benar-benar diamati; null jika tidak diberikan|
|fetched_at|Waktu backend mengambil/membentuk proyeksi, tidak menggantikan observed_at|
|freshness_status|FRESH, STALE, UNKNOWN; dihitung dari observed_at terhadap fetched_at|
|tenant_id / network_id|Identitas yang tersedia dari sumber; null bila belum diketahui, bukan diisi dari target konfigurasi|
|collection_status|COMPLETE, PARTIAL, UNKNOWN; scope harus dibaca sesuai collection|

Freshness default120detik: observation yang lebih lama menjadi STALE, observation kosong menjadi UNKNOWN, timestamp masa depan melebihi toleransi5detik juga UNKNOWN. Timestamp observasi/pengambilan wajib timezone-aware. TTL ini aturan kontrak tampilan saat ini, bukan jaminan cadence atau TTL Ruijie.

`app/domain/admin_contracts.py`: response model untuk seluruh GET admin aktif: me/settings, overview, orders/detail, payments, vouchers, packages (InternetPackage), inventory/ledger, provisioning/delivery, recovery, readiness dan devices. Model proyeksi bisnis memakai field allowlist; envelope metadata ditambahkan tanpa mengganti URL.

### Monitoring v2

Endpoint tetap GET /admin/vouchers/{voucher_id}/devices?mode=MOCK. Contract_version='2'. DeviceSnapshot berada pada service monitoring yang sudah ada.

Identitas: voucher_id internal, account_id/remote_voucher_uuid/remote_account_uuid/profile_id nullable. Tidak menebak remote UUID dari UUID lokal, hostname atau IP.

Counter: online_count, bound_device_count, max_device_count, network_client_count dan unverified_client_count terpisah. Unknown=null, bukan0. Alias lama bound_client_count dan max_devices tetap tersedia. Data partial tidak dapat mengklaim jumlah seluruh jaringan/perangkat online voucher. returned_count menunjukkan baris yang diterima; total_count hanya diisi bila collection lengkap pada fixture monitoring.

Accounting: quota_total_mb, quota_used_mb, quota_remaining_mb nullable; quota_unit/accounting_unit MB atau UNKNOWN; duration_minutes nullable, duration_unit MINUTES atau UNKNOWN. Unit unknown tidak diubah menjadi konversi numerik. Counter kuota yang diketahui diperiksa konsistensinya. Kapasitas yang tidak diketahui tetap null. Nilai entitlement database yang diketahui tetap tersedia meskipun telemetry gagal.

Perangkat: client_id opaque khusus identitas fixture (bukan remote UUID atau bukti kepemilikan), IP tervalidasi, MAC sudah disamarkan di backend, hostname/gateway opsional, status ONLINE/OFFLINE/UNKNOWN, last_seen nullable. IP dan masked MAC tidak dijadikan kunci korelasi. Duplicate raw client identity ditolak sebelum projection. Kode/password/token tidak dimuat atau diserialisasi.

Default fixture tetap simulasi eksplisit, tetapi tidak menghasilkan timestamp pengamatan/last_seen palsu dari datetime.now. fetched_at/updated_at hanya waktu proyeksi. Fixture yang secara eksplisit menyediakan observed_at dapat diuji freshness-nya. Fixture accounting tanpa unit terverifikasi tidak menghasilkan used/remaining.

Jika pembacaan/parsing/accounting gagal, seluruh telemetry attempt dibuang: semua count telemetry/accounting null, devices kosong, association unverified, availabilityUNAVAILABLE dan collectionUNKNOWN. Tidak ada hasil parsial tertinggal atau fallback ke fixture lain. Identitas/entitlement lokal yang sudah dibaca tetap dipertahankan sebagai metadata DATABASE.

## Normalisasi Ruijie

ClientPresence mempertahankan field terdokumentasi ip, userName (client hostname, bukan akun), deviceName, updateTime, onlineTime, activeSec, mac dan linkedDevice. Field tidak tersedia nullable. updateTime fixture terdokumentasi berupa epoch milliseconds dinormalisasi ke observed_at per-client; halaman tidak mengarang observed_at keseluruhan dari fetched_at. Raw MAC dan linkedDevice tetap excluded dari serialisasi model umum.

RuijieSessionReader.current_page mempertahankan list, totalCount, pagination metadata, sumberMOCK dan verifikasiASSOCIATION_UNVERIFIED. totalCount hilang tetap null/UNKNOWN, bukan0. Duplikasi client identity ditolak. Scope network dibatasi ke8141116 yang disetujui. Tidak menyimpulkan client yang tidak muncul pada satu halaman sebagai offline.

UserGroupReader.collection_page menyediakan metadata; method page lama tetap mengembalikan tuple(groups,total). VoucherPage menambahkan pagination tanpa menghapus count/items; reader all lama tetap fail-closed bila scan tidak selesai. SessionReader.current lama tetap tuple; current_page adalah consumer yang membutuhkan metadata kelengkapan.

noOfDevice, maxClients dan limitClients dipertahankan sebagai field berbeda. Review candidate reconciliation kini memerlukan device_limit_semantics_verified dan device_limit_field yang dipilih eksplisit, bukan operasi OR otomatis antara kedua field. Ini tetap dry-run, tidak mengaktifkan import atau provisioning.

## TypeScript dan runtime validation

`types.ts` menyediakan DataSource, VerificationStatus, FreshnessStatus, Completeness, Provenance, DatabaseProvenance, DeviceSnapshot dan VoucherDevice. Metadata legacy pada database projections bersifat opsional; jika belum dikirim, UI menunjukkan asal belum tersedia, bukan mengarang sumber.

`contracts.ts` memvalidasi unknown JSON sebelum `api.get<T>` menyerahkan data ke consumer. Tidak menambah dependensi. Memeriksa objek/array, primitive, required-nullable field, UUID, IP, masked MAC, timestamp, enum, count, duplikasi opaque identity, kesesuaian source endpoint, bukti relasi, unit dan freshness. Payload invalid menghasilkan ContractError generik tanpa mencetak payload/secret.

Monitoring v2 strict: raw MAC ditolak; response LIVE pada route MOCK atau klaim live_verifiedtrue ditolak. ASSOCIATION_UNVERIFIED tidak dapat membawa daftar perangkat terverifikasi. Collection partial/unknown tidak dapat membawa total keseluruhan. Unknown unit tidak ditampilkan sebagai angka hasil konversi. No fallback fixture ketika fetch/validation gagal.

Legacy responses pada endpoint database tetap divalidasi bentuk bisnisnya sesuai consumer tanpa mengarang provenance yang belum ada. Catalog/config tetap berbeda dari telemetry. Field baru canonical diterima secara additive; tidak mengubah enum source menjadi Production berdasarkan namespace record.

UI mempertahankan modal responsif, masking MAC, refresh manual tanpa polling, pemisahan online/binding/kapasitas. Menampilkan Simulasi untuk MOCK, asal database tanpa klaim Production, stale secara eksplisit, dan Belum tersedia untuk unknown. Fetched dan observed diberi label terpisah. Metadata live yang tidak diizinkan tidak memperoleh badge Ruijie aktif.

## Kompatibilitas dan keamanan

URL admin dan field bisnis lama tetap. bound_client_count/max_devices/updated_at/mode dipertahankan; source lama yang deskriptif tersedia sebagai legacy_source. updated_at tidak lagi digunakan UI sebagai observation time. MAC menjadi masked pada wire sesuai tujuan keamanan; consumer internal maskMac menerima bentuk masked maupun raw untuk kompatibilitas helper, tetapi validator wire v2 hanya mengizinkan masked.

Basic admin server-side, loopback development, HTTPS production, explicit CORS dan no-store tetap berlaku. Tidak ada credential baru atau perubahan .env privat. HTTP transport tetap MockTransport-only, production creator/recovery disabled, query-token tidak dikirim ke browser, dan flag konfigurasi tidak dapat mengaktifkan live transport. Tidak ada perubahan Midtrans.

Tidak ada migrasi baru: kontrak/envelope adalah proyeksi API, bukan perubahan storage. Tidak menambah tracking IP permanen.

## Kesiapan Milestone 3 dan risiko tersisa

Siap untuk review kontrak dan rancangan adapter read-only terpisah. Belum siap menyalakan LIVE dengan perubahan flag. Memerlukan persetujuan eksplisit, credential Open API resmi yang scoped, tenant/network/gateway/firmware terverifikasi, redaction query/log/tracing, transport TLS/rate-limit teruji dan capability contract live yang dipercaya backend/frontend.

Korelasi voucher-client, unit quota/duration/bandwidth, arti batas perangkat dan remote identity mapping masih perlu bukti tenant/support. Pagination lengkap bukan bukti relasi voucher. Metadata keberhasilan HTTP tidak membuat data VERIFIED. Model/reader RUIJIE_READ_ONLY yang nyata perlu wiring terpisah pada milestone berikutnya; saat ini ditolak tertutup.

Cache/token lock masih per proses, identitas remote belum disimpan persisten, dan Basic Auth belum menggantikan kebutuhan auth individu/MFA untuk production. Sebagian blok readiness/checklist tetap berupa metadata audit terkontrol; kontrak telemetry tidak menjadikannya bukti live. Tidak ada implementasi Milestone3 yang dimulai.

## Hasil aktual - 27 Oktober 2026

- **324 backend tests lulus,0 gagal,0 skipped** melalui runner PostgreSQL: SQLite/PostgreSQL schema uji terisolasi, seluruh regresi Midtrans/DOKU/inventory/recovery tetap lulus. Tidak menjalankan migration verifier pada database operasional; tidak ada migration file baru.
- **21 frontend unit tests lulus**, mencakup7 unit sebelumnya dan14 kasus kontrak tambahan.
- **54 browser tests lulus**:45 regresi sebelumnya tetap dipertahankan,9 tambahan pada desktop/mobile/tablet untuk invalid response, LIVE mismatch tanpa fallback, partial/stale/unverified dan null-versus-zero. Viewport320/360/390/1440 pada tes modal tetap lulus.
- Typecheck, ESLint, production build dan bundle audit lulus. Empat artifact teks publik admin diperiksa tanpa membaca credential privat.
- CLI verify_ruijie_dry_run berhasil dengan sourceMOCK, verificationUNKNOWN, observed_atnull, freshnessUNKNOWN, live_transportfalse dan writes0. Tidak membuka koneksi Ruijie atau credential production.
- Audit source/config/docs tidak menemukan pola credential yang dikenal. Token/kode/ciphertext tidak ditambahkan ke respons monitoring; raw MAC diganti masked MAC.
- Tidak ada perubahan website publik/WhatsApp UI, Midtrans, data database operasional, gateway atau production. Tidak ada deployment. Peringatan TestClient/httpx lama tetap muncul tanpa kegagalan tes.

Frontend masih memakai AbortController untuk pembatalan; budget timeout HTTP frontend khusus belum ditambahkan. Transport live, retry/backoff nyata, caching/rate-limit lintas proses, identitas remote persisten dan bukti unit/korelasi tenant tetap kebutuhan Milestone3 yang harus direview lebih dahulu.

## Manifest file

Dibuat:

- `backend/app/domain/data_contracts.py`
- `backend/app/domain/admin_contracts.py`
- `backend/tests/test_data_contracts.py`
- `admin-dashboard/src/lib/contracts.ts`
- `admin-dashboard/unit/contracts.test.ts`
- `docs/DATA_CONTRACTS.md`

Diubah:

- `backend/app/services/voucher_devices.py`
- `backend/app/integrations/ruijie_open_api/models.py`
- `backend/app/integrations/ruijie_open_api/readers.py`
- `backend/app/services/ruijie_readiness.py`
- `backend/app/services/ruijie_reconciliation.py`
- `backend/app/api/admin.py`
- `backend/tests/test_multi_device.py`
- `backend/tests/test_ruijie_open_api.py`
- `admin-dashboard/src/lib/types.ts`
- `admin-dashboard/src/lib/api.ts`
- `admin-dashboard/src/lib/devices.ts`
- `admin-dashboard/src/App.tsx`
- `admin-dashboard/tests/admin.spec.ts`
- `admin-dashboard/package.json`
- `docs/ADMIN_DASHBOARD.md`
- `docs/DEVELOPMENT.md`


## M3A - offline transport readiness

The Milestone 2 boundary above is retained as historical context. M3A now adds separately authenticated network-devices/network-clients contracts, nullable observations, partial pagination and origin-bound provenance. Current runtime remains MOCK with no permit issuer. Device status/model semantics are not guessed; client associations remain unverified. See [architecture, evidence, configuration and activation checklist](RUIJIE_READ_ONLY_READINESS.md).

### M3A validation results - 2026-10-27

- Backend: **354 passed, 0 failed, 0 skipped**, including PostgreSQL regressions using isolated owned test schemas; baseline 324 retained. Midtrans, DOKU, Ruijie mock, inventory, recovery and bot backend regressions included.
- Admin frontend unit: **25 passed**, baseline 21 retained. Browser: **54 passed** across desktop/mobile/tablet.
- Typecheck, lint, production build and bundle audit passed. Bundle audit checked four artifacts.
- Credential-pattern scan across 21 changed source/config/documentation files: zero findings; runtime tests additionally verify redaction and secret field removal. This is not certification of external logging/APM behavior.
- First backend run failed only in two new API tests because a socket patch also blocked Windows asyncio's local socketpair. The test harness was corrected and the entire suite rerun successfully.
- No live Ruijie calls, credential validation, operational data changes, schema migration or deployment. Real TLS/network behavior and vendor semantics remain unverified.


## M3B-PREFLIGHT - additive offline checkpoint

M3A source and saved test results were audited again. Added a separate mock-only sequential smoke runner: identity, Gateway/AP/Switch first pages, current clients. It ignores environment credentials/mode, has no LIVE flag or permit input, limits fake attempts and stops on failure. Reports contain allowlisted stage/audit metadata only. PASS is an offline outcome, never proof of LIVE verification; source remains MOCK, live_authorized/live_verified false, observed_at null, and associations unverified. Snapshot fetched_at and nullable/partial pagination are preserved.

See [M3B audit, sensitivity/authorization matrix and future runbook](RUIJIE_READ_ONLY_READINESS.md). The proposed TTL/revocation/durable-audit design is not an active authorization system. Full-plan authorization before token acquisition, vendor semantics/rate limits and a secure audit sink remain live blockers. No database migration, operational transaction change, account/history access or Midtrans change is required.


### M3B-PREFLIGHT actual validation - 2026-10-27

- Backend full PostgreSQL regression runner: **362 passed, 0 failed, 0 skipped** (209.417 seconds). Includes all 354 M3A tests and eight new preflight tests; test databases use isolated owned schemas, not operational transactions.
- Final focused preflight rerun: **8 passed**. The CLI also exited 0 with status PASS, source MOCK, live_authorized=false, live_verified=false, network_requests=0 and fake_http_attempts=7. Socket-connect and real HTTPTransport construction are forbidden in the rehearsal test.
- Admin frontend: **25 unit passed**, **54 browser passed** across desktop/mobile/tablet. Typecheck, lint, production build and bundle audit passed. Four public text bundle artifacts scanned without credential findings. Frontend source was not changed.
- Six changed source/test/documentation files scanned for known credential patterns: zero findings. No actual environment secrets were read by the rehearsal or printed in reports. Fixture values are explicitly synthetic and do not represent credentials issued by Ruijie.
- The first CLI display attempt was piped through Select-Object -First, which truncated stdout and returned nonzero. The command was rerun with complete output captured before summarizing and exited 0; this was an output-pipeline issue, not a live request or successful result assumed from truncation.
- No live API calls, credential validation, provisioning, Midtrans changes, database migration, operational data changes, commit, push or deployment. TLS/vendor behavior is still unverified.

M3B-PREFLIGHT status: **PASS (offline preparation only)**. LIVE execution remains **BLOCKED** pending the explicit approvals and implementation prerequisites in the runbook.


## M3B-GATE - OFFLINE ONLY

Added an offline-only plan-first gate with test-scoped fake permits, TTL/revocation/single-use enforcement and a persistent local typed append-only audit sink. It validates the entire six-read smoke plan before any token manager/get or data request. Runtime DTOs and UNKNOWN/null/masked MAC/unverified client associations are unchanged. Fake permits are rejected in development/production and by the actual LIVE client. Local audit is hash-chained and fsynced, not a distributed or immutable production store. Existing M3A/PREFLIGHT records remain historical; real issuer/audit wiring and vendor permissions remain BLOCKED. See [control matrix and blockers](RUIJIE_READ_ONLY_READINESS.md).


### M3B-GATE final validation - 2026-10-27

- Full backend PostgreSQL regression rerun: **381 passed, 0 failed, 0 skipped** in 208.458 seconds. Baseline 362 retained plus 19 offline gate tests. Midtrans, DOKU, Ruijie mock, inventory, recovery and bot regressions remain passing. Runner uses isolated owned test schemas; no operational migration or data changes were performed.
- Focused gate: **19 passed**; frontend unit **25 passed**, browser **54 passed**. Typecheck, lint, production build and bundle audit passed.
- Fake gated rehearsal: **PASS**, source MOCK, seven fake exchanges, zero network requests. Denied-plan probe: zero token-manager calls, zero fake/data wire calls, zero live transport constructions.
- Six changed source/test/docs files scanned: zero known credential-pattern findings. Test fixtures contain no issued production credentials.
- Status **PASS for M3B-GATE offline scope**. LIVE remains **BLOCKED**, with no real issuer, no live requests, no production token, no provisioning, no Midtrans change, no deployment, no commit or push.


## M3B-PRODUCTION-BOUNDARY - OFFLINE ONLY

The runtime Ruijie socket constructor has been removed: even a manually assembled legacy capability cannot acquire a production token. Existing MOCK DTOs remain compatible; UNKNOWN/null, masked MAC and unverified associations are preserved. Added a server-authenticated read principal with no approval permission, and test-only PostgreSQL permit/budget/audit coordination. Revision 0011 is tested only in isolated schemas, not applied to operational data. Production identity, durable denial audit, privileged-role audit integrity, token coordination and vendor approvals remain BLOCKED. Status PARTIAL for production readiness; no LIVE execution. See [architecture, control matrix and blockers](RUIJIE_READ_ONLY_READINESS.md).


### M3B-PRODUCTION-BOUNDARY actual evidence - 2026-10-27

- Full backend PostgreSQL regression: **392 passed, 0 failed, 0 skipped** in 217.488 seconds, preserving all 381 previous tests and adding 11 boundary/storage tests. Migration 0011 ran in isolated owned PostgreSQL schemas and the existing SQLite test databases only. Operational/production schema was not upgraded. A final focused rerun after SQLAlchemy metadata updates passed all 11 boundary tests.
- Concurrent independent PostgreSQL connections/coordinator instances: four contenders for one permit -> exactly one consumption/audit; two distinct permits sharing capacity -> exactly one reservation; concurrent revocation/consumption -> later attempts denied; audit insertion failure -> consumed state and scope reservation rolled back. These are connection-concurrency tests, not a multi-process/container/failover certification.
- Manual legacy LIVE capability with complete fixture credentials cannot construct read/auth/client socket transport: live HTTPTransport constructor count zero and token-manager get count zero. Shared storage/cooldown rejection also occurs before token-manager get. Prior missing/expired/revoked/reused/wrong scope/host/path/method/forged permit and audit-failure negative tests remain passing.
- Gated mock CLI exited 0: status PASS, source MOCK, network_requests=0, fake_http_attempts=7, live_verified=false. The shared PostgreSQL rehearsal likewise recorded seven attempts without a Ruijie socket call.
- Admin frontend: **25 unit tests passed, 54 browser tests passed**; typecheck, lint, production build and bundle audit passed (four public text artifacts). Frontend source is unchanged.
- Ten changed source/migration/test/docs files scanned for known credential patterns: zero findings. No secrets, production credentials or customer voucher codes printed. Existing TestClient deprecation warning remains non-failing.
- Status **PARTIAL** for the requested production boundary: offline enforcement/storage foundation validated, LIVE **BLOCKED**. No real approver/permit issuance, production token, Ruijie request, provisioning, account change, Midtrans change, production/operational migration, deployment, commit or push.


## M3B-OPERATIONAL-HARDENING - OFFLINE ONLY

Added PostgreSQL SHA-256 per-permit audit chains with explicit legacy-unverified counts and pre-consumption verification; test-only least-privilege role recipe; TTL/fenced mock refresh coordination and real process recovery tests; shared mock HTTP 429 cooldown and no automatic retry of uncertain token POST. Existing source/UNKNOWN/null/MAC masking/unverified-association contracts remain unchanged. Identity remains BLOCKED for real approvers; no LIVE token cache or issuer exists. Revision 0012 is exercised only in isolated test schemas. Status PARTIAL, LIVE BLOCKED. See [architecture, evidence, limitations and readiness matrix](RUIJIE_READ_ONLY_READINESS.md).


### M3B-OPERATIONAL-HARDENING actual validation - 2026-10-27

- Full backend regression: **403 passed, 0 failed, 0 skipped** in 230.090 seconds (392 baseline + 11 operational tests). Includes isolated PostgreSQL migrations through 0012, legacy SQLite tests, Midtrans/DOKU/Ruijie mock, bot, inventory and session recovery regressions. A final focused rerun after the token-uncertainty/legacy assertion and role-grant refinements passed all **11 operational tests** in 7.844 seconds.
- Windows spawn: two separate processes consumed one persistent permit with outcomes ALLOW/DENY; a fresh coordinator rejected replay. A child acquired and committed a one-second mock refresh lease, then exited without release; after actual expiry a new owner obtained a larger fence and completed, while the old owner was rejected. Refresh contention with four owners allowed one winner.
- Connection termination inside the transaction rolled back consumption/quota. Simulated commit acknowledgment loss returned DENY even though DB state committed; no token-manager call occurred and replay was rejected. No automatic retry was performed. Audit failure rolled back lease/state; corrupt audit verification blocked before token. These tests are local process/connection recovery, not HA/replica failover certification.
- Transactional NOLOGIN/NOSUPERUSER executor role could append/read audit but not update/delete/truncate, disable triggers, alter approver or clear revocation. Role/grants were rolled back, leaving no persistent role. Owner tampering was detectable in the tested corruption case, but resistance to owner/superuser is NOT claimed.
- Shared mock HTTP 429 persisted a future cooldown; later attempts were denied. Both token transports stopped after one uncertain token POST (timeout/5xx), with no automatic replay.
- Admin frontend: **25 unit passed**, **54 browser passed** (42.4 seconds); typecheck, lint, production build and bundle audit passed. Four public text artifacts scanned. Frontend source was not changed.
- CLI rehearsal exited 0: PASS, MOCK, network_requests=0, fake_http_attempts=7, live_authorized=false, live_verified=false. Previous rejected-plan tests retained zero token access/zero Ruijie wire construction; runtime socket boundary remains hard-blocked.
- Credential-pattern scan of 12 changed source/migration/test/docs files: **zero findings**. No secret/customer-code values printed. Existing TestClient deprecation warnings remain non-failing.
- Migration 0012 ran ONLY in owned isolated test schemas / temporary test databases. No operational or production migration, account/gateway changes, real voucher provisioning, real payment, live token/request, deployment, commit or push.

Final status: **PARTIAL; LIVE BLOCKED**. Individual production approver identity is explicitly BLOCKED. Recommended next step is additional OFFLINE identity-policy/least-privilege transition and real token-cache design, not M3B-LIVE-AUTHORIZATION. Vendor permissions, verified token lifetime/rate limits, audit retention/privileged-insider policy and a trusted individual identity source are still required.


## M3B-IDENTITY-READINESS - OFFLINE ONLY

Added service-level individual PBKDF2 login, digest-only opaque sessions and server-owned operator/approver/executor RBAC. Mock approval identity is checked before token acquisition and on every fake dispatch; revocation/expiry/self-approval/cross-scope checks are enforced. Existing shared Basic cannot approve LIVE. Added a reproducible isolated executor SQL recipe and encrypted fenced fake-cache contract; no real token cache is connected. Migration 0013 seeds no accounts and is tested only in isolated schemas. Production onboarding/auth exposure/key design/vendor contracts remain PARTIAL/BLOCKED. All source/UNKNOWN/null/MAC/association contracts are retained. See [RBAC, privileges, cache contract and prerequisite decision](RUIJIE_READ_ONLY_READINESS.md).


### M3B-IDENTITY-READINESS actual validation - 2026-10-27

- Full backend: **419 passed, 0 failed, 0 skipped** in 262.932 seconds (403 retained + 16 new identity/cache/privilege tests). Isolated PostgreSQL and existing SQLite migrations through 0013 succeeded in owned test schemas only. No operational/production migration was run.
- Focused identity readiness: **16 passed** in 25.986 seconds. Three generated per-test subjects authenticated individually with reused PBKDF2 password verification; roles and scopes came from server rows. No default/operational account or credential was created.
- Integrated denied contexts (forged/shared Basic, missing approval, invalid role, self-approval, role revocation, expired/revoked authentication, cross-scope, audit/storage failures and replay) retained zero token-manager calls, zero fake wire requests and zero HTTPTransport construction. Login/session expiry is additionally tested directly. Existing independent-process permit/lease recovery and ambiguous commit/socket-denial regressions remain passing.
- Concurrent identity approval consumption allowed one of three contenders. Concurrent fake cache refresh/publication allowed one of four contenders. Stale-owner publication after takeover was rejected; encrypted cache content remained the new owner's value. Cache publication audit failure rolled back cache/lease completion. No plaintext token was present in ciphertext or audit.
- Reproducible SQL recipe was exercised with transactional isolated roles: identity/password/session access and historical audit mutation denied. Roles/grants were rolled back. Privileged-owner resistance and production role rollout are not claimed.
- Frontend: **25 unit passed, 54 browser passed** (32.2 seconds). Typecheck, lint, production build and bundle audit passed; four public text artifacts scanned. No frontend source changed.
- CLI rehearsal: **PASS**, source MOCK, seven fake exchanges, network_requests=0, live_authorized=false, live_verified=false. The individually authenticated gated test also completed in MOCK, with subsequent replay denied.
- Known credential-pattern scan across 11 changed source/migration/test/recipe/docs files: zero findings; no secrets printed. Existing TestClient deprecation warnings remain non-failing.
- Component outcome: individual-auth/RBAC and gate binding PASS offline / PARTIAL for deployment; database recipe PASS offline / PARTIAL for real rollout; shared fake-cache contract PASS offline / BLOCKED for real tokens. Overall **PARTIAL**, Ruijie LIVE **BLOCKED**.
- GO for external prerequisite DOCUMENT/PERMISSION collection only; NO-GO for API access, credential validation, LIVE permit issuance or execution. No Midtrans change, provisioning, operational account change, deployment, commit or push.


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


## M5-M6 local operations additions (2026-10-28)

New typed customer order/history and reconciliation projections explicitly carry mode=MOCK. Payment, allocation, delivery and fulfillment stage remain separate; redeemed_at, expires_at and remaining_quota_mb stay null/UNKNOWN without usage evidence. Admin frontend runtime checks reject LIVE substitution for operations routes. Credential/ciphertext remain excluded from these projections. Existing Ruijie provenance, masking and association rules are unchanged. See [M5](M5_VOUCHER_OPERATIONS.md) and [M6](M6_EXTERNAL_INTEGRATION_READINESS.md).


## Master continuation: MAC approvals and transport status

MAC request/status/decision projections use existing DatabaseRecord/DatabasePage provenance, with observed_at unknown and fetched_at generated at response time. Snapshots are explicitly MOCK; saved and current revisions are distinct. No raw MAC, session token, voucher code or encrypted credential is projected to admin. Client validates both snapshots and clears previous data on a failed contract refresh. The separate whatsapp-status control-plane contract uses DATABASE/MOCK/BAILEYS source labels for connector health, not Ruijie/client/voucher telemetry; it cannot set real_whatsapp_verified or live_commerce true. No business DataSource enum or voucher-client association contract was widened.
