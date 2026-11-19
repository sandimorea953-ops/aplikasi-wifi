# BICONNECT M16.2 — REAL INVENTORY ACCEPTANCE & HARDENING REPORT

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Git Commit Baseline:** `7e827c6`  
**Milestone Transition:** `M16_1_DUAL_PATH_VERIFIED` -> `M16_2_PRODUCTION_MOCK_DEPLOYED — REAL_INVENTORY_PILOT_PENDING`  
**Target Production Server:** `139.190.99.196` (`/opt/biconnect/current`)  
**Timestamp:** 19 November 2026  

---

## 1. EXECUTIVE SUMMARY & DUAL-PATH STRATEGY

BiConnect operates on a dual-path voucher architecture designed for uninterrupted commercial resilience and strict security isolation:

```
                                  +---------------------------------------+
                                  |         BICONNECT VOUCHER FLOW        |
                                  +---------------------------------------+
                                                      |
                                    Package Selected & Order Created
                                                      |
                         +----------------------------+----------------------------+
                         |                                                         |
                         v                                                         v
             [ PATH A: REAL INVENTORY ]                               [ PATH B: OPEN API MINTING ]
         Pre-provisioned Vault Inventory                           Ruijie Cloud Dynamic API
     - AES-256-GCM encrypted at rest                           - Blocked: Code 5 (CS261024-0020)
     - HMAC-SHA256 leak-safe indexing                          - Root cause: UNCONFIRMED
     - All 8 canonical packages supported                      - Production calls: STRICTLY BLOCKED
     - Concurrency CAS atomic reservations                     - Mock-only mode preserved
     - Status: REAL_INVENTORY_PILOT_PENDING                    - Status: RUIJIE_BLOCKED_ROOT_CAUSE_UNCONFIRMED
```

In milestone M16.2, engineering focus is centered on closing all physical inventory gaps in **Path A**, ensuring atomic stock reservation before payment checkout, guaranteeing zero inventory release for paid orders, handling late payments gracefully, supporting all 8 canonical packages (including multi-device packages `30HARI_140GB_2HP` and `30HARI_190GB_3HP`), enforcing zero credential leakage, and providing full administrator visibility.

---

## 2. COMPLETE INVENTORY SAFETY ARCHITECTURE & INVARIANTS

### 2.1 Atomic Stock Reservation Before Payment Checkout
Previous implementations checked available stock count (`avail <= 0`) prior to initiating checkout. Under high concurrency, multiple customers could simultaneously observe `avail = 1` and proceed to checkout, risking over-allocation.

In M16.2, **atomic stock reservation** is enforced before payment initialization:
1. When customer confirms order (via WhatsApp interactive button or text confirmation), `CustomerSessionRouter._handle_waiting_payment` checks if the order already holds an active reservation.
2. If not, it executes `CustomerDataStore.reserve_inventory_voucher(order.package_code, order.order_id, recipient)`.
3. The database performs an atomic compare-and-swap (CAS) `UPDATE real_voucher_inventory SET status='RESERVED', assigned_order_id=?, reserved_at=? WHERE inventory_id=? AND status='AVAILABLE'`.
4. If the reservation returns `None` (stock exhausted), the router immediately responds with `OUT_OF_STOCK_REPLY` (`⚠️ Maaf, stok voucher untuk paket ... sedang habis`) and **aborts checkout without generating a DOKU payment link**.
5. Only the customer who wins the atomic reservation is provided a payment link.

### 2.2 Verified Paid Order Inventory Protection
A critical invariant has been added across `CustomerDataStore`:
- **Strict Invariant:** Any inventory voucher linked to an order with `order_status IN ('PAID', 'FULFILLED', 'ACTIVE', 'COMPLETED')` or `payment_status IN ('PAID', 'SUCCESS', 'SETTLED')` **CAN NEVER BE RELEASED**.
- In `CustomerDataStore.release_reservation_for_order(order_id)`: The method inspects `customer_orders`. If the order is verified paid or fulfilled, it logs a warning (`Refusing to release reservation for order ...`) and returns `False` immediately.
- In `CustomerDataStore.save_order()`: Auto-release on cancellation/failure is gated by `if is_cancelled_or_expired and not is_verified_paid:`.

### 2.3 Late Successful Payment After Reservation Release
If a customer makes a payment right as an order timer expires, or if the payment gateway callback arrives after the reservation was released back to `AVAILABLE`:
- **Case 1 (Stock Available):** `VoucherFulfillmentService._fulfill_order_locked` attempts to re-reserve an available voucher of the same package. Upon success, it assigns the voucher and delivers it to the customer seamlessly.
- **Case 2 (Stock Depleted):** If all stock of that package was consumed by other customers, `reserve_inventory_voucher` returns `None`. Under no circumstances are fake vouchers invented in production. The order transitions authoritatively to `OrderStatus.PAID_AWAITING_STOCK`, enqueues a notification to the customer explaining that their payment was received and admin is restocking, and logs an alert for the operator.

### 2.4 Duplicate Payment Callback Idempotency
- Webhooks in `doku_webhook.py` check if `order.order_status in (PAID, FULFILLED)`. If so, they return HTTP 200 immediately.
- `VoucherFulfillmentService.fulfill_order` acquires a database-level lock on `order.order_id`. Inside the lock, `self.store.get_voucher_by_order_id(order.order_id)` reuses any existing voucher, returning `status: "ALREADY_FULFILLED"`. Zero duplicate vouchers are issued, and zero additional stock is consumed.

### 2.5 Process Recovery & Stale Reservation Cleanup
- In `outbox_worker.py`, the daemon loop periodically executes `store.release_stale_reservations(ttl_seconds=900)` every 60 seconds.
- Reservations older than 15 minutes belonging to unpaid orders are released back to `AVAILABLE`.
- Any order verified `PAID` or `FULFILLED` is excluded via a SQL `LEFT JOIN customer_orders` filter.
- If the worker or server crashes and restarts, the first maintenance cycle immediately releases abandoned reservations, restoring accurate stock availability.

---

## 3. CANONICAL EIGHT-PACKAGE MAPPING & MULTI-DEVICE RESOLUTION

### 3.1 Eight Official Packages Summary

| No | Package Code | Quota (MB) | Duration | Price (IDR) | Devices | User Group ID | Physical Import (Path A) | Open API Minting (Path B) |
|---|---|---|---|---|---|---|---|---|
| 1 | `8JAM_2GB` | 2,048 MB | 8 Jam (480 m) | Rp6.000 | 1 HP | `430324` | **APPROVED** | Mapped (`mock_only=False`) |
| 2 | `1HARI_5GB` | 5,120 MB | 24 Jam (1.440 m) | Rp11.000 | 1 HP | `436676` | **APPROVED** | Mapped (`mock_only=False`) |
| 3 | `3HARI_12GB` | 12,288 MB | 3 Hari (4.320 m) | Rp22.000 | 1 HP | `484370` | **APPROVED** | Mapped (`mock_only=False`) |
| 4 | `7HARI_25GB` | 25,600 MB | 7 Hari (10.080 m) | Rp40.000 | 1 HP | `430317` | **APPROVED** | Mapped (`mock_only=False`) |
| 5 | `14HARI_50GB` | 51,200 MB | 14 Hari (20.160 m) | Rp65.000 | 1 HP | `430316` | **APPROVED** | Mapped (`mock_only=False`) |
| 6 | `30HARI_80GB` | 81,920 MB | 30 Hari (43.200 m) | Rp100.000 | 1 HP | `430305` | **APPROVED** | Mapped (`mock_only=False`) |
| 7 | `30HARI_140GB_2HP` | 143,360 MB | 30 Hari (43.200 m) | Rp150.000 | 2 HP | `None` | **APPROVED** | Blocked (`mock_only=True`) |
| 8 | `30HARI_190GB_3HP` | 194,560 MB | 30 Hari (43.200 m) | Rp200.000 | 3 HP | `None` | **APPROVED** | Blocked (`mock_only=True`) |

### 3.2 Resolution of Multi-Device Packages (`140GB_2HP` & `190GB_3HP`)
- In Ruijie Reyee Cloud Web Portal, vouchers can be created with a concurrency limit of 2 devices ("TwoAccount") or 3 devices ("ThreeAccount").
- `VoucherImportRow` previously rejected these packages because `pkg.mock_only or pkg.user_group_id is None`.
- In M16.2, physical inventory import allows all 8 packages. For `30HARI_140GB_2HP` and `30HARI_190GB_3HP`:
  - `max_devices` must match (2 for 140GB, 3 for 190GB).
  - Quota and duration must match canonical specifications (143,360 MB / 194,560 MB and 43,200 min).
  - `user_group_id` remains `None` unless exported by the operator's portal profile. **Zero fake user group IDs are invented**.
  - Package aliases added: `TWOACCOUNT`, `THREEACCOUNT`, `TWO_ACCOUNT`, `THREE_ACCOUNT`, `140GB_2HP`, `190GB_3HP`.
- In `CustomerSessionRouter._is_mock_only_blocked`: If real physical inventory is present in the vault (`get_available_inventory_count(pkg.code) > 0`), sale is permitted in production. If vault inventory is empty, `mock_only=True` continues to block mock generation in production.

---

## 4. REAL INVENTORY IMPORT & TOOLING AUDIT

### 4.1 CLI & PowerShell Importer
- `backend/scripts/inventory_cli.py`: Python CLI supporting `preflight`, `import`, `summary`, and `list`.
- `backend/scripts/import_ruijie_vouchers.ps1`: Operator PowerShell wrapper supporting `-PreflightOnly` (dry-run) and `-OperatorId`.
- Both tools verify:
  1. Header normalization: supports Ruijie CSV/TSV/JSON aliases (`Voucher Code`, `PIN`, `Code`, `User Group`, `Profile`, `Quota (MB)`, `Duration (Min)`, `Max Devices`).
  2. Duplicate detection: identifies duplicate rows within the file and against existing database code hashes.
  3. Preflight dry-run: outputs readiness verdict (`READY_FOR_IMPORT` vs. `WARNINGS_FOUND`) without database mutation.
  4. At-rest encryption: voucher codes are encrypted with AES-256-GCM authenticated ciphertext.
  5. Zero credential leakage: masked codes (`RJ-***-1234`) in outputs; plaintext passwords and full codes are never printed.

---

## 5. OPERATOR RUNBOOK & GUI CHECKLIST FOR RUIJIE CLOUD WEB PORTAL

To generate real physical inventory for BiConnect:

### Step 1: Log in to Ruijie Cloud Web Portal
1. Navigate to: `https://cloud-as.ruijienetworks.com`
2. Log in using your network administrator credentials.
3. Select Network Group: **BiConnect** (`8141116`) -> Gateway: **EG310GH-P-E**.

### Step 2: Create Multi-Device Voucher Profiles (One-Time Setup)
1. Go to **Auth** > **Voucher** > **Voucher Package** (or **User Group**).
2. For 2-Device Package:
   - Name: `30HARI_140GB_2HP` (or `TwoAccount`)
   - Max Concurrent Devices: **2**
   - Quota Limit: **140 GB** (143,360 MB)
   - Duration: **30 Days** (43,200 Minutes)
   - Rate Limit: **5 Mbps Down / 5 Mbps Up**
3. For 3-Device Package:
   - Name: `30HARI_190GB_3HP` (or `ThreeAccount`)
   - Max Concurrent Devices: **3**
   - Quota Limit: **190 GB** (194,560 MB)
   - Duration: **30 Days** (43,200 Minutes)
   - Rate Limit: **5 Mbps Down / 5 Mbps Up**

### Step 3: Batch Generate Vouchers
1. Go to **Auth** > **Voucher** > **Add Voucher** / **Batch Generate**.
2. Select the desired Voucher Package (e.g. `8JAM_2GB`, `1HARI_5GB`, ..., `30HARI_140GB_2HP`).
3. Set Quantity (e.g. 50 vouchers).
4. Generate the batch.

### Step 4: Export to CSV
1. Filter the batch by generated date/time.
2. Click **Export** -> select **CSV** format.
3. Save the exported CSV locally (e.g., `C:\Vouchers\ruijie_batch_20261119.csv`).

### Step 5: Validate via Dry-Run Preflight
Run the PowerShell preflight command:
```powershell
.\backend\scripts\import_ruijie_vouchers.ps1 -FilePath "C:\Vouchers\ruijie_batch_20261119.csv" -PreflightOnly
```
Verify the output displays:
```
PREFLIGHT AUDIT SUMMARY:
  Internal In-File Duplicates : 0
  Existing Database Duplicates: 0
  Contract Status             : REAL_RUIJIE_EXPORT_VERIFIED
>>> PREFLIGHT VERDICT: READY_FOR_IMPORT <<<
```

### Step 6: Import into Production Vault
Run the import command:
```powershell
.\backend\scripts\import_ruijie_vouchers.ps1 -FilePath "C:\Vouchers\ruijie_batch_20261119.csv" -OperatorId "OP-WAHYU" -Environment "production"
```
Verify the output:
```
IMPORT BATCH RESULT:
  Target DB       : customer_vault.sqlite
  Batch ID        : BATCH-XXXXXX
  Imported Count  : 50
  Duplicate Count : 0
  Invalid Count   : 0
```

---

## 6. ACCURATE CUSTOMER INFORMATION SEMANTICS

Customer WhatsApp messages have been verified to prevent confusing or fabricated telemetry:
1. **Purchased Quota vs. Sisa Kuota:** Messages explicitly show `• Kuota Paket: *5 GB*` and `• Sisa Kuota: *5.00 GB*`.
2. **Durasi Aktif:** Messages state: `ℹ️ Durasi aktif mulai berjalan sejak login pertama di WiFi hotspot.`
3. **Status Perangkat (MAC):**
   - If no MAC bound: `• Belum ada MAC perangkat terikat (MAC Bound: TIDAK · 0 terpakai)`.
   - Notes clearly explain: `ℹ️ Status aktif memerlukan login captive portal pada hotspot.`
   - No dummy random MACs (e.g. `00:1A:2B:3C:...`) are ever generated.

---

## 7. ADMIN INVENTORY MANAGEMENT ENDPOINTS

The admin REST API provides authenticated monitoring:

### 1. `GET /admin/real-inventory`
- **Authentication:** HTTP Basic Auth (Admin Role)
- **Response Payload:**
  - `totals`: `{ available, reserved, assigned, invalid }`
  - `packages`: Array of 8 canonical packages with stock breakdown and `low_stock_warning: true` when `available < 5`.
  - `awaiting_stock_count`: Integer count of paid orders waiting for restock.
  - `recent_items`: Array of latest inventory items with masked codes (`RJ-***-1234`), zero password fields.
  - `audit_logs`: Latest 25 audit ledger entries.

### 2. `POST /admin/real-inventory/preflight`
- **Authentication:** HTTP Basic Auth (Admin Role)
- **Request Body:** `{ "content": "<csv or json text>", "format": "csv" }`
- **Response Payload:** Preflight summary with format detection, ready rows, rejected rows, duplicate counts, and canonical warnings without writing to database.

---

## 8. TEST SUITE & VERIFICATION EVIDENCE

- Dedicated M16.2 Test Suite: `backend/tests/test_m16_2_inventory_acceptance.py`
  - **10 / 10 EXECUTED TESTS PASSED (100% Pass Rate)**
- Focused Inventory & Fulfillment Regressions:
  - `test_real_voucher_inventory.py`: **10 / 10 PASS**
  - `test_voucher_fulfillment_service.py`: **8 / 8 PASS**
  - `test_m16_1_dual_path_voucher_readiness.py`: **15 / 15 PASS**
  - `test_packages_contract.py`: **2 / 2 PASS**
- Concurrency Verification:
  - `ThreadPoolExecutor(max_workers=10)`: Tested atomic CAS under competing buyers for last voucher. Exactly 1 winner, remaining rejected with `OUT_OF_STOCK_REPLY`.
  - Duplicate callbacks for same order: Idempotent reuse, zero double issuance.
- Verified Paid Order Protection:
  - Inventory for `PAID`/`FULFILLED` orders cannot be released by `release_reservation_for_order` or `release_stale_reservations`.
