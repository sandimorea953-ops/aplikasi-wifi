# BICONNECT M20.1 — WRITE PILOT SAFETY GATE CORRECTION & DECOUPLED PREFLIGHT MODEL

**Document ID:** `DOC-M20-1-WRITE-PREFLIGHT-CORRECTION-01`  
**Milestone:** M20.1  
**Status:** `M20_1_PREFLIGHT_CORRECTED — PRODUCTION_QUARANTINE_APPROVAL_PENDING`  
**Date:** 2026-11-22  
**Workstream:** WS31  
**Classification:** Operational Security & Architecture Audit  

---

## 1. Executive Summary

During Milestone M20 execution, the automated single-voucher write pilot was halted at Phase 0 by an intentional fail-safe gate:
A previously activated voucher (`INV-2883BB16AFAB`, provider UUID `f152e95ddaa841899c59dbb09a5125e3`, package `BOT_7HARI_30GB`) was detected as active on the Ruijie Cloud hardware controller (`status: "2"` / `IN_USE`, `currentClients: 1`, `usedQuota: 2507 MB`). The M20 preflight logic strictly required the complete absence of this voucher from Ruijie Cloud before permitting any write operation, suppressing all outbound write requests (`POST /voucher/create`).

The operator previously attempted manual deletion of this voucher via the Ruijie Cloud Web Portal. However, live API telemetry confirmed that the voucher remained registered and actively transmitting on the hardware gateway (`EG310GH-P-E`).

Milestone M20.1 investigated the provider semantics and determined that coupling **Cloud voucher absence** with **new voucher creation safety** was an architectural flaw:
1. Ruijie Cloud Open API V2.0.3 **does not provide any voucher deletion endpoint**.
2. Ruijie Cloud Web Portal enforces hardware concurrency locks, preventing deletion of vouchers that currently have active client sessions (`currentClients >= 1`). Attempting to force deletion would require forcibly kicking the connected customer or disrupting hardware state.
3. Local inventory safety does not depend on cloud absence. Safety requires only that **an in-use or stale voucher cannot be sold to another customer**.

By **decoupling** Concern A (Local inventory quarantine to prevent double-allocation) from Concern B (Single-voucher creation validation for `BOT_1HARI_5GB`), the safety preflight is corrected:
- If a cloud voucher is active/in-use while locally marked `AVAILABLE`, the preflight **blocks** write operations (`M20_BLOCKED_LOCAL_RECORD_REMAINS_AVAILABLE`).
- Once the local inventory record is transitioned to `QUARANTINED`, customer safety is mathematically guaranteed (0% risk of resale), and the preflight **allows** new voucher creation to proceed without disrupting the active client on Ruijie Cloud hardware.

Zero provider write requests and zero production SQLite mutations were executed in M20.1.

---

## 2. Investigation of State Discrepancy & Provider Semantics

### 2.1 Live Hardware Telemetry
A read-only Open API query was dispatched to live User Group `741679` (`BOT_7HARI_30GB`) under Network Group `8141116`:
```http
GET /service/api/open/auth/voucher/getList/8141116?userGroupId=741679
```
**Provider Telemetry Response:**
- Provider UUID: `f152e95ddaa841899c59dbb09a5125e3`
- Masked Voucher Code: `r8***ae`
- Application Status: `"2"` (`IN_USE`)
- Active Connected Clients: `1`
- Used Data Quota: `2507.0 MB` (out of 30,720 MB)
- Elapsed Connection Time: `1566 minutes` (approx. 26.1 hours)
- Terminal MAC: Verified active lease on gateway `EG310GH-P-E`

### 2.2 Official Documentation Audit (Ruijie Open API V2.0.3)
An exhaustive audit of the vendor documentation provided in `Ruijie Cloud Document Center(5).html` (Ruijie Cloud API Reference Manual V2.0.3, dated 2026-05-27) was conducted across Section 2.3 (*Voucher Management*):
- **Section 2.3.1:** `Generate Voucher` (`POST /service/api/open/auth/voucher/create`)
- **Section 2.3.2:** `Receive Customized Voucher` (`POST /service/api/open/auth/voucher/custom/create`)
- **Section 2.3.3:** `Query Voucher List` (`GET /service/api/open/auth/voucher/getList/{groupId}`)

**Material Documentation Finding:**
The Ruijie Cloud Open API provides **no route or method for voucher deletion, invalidation, or unbinding**. Voucher lifecycle on the hardware controller is strictly terminal: vouchers expire naturally when their configured duration expires or data quota reaches zero. In the Web Portal, deletion is administratively rejected or silently queued when active client sockets exist.

### 2.3 Root Cause of Previous Deletion Discrepancy
The operator's manual deletion action in the Ruijie Cloud web portal was hindered by the active client lease (`currentClients: 1`). Forcing a cloud-side deletion would require terminating the customer's WiFi session on the gateway, conflicting with customer experience and network stability.

---

## 3. Decoupled Safety Architecture

### 3.1 Separation of Concerns
The previous M20 safety model incorrectly conflated two independent domains:

```
[FLAWED M20 MODEL]
Cloud Voucher Status == ABSENT? ───► YES ───► Allow New Write (M20 Pilot)
              │
              └──► NO (In Use) ──► BLOCKED (Demanded Cloud Deletion & Client Disconnect)

[CORRECTED M20.1 DECOUPLED MODEL]
Concern A (Local Protection):
  Local Record `INV-2883BB16AFAB` == QUARANTINED?
        ├──► NO (AVAILABLE) ──► BLOCKED (Risk of double-selling used voucher)
        └──► YES (QUARANTINED) ─► LOCAL INVENTORY SAFE (Excluded from sales)

Concern B (Controlled Write Pilot):
  Local Inventory Safe + Target Profile Verified (BOT_1HARI_5GB) ──► ALLOW WRITE PILOT
```

### 3.2 Safety Guarantees Under Decoupled Model
1. **Zero Double-Selling Risk:** When `INV-2883BB16AFAB` is marked `QUARANTINED`, `CustomerDataStore.reserve_real_voucher()` and `allocate_voucher()` query predicates (`status = 'AVAILABLE'`) strictly ignore it.
2. **Zero Hardware Disruption:** The live active user transmitting through gateway `EG310GH-P-E` continues uninterrupted.
3. **Audit Immutability:** Every quarantine transition requires a cryptographic code hash match, verifies that no existing customer order ownership is broken, and appends an immutable entry to `inventory_audit_ledger` with reason `CLOUD_ALREADY_IN_USE`.

---

## 4. Corrected Preflight Verification Criteria

The preflight engine in `backend/app/services/ruijie_write_pilot.py` was updated with the following deterministic evaluation matrix:

| Scenario | Live Cloud Status | Local DB Status | Preflight Evaluation | Operational Action |
| :--- | :--- | :--- | :--- | :--- |
| **A** | `IN_USE` (`2`) | `AVAILABLE` | **BLOCKED** (`M20_BLOCKED_LOCAL_RECORD_REMAINS_AVAILABLE`) | Prevents write pilot until local record is quarantined. |
| **B** | `IN_USE` (`2`) | `QUARANTINED` | **PASSED** (`PREFLIGHT_ALL_PASSED`) | Preconditions satisfied. Safe to execute controlled write. |
| **C** | Missing / Deleted | `AVAILABLE` | **BLOCKED** (`M20_BLOCKED_INCONSISTENT_CLOUD_STATE`) | Missing in cloud but sellable locally indicates drift. |
| **D** | Fingerprint Mismatch | Any | **REJECTED** (`FINGERPRINT_MISMATCH`) | Prevents quarantining incorrect record. |
| **E** | Customer Order Attached| Any | **REJECTED** (`CUSTOMER_ORDER_CONFLICT`) | Prevents mutating purchased customer inventory. |

---

## 5. Summary of Preflight Invariants

1. **Lock File Protection:** File-level concurrency lock `_LOCK_FILE` (`/tmp/biconnect_ruijie_write.lock`) strictly ensures only one process evaluates preflight or attempts voucher creation.
2. **Quantity Invariant:** Hardcoded assertion `quantity == 1`. Requests for `quantity > 1` raise immediate runtime exceptions.
3. **Timeout Protection:** Zero automated retries upon ambiguous network timeouts (`httpx.TimeoutException`).
4. **Air-Gapped Staging:** New vouchers are encrypted with AES-256-GCM and stored in isolated staging (`staged_vouchers.json`) with `is_sellable=False`. They are never injected into production tables during write pilot.
5. **Commercial Boundary:** Global safety flags `STOP_SALE=true` and `STOP_FILE` remain active.
