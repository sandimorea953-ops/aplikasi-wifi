# BICONNECT M19 — AUTOMATIC STOCK REPLENISHMENT PLAN

**Milestone:** M19 — Ruijie Cloud Integration & Voucher Management  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Components:** `ruijie_stock_monitor.py`, `ruijie_stock_service.py`, `inventory_cli.py`  
**Open API Endpoint:** `POST /service/api/open/auth/voucher/create/{groupId}`  
**Status Date:** 2026-11-22  
**Design Status:** `SPECIFICATION_ACCEPTED — DEFERRED_UNTIL_OPEN_API_UNBLOCKED`

---

## 1. Overview & Architectural Principles

To ensure uninterrupted customer service while avoiding inventory bloat or financial risk, BiConnect specifies a resilient, **automated inventory replenishment system** that operates strictly via the official Ruijie Cloud Open API once vendor authentication (`BLK-RUIJIE`) is resolved.

### Core Architectural Invariants:
1. **No Browser Automation in Production:** Browser automation (e.g. Puppeteer/Playwright) is acceptable strictly for operator-supervised staging exports, but **FORBIDDEN as an unmonitored production backend service**. Production automated replenishment must rely exclusively on deterministic HTTP REST endpoints with signed authentication.
2. **Strict Inventory Caps:** Each package is governed by an absolute inventory ceiling (e.g. maximum 50 vouchers) to prevent runaway generation in case of monitoring anomalies.
3. **Atomic Envelope Encryption:** Vouchers received from Ruijie Cloud are immediately encrypted in application memory with AES-256-GCM before writing to the SQLite database.
4. **Fail-Closed Operator Control:** Automated replenishment is disabled by default (`BICONNECT_AUTO_REPLENISHMENT_ENABLED=false`) and requires explicit operator activation.

---

## 2. Automated Replenishment State Machine

```
[RuijieStockMonitor: Polling Loop (Every 5m)]
                    │
                    ▼
   [Query Available Stock in SQLite Vault]
                    │
     (Available Stock <= Threshold?)
         │                     │
        No                    Yes (e.g. Stock <= 3)
         │                     ▼
     [Sleep]          [Check Circuit Breaker & Safe Flags]
                               │
                       (Flags OK & Cap Not Exceeded?)
                               │
                               ▼
            [Acquire Replenishment Concurrency Lock]
                               │
                               ▼
        [POST /service/api/open/auth/voucher/create/{groupId}]
                               │
                     (API Returns Vouchers?)
                      │                     │
                     Yes                    No / Error 5xx
                      │                     │
                      ▼                     ▼
          [AES-256-GCM Encrypt]    [Increment Failure Counter]
                      │                     │
          [Atomic SQLite Commit]   (Failures >= 3 -> TRIP CIRCUIT)
                      │                     │
          [Audit Ledger Record]    [Send Operator Alert]
                      │
          [Release Concurrency Lock]
```

---

## 3. Package Policy & Quota Threshold Matrix

| Package Code | Group ID / Name in Ruijie | Low Stock Threshold | Target Batch Size | Maximum Inventory Cap | Speed Profile |
|---|---|---|---|---|---|
| `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | 3 Vouchers | 5 Vouchers | 30 Vouchers | 5 Mbps |
| `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | 3 Vouchers | 10 Vouchers | 50 Vouchers | 5 Mbps |
| `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | 3 Vouchers | 5 Vouchers | 30 Vouchers | 5 Mbps |
| `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | 3 Vouchers | 5 Vouchers | 30 Vouchers | 5 Mbps |
| `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | 2 Vouchers | 5 Vouchers | 25 Vouchers | 5 Mbps |
| `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | 2 Vouchers | 5 Vouchers | 25 Vouchers | 5 Mbps |
| `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | 2 Vouchers | 5 Vouchers | 25 Vouchers | 5 Mbps |
| `BOT_30HARI_150GB_1HP` | `BOT_30HARI_150GB_1HP` | 2 Vouchers | 4 Vouchers | 20 Vouchers | 5 Mbps |
| `BOT_2AKUN_150GB` | `BOT_2AKUN_150GB` | 2 Vouchers | 4 Vouchers | 20 Vouchers | 5 Mbps |
| `BOT_3AKUN_200GB` | `BOT_3AKUN_200GB` | 2 Vouchers | 4 Vouchers | 20 Vouchers | 5 Mbps |

---

## 4. Technical Safeguards & Implementation Details

### 4.1 Duplicate Generation & Collision Protection
- **Idempotent Batch Tracking:** Each generation request creates an immutable `batch_uuid`.
- **Pre-Insert Uniqueness Check:** Before writing generated voucher codes into `real_voucher_inventory`, the worker runs a hash lookup against all existing historical codes (`SELECT 1 FROM real_voucher_inventory WHERE voucher_code_hash = ?`).
- If a hash collision occurs, the entire batch is rolled back and the provider response is quarantined for manual inspection.

### 4.2 Secure Credential Storage & Encryption
- In accordance with `backend/app/core/voucher_crypto.py`:
  - Encryption algorithm: **AES-256-GCM** with 96-bit random nonce and 128-bit authentication tag.
  - Ciphertext format: `enc:v2:<salt_b64>:<nonce_b64>:<tag_b64>:<ciphertext_b64>`.
  - Master key: Injected via `BICONNECT_VOUCHER_ENCRYPTION_KEY` environment variable. Plaintext keys are never written to disk or logs.

### 4.3 Circuit Breaker & Failure Recovery
- **Consecutive Failure Limit:** 3 consecutive HTTP errors or timeouts trips the replenishment circuit breaker.
- **State on Trip:**
  - `auto_replenishment_state = "TRIPPED"`
  - High-priority operational alert dispatched to Admin Dashboard (`/admin/ops-health-panel`).
  - Worker enters cool-down period (1 hour) before retrying.
- **Emergency Stop Integration:** If `/var/lib/biconnect/api-co-id-pilot.stop` or `BICONNECT_STOP_SALE_ENABLED=true` is active, automated replenishment is immediately suppressed.

### 4.4 Audit Trail & Immutability
Every replenishment cycle appends an immutable entry to `inventory_audit_ledger`:
```sql
INSERT INTO inventory_audit_ledger (
    event_id,
    event_type,
    batch_id,
    package_code,
    quantity,
    operator_id,
    notes,
    created_at
) VALUES (?, 'AUTO_REPLENISHMENT', ?, ?, ?, 'SYSTEM-AUTO-REPLENISHER', ?, ?);
```

---

## 5. Deployment & Activation Roadmap

```
[Milestone M19: Design & Unit Acceptance] ──> COMPLETE
                 │
[Ticket CS261024-0020 Resolved by Ruijie] ──> PENDING VENDOR
                 │
[Single-Batch Read/Write Sandbox Drill]   ──> GATED
                 │
[Operator Written Authorization]          ──> GATED
                 │
[Activate BICONNECT_AUTO_REPLENISHMENT_ENABLED=true] ──> PRODUCTION GO-LIVE
```

This plan guarantees that automated replenishment will remain safely disabled in production until Ruijie Open API access is confirmed and verified end-to-end.
