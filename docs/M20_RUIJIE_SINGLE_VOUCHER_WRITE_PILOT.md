# BICONNECT M20 — CONTROLLED RUIJIE OPEN API SINGLE-VOUCHER WRITE PILOT

**Document ID:** `DOC-M20-WRITE-PILOT-01`  
**Milestone:** M20  
**Status:** `M20_BLOCKED — STALE_PROVIDER_VOUCHER_RECONCILIATION_REQUIRED`  
**Date:** 2026-11-22  
**Target Package:** `BOT_1HARI_5GB` (Network Group `8141116`, User Group `741675`, Auth Profile `96141211864576049075804115818652`)  
**Safety Protocol:** `STOP_SALE=true` · Fail-Closed Inventory Preflight · Concurrency File Lock · Zero Live Commercial Transaction  

---

## 1. Executive Summary & Verdict

Milestone **M20** governs the execution of a strictly controlled single-voucher creation pilot via the official Ruijie Cloud Open API (`POST /service/api/open/auth/voucher/create/8141116`). The operation was initiated following an operator advisory that the previously activated `BOT_7HARI_30GB` voucher had been manually deleted from Ruijie Cloud.

In strict adherence to the **Phase 0 Mandatory Inventory Safety Preflight**, the BiConnect backend probed live Ruijie Cloud Open API endpoints prior to issuing any write request.

### Definitive Verdict: `M20_BLOCKED — STALE_PROVIDER_VOUCHER_RECONCILIATION_REQUIRED`

**Preflight Assessment:**
1. **Cloud Absence Verification FAILED:**  
   Live querying of Ruijie Cloud Open API (`GET /service/api/open/auth/voucher/getList/8141116?userGroupId=741679`) proved that the voucher with provider UUID `f152e95ddaa841899c59dbb09a5125e3` (masked code `r8***ae`) was **NOT deleted**. It remains live, reporting `status: "2"` (`IN_USE`), with `currentClients: 1`, `usedQuota: 2,507.0 MB`, and `usedTime: 1,566 min`.
2. **Local Production Inventory Gated:**  
   The corresponding inventory record `INV-2883BB16AFAB` has not yet been quarantined in the production vault (`/var/lib/biconnect/customer_vault.sqlite`). The operator instructed: *"Do not mutate production inventory merely to satisfy the preflight. If an additional production quarantine or status mutation is required, STOP and request separate explicit approval."*
3. **Write Execution Strictly Intercepted:**  
   Because the stale voucher was not deleted from Ruijie Cloud and remains unquarantined in production inventory, the write pilot controller **halted execution before dispatching `POST /service/api/open/auth/voucher/create/8141116`**. Exactly **0** write requests were sent to Ruijie Cloud.

---

## 2. Phase 0 Safety Preflight Matrix

| Check Domain | Target Indicator | Expected Criterion | Live Observed Value | Safety Gate Verdict |
| :--- | :--- | :--- | :--- | :---: |
| **Cloud Absence** | Provider UUID `f152e95ddaa841899c59dbb09a5125e3` | Voucher absent from Ruijie Cloud getList | **PRESENT** (`status: "2"`, `IN_USE`, clients=1) | **FAIL (BLOCKED)** |
| **Cloud Quota Telemetry** | Used Traffic & Online Duration | Zero or Absent | `usedQuota: 2507.0 MB`, `usedTime: 1566 min` | **FAIL (ACTIVE HARDWARE)** |
| **Local Status Safety** | `INV-2883BB16AFAB` in Production Vault | Status != `AVAILABLE` (Quarantined/Excluded) | Un-quarantined on VPS (`AVAILABLE`) | **FAIL (BLOCKED)** |
| **Write Interlock** | `POST /voucher/create` Dispatch | Blocked until all preflight gates PASS | Dispatch suppressed; zero calls made | **PASS (SAFEGUARDED)** |
| **Target User Group** | ID `741675` (`BOT_1HARI_5GB`) | Verified live against Cloud | Verified: 5,120 MB / 1,440 min / 1 dev / 5 Mbps | **PASS (VERIFIED)** |
| **Target Auth Profile** | ID `96141211864576049075804115818652` | Exact 32-character numeric ID | Verified live on user group `741675` | **PASS (VERIFIED)** |
| **Concurrency Lock** | `ruijie_write_pilot.lock` | Exclusive execution | Lock acquired & released cleanly | **PASS (VERIFIED)** |
| **Single-Voucher Limit**| `quantity == 1` | Strict enforcement | Hard-enforced by service schema | **PASS (VERIFIED)** |

---

## 3. Implementation of Write Pilot Safeguards (`backend/app/services/ruijie_write_pilot.py`)

The M20 architecture introduces production-grade safety mechanisms:

1. **`RuijieWritePreflight`**:
   - Programmatically executes Phase 0 checks before invoking the creation endpoint.
   - Probes Ruijie Cloud live via `GET /service/api/open/auth/voucher/getList/8141116` with pagination and UUID filtering.
   - Inspects the local vault for exclusion of `INV-2883BB16AFAB`.
   - Halts and returns `M20_BLOCKED` if any anomaly is detected.
2. **`RuijieSingleVoucherWritePilot`**:
   - Enforces a concurrency lock file (`.private/ruijie_write_pilot.lock`).
   - Generates a unique, non-repeating operation ID (`OP-M20-WRITE-PILOT-...`).
   - Limits creation strictly to `quantity = 1`. Any request for `quantity > 1` is immediately rejected.
   - Zero-Retry Ambiguity Boundary: On HTTP timeout or 5xx error, the service **never retries automatically**, returning `AMBIGUOUS_TIMEOUT_RECONCILIATION_REQUIRED`.
3. **`SecureVoucherStaging`**:
   - Automatically encrypts newly created vouchers with AES-256-GCM.
   - Generates an HMAC-SHA256 fingerprint.
   - Isolates vouchers in `.private/staged_vouchers.json` with `is_sellable: False` and `customer_id: None`, preventing exposure to the production fulfillment engine.

---

## 4. Required Operator Action for Milestone Progression

To unblock the real single-voucher creation pilot:

1. **Verify Manual Deletion in Ruijie Cloud Console:**  
   The voucher `r8***ae` (UUID `f152e95ddaa841899c59dbb09a5125e3`) was observed online and active. It must be explicitly terminated and deleted from the Ruijie Cloud dashboard under Network Group `8141116` -> Auth Profile / Vouchers.
2. **Authorize Atomic Production Vault Quarantine:**  
   Explicitly authorize updating `INV-2883BB16AFAB` from `AVAILABLE` to `QUARANTINED` with reason `CLOUD_ALREADY_IN_USE` in `/var/lib/biconnect/customer_vault.sqlite`.
3. **Re-run M20 Write Pilot:**  
   Once the preflight detects zero presence in Ruijie Cloud and confirmed local quarantine, the system will proceed to dispatch the authorized `quantity = 1` creation request.
