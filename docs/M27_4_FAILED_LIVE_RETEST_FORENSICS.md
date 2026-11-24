# BICONNECT M27.4 — FAILED LIVE RETEST FORENSICS & SAFE CONTAINMENT REPORT

**Milestone:** BICONNECT M27.4 — LIVE RETEST INCIDENT INVESTIGATION  
**Final Verdict:** `M27_4_FAILED_RETEST_ROOT_CAUSE_CONFIRMED — PRODUCTION_RESTORED`  
**Root Cause Classification:** `K. META_ERROR_131031` (Meta WhatsApp Cloud API Account Policy Restriction / Lock)  
**Production Host:** VPS `139.190.99.196`  
**Production Release:** M21.1 (commit `8b91e02`)  
**BiConnect WhatsApp Number:** `+62 851-2111-4667` (E.164: `6285121114667`)  
**Authorized Tester:** `+62 895-6183-14660` (Masked: `628***4660`)  
**Target WABA ID:** `938285798175147`  
**Execution Timestamp:** 2026-11-24 17:46:27 WIB (`2026-11-24T10:46:27Z` UTC)  
**Inbound Webhook Time:** 2026-11-24 17:50:51 WIB (`2026-11-24T10:50:51Z` UTC)  
**Outbound Dispatch Time:** 2026-11-24 17:50:55 WIB (`2026-11-24T10:50:55Z` UTC)  
**Containment Timestamp:** 2026-11-24 17:51:04 WIB (`2026-11-24T10:51:04Z` UTC)  

---

## 1. Executive Summary & Incident Timeline

During the authorized 15-minute M27.4 single-message controlled live retest on production VPS `139.190.99.196`, the authorized tester dispatched `"Halo"` from handset `+62 895-6183-14660` to BiConnect official number `+62 851-2111-4667`.

The BiConnect platform performed **100% of its engineering responsibilities without failure**:
1. **Inbound Webhook:** Received from API.CO.ID IP `145.79.8.88` at `17:50:51 WIB`, passed HMAC signature verification, passed tester allowlist check, and was enqueued into the isolated database `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` as inbox row `4b0c03720054c25f11a12f7700c56f341e8bfe71b4bf86e5f245d42f7fb9d3d3`.
2. **Interactive Reply Preparation:** `prepare_one()` parsed the inbound message and generated the initial Main Menu interactive selection with fallback text into outbox row 1 (`status='PENDING'`).
3. **Lease Acquisition & Dispatch:** The background worker claimed row 1, acquired an exclusive sender lease on `/opt/biconnect/shared/.private/whatsapp-transports.sqlite` without permission errors (conclusively proving the M27.3 SQLite permission repair works in live production), and executed HTTP POST to `https://chat.api.co.id/api/v1/public/messages/send`.
4. **Provider Acceptance:** API.CO.ID responded with `HTTP/1.1 200 OK`, assigning provider message ID `cmwukqf9240f7ldnqapzykhi5` and Meta WAMID `wamid.HBgONjI4OTU2MTgzMTQ2NjAVAgARGBRDRUU4QUZFMTNGMDY5NTI5QTREMAA=`. Outbox row 1 transitioned to `ACCEPTED`.
5. **Downstream Delivery Failure:** 5 seconds later (`17:51:00 WIB`), API.CO.ID conversation reconciliation reported that Meta Cloud API rejected delivery with:
   $$\mathbf{131031: \ Akun \ WhatsApp \ Business \ Anda \ dikunci \ karena \ melanggar \ kebijakan.}$$
6. **Automated Containment:** The BiConnect pilot store immediately detected the policy lock, marked outbox row 1 `FAILED`, disabled the pilot store (`ACCOUNT_RESTRICTED_131031`), and the host auto-containment daemon restored `MOCK` mode, touched emergency stop `/var/lib/biconnect/api-co-id-pilot.stop`, and restarted services at `17:51:04 WIB` (under 10 seconds from error detection).

---

## 2. Priority 0 — Immediate Safe Containment Verification

Production VPS `139.190.99.196` was completely contained and restored to safe `MOCK` mode before starting forensic analysis:

| Containment Check | Configured Value | Verified Effective State | Status |
| :--- | :--- | :--- | :--- |
| **Emergency Stop File** | `/var/lib/biconnect/api-co-id-pilot.stop` | Mode `0644`, verified present | ✅ ACTIVE |
| **BICONNECT_API_CO_ID_MODE** | `MOCK` | Verified in `/proc/202405/environ` and `/proc/202406/environ` | ✅ MOCK |
| **BICONNECT_STOP_SALE_ENABLED** | `true` | Verified in process environments | ✅ ENFORCED |
| **BICONNECT_API_CO_ID_NATIVE_ENABLED** | `false` | Verified in `/etc/biconnect/biconnect.env` | ✅ DISABLED |
| **BICONNECT_DOKU_MODE** | `sandbox` | Verified in process environments | ✅ SANDBOX |
| **BICONNECT_RUIJIE_MODE** | `mock` | Verified in process environments | ✅ MOCK |
| **biconnect-backend.service** | PID `202405` | Responding `200 OK` on `/health` | ✅ HEALTHY |
| **biconnect-worker.service** | PID `202406` | Worker initialized in `MOCK` mode | ✅ HEALTHY |
| **Watchdog PID 200601** | Terminated | No residual processes running | ✅ TERMINATED |
| **Tracer PID 200602** | Terminated | Auto-containment script exited cleanly | ✅ TERMINATED |
| **Voucher Inventory** | 39 AVAILABLE, 1 QUARANTINED | `INV-388279CFE5E1` untouched | ✅ INTACT |

---

## 3. Priority 1 — Immutable Forensic Evidence Preservation

All runtime evidence, databases, logs, and dumps were preserved in dedicated read-only storage at `/var/backups/biconnect/forensics/m27_4_20261124/`:

1. **`api-co-id-pilot-m27-4.sqlite.bak` (53,248 bytes):** SQLite `.backup` of the isolated M27.4 database taken immediately after containment.
2. **`api-co-id-pilot-m27-4.dump.sql` (10,847 bytes):** Full SQL schema and table dump of all inbox, outbox, control, and audit rows.
3. **`api-co-id-pilot-m27-2.sqlite.preserved` (53,248 bytes):** Preserved copy of the historical M27.2 database (remained untouched with 0 handles).
4. **`journal_services_m27_4.log` (8,189 bytes):** Complete systemd journal log for `biconnect-backend` and `biconnect-worker` during the pilot window.
5. **`m27_4_trace.log` (4,858 bytes):** Second-by-second execution and auto-containment trace log.
6. **`nginx_whatsapp_access.log` (957 bytes):** Nginx HTTP access log showing inbound webhook POST from `145.79.8.88`.
7. **`api_co_id_conversation_messages.json`:** Direct authenticated API.CO.ID message API payload proving downstream Meta Error 131031.

---

## 4. Priority 2 — Inbound Webhook Trace ("Halo")

- **Inbound Message ID (Provider):** `cmwukqc3s40ecldnq15vyhgpo`
- **Inbound WAMID:** `wamid.HBgONjI4OTU2MTgzMTQ2NjAVAgASGCBBQzI3OEMxNENBREQ5MDU3NEE3NkFDREIyNDEwN0I2MQA=`
- **Sender Handset:** `+62 895-6183-14660` (Masked: `628***4660`)
- **Recipient Phone ID:** `cmvua5domzxbljk9gl7u598tx`
- **Inbound Timestamp (Provider):** `2026-11-24T10:50:49.000Z` (`17:50:49 WIB`)
- **Webhook Arrival at VPS:** `2026-11-24 17:50:51 WIB` (`POST /webhooks/api-co-id/native HTTP/1.1 200 OK`, size 55 bytes)
- **Signature Verification:** PASSED (HMAC SHA-256 match).
- **Allowlist Verification:** PASSED (`62895618314660` match).
- **Freshness Verification:** PASSED (elapsed delta ~2.0 seconds $\le 300\text{s}$).
- **Deduplication:** PASSED (`api_co_id_pilot_inbox_aliases` recorded alias hash `92c14799d9e77ff88a61dc73cad1a38038aba8181aad557fd97ffaf5658b6b9c`).
- **Inbox Record:** Inserted as ID `4b0c03720054c25f11a12f7700c56f341e8bfe71b4bf86e5f245d42f7fb9d3d3` with status `RECEIVED`, then updated to `PREPARED`.
- **Classification:** **G. Was queued successfully.**

---

## 5. Priority 3 & 5 — Outbound Dispatch & Provider Error Trace

The outbound reply dispatch sequence progressed as follows:

```mermaid
sequenceDiagram
    autonumber
    participant T as Tester (+62 895-6183-14660)
    participant N as Nginx & FastAPI
    participant Q as Isolated Pilot DB (m27-4)
    participant W as BiConnect Worker
    participant L as Transport Lease DB
    participant P as API.CO.ID Gateway
    participant M as Meta WhatsApp Cloud API

    T->>P: Send "Halo" (17:50:49 WIB)
    P->>N: POST /webhooks/api-co-id/native (17:50:51 WIB)
    N->>Q: Insert Inbox & Alias (RECEIVED)
    W->>Q: prepare_one() -> Outbox Row 1 (PENDING)
    W->>Q: _claim() -> Outbox Row 1 (SENDING)
    W->>L: sender_lease(+62 851-2111-4667) -> Acquired (0660 OK)
    W->>P: POST /messages/send (Interactive Main Menu)
    P-->>W: HTTP 200 OK (provider_id: cmwukqf9240f7ldnqapzykhi5)
    W->>Q: Update Outbox (ACCEPTED -> SENT)
    P->>M: Forward downstream to Meta Cloud API
    M-->>P: ERROR 131031 (Account Policy Restriction)
    W->>P: reconcile_outbox() (17:51:00 WIB)
    P-->>W: remote_status=FAILED, code=131031
    W->>Q: Update Outbox Row 1 (FAILED, error=131031)
    W->>Q: disable("ACCOUNT_RESTRICTED_131031")
    Note over N,W: Auto-Containment triggers -> MOCK restored (17:51:04 WIB)
```

### Exact Outbox Database Row 1 Telemetry
- **Row ID:** `1`
- **Inbound Reference:** `4b0c03720054c25f11a12f7700c56f341e8bfe71b4bf86e5f245d42f7fb9d3d3`
- **Recipient:** `+62 895-6183-14660`
- **Initial Provider HTTP Status:** `200 OK`
- **Assigned Provider Message ID:** `cmwukqf9240f7ldnqapzykhi5`
- **Assigned Meta WAMID:** `wamid.HBgONjI4OTU2MTgzMTQ2NjAVAgARGBRDRUU4QUZFMTNGMDY5NTI5QTREMAA=`
- **Terminal Status:** `FAILED`
- **Attempt Count:** `1` (Zero automatic retries attempted)
- **Last Error:** `131031: Akun WhatsApp Business Anda dikunci karena melanggar kebijakan.`

---

## 6. Priority 4 — Database Path Consistency Audit

A strict path consistency check across all services proved 100% architectural alignment:

| Component | Path Read From | Effective SQLite Database Path | Verified Handle Count |
| :--- | :--- | :--- | :--- |
| **Activation Script** | CLI `--database-path` | `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` | 0 (ephemeral run) |
| **FastAPI Backend** | `config.api_co_id_pilot_database_path` | `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` | Active during pilot |
| **Background Worker** | `settings.api_co_id_pilot_database_path`| `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` | Active during pilot |
| **Shutdown Script** | `settings.api_co_id_pilot_database_path`| `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` | 0 (ephemeral run) |
| **Watchdog Process** | `/etc/biconnect/biconnect.env` | `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` | 0 (timer daemon) |
| **Tracer Daemon** | Hardened bash script | `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` | Monitored read-only |
| **Historical M27.2 DB** | Forensic evidence | `/var/lib/biconnect/api-co-id-pilot.sqlite` | **0 handles (untouched)** |

---

## 7. Priority 6 — Watchdog and Auto-Containment Audit

1. **Watchdog PID 200601:**
   - Launch: `17:46:27 WIB`. Scheduled expiration: `18:01:27 WIB` (900 seconds).
   - Did it trigger prematurely? **NO.** It was still sleeping when the transaction completed. Terminated cleanly during containment.
2. **Auto-Containment Tracer PID 200602:**
   - Monitored `/var/lib/biconnect/api-co-id-pilot-m27-4.sqlite` and service journals.
   - Did it disarm the pilot prematurely? **NO.**
   - Sequence:
     - `17:50:52 WIB`: Logged `[INBOX_EVENT]`.
     - `17:50:54 WIB`: Logged `[OUTBOX_EVENT] Outbox updated: 1|SENDING|1|`.
     - `17:50:56 WIB`: Logged `[OUTBOX_EVENT] Outbox updated: 1|SENT|1|`.
     - `17:51:01 WIB`: Logged `[OUTBOX_EVENT] Outbox updated: 1|FAILED|1|131031...`.
     - `17:51:01 WIB`: Triggered fail-closed containment **only after** outbox reached terminal `FAILED` status.
     - `17:51:04 WIB`: Completed containment and verified `MOCK` mode restored.

---

## 8. Priority 7 — Confirmed Root Cause Classification

$$\mathbf{PRIMARY \ ROOT \ CAUSE: \ K. \ META\_ERROR\_131031}$$

### Technical Findings & Evidence
1. **Application Layer Perfection:**
   - Nginx, FastAPI backend, SQLite transaction engine, worker daemon, and transport lease synchronization functioned flawlessly.
   - The M27.3 SQLite permission repair on `/opt/biconnect/shared/.private/whatsapp-transports.sqlite` was validated in live production. Lease acquisition succeeded immediately without error.
2. **API.CO.ID Gateway Integration:**
   - Webhook ingress and authenticated outbound POST to `https://chat.api.co.id/api/v1/public/messages/send` operated with HTTP 200 OK.
3. **Meta Downstream Policy Block:**
   - The operator-reported "Meta portfolio review approval on November 23, 2026" did not lift the phone number / WABA restriction for Cloud API outbound messaging.
   - Meta Cloud API returned Error `131031`: *"Akun WhatsApp Business Anda dikunci karena melanggar kebijakan."*
   - Because Meta enforces this policy lock downstream, no automated outbound WhatsApp message can be delivered until the business account restriction is formally appealed and resolved directly in Meta Business Suite / WhatsApp Account Review.

---

## 9. Priority 8 — Safe Local Regression Test Results

A dedicated forensic test suite was created in `backend/tests/test_m27_4_live_retest_forensics.py` and executed against the live Python environment on VPS:

```text
test_01_inbound_halo_enqueued_successfully ... ok
test_02_outbox_prepared_and_claimed_with_lease ... ok
test_03_outbound_http_200_accepted_and_reconciles_to_sent ... ok
test_04_reconciliation_detects_meta_131031_and_disables_pilot ... ok
test_05_no_retries_after_131031_fail_closed ... ok
test_06_commercial_boundary_preserved ... ok

Ran 6 tests in 1.254s
OK
```

All 6 test cases passed, conclusively verifying:
- Inbound "Halo" webhook processing.
- Lease acquisition without permission failures.
- Zero retry policy on failure (`attempts=1`).
- Automatic fail-closed containment upon encountering Error 131031.
- Complete commercial boundary preservation (`STOP_SALE=true`).

---

## 10. Operational Summary & Operator Action Items

> [!CAUTION]
> **NO FURTHER LIVE MESSAGING ATTEMPTS SHOULD BE MADE.**
> Repeated messaging attempts against an account restricted under Meta Error 131031 will not succeed and may jeopardize account standing.

### Operator Actions Required:
1. **Meta Business Manager Investigation:**
   - Navigate to Meta Business Manager $\to$ **Business Support Home** $\to$ **WhatsApp Accounts**.
   - Inspect WABA ID `938285798175147` and Phone Number `+62 851-2111-4667`.
   - Review the specific policy violation notice associated with Error 131031 (e.g. Commerce Policy, Terms of Service, or verification tier).
   - Submit an official review appeal directly to Meta.
2. **API.CO.ID Support Ticket:**
   - Provide API.CO.ID support with:
     - WABA ID: `938285798175147`
     - Phone Number ID: `cmvua5domzxbljk9gl7u598tx`
     - Provider Message ID: `cmwukqf9240f7ldnqapzykhi5`
     - Meta WAMID: `wamid.HBgONjI4OTU2MTgzMTQ2NjAVAgARGBRDRUU4QUZFMTNGMDY5NTI5QTREMAA=`
     - Error Code: `131031`
   - Request clarification on why Meta Cloud API reports the account is locked despite portfolio review approval.
3. **Production State:**
   - Production VPS `139.190.99.196` remains safely locked in `MOCK` mode, emergency stop active, and `STOP_SALE=true`.
