# M8.5 — REST polling WhatsApp pilot

> CURRENT ACTIVATION CHECKPOINT: **READY_TO_RECEIVE_HALO** for the explicitly approved30-minute session described at the end of this report. Operator approval and owner consent were provided in chat. Earlier BLOCKED and PENDING_APPROVAL sections are historical and retained, not current worker-state claims. No REAL_MESSAGE_PASS is claimed.

Historical baseline, 2026-10-30, Asia/Jakarta: **BLOCKED** at that earlier checkpoint because TEST_RECIPIENT equalled the business sender. The guard rejected that before HTTP. This was subsequently corrected privately by the operator; current evidence is in FINAL request ae2cc935 below. No number is printed and no real message has been sent.

## Earlier read-only evidence (before recipient correction)

| Operation | Actual result |
| --- | --- |
| GET conversations, limit1, channel=whatsapp | HTTP500; not converted to an empty successful result |
| GET conversations, limit1, optional channel omitted | HTTP200; valid list/pagination envelope |
| Configured target match on that page | No; returned page had one record and has_more=false; unrelated identity/content discarded |
| GET conversations/{configured test phone}/messages, direction=inbound, limit200 | HTTP404 with CUSTOMER_NOT_FOUND indication |
| Real inbound payload normalization | Not verified: no successful target message response |
| Actual checkpoint bootstrap | Exit1 on GET404; polling SQLite/checkpoint file not created |
| Actual worker without approval | BLOCKED, POLLING_SEND_APPROVAL_REQUIRED, before GET/send/store creation |
| Real outbound messages | Zero |
| Final identity preflight | BLOCKED: TEST_RECIPIENT_EQUALS_BUSINESS_SENDER, before HTTP |

The GET diagnostics above were performed before discovering the identity mismatch and adding its guard. They describe the configured target at that time (the business sender), not a separately verified test phone. Operator also confirmed that no test message had yet been sent after Connected. Do not infer the intended distinct test recipient is absent without first correcting configuration and repeating the read-only check.

Diagnostic UTC time12:37:22, 2026-10-30: unfiltered conversations200, CF-Ray a52a788d7b2d7ae3-CGK; target messages404, CF-Ray a52a788dcc417ae3-CGK. Request identifiers are not credentials. No phone, API key, raw provider body or message content is recorded here.

The500 occurs with the documented channel filter on this account, while omission works. This is an observed provider/query failure, not proof the parameter is globally unsupported. The404 is a provider indication that it cannot find the configured customer; it does not prove the phone is wrong or that WhatsApp itself is disconnected. No customer/contact is fabricated or created. No undocumented endpoint is tried.

## Official contract and scope

[Conversations documentation](https://docs.api.co.id/chat-api/conversations/) supports phone or customer ID for the messages path. List parameters are channel/limit/cursor; messages parameters are direction/limit/cursor. There is no documented channel query on the messages endpoint. Messages are newest first, with an ISO date cursor; parsed customer phone and each message's explicit WhatsApp phone-number ID must match private configuration. Outbound/unknown direction and unproven sender scope are rejected. Nontext messages cannot trigger replies.

Only one list record is fetched for diagnostics; no broad customer scan or other-customer persistence. Steady polling reads only the configured phone's conversation. The optional-filter failure is reported separately, not silently discarded. A successful unfiltered list plus a successful scoped inbound GET is sufficient for a future read-only pass; neither is an entitlement to send.

Timestamp-cursor ties have no verified stable tie-break contract. Real catch-up fails closed if a full active page requires following such an ambiguous cursor. Old history below the fixed session fence needs no traversal. Mock pagination verifies bounded collection and failure rollback; this is not a claim of vendor completeness under arbitrary timestamp ties. More vendor evidence is needed before wider-volume rollout.

## Implemented files and architecture

- `backend/app/integrations/whatsapp/api_co_id_polling.py`: isolated authenticated Reader, strict normalization, bounded pagination, PollStore, local worker lock and PollingSender.
- `backend/scripts/run_api_co_id_polling.py`: private preflight/read diagnostics, explicit checkpoint, single worker and conservative15-second interval. No HTTP listener, tunnel, dashboard mutation or auto-enable behavior.
- `backend/app/core/config.py`, `backend/.env.example`: separate BICONNECT_API_CO_ID_POLLING_MODE, default OFF. Existing API_CO_ID_MODE is unchanged.
- `backend/tests/test_api_co_id_polling.py`: fake HTTP only; parser/security/transaction/restart/concurrency coverage.

Existing MOCK, META_CLOUD, BAILEYS_BRIDGE and API_CO_ID webhook implementations are unchanged. The sender reuses the existing official POST messages/send payload and the existing sender lease. Only bot.pilot_information handles Halo, Katalog/Paket and Bantuan/Help; unknown commands, purchases and administrative actions cannot dispatch. No payment, Ruijie provisioning, reset, marketing, templates or broadcast is added.

## Persistent state and guarantees

Future runtime files, created only after a successful scoped GET:

- backend/.private/api-co-id-polling.sqlite
- backend/.private/api-co-id-polling.worker.lock

The separate SQLite store binds the existing Fernet key to sender/recipient scope. It encrypts message bodies, hashes event IDs/fingerprints, and atomically audits state transitions. No signing secret is required. A changed key/scope blocks reuse rather than replacing keys/data.

Read-only preparation verifies a valid source before saving prepared metadata. First approved arming sets a fixed UTC session fence; all earlier history is ignored. Same-approval restart preserves the fence; a new approval/expiry creates a new fence without clearing deduplication, STOP or attempt counters. Send the new Halo only after the worker explicitly reports armed. Messages racing before that fence are conservatively historical, not retroactively replied to.

Every tick starts at the newest page, collects required pages before any checkpoint/queue commit and deduplicates by message ID. A growing head is reconsidered next tick; read errors and incomplete pages never advance last-success metadata. Stable IDs with changed content raise a conflict. Claim/audit/budget commits before network I/O; no database transaction spans HTTP send. Same inbound causes at most one automatic attempt. Crash-left SENDING and UNKNOWN require manual reconciliation and are never resent automatically; provider exactly-once delivery is not asserted.

OS byte locking rejects a second local worker and releases after process exit. This is single-host coordination, not distributed production readiness. Shared sender leases coordinate participating API/Meta paths; independently running bridge transports must remain disabled for this sender.

Earlier code allowed ten attempts; the FINAL initial pilot now enforces **three lifetime automatic attempts per store**, ten-second outbound cooldown, minimum15-second polling interval and explicit expiry no more than one hour away. No budget/STOP reset on restart. STOP persists and cancels pending replies. Only authenticated inbound less than five minutes old is eligible, conservatively within WhatsApp's reply window; no unverified old-message/template sends. Provider quota itself remains unverified. HTTP429/read failures stop the worker; no automatic hot retry. Any ambiguous outbound or final audit uncertainty holds the event for reconciliation. PROVIDER_ACCEPTED does not prove phone delivery.

## Configuration and tested commands

Private existing settings used: API key, queue Fernet key, test recipient, sender number and phone-number ID. No values changed, no signing secret required or invented. Environment remains development and the existing webhook mode remains MOCK. Production environment is rejected.

Read-only check, executed with live private configuration and no sends:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_polling.py --read-only
```

Checkpoint command was tested and correctly refused GET404 without creating state:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_polling.py --checkpoint
```

Future sending requires separate genuine operator approval and recipient consent references, valid expiry, private BICONNECT_API_CO_ID_POLLING_MODE=PILOT and explicit --approve-send. None is populated or activated automatically. Do not reuse mock references as real consent. After these requirements and successful GET/normalization are reviewed, the prepared worker command is:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_polling.py --worker --watch --interval 15 --approve-send
```

This sending command has NOT been executed against real recipients. Ctrl+C stops it cleanly; no daemon/service is installed. Protect env/store files with private ACLs and retain the same encryption key. Do not delete state to bypass uncertain sends, budget or STOP.

## Tests and outstanding validation

Focused polling suite initially: **23 passed**, zero failures/skips. A final additional case covers sender-equals-recipient rejection, making24 polling cases. Includes Halo/catalog/help, no-signing-secret operation, initial fence, head growth, pagination failure rollback, ambiguous cursor rejection, deduplication/restart/conflict, allowlist/sender/direction, malformed timestamps, consent/expiry/OFF/socket denial, STOP, cooldown/cap,401/403/429/500/404, timeouts, ambiguous outbound, encryption/key preservation, worker lock, parallel duplicate ingestion and audit failure before send.

Complete provider and backend/PostgreSQL regression results are recorded after execution below; previous645 results are historical and are not substituted for this milestone's tests. A Windows sandbox-helper file lock (WinError32) prevented normal helper launches; authorized fixture tests used direct tool execution instead. No firewall or system security setting was disabled.

## Earlier operator action and GO/NO-GO (superseded by FINAL below)

**NO-GO for real replies.** The configured test recipient is the business sender itself, a normalized real inbound is unavailable, and private polling mode/consent/approval/expiry remain unarmed. No actual checkpoint is claimed initialized.

Next operator action: privately set BICONNECT_API_CO_ID_TEST_RECIPIENT in backend/.env to a DIFFERENT WhatsApp number the operator controls or whose owner consented; do not paste the number into chat. From that phone send Halo to the already-connected BiConnect business number. This only establishes inbound data, not approval for backend replies. Then Codex can repeat the read-only check without further manual PowerShell steps. If404 persists despite that message appearing in api.co.id, ask the provider to check customer lookup/synchronization with sanitized status/time/request IDs only. The optional channel-filter500 should also be clarified with the provider.

Only after target GET and normalization pass should a separate bounded outbound session be approved. REAL_MESSAGE_PASS requires an operator-confirmed reply actually visible on the test phone, not mocks or provider acceptance alone. Existing disabled webhook, website, DNS and Coexistence were not modified; this polling mode does not depend on their state.

## Final regression evidence

Full backend regression with isolated PostgreSQL enabled: **682 passed, zero failed, zero skipped**, 529.579seconds, exit0. Log: backend/test-output/m85-postgres-regression.log (ignored). No operational schema migration was run. This snapshot preceded the final narrow self-recipient guard; final focused provider validation covers that new guard and is recorded below rather than falsely adding it to682. No live worker is running.

Final provider/launcher/webhook/polling rehearsal: **62 passed**, zero failures/skips, 17.471seconds, including24 polling cases. Final actual read-only launcher exits1 with TEST_RECIPIENT_EQUALS_BUSINESS_SENDER before making requests. That expected preflight refusal is not a failed unit test and not a live read success. No new public listener, dashboard mutation, secret replacement, MODE change, commit or push occurred.


## Recheck request 51d28ce1

Checked at 2026-10-30T13:02:31.734246+00:00. Status remains BLOCKED. Private preflight: test recipient still equals business sender; webhook mode MOCK, polling OFF, approval/consent/expiry absent. The actual read-only launcher returned TEST_RECIPIENT_EQUALS_BUSINESS_SENDER before any HTTP request. No API GET was retried past that guard, no message sent, no configuration changed, and no checkpoint initialized. Existing GET500/404 and full682 regression evidence above are historical, not new runs. Focused polling suite re-run:24 passed, zero failures/skips. Operator must privately configure a distinct controlled/consenting test phone and send Halo from it; no number or consent is inferred from other providers.

## FINAL request ae2cc935 — earlier preparation evidence and observer

2026-10-30: **POLLING_PILOT_READY_PENDING_APPROVAL**, not READY_TO_RECEIVE_HALO for automatic replies and not REAL_MESSAGE_PASS.

| Check | Actual result |
| --- | --- |
| Sender/test recipient | Different; both match accepted628 format; neither printed |
| Existing key/API settings | API key and sender ID present; existing Fernet format valid; no key changed |
| GET conversations without optional channel | PASS, authenticated response parsed |
| GET conversations channel=whatsapp | Still500; reported explicitly, not treated as empty success |
| GET test recipient inbound messages | PASS, three real messages normalized |
| Customer/channel/business identity | Exact allowlisted customer and configured WhatsApp phone-number ID matched on every returned inbound; has_more=false |
| Historical replies | None; checkpoint fence excludes old input |
| Persistent checkpoint | Prepared successfully in separate local polling SQLite; no prior data deleted |
| Read-only observer | Running every15seconds, no sender constructed, no outgoing-message endpoint used |
| Duplicate worker | Actual second acquisition rejected with POLLING_WORKER_ALREADY_ACTIVE |
| Restart/shutdown | Original observer stopped normally via its own.stop sentinel, then a new observer resumed the same checkpoint |
| Outbound authorization | Not armed; approval/consent/expiry absent; polling OFF, webhook MOCK unchanged |
| New public endpoints/tunnel | None |
| Actual WhatsApp sends | Zero |

The real message payload was accepted by the existing strict parser rather than guessed. Sender/recipient/channel scope is proven by its authenticated fields. There is no vendor window-flag verification claimed here; a future approved reply also requires a newly received inbound less than five minutes old. Source data is never used as approval to send.

### Active session and supported launcher

Final observer PID29744, detached hidden local process. Started2026-10-30 20:15:51 WIB (13:15:51UTC); scheduled expiry2026-10-30 21:15:51 WIB (14:15:51UTC). This is a bounded temporary observer, not a permanent Windows service. A live PID and fresh heartbeat were checked across independent tool calls, not inferred from an old start log. State must be rechecked before any later activation; no unlimited availability guarantee is made.

Status file:

`backend/.private/polling-observer-33711ff57e7b438286f688cefcde95c9.json`

Foreground fallback command (already launched independently; do not start a duplicate):

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_polling.py --observe --watch --interval 15 --run-seconds 3600
```

This command only performs GETs and encrypted local observation/checkpointing. The observer cannot turn into a sender merely because env values change. New inbound during observation is recorded OBSERVED_NO_SEND; it cannot become an unsolicited delayed reply later. STOP is persisted and cancels pending dispatch even in observation mode. The actual initial three messages produced no outbound queue entries; the initial database audit/event counts were zero, correctly reflecting no new events/attempts.

Supported clean stop for this exact observer:

```powershell
New-Item -ItemType File -Path .\backend\.private\polling-observer-33711ff57e7b438286f688cefcde95c9.stop
```

Ctrl+C stops the foreground fallback. Stop releases the OS worker lock. Restart preserves prepared metadata and deduplication; no encryption key or queue reset. The previous observer was actually stopped and restarted through this flow.

### Approval boundary and one operator action

No --approve-send command was run. No approval/consent reference or expiry was fabricated, and no private mode was auto-changed.

**One next action:** explicitly approve a bounded session (for example30minutes, max3 replies, one configured recipient) and confirm the test-number owner's consent. Do not post the number or credentials in chat. This authorizes only Halo initially; Katalog/Bantuan should be requested after Halo delivery is confirmed and within the same budget and approved scope.

After that real approval, activation must explicitly permit private polling mode PILOT and provide genuine approval/consent references plus expiry within60minutes. Leave webhook mode MOCK and the existing disabled webhook untouched. Stop the read-only observer first, retain its store/key, then the supported sender launcher is:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_api_co_id_polling.py --worker --watch --interval 15 --run-seconds 3600 --approve-send
```

The command above is preparation only and has NOT been executed for real sending. Its startup revalidates authorization, scoped GET and lock, then creates a fresh approved fence before printing READY_TO_RECEIVE_HALO. Wait for that status before sending a NEW Halo; historical or observation-only messages are not retroactively replied to. Provider acceptance alone cannot establish phone delivery. Operator confirmation of the actual phone reply is required before REAL_MESSAGE_PASS. No templates, marketing, broadcasts, payment, voucher/reset or production actions are available.

The real sender launcher defaults to `--commands halo` (Halo/Hi/Hai only). Katalog/Bantuan are not dispatched in that initial scope. Only after the requested later operator approval can the worker be cleanly restarted with `--commands all`, keeping the same store, STOP flag, deduplication and remaining three-attempt budget. Never use that flag as a substitute for actual approval. The read-only observer is unaffected by command scope because it never sends.

### Current validation

- Final focused polling coverage:30 cases, including observer no-sender, persistent STOP, failed-read checkpoint preservation, observed-message suppression after approval, exact three-attempt cap and initial Halo-only scope.
- Final whole API_CO_ID rehearsal:68 passed, zero failures/skips,25.137seconds, including legacy webhook/standby/HTTPS boundaries and polling. Earlier29/67 counts preceded the final narrow command-scope guard.
- Full updated backend with isolated PostgreSQL enabled: **688 passed, zero failures, zero skipped**,546.568seconds, runner exit0. Log: backend/test-output/m85-final-postgres-regression.log (ignored). The snapshot preceded the final compatible Halo-only CLI scope guard; the final68-case provider suite ran afterwards and covers it. Counts are separate executions, not added totals. No operational migration or transaction mutation was performed.
- Current modifications: api_co_id_polling.py, run_api_co_id_polling.py, polling unit tests and this existing document. API key/Fernet key, main backend routes, existing providers, website, DNS, Coexistence, disabled webhook and operational transaction data are unchanged.

## Approved live activation — 2026-10-30

**READY_TO_RECEIVE_HALO**, not REAL_MESSAGE_PASS.

### Actual authorization

Operator explicitly requested one session of at most30minutes, three replies, one configured recipient, Halo/Katalog/Bantuan only, no proactive messages or live commerce/provisioning. In response to consent question call_c1741d11fef44e34b25e6303be1b09ba, the operator answered: "Nomor milik saya; saya setuju". This is the actual consent statement, not consent inferred from operator approval or a generated mock reference.

Approval record: `backend/.private/polling-live-approval-8256052c012f486cb666eab8f8fa6d45.json`. Its operator_approval and recipient_consent sections are the actual references used by the existing gate. The generated filename is only a local correlation ID; it is not claimed as an external approval ID. Scope is bound with an HMAC, without storing or displaying the full recipient number in the record/report.

### Preflight and activation evidence

- Sender and recipient differ and pass the accepted number pattern. Existing Fernet key passes validation and is unchanged.
- Scoped real GET passed with three inbound historical messages, matching exact recipient and WhatsApp business ID. No dependency on the failed optional conversation channel filter.
- Official GET webhooks returned200: exactly one matching BiConnect-FastAPI-Webhook and is_active=false. No webhook update performed.
- No other known project sender worker or active participating sender lease was found before launch. The previous observer was found already BLOCKED/inactive with send_armed=false; the polling lock was available. It was not force-killed and no queue was deleted.
- Existing prepared checkpoint retained. New approved session fence:2026-10-30T13:32:28.562006+00:00 (20:32:28WIB). Earlier history cannot trigger a reply.
- Worker launched hidden/independently with existing --worker --watch --commands all --approve-send --interval15 --run-seconds1800 mechanism. Commands all is within the current explicit authorization for Halo, Katalog and Bantuan; synonyms remain informational only. No code changes were needed for activation.
- Windows venv launcher PID36636 and interpreter PID37044 are one parent-child worker chain, not two independent workers. SQLite single-worker lock remains enforced.
- Child-process environment only: polling mode PILOT, genuine approval/consent record references and bounded expiry. backend/.env remains unchanged with its saved polling default OFF; webhook mode stays MOCK. No API/Fernet key copied into CLI arguments or logs.
- Actual stdout printed READY_TO_RECEIVE_HALO followed by multiple successful GET ticks with attempt_recorded=false. No proactive POST was made.

### Session limits and handoff

Expiry for sending: **2026-10-30 21:01:33 WIB** (14:01:33.988810UTC), less than30minutes from actual worker arming. Existing authorization is rechecked before polling/dispatch, so no reply may be sent after expiry. Cooldown10seconds, maximum3 attempts, durable deduplication and STOP persist. An uncertain SENDING/UNKNOWN outcome blocks further dispatch and is never automatically retried.

At the readiness check: remaining budget3; actual sends0; no outbound events. Operator may now send a NEW Halo from the configured test phone. API acceptance must be recorded separately from operator-confirmed phone receipt. Do not mark REAL_MESSAGE_PASS without that receipt confirmation.

Safe worker logs:

`backend/.private/polling-live-8256052c012f486cb666eab8f8fa6d45.out.log`

`backend/.private/polling-live-8256052c012f486cb666eab8f8fa6d45.err.log`

Activation validation:30 focused polling tests passed, zero failures/skips. Prior full688 and provider68 runs remain the unchanged-code regression baseline, not falsely claimed as rerun for this configuration-only activation. No public listener, tunnel, website/DNS, WhatsApp Coexistence, payment, Ruijie, commit or push change occurred.

## M8.6 closure — 30 Oktober 2026
Audit akhir: PARTIAL; Halo/Paket REAL_MESSAGE_PASS berdasarkan laporan screenshot operator. Pesan 2 tercatat IGNORED oleh whitelist polling. Budget terpakai 2/3. Saat audit sekitar 21:45 WIB worker sudah tidak aktif dan izin kedaluwarsa; penyebab exit historis tidak tercatat. Tidak ada pengiriman ulang. Lihat [laporan hasil pilot](API_CO_ID_LIVE_PILOT_RESULT.md) untuk bukti, batasan, dan rekomendasi M8.7. Catatan aktivasi di atas dipertahankan sebagai riwayat.
## M8.8 — menu dan reliability, OFFLINE ONLYPerubahan kompatibel: `--commands halo` tetap default; `--commands all` tetap whitelist teks lama. Scope baru `--commands menu` menambahkan Menu/Kembali/Batal dan angka ASCII 0–999. **Flag bukan persetujuan LIVE.** Tidak ada izin lama diperbarui, sender diaktifkan atau GET provider dilakukan pada milestone ini. Pilot lama tetap tutup; pengujian nyata memerlukan izin dan consent sesi baru yang mencakup menu numerik.Menu utama memakai navigasi teks yang sudah tersedia: Paket/Bantuan. Angka hanya merujuk katalog yang terakhir ditampilkan, bukan persetujuan pembelian. Alur offline: Halo → Paket → 2 → detail informasional → Menu. Angka di luar konteks, nomor salah atau katalog kedaluwarsa mendapat panduan membuka Paket. Menu/Kembali/Batal menghapus konteks pilihan. Tidak ada order, pembayaran atau voucher dibuat oleh router ini.State disimpan terenkripsi dalam tabel SQLite additive `polling_conversation`, terikat HMAC penerima dan binding sender/phone ID/key existing. TTL konteks 10 menit, diperbarui oleh interaksi menu yang diproses. Mapping nomor menyimpan kode paket saat katalog ditampilkan, bukan lookup urutan terbaru. Kode yang sudah hilang ditolak. State kedaluwarsa dibuang secara logis sebelum routing, bukan dihidupkan kembali oleh angka salah. Restart mempertahankan state, deduplikasi, STOP dan budget. Tidak ada migrasi PostgreSQL atau perubahan data pilot existing; tabel baru dibuat hanya saat store dibuka oleh launcher yang kelak diizinkan atau test sementara.Whitelist tidak dibuka untuk teks bebas: teks tidak dikenal dicatat IGNORED tanpa balasan, menghindari perluasan izin/pemakaian budget; pilihan numerik tidak dikenal diberi panduan. Media diabaikan. TEXT kosong/invalid ditolak schema sebelum checkpoint bergerak, dengan error aman; spasi saja tidak dikirim. Ini kebijakan fail-closed, bukan fitur percakapan generatif.Routing/state dan claim SENDING berada dalam transaksi SQLite yang sama; audit failure me-rollback state dan budget sebelum HTTP. Provider call tetap di luar transaksi. SENDING/UNKNOWN tetap memblokir retry setelah crash/hasil ambigu. ID outbound baru disimpan terenkripsi pada `polling_receipts`, atomik bersama status final; data historis tidak di-backfill. PROVIDER_ACCEPTED tidak diubah menjadi DELIVERED/READ tanpa bukti vendor.### Lifecycle dan penghentian`run_worker()` mencatat STARTING, RUNNING, STOPPING/STOPPED, EXPIRED atau FAILED beserta UTC timestamp pada `polling_lifecycle`; stdout hanya memuat kode aman. Startup sebelum store tersedia mencatat status di stdout/stderr. Audit persistence failure menghentikan worker; hard kill/power loss tetap tidak dapat menjamin event final dan tidak direkayasa.Penghentian normal: duration elapsed, satu tick selesai, Ctrl+C, STOP pelanggan, budget habis, atau `--stop-file <path-lokal>`. Operator dapat membuat file tersebut untuk meminta shutdown; file tidak dihapus/reset otomatis. Tunggu request HTTP in-flight selesai/timeout; hasil ambigu tidak diulang. Periksa event final dan proses sebelum restart. Izin expired diperiksa sebelum setiap tick/send dan mencatat EXPIRED.Retry hanya untuk READ_TRANSPORT_FAILED (maksimal dua retry, backoff 2/4 detik) dan READ_RATE_LIMITED (jeda konservatif 60 detik, maksimal dua retry). Retry tidak memajukan checkpoint jika pembacaan belum lengkap. Jeda dapat dipotong stop/duration. Nilai quota/Retry-After vendor belum diverifikasi; 60 detik bukan klaim kontrak vendor. Tidak ada retry POST, auth error, schema error atau ambiguous send. Lock OS existing tetap mencegah dua launcher lokal; ini bukan koordinasi antar-host.### Pengujian lokal amanPowerShell dari root workspace, lalu folder backend (hanya fake transport dan store sementara):```powershellSet-Location .\backend.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_api_co_id*.py' -q```Jangan jalankan launcher `--worker --approve-send` untuk rehearsal ini. Hasil aktual, batasan PostgreSQL dan status final dicatat pada bagian M8.8 di laporan hasil pilot.### Recovery preparation — 30 Oktober 2026GET-only recovery membuktikan sender connected dan inbound tersedia, tetapi consumer nyata tidak aktif: DEMO berjalan terpisah, polling OFF dan webhook Disabled. Lihat bagian recovery pada [laporan hasil](API_CO_ID_LIVE_PILOT_RESULT.md) untuk metadata provider yang perlu direview operator dan proposal30menit/3balasan yang masih PENDING_APPROVAL.Budget kini terikat approval hash untuk sesi baru yang sah. `attempts` tetap lifetime, bukan direset. Pada transisi permit, pemakaian legacy dipertahankan dan budget permit baru dimulai0; restart permit yang sama tidak membuat budget baru, dan berpindah kembali ke permit yang sudah dipakai ditolak. Tidak ada counter asli diubah atau izin nyata diterbitkan oleh persiapan offline ini. STOP/deduplikasi/cooldown/UNKNOWN berlaku lintas sesi, fence baru menolak history, dan scope menu tetap opt-in. Suite provider final93passed,0failed,0skipped. Jangan memakai ulang persetujuan Oktober30 pukul21:01 yang sudah kedaluwarsa.### M8.9 actual live completion — 30 October 2026**REAL_MESSAGE_PASS:** authorized scope menu pilot ran23:27:07–23:29:34 WIB. Halo → Paket →2 produced three distinct PROVIDER_ACCEPTED replies; official scoped GET subsequently reported READ / DELIVERED / READ. Operator explicitly confirmed all three replies received on the test phone with correct content, including14HARI_50GB detail. No historical messages replied to, no repeated send, no budget overrun. Worker automatically stopped with BUDGET_EXHAUSTED after3of3 attempts; both parent/interpreter process IDs were verified exited. No next session or24-hour activation was started.The preceding unused recovery worker was first stopped normally, preserving its0usage and audit. M8.9 used its own real operator approval, same single owner-consenting allowlist, a fresh fence and a new scoped budget; lifetime attempts now5 including two historical sends. Existing configuration/key/DEMO and provider settings are unchanged. Full timestamps, hashed message correlations, actual consent/receipt sources and limitations are in [the M8.9 result](API_CO_ID_LIVE_PILOT_RESULT.md). Past milestone PARTIAL results are retained as history; this success is scoped to the three informational live interactions only.M9 (31 October) updates DEMO conversations to the mandatory eight-package contract; it does not start this real worker or reuse the exhausted M8.9 approval. A fresh GET-only check confirmed connectivity while polling remained OFF and webhook Disabled. See [M9 report](M9_COMPLETE_WHATSAPP_AUTOMATION.md) for offline731-backend/final949-total evidence and the separate operational blockers. Do not route MOCK payment/voucher delivery to real WhatsApp by merely changing a mode flag.
