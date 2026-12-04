# BiConnect M15.3 — WhatsApp Live Pilot Execution & Hardening Report

**Execution Timestamp:** 2026-11-14 14:15:55 UTC (21:15:55 WIB)  
**Investigation Timestamp:** 2026-11-14 15:30:00 UTC (22:30:00 WIB)  
**Status:** `M15_3_ENGINEERING_READY — META_ACCOUNT_RESTRICTED`  
**Operator Approval Ref:** `M15.3-APPROVAL-20261114`  
**Tester Consent Ref:** `M15.3-OPERATOR-TESTER-CONSENT-20261114`  
**Authorized Tester:** `628956***4660` (Masked: `62895618314660`)  
**Business Sender:** `+62 851-2111-4667` (ID: `cmvua5domzxbljk9gl7u598tx`, Meta WABA ID: `938285798175147`)  
**Permanent Ingress:** `https://api.biconnect.click/webhooks/api-co-id/native` (ID: `cmwgh1u3g3d50kd0m6h45fdpu`)  

---

## 1. Executive Summary

During the authorized WhatsApp Live Pilot on 2026-11-14, the inbound webhook pipeline, HMAC-SHA256 signature verification, sender allowlist enforcement, durable inbox enqueueing, asynchronous worker execution, and native interactive message payload composition succeeded flawlessly on the production VPS without laptop dependency.

However, delivery of the outbound response to the tester's handset failed. An investigation through the official API.CO.ID message status query endpoint revealed that while the provider's HTTP API synchronously accepted the dispatch (`HTTP 200 OK`, Provider Message ID `cmwgi62b23moikd0mgbdac6tx`), Meta asynchronously rejected delivery with:
```json
{
  "code": 131031,
  "message": "Akun WhatsApp Business Anda dikunci karena melanggar kebijakan"
}
```

Production VPS was immediately restored to safe `MOCK` mode, emergency stop was activated (`/var/lib/biconnect/api-co-id-pilot.stop`), and all API.CO.ID webhooks were set to inactive (`is_active: False`).

Extensive offline application hardening was executed to resolve poison-message queue contention, decouple provider acceptance from handset delivery, enforce automatic fail-closed pilot shutdown on Meta account restrictions, implement outbox delivery reconciliation, expand Indonesian greeting allowlists, pass all 1,111 backend unit tests and 232 Linux transaction tests, and build an official release artifact `v2026.11.15-m15.3-20261115T045718Z-44d7aa77af`.

---

## 2. Inbound Pipeline Execution & Outbound Failure Investigation

### 2.1 Inbound Pipeline Verification
1. **Inbound Webhook Delivery:** Handset sent message `"Halo"` to `+62 851-2111-4667`. API.CO.ID delivered webhook event `message.received` to `https://api.biconnect.click/webhooks/api-co-id/native`.
2. **HMAC Signature & Allowlist:** Webhook signature verified with permanent secret; tester handset `628956***4660` matched allowlist.
3. **Durable Inbox:** Committed to encrypted SQLite table `api_co_id_pilot_inbox`. Immediate HTTP 200 returned to provider within 180ms.
4. **Worker Processing:** `biconnect-worker` picked up the event, verified session context, and composed a native interactive list menu (8 packages and customer options).
5. **Provider Acceptance:** Dispatched to `https://chat.api.co.id/api/v1/public/messages/send`. API.CO.ID returned:
   - HTTP Status: `200 OK`
   - Provider Message ID: `cmwgi62b23moikd0mgbdac6tx`

### 2.2 Handset Non-Delivery & Root Cause Tracing
Handset operator reported **zero incoming messages**. Deep investigation via API.CO.ID conversation and message status API revealed:
- **Message Record:**
  - `id`: `cmwgi62b23moikd0mgbdac6tx`
  - `status`: `FAILED`
  - `error.code`: `131031`
  - `error.message`: `Akun WhatsApp Business Anda dikunci karena melanggar kebijakan`
  - `error.type`: `Meta Policy Restriction`
- **Root Cause:** Meta WhatsApp Business Account (`WABA ID: 938285798175147`) has been locked/restricted by Meta for business policy review. When locked:
  - Meta continues to accept and forward inbound webhooks.
  - API.CO.ID accepts outbound API calls into its queue.
  - Meta rejects all outbound transmission attempts with Error 131031.
  - Resolving this blocker requires the account owner/operator to complete the policy appeal in Meta Business Support Home (Account Quality).

---

## 3. Production Safe State Restoration

Production environment was immediately restored to safe standby mode:
1. **Emergency Stop Created:** `/var/lib/biconnect/api-co-id-pilot.stop` created on VPS.
2. **Configuration Restored:** `/etc/biconnect/biconnect.env` restored to clean pre-pilot backup:
   - `BICONNECT_STOP_SALE_ENABLED=true`
   - `BICONNECT_API_CO_ID_MODE=MOCK`
   - `BICONNECT_API_CO_ID_NATIVE_ENABLED=false`
   - `BICONNECT_API_CO_ID_NATIVE_WEBHOOK_MODE=OFF`
   - `BICONNECT_DOKU_MODE=sandbox`
   - `BICONNECT_DOKU_PRODUCTION_ENABLED=false`
   - `BICONNECT_DOKU_CHECKOUT_ENABLED=false`
   - `BICONNECT_RUIJIE_MODE=mock`
3. **Webhooks Confirmed Inactive:** Verified directly against `GET https://chat.api.co.id/api/v1/public/webhooks`:
   - Permanent webhook `cmwgh1u3g3d50kd0m6h45fdpu`: `is_active: False`
   - Diagnostic webhook `cmwdcn2t8vvv4jk9gr6i98sl7`: `is_active: False`
   - Legacy tunnel webhook `cmvxo1zx2t39jjk9geiifegm2`: `is_active: False`
4. **Service Health:** `biconnect-backend`, `biconnect-worker`, `cloudflared`, and `nginx` active and healthy.

---

## 4. Offline Hardening Implemented

| Item | Problem / Gap Identified | Hardening Implemented | Verified Files |
|---|---|---|---|
| **Poison Message Handling** | Unrecognized input (e.g. `"P"`) threw `ProviderProblem: ACTION_OUT_OF_SCOPE`, blocking the FIFO queue. | `prepare_one()` catches `ProviderProblem` & `ValidationError`. User input errors -> `IGNORED_UNSUPPORTED`; context mismatches -> `REJECTED_SELECTION`. Queue never blocks. | [`backend/app/integrations/whatsapp/api_co_id_durable_pilot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/api_co_id_durable_pilot.py#L350-L400) |
| **Greeting Lexicon** | Short Indonesian opener `"P"` / `"Tes"` rejected as out of scope. | Added `'p'`, `'ping'`, `'tes'`, `'test'` to `compose()` greeting allowlist. | [`backend/app/integrations/whatsapp/native_information.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/native_information.py#L43) |
| **Outbound Budget** | Hardcoded limit was 3 instead of operator authorized 30. | Standardized `PILOT_BUDGET = 30` with atomic check in SQLite. | [`backend/app/integrations/whatsapp/api_co_id_durable_pilot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/api_co_id_durable_pilot.py#L35) |
| **Delivery State Decoupling** | Outbound HTTP 200 was falsely marked as `DELIVERED`. | HTTP 200 now marks `ACCEPTED`. `DELIVERED` requires authentic receipt or reconciliation. Distinct state machine: `ACCEPTED` -> `SENT` -> `DELIVERED` -> `READ` / `FAILED` / `UNKNOWN`. | [`backend/app/integrations/whatsapp/api_co_id_durable_pilot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/api_co_id_durable_pilot.py#L535-L620) |
| **Delivery Webhook Receipts** | Receipts (`message.sent`, `message.delivered`, `message.failed`) were ignored. | Implemented `handle_receipt()` with status precedence and error capturing. | [`backend/app/integrations/whatsapp/api_co_id_durable_pilot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/api_co_id_durable_pilot.py#L570-L620) |
| **Outbox Reconciliation** | If delivery receipts are disabled/undelivered, outbox remains indefinitely `ACCEPTED`. | Implemented `reconcile_outbox()` polling official conversation messages (`GET /api/v1/public/conversations/{recipient}/messages?limit=10`). | [`backend/app/integrations/whatsapp/api_co_id_durable_pilot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/api_co_id_durable_pilot.py#L626-L701) |
| **Automatic Meta Restriction Suspension** | Error 131031 allowed worker to continue futile dispatches. | On detection of Error 131031 or policy suspension, `disable("ACCOUNT_RESTRICTED_131031")` touches emergency stop file, marks control table disabled, and records audit. | [`backend/app/integrations/whatsapp/api_co_id_durable_pilot.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/integrations/whatsapp/api_co_id_durable_pilot.py#L281-L290) |
| **Worker Background Loop** | Worker only processed inbox/outbox, not delivery reconciliation. | Added `reconcile_outbox()` observation to `BiConnectOutboxWorker` tick loop. | [`backend/app/services/outbox_worker.py`](file:///c:/Users/CYBORG/BiConnect/backend/app/services/outbox_worker.py#L279) |

---

## 5. Verification & Quality Gates

### 5.1 Durable Pilot Test Suite
- **Command:** `python -m unittest backend/tests/test_api_co_id_durable_pilot.py`
- **Result:** **23 PASS, 0 FAIL, 0 ERROR (0.732s)**
- **Coverage:**
  - `test_http_200_records_accepted_not_delivered` (PASS)
  - `test_delivery_receipt_transitions_to_delivered_and_read` (PASS)
  - `test_account_restriction_131031_receipt_suspends_pilot_fail_closed` (PASS)
  - `test_conversation_reconciliation_detects_131031_and_suspends` (PASS)
  - `test_terminal_and_ambiguous_states_never_resent` (PASS)
  - `test_selection_mismatch_classified_as_rejected_selection` (PASS)
  - `test_unsupported_text_event_is_ignored_without_holding_queue` (PASS)
  - `test_webhook_auth_allowlist_and_duplicate_are_atomic` (PASS)
  - `test_persistent_budget_rate_limit_and_emergency_disable` (PASS)

### 5.2 Full Backend Regression Suite
- **Command:** `python -m unittest discover -s backend/tests -p test_*.py`
- **Result:** **Ran 1,111 tests in 197.587s: OK (889 PASS, 0 FAIL, 0 ERROR, 222 SKIP)**
- **Note:** 222 skipped tests are PostgreSQL-specific integration suites (production uses SQLite).

### 5.3 Linux Deployment Transaction Suite
- **Command:** `wsl -d Ubuntu -- bash /mnt/c/Users/CYBORG/BiConnect/deploy/scripts/test_release_transaction.sh`
- **Result:** **PASS=232 FAIL=0 SKIP=0**
- **Coverage:** Atomic directory switching, symlink integrity, permissions, rollback semantics, file integrity.

---

## 6. Official Release Artifact

An official code-only release artifact containing all hardening was produced:

- **Release Tag:** `v2026.11.15-m15.3-20261115T045718Z-44d7aa77af`
- **Archive Path:** `backend/test-output/releases/v2026.11.15-m15.3-20261115T045718Z-44d7aa77af/v2026.11.15-m15.3-20261115T045718Z-44d7aa77af.tar.gz`
- **SHA-256 Checksum:** `afb273de502a88ed643a524db2ab3fa68bf644cfd4e3aafb019fcd58f14fa950`
- **Manifest File:** `backend/test-output/releases/v2026.11.15-m15.3-20261115T045718Z-44d7aa77af/MANIFEST.json`
- **File Inventory:** 163 release files (0 symlinks, LF line endings, 0 plaintext secrets).
- **Archive Smoke Test:** `ARCHIVE_IMPORT_HEALTH_READINESS_SMOKE: PASS`
- **Deployment Status:** **NOT DEPLOYED** (held in accordance with safety instructions pending operator approval and Meta account restoration).

---

## 7. Operator Reactivation Playbook (Post-Meta Unlock)

When Meta resolves the policy restriction on WABA ID `938285798175147`:

1. **Verify Meta Account Status:**
   - Confirm in Meta Business Suite > Account Quality that the WhatsApp Business Account status is **Active** / **Normal**.
   - Send a manual template or test message from API.CO.ID web console to verify Meta delivery.
2. **Deploy M15.3 Release:**
   - Execute authorized release deployment of artifact `v2026.11.15-m15.3-20261115T045718Z-44d7aa77af` to `/opt/biconnect/releases/`.
   - Verify health and readiness via `deploy/scripts/healthcheck.sh`.
3. **Re-activate Webhook Callback:**
   - Operator enables webhook `cmwgh1u3g3d50kd0m6h45fdpu` on API.CO.ID console or via API (`is_active: True`).
4. **Trigger Authorized Live Pilot:**
   - Remove `/var/lib/biconnect/api-co-id-pilot.stop`.
   - Execute `activate_api_co_id_pilot.py` with authorized reference and budget (30).
   - Tester handset sends `"Halo"`.
   - Verify outbox status transitions from `ACCEPTED` to `DELIVERED` via `reconcile_outbox()`.
