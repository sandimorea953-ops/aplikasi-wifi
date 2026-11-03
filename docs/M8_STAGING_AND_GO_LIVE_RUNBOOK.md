# M8 - Local/staging/go-live runbook

> Completion update28 October2026: the conditional development upgrade has now been authorized and executed after exact backup/restore/migration rehearsal. Main database is0014; historical0013 observations below remain as M8 evidence. See [final report](BICONNECT_FINAL_COMPLETION_REPORT.md). Existing stale process8000 was preserved because admin credentials are runtime-only and must be entered by the operator. No production/staging deployment occurred.

Tanggal: 28 Oktober 2026. Tidak ada deployment, commit/push, live provider call atau migrasi operasional pada pekerjaan ini.

## Kondisi aktual dan startup

Port8000(PID29004),5174(PID20488),5176(PID38252) ditemukan LISTENING; nama proses python/node. Backend8000 merespons health200 dan title BiConnect API. Command line proses tidak dicetak dan ownership workspace tidak dipastikan dari nama executable saja. Tidak ada proses existing dihentikan. Schema development yang dikonfigurasi dibaca secara read-only: **0013**; aplikasi M7 memerlukan **0014**. Health liveness bukan readiness.

Launcher diperbaiki: port check sebelum prompts/file writes; database harus PostgreSQL loopback bernama khusus development/test; production/LIVE flags ditolak; validasi lima secret lokal yang berbeda dan Fernet keys; DB connectivity, Alembic head dan required columns dicek read-only. **Tidak lagi menjalankan migrasi otomatis**. Ini perubahan kompatibilitas keselamatan yang disengaja terhadap perilaku launcher M7; catatan historis auto-migration tidak lagi menjadi instruksi terkini.

Urutan: config/ports -> read-only DB readiness -> backend -> authenticated `/bot/readiness` -> frontend -> monitor owned child processes. Ctrl+C menghentikan hanya proses milik launcher. Tidak ada kill-by-port atau bootstrap akun privileged/default password. `--with-admin` tetap meminta credential lokal yang dipilih operator.

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --check
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --with-admin
```

Jika port terpakai, launcher berhenti dengan PID dan instruksi reuse/original-terminal shutdown. Jangan membunuh proses tanpa memastikan kepemilikannya. Gunakan instance existing yang sesuai; untuk mengadopsi source baru, operator menutup instance di terminal aslinya setelah memastikan tidak ada pekerjaan aktif. Jangan menjalankan backend kedua pada8000. GUI utama tetap backend8000, admin5174, simulator5176; proxy admin hanya boleh loopback dan dapat dioverride lewat server-side `BICONNECT_ADMIN_BACKEND`, bukan VITE secret.

## Migrasi operator - tidak dieksekusi di sini

1. Tentukan DBdevelopment yang benar dan pastikan bukan production; periksa revision saat ini, snapshot/backup dan encryption-key custody.
2. Hentikan penulis/scheduler milik aplikasi secara terkontrol; jangan drop volume/database.
3. Setelah otorisasi operator untuk DB yang dituju, dari backend jalankan `.venv\Scripts\python.exe -m alembic current`, review chain0013->0014, lalu `.venv\Scripts\python.exe -m alembic upgrade head`.
4. Verifikasi revision0014, tabel/FK/unique/check/index dan existing-record counts. Jalankan preflight/readiness dan GUI.

Langkah3 tidak boleh diarahkan ke production tanpa release/backup/change approval tersendiri. Pada M8, upgrade/downgrade0014 diuji hanya di schema/SQLite disposable milik test. Data sebelumnya pada orders dipertahankan saat downgrade0014 dan upgrade ulang. Tidak ada revisi baru setelah0014.

## Acceptance satu perintah

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_full_acceptance.py
```

Runner memeriksa dependency/Node dan database loopback development, menjalankan seluruh backend di schema test miliknya, acceptance PostgreSQL/SQLite, ketiga frontend, browser dan actual-runtime UAT. Output consolidated di `backend/test-output/m8-*/summary.json`; log disanitasi dan directory di-ignore. Independent failures dikumpulkan; safety preflight fail-fast. `--sqlite-only` menghasilkan PARTIAL, tidak berpura-pura menguji PostgreSQL/runtime. Runtime UAT memakai port dinamis dan ephemeral secret dalam memory/env, bukan8000/5174/5176 yang sedang dipakai operator. Existing processes tidak disentuh.

## Staging configuration

`deploy/staging.env.example` adalah template kosong/disabled. Tidak menciptakan URL/domain/IP/resource atau credential. MOCK staging menggunakan development guards dan tetap private/loopback; tidak menyatakan environment ini sudah dibuat. Copy ke secret store lokal yang di-ignore sesuai kebijakan operator, isi DB **terpisah**, keys terpisah dan hashed admin password; jangan reuse credential production.

| Item | Status |
| --- | --- |
| Template env/disabled provider defaults | ALREADY CONFIGURED sebagai contoh saja |
| Isolated app/proxy/DB/schema/browser | VERIFIED LOCALLY pada harness |
| Staging server/domain/HTTPS/database/backup target | CONFIGURATION REQUIRED; tidak diinventaris sebagai sudah tersedia |
| Admin identity, consent/privacy/retention, key custody | REQUIRES OPERATOR ACTION |
| WABA/template/channel, merchant dan Ruijie entitlement | REQUIRES VENDOR APPROVAL/VERIFICATION |
| External deployment | NOT AUTHORIZED/NOT ATTEMPTED |

## Backup/restore/rollback

Siapkan PostgreSQL client `pg_dump`/`pg_restore` atau approved GUI backup, target file/private storage yang dipilih operator, access control dan checksum. Gunakan credential store/pgpass yang terlindung, bukan password CLI/chat; backup database dan encryption keys dengan custody terpisah. Lakukan restore rehearsal ke DB terpisah sebelum release; bandingkan schema/revision/counts dan decryptability dengan akses yang sah tanpa mencetak code. **Backup/restore operasional tidak dieksekusi** dan tidak diklaim berhasil oleh acceptance migration tests.

Rollback: stop owned workers, disable outbound, preserve DB/keys/audit, deploy source version yang kompatibel setelah approval. Prioritaskan roll-forward schema additive; downgrade0014 menghapus tabel MOCK M7 dan bukan pengganti backup. Jangan downgrade data aktif hanya karena source rollback. Hasil send/payment ambigu direkonsiliasi berdasarkan stable references, bukan blind POST retry/regenerasi voucher.

## Worker, health dan release gate

Liveness `/health`; authenticated MOCK readiness `/bot/readiness` menguji config+revision+required columns tanpa membaca rows credential. Readiness tidak melakukan vendor validation. Scheduler `run_m7.py --scheduler --watch` hanya dijalankan operator terhadap migrated MOCK DB, cadence15menit, shared PostgreSQL advisory serialization/unique keys; SENDING ambigu gagal tertutup. Supervisor/process monitoring staging belum dideploy.

Log hanya class/outcome/correlation/status; tidak request body, Authorization, token, raw voucher code/password. Monitor FAILED/RETRY_PENDING/EXPIRED/CANCELLED, stale cache, paid-not-allocated dan delivery failures. 429 hormati cooldown; UNKNOWN tidak diganti0. Real multi-worker secret storage/admin RBAC, TLS, external callbacks/templates, backups/restore dan provider entitlements harus disetujui dan dibuktikan sebelum production. No automatic GO dari hasil fake UAT.

## Completed development backup evidence and repeat safety

`scripts/rehearse_development_upgrade.py` is an explicit maintenance tool, never invoked by startup. It checks actual Compose workspace/service/image/loopback binding, configured database/user and PostgreSQL cluster identity, development/MOCK flags, mock-only payments, absence of real hotspot credentials and active other transactions. It refuses revisions other than0013, so do not rerun it on the upgraded database. It is deliberately not a generic production migration tool.

The tool exports a consistent PostgreSQL snapshot, pg_dump custom archive into an owner-only Windows ACL directory under ignored `.private/backups`, restores to its own randomly named database, compares every public table count/digest, checks audit hash integrity, migrates the copy and verifies constraints/indexes/required columns/data preservation. Opt-in `--upgrade-development` takes a fresh backup/rehearsal, locks old tables with NOWAIT/short timeouts, checks no data drift and performs additive0014 in the same transaction. Existing data in34 non-version tables was preserved. Both private archives are retained. Audit table happened to contain0 rows: this is not proof of a historical nonempty chain; regression tests exercise nonempty chains separately.

Rollback instructions: preserve both archives and current keys; stop only approved owned writers; restore the selected pre-upgrade archive into a new isolated database with `pg_restore --exit-on-error --no-owner --no-privileges` using protected local credential mechanisms, verify counts/digests/schema and key decryptability before any approved connection switch. Do not restore over an existing database, drop volumes, terminate unknown sessions or downgrade active notification tables blindly. Exact local restore has been rehearsed; production restore and RPO/RTO are not certified. Keys must remain in separately protected custody and are not in the database backup.

## Private staging execution checklist (commands prepared, NOT executed)

Prerequisites: operator-approved private release directory/host, separate PostgreSQL17 development/MOCK database and restricted runtime role, Python3.13/Node>=22.12, owner-controlled secrets, backup destination, HTTPS/network policy if any external ingress is later approved. No staging host/domain/database/credential is assumed to exist. Do not point staging at this development database or a production database. Template `deploy/staging.env.example` lists environment names; Settings and `.env.example` remain the runtime schema. Keep all provider production/LIVE flags disabled and admin origins explicit.

Within the approved release directory, prepare dependencies locally (only after approval to access package registries):

```powershell
py -3.13 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
Push-Location admin-dashboard
npm.cmd ci
npm.cmd run build
Pop-Location
Push-Location whatsapp-bot
npm.cmd ci
npm.cmd run build
Pop-Location
```

Fill private backend environment files through approved local/secret-store controls, not source or chat. Provision five different simulator keys and valid encryption keys; the existing interactive launcher can generate missing local mock configuration. Set the separate database URL and check identity/backup before **explicitly approved staging-only** migration:

```powershell
Push-Location backend
.venv/Scripts/python.exe -m alembic current
# Only after target/backup/change approval:
.venv/Scripts/python.exe -m alembic upgrade head
.venv/Scripts/python.exe scripts/run_bot_local.py --check
.venv/Scripts/python.exe scripts/run_bot_local.py --with-admin --with-scheduler
Pop-Location
```

The last command is an interactive PRIVATE MOCK rehearsal, not a public production web server recipe. No default admin identity. Supervisor deployment must run backend and scheduler under approved identities; do not store interactive passwords in Task Scheduler arguments. For unattended configuration, supply existing server admin username/password hash via protected environment; do not invent a new auth stack. `run_m7.py --scheduler --watch` is the fake worker command, serialized via existing PostgreSQL controls; monitor its exit and durable job states. All launcher-owned services stop on child failure/Ctrl+C. Real workers, callbacks, TLS and production gateway remain disabled.

Smoke after any approved start: health200, authenticated bot readiness200/revision0014/MOCK/outboundfalse, simulator login/catalogue, admin login/no-secret DTO, mock purchase/delivery UNUSED, explicit mock activation/H-1/NOT_NOW or independent repurchase, alert/daily report and scheduler tick. Use the existing full acceptance command on isolated schemas. Recheck opt-out, duplicate callbacks and ambiguous sends. Never infer vendor connectivity from these checks.

Meta setup is review-only until separate approval: WhatsApp Manager ownership/phone ID/permissions, HTTPS callback verification/subscription, app-secret signature checks, approved API version and approved template language/category must be recorded. The current `/bot/meta/fake-webhook` needs operator authentication and fake identities; **do not register it as a public Meta production webhook**. The disabled real receiver/sender still require a targeted authorized rollout after provider evidence; configuring environment variables alone will not enable them.

Log retention and alert owner must be approved before rollout; do not arbitrarily delete historical data/audit. Monitor scheduler exit/heartbeat via supervisor, FAILED/ambiguous jobs, 429 cooldown, stale observations, paid-unfulfilled orders and backup success. Maintain release version/hash, private backup manifest, approved rollback connection target and named on-call owner. These operator artifacts and external smoke evidence are required for STAGING_READY/production GO.
