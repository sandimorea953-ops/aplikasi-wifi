# BICONNECT M19 — INVENTORY RECONCILIATION PLAN

**Milestone:** M19 — Ruijie Cloud Integration & Voucher Management  
**Target Environment:** Production VPS (`139.190.99.196`)  
**Production Batch:** `BATCH-CB98E9AE` (Source: `PILOT-M16.7-20261120-B01`)  
**Database:** `/var/lib/biconnect/customer_vault.sqlite`  
**Status Date:** 2026-11-22  
**Plan Status:** `RECONCILIATION_PLAN_READY — ZERO_MUTATION_ENFORCED`

---

## 1. Executive Summary & Inventory Baseline

BiConnect's production database on VPS `139.190.99.196` stores **40 authentic, unused BOT vouchers** across 10 approved packages (exactly 4 vouchers per package). All 40 vouchers were generated directly inside Ruijie Cloud Asia under Network Group `8141116`, exported, cryptographically verified, and imported under Milestone M17 with zero plaintext leakage (`enc:v2:...` AES-256-GCM envelope encryption).

This reconciliation plan defines the strict bidirectional synchronization rules between BiConnect's local encrypted vault and Ruijie Cloud once Open API access or authorized read-only export drills occur.

### Non-Negotiable Operational Constraints:
1. **Preserve Batch BATCH-CB98E9AE:** The 40 production vouchers must remain in `AVAILABLE` status. Zero test orders, zero simulated fulfillments, and zero test reservations may touch this production batch.
2. **Never Assume Unused Legacy Vouchers are Unsold:** The operator previously sold legacy vouchers through offline channels. Any voucher found in Ruijie Cloud belonging to legacy groups (e.g. `24JAM_3GB`, legacy `30HARI_80GB`) must remain strictly quarantined and **must never be imported into sellable inventory**.
3. **Zero Automated Mutation During Audits:** Reconciliation is strictly read-only (`writes: 0`, `action: "NONE"`).

---

## 2. Multi-State Reconciliation Matrix

The reconciliation engine in `backend/app/services/ruijie_reconciliation.py` correlates local database states against remote Ruijie Cloud states:

```
                            [Ruijie Cloud State]
                   UNUSED        IN_USE         EXPIRED       NOT_FOUND
               ┌──────────────┬──────────────┬──────────────┬──────────────┐
  AVAILABLE    │  MATCH (OK)  │  QUARANTINE  │  MARK EXPIRE │  ALERT / OFF │
               ├──────────────┼──────────────┼──────────────┼──────────────┤
[Local Vault]  │  VALID ORDER │  CONFLICT    │  EXPIRE HOLD │  ORDER FAIL  │
  RESERVED     │  (CHECKOUT)  │  (MANUAL)    │  (RELEASE)   │  (REFUND)    │
               ├──────────────┼──────────────┼──────────────┼──────────────┤
  ASSIGNED     │  SOLD (WAIT) │  SOLD (USED) │  HISTORICAL  │  DATA DRIFT  │
               └──────────────┴──────────────┴──────────────┴──────────────┘
```

### Detailed State Correlation Rules:

| Local Status | Provider Status | Interpretation | Reconciliation Action | Safety Rule |
|---|---|---|---|---|
| **`AVAILABLE`** | **`UNUSED`** | Healthy, unsoldCount voucher ready for sale. | `MATCH_CONFIRMED`. Retain in `AVAILABLE` pool. | No action required. Sellable. |
| **`AVAILABLE`** | **`IN_USE`** | **CRITICAL ANOMALY:** Local vault thought voucher was in stock, but cloud reports active device/quota consumption. | Transition local to `QUARANTINE_MUTATED_EXTERNALLY`. Decrement sellable count. Alert operator. | **NEVER SELL.** Prevents double-allocation of a used voucher to a paying customer. |
| **`AVAILABLE`** | **`EXPIRED`** | Cloud validity window expired before sale. | Transition local to `EXPIRED`. Log audit record. | Remove from sellable catalog. |
| **`AVAILABLE`** | **`NOT_FOUND`** | Voucher was deleted manually in Ruijie Cloud Web Portal. | Transition local to `QUARANTINE_MISSING_IN_PROVIDER`. Alert operator. | **NEVER SELL.** Prevents selling phantom vouchers. |
| **`RESERVED`** | **`UNUSED`** | Normal customer checkout in progress (within 15-minute window). | Retain `RESERVED` until payment or reservation timeout. | CAS lock holds stock. |
| **`RESERVED`** | **`IN_USE`** | External collision during reservation. | Abort reservation; flag order `FULFILLMENT_MISMATCH`; allocate alternate voucher. | Customer payment protected. |
| **`ASSIGNED`** | **`UNUSED`** | Customer paid and received voucher; has not yet logged in on WiFi. | Retain `ASSIGNED`. Normal state for new purchases. | Customer has valid credential. |
| **`ASSIGNED`** | **`IN_USE`** | Customer is actively connected and consuming quota. | Retain `ASSIGNED`. Update session telemetry if API accessible. | Healthy active customer. |
| **`ASSIGNED`** | **`EXPIRED`** | Customer finished quota or validity period elapsed. | Mark local `EXPIRED`. Trigger repurchase reminder if opted-in. | Lifecycle complete. |
| **`LEGACY_*`** | Any | Vouchers from pre-BOT packages. | Retain in `QUARANTINE_LEGACY`. | **FORBIDDEN TO RESTOCK.** |

---

## 3. Production Batch Integrity Verification (Batch BATCH-CB98E9AE)

### Authoritative Package Allocation Matrix:
| Package Code | Group Name in Ruijie | Quota | Duration | Max Dev | Speed | Price | Expected Stock | Current Status |
|---|---|---|---|---|---|---|---|---|
| `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | 2 GB | 8 Hours | 1 HP | 5 Mbps | Rp5.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | 5 GB | 24 Hours | 1 HP | 5 Mbps | Rp10.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | 15 GB | 3 Days | 1 HP | 5 Mbps | Rp20.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | 30 GB | 7 Days | 1 HP | 5 Mbps | Rp30.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | 50 GB | 14 Days | 1 HP | 5 Mbps | Rp50.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | 80 GB | 30 Days | 1 HP | 5 Mbps | Rp80.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | 100 GB | 30 Days | 1 HP | 5 Mbps | Rp100.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_30HARI_150GB_1HP` | `BOT_30HARI_150GB_1HP` | 150 GB | 30 Days | 1 HP | 5 Mbps | Rp135.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_2AKUN_150GB` | `BOT_2AKUN_150GB` | 150 GB | 30 Days | 2 HP | 5 Mbps | Rp150.000 | 4 | `AVAILABLE` (4/4) |
| `BOT_3AKUN_200GB` | `BOT_3AKUN_200GB` | 200 GB | 30 Days | 3 HP | 5 Mbps | Rp200.000 | 4 | `AVAILABLE` (4/4) |
| **TOTAL** | — | — | — | — | — | — | **40** | **AVAILABLE (40/40)** |

---

## 4. Quarantined Legacy Inventory Protection Policy

During initial operations, the operator manually generated and sold vouchers under earlier package names:
- `1HARI_3GB`, `3HARI_7GB`, `7HARI_15GB`, `14HARI_30GB`, `30HARI_50GB`, `30HARI_100GB` (Legacy), `2AKUN_120GB`, `3AKUN_150GB`.

### Protection Protocols:
1. **Strict Table Isolation:** Legacy customer vouchers reside in `customer_vouchers` associated with historical customer phone numbers. They do **not** mix with `real_voucher_inventory`.
2. **No Re-Importation:** Even if Ruijie Cloud Web Portal shows unused vouchers in legacy user groups, BiConnect's importer rejects them automatically with `LEGACY_GROUP_QUARANTINED`.
3. **No Retroactive Disconnection:** Existing customers possessing legacy vouchers remain connected to the hotspot network without disruption.

---

## 5. Execution Procedure for Future Reconciliation Drills

When Open API access is restored or an authorized cloud export CSV is provided:
1. **Pre-Drill Database Backup:**
   ```bash
   sudo /opt/biconnect/current/deploy/scripts/backup_sqlite.sh
   ```
2. **Execute Read-Only Reconciliation:**
   ```bash
   sudo -u biconnect /opt/biconnect/venv/bin/python3 /opt/biconnect/current/backend/scripts/inventory_cli.py reconcile --dry-run
   ```
3. **Verify Zero Writes:** Check `writes: 0` in stdout and confirm database SHA-256 is unchanged.
4. **Review Discrepancy Findings:** If anomalies are detected, present findings to operator for manual review prior to applying any database status transitions.
