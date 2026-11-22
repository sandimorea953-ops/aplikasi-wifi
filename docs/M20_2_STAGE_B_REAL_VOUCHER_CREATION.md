# BICONNECT M20.2 — STAGE B: REAL RUIJIE VOUCHER CREATION EXECUTION REPORT

**Document ID:** `DOC-M20-2-STAGE-B-CREATION-01`  
**Milestone:** M20.2 Stage B  
**Status:** `M20_2_STAGE_B_SINGLE_VOUCHER_CREATION_VERIFIED`  
**Target Verdict:** `M20_2_STAGE_B_SINGLE_VOUCHER_CREATION_VERIFIED — COMMERCIAL_SALES_DISABLED`  
**Execution Timestamp:** `2026-11-22 13:30:33 UTC`  
**Operation ID:** `OP-M20-2-B01-20261122133033-9c71e5`  
**Operator Authorization:** `OP-ADMIN-M20.2-STAGE-B-AUTHORIZED`  
**Network Group ID:** `8141116` (`BiConnect`)  
**Package:** `BOT_1HARI_5GB`  
**Target User Group ID:** `741675`  
**Target Auth Profile ID:** `96141211864576049075804115818652`  
**Target Endpoint:** `POST https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/create/8141116`  

---

## 1. Executive Summary

In Milestone M20.2 Stage B, under explicit operator authorization, the BiConnect backend executed **exactly ONE** authentic voucher creation request to the official Ruijie Cloud Open API.

All mandatory pre-conditions, baseline audits, durable state transitions, and safety locks passed without exception.

The operation successfully generated an authentic Ruijie Cloud voucher for package `BOT_1HARI_5GB` on Gateway `EG310GH-P-E`, verified it 1:1 via an independent read-only cloud query, securely staged the credentials with AES-256-GCM encryption in an isolated non-sellable holding store, and preserved the production SQLite database at exactly 39 `AVAILABLE` and 1 `QUARANTINED` vouchers.

---

## 2. Official Retail Price Correction Baseline

Prior to the write pilot dispatch, the operator explicitly corrected the official BiConnect retail catalog. The corrections were validated and applied across backend package definitions, pricing test suites, and documentation:

1. **`BOT_30HARI_150GB_1HP`**:
   - Quota: `150 GB` (153,600 MB)
   - Duration: `30 days` (43,200 min)
   - Max Devices: `1 Device`
   - Speed: `5 Mbps / 5 Mbps`
   - Official Retail Price: **`IDR 35,000`** (corrected from 135,000)
   - Unit Tests: `test_bot_packages_readiness.py` and `test_inventory_summary_regression.py` updated and passed 100%.

2. **`BOT_2AKUN_150GB`**:
   - Quota: `150 GB` (153,600 MB)
   - Duration: `30 days` (43,200 min)
   - Max Devices: `2 Devices` (shared quota)
   - Speed: `5 Mbps / 5 Mbps`
   - Official Retail Price: **`IDR 150,000`** (confirmed invariant)

3. **`BOT_1HARI_5GB` (Stage B Target Package)**:
   - Quota: `5 GB` (5,120 MB)
   - Duration: `24 hours` (1,440 min)
   - Max Devices: `1 Device`
   - Speed: `5 Mbps / 5 Mbps`
   - Official Retail Price: **`IDR 10,000`** (provider unit representation: `10.0`)

---

## 3. Mandatory Stage A Revalidation

Before dispatching any write request, production VPS `139.190.99.196` was independently queried to verify that Stage A quarantine invariants held:

- **Target Record `INV-388279CFE5E1` Status:** `QUARANTINED` (`CLOUD_ALREADY_IN_USE`).
- **Production Inventory Baseline:** Exactly `40` records (39 `AVAILABLE`, 1 `QUARANTINED`, 0 `RESERVED`, 0 `ISSUED`).
- **Audit Ledger Baseline:** Exactly `41` entries (`LED-Q-40D36C99352A` confirmed).
- **Customer Conflict Check:** Exactly `0` customer orders, `0` customer vouchers.
- **Allocation Protection:** Confirmed that `reserve_inventory_voucher('BOT_7HARI_30GB')` strictly excludes `INV-388279CFE5E1`.
- **Database Integrity:** `PRAGMA integrity_check;` returned `ok`.

---

## 4. Pre-Creation Cloud Snapshot

A read-only query was dispatched to live User Group `741675` (`BOT_1HARI_5GB`) in Network Group `8141116`:
```http
GET /service/api/open/auth/voucher/getList/8141116?userGroupId=741675&start=0&pageSize=100
```

### Pre-Creation Baseline Findings:
- **Baseline Voucher Count in Group 741675:** Exactly `4` (from historical M16.7 batch `PILOT-M16.7-20261120-BOT_1HARI_5GB-B01`).
- **Baseline UUIDs:**
  1. `a0a0847bd1714ad68bed0c2e6bccee3e` (`mc***fd`, status: 1)
  2. `3815853d98e84f14b807a7d9f1c5b69f` (`7e***vt`, status: 1)
  3. `178a2ccfc6d7482e90acdd5e5c584c5d` (`fg***cg`, status: 1)
  4. `14425d0b35114052b56d69778ead81c4` (`af***uu`, status: 1)
- **Expected Post-Creation Count:** Exactly `5` (`baseline + 1`).

---

## 5. Durable Exactly-Once Safety Execution

### 5.1 State Transitions
The operation executed through three durably committed states:

1. **`PREPARED`**: Operation metadata, request fingerprint, pre-creation snapshot committed to `.private/ruijie_write_pilot_operation.json`.
2. **`DISPATCHING`**: Exclusive lock file `.private/ruijie_write_pilot.lock` created; state updated on disk **before** the network socket opened.
3. **`SUCCEEDED`**: Committed upon provider confirmation, cloud reconciliation, and secure encrypted staging.

### 5.2 Network Request Details
- **Endpoint:** `POST https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/create/8141116`
- **Query Parameters:** `token=d63dss0a81e4415a889ac5b78fsc904a&access_token=[REDACTED_32_CHAR_TOKEN]`
- **Headers:** `Content-Type: application/json`
- **Payload:**
  ```json
  {
    "quantity": 1,
    "profile": "96141211864576049075804115818652",
    "userGroupId": 741675,
    "remark": "BiConnect M20.2 Stage B Pilot OP-M20-2-B01-20261122133033-9c71e5"
  }
  ```
- **Request Fingerprint (SHA-256):** `9c29377ca5362ffb585386db8220cefa15ba5fc4787f0ee3ec57088195a98bf6`
- **Dispatch Count:** Exactly `1` (zero retries, zero redirects, zero duplicates).

---

## 6. Provider Response Telemetry

- **HTTP Status:** `200 OK`
- **Outer Application Code:** `0`
- **Provider Message:** `"Success."`
- **Vouchers Returned in Response:** Exactly `1`

### Newly Created Voucher Attributes:
- **Provider UUID:** `ba2ae3bc6feb45f8b17d3d0317201f4a`
- **Masked Voucher Code:** `mn***df`
- **Voucher SHA-256 Hash:** `9acbc224d8af39b195b256e50ee435b252858867d87e36872f64b4618ca45ca6`
- **Provider Status:** `1` (`UNUSED`)
- **Quota:** `5120.0 MB` (5 GB)
- **Time Period:** `1440 min` (24 Hours)
- **User Group ID:** `741675`
- **Package Name:** `BOT_1HARI_5GB`
- **Max Clients:** `1`
- **Current Active Clients:** `0`

---

## 7. Isolated Secure Staging

The generated voucher was staged in the air-gapped holding area `.private/staged_vouchers.json`:

- **Staging ID:** `STG-95B24E6B0714`
- **Encryption Algorithm:** `AES-256-GCM` (NIST SP 800-38D)
- **Key Envelope:** `enc:v2:v2_primary:fRzQrR0jzjI6WJ...`
- **HMAC-SHA256 Fingerprint:** `41fa6571fa08da6da5e6566d5fe06d15a99ea4e84992383794b611e921d7b38c`
- **Is Sellable:** `False`
- **Is Production Ready:** `False`
- **Customer ID:** `None`
- **Audit Status:** `M20_PILOT_STAGED_ISOLATED`
- **Status:** `STAGED_NOT_SELLABLE`

> [!CAUTION]
> **Production Inventory Unchanged:** The newly created voucher was **NOT** imported into `/var/lib/biconnect/customer_vault.sqlite`. Production inventory remains strictly at 39 `AVAILABLE` and 1 `QUARANTINED` vouchers. Commercial sales remain blocked by `STOP_SALE=true`.
