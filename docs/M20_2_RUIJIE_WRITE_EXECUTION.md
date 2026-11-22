# BICONNECT M20.2 — STAGE B: CONTROLLED RUIJIE WRITE PILOT SPECIFICATION & REVALIDATION

**Document ID:** `DOC-M20-2-RUIJIE-WRITE-EXECUTION-01`  
**Milestone:** M20.2  
**Status:** `WRITE_APPROVAL_PENDING — GATE_A_PREREQUISITE_ACTIVE`  
**Date:** 2026-11-22  
**Workstream:** WS33  
**Target Package:** `BOT_1HARI_5GB`  
**Target Endpoint:** `POST https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/create`  

---

## 1. Executive Summary

Milestone M20.2 Stage B establishes the validated configuration, hardware baseline, and software guardrails for the controlled single-voucher write pilot on Ruijie Cloud.

In strict adherence to **APPROVAL GATE B**, **zero outbound POST requests have been dispatched to the Ruijie Open API**. This document records the live hardware revalidation, the pre-creation baseline inventory count, and the multi-layered execution safeguards ready for operation once Approval Gate A and Approval Gate B are formally authorized.

---

## 2. Live Provider Revalidation Evidence

A live read-only verification was executed against the Ruijie Cloud Open API (`GET /service/api/open/auth/userGroup/getList/8141116`):

| Parameter | Backend Specification | Ruijie Cloud Hardware Verified Value | Status |
| :--- | :--- | :--- | :--- |
| **Package Code** | `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | **VERIFIED** |
| **Network Group ID** | `8141116` (`BiConnect`) | `8141116` (`BiConnect`) | **VERIFIED** |
| **User Group ID** | `741675` | `741675` | **VERIFIED** |
| **Auth Profile ID** | `96141211864576049075804115818652` | `96141211864576049075804115818652` | **VERIFIED** |
| **Data Quota** | `5120 MB` (5 GB) | `5120.0 MB` | **VERIFIED** |
| **Duration** | `1440 min` (24 Hours) | `1440 min` | **VERIFIED** |
| **Device Limit** | `1 Device` | `1 Device` | **VERIFIED** |
| **Download Rate** | `5 Mbps` (5120 Kbps) | `5120 Kbps` | **VERIFIED** |
| **Upload Rate** | `5 Mbps` (5120 Kbps) | `5120 Kbps` | **VERIFIED** |
| **Catalog Price** | `10.0` (IDR 10,000) | `10.0` (IDR 10,000) | **VERIFIED** |
| **Target Quantity**| Exactly `1` | Asserted `quantity == 1` | **VERIFIED** |

---

## 3. Pre-Creation Provider Inventory Baseline

A read-only query was dispatched to live User Group `741675` (`BOT_1HARI_5GB`):
```http
GET /service/api/open/auth/voucher/getList/8141116?userGroupId=741675
```
**Provider Telemetry Baseline:**
- **Total Existing Vouchers in Group 741675:** `0 (Zero)`
- **Starting Count:** `0`
- **Post-Creation Target Count:** `1`

This baseline guarantees that any voucher resulting from the pilot is uniquely identifiable and reconcilable 1:1 against the Ruijie Cloud hardware controller.

---

## 4. Multi-Layered Write Safety Controls

### 4.1 Invariant 1: Persistent Operation ID & Exclusive File Lock
- Every execution generates a UUID-based operation ID: `OP-WRITE-M20.2-<TIMESTAMP>-<RANDOM>`.
- An exclusive non-blocking file lock (`_LOCK_FILE = /tmp/biconnect_ruijie_write.lock`) is acquired prior to network dispatch.
- Overlapping executions fail immediately with `RuijieConcurrencyLockError`.

### 4.2 Invariant 2: Hardcoded Quantity Invariant
- The engine asserts `quantity == 1`. Requests with any other quantity raise an immediate `AssertionError` prior to socket creation.

### 4.3 Invariant 3: Single Dispatch Attempt (Zero Auto-Retry on Timeout)
- The HTTP client executes at most one `POST` request with a bounded timeout (`timeout=15.0`).
- If an ambiguous timeout occurs (`httpx.TimeoutException`, `socket.timeout`), the engine **does not retry**. The operation halts in `AMBIGUOUS_TIMEOUT_REQUIRING_RECONCILIATION` state.

### 4.4 Invariant 4: Secure Air-Gapped Staging
- Upon receiving a successful provider response (`code: 0`, `vouchers: [...]`), the raw voucher code is encrypted with **AES-256-GCM** using the system vault key.
- The encrypted payload is persisted to an air-gapped staging file (`staged_vouchers.json`) with HMAC-SHA256 integrity verification.
- Metadata attributes:
  ```json
  {
    "is_sellable": false,
    "customer_id": null,
    "staging_status": "ISOLATED_PILOT_STAGING"
  }
  ```
- **The staged voucher is NEVER inserted into `real_voucher_inventory` or made sellable to customers during this milestone.**

---

## 5. Approval Gate B Status

- **Status:** `WRITE_APPROVAL_PENDING`
- **Cloud Write Dispatches Executed:** `0 (Zero)`
- **Prerequisites:**
  1. Operator approval of **Gate A** (Production Voucher Quarantine).
  2. Operator approval of **Gate B** (Dispatching exactly one live write request).
