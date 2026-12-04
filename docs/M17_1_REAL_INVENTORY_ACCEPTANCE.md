# BICONNECT M17.1 — REAL INVENTORY ACCEPTANCE REPORT

**Document ID:** DOC-M17-1-ACCEPTANCE-001  
**Timestamp:** 2026-11-22T02:15:00Z  
**Classification:** Real Inventory Vault Acceptance & Interface Certification  
**Status:** `REAL_INVENTORY_READY`  
**Host Target:** VPS `139.190.99.196`  
**Production Vault:** `/var/lib/biconnect/customer_vault.sqlite`  
**Active Batch:** `BATCH-CB98E9AE` (Source: `PILOT-M16.7-20261120-B01`)  

---

## 1. Executive Summary

Milestone M17.1 certifies the operational acceptance of the 40 authentic Ruijie Cloud BOT vouchers imported into the production SQLite vault on VPS `139.190.99.196`.

All 40 vouchers have been verified in place:
- **Total Stock:** 40
- **Available:** 40
- **Reserved:** 0
- **Assigned:** 0
- **Invalid / Quarantined:** 0
- **Catalog Coverage:** Exactly 4 vouchers per each of the 10 approved BOT packages.
- **Cryptographic Encryption:** AES-256-GCM symmetric envelope encryption with blind HMAC-SHA256 indexing.
- **Zero Plaintext Exposure:** Zero plaintext credentials leaked in logs, database dumps, API responses, or frontend state.

---

## 2. 10-Package Production Catalog Audit

The real voucher inventory in `/var/lib/biconnect/customer_vault.sqlite` maps 1:1 to the 10 approved BOT packages:

| Package Display Name | Ruijie Package Code | Quota | Duration | Max Devices | Profile Speed | Selling Price | Physical Stock | Status |
|---|---|---|---|---|---|---|---|---|
| BOT 8 Jam 2 GB | `BOT_8JAM_2GB` | 2,048 MB | 480 min (8h) | 1 device | 5 Mbps | Rp5.000 | **4** | `AVAILABLE` |
| BOT 1 Hari 5 GB | `BOT_1HARI_5GB` | 5,120 MB | 1,440 min (1d) | 1 device | 5 Mbps | Rp10.000 | **4** | `AVAILABLE` |
| BOT 3 Hari 15 GB | `BOT_3HARI_15GB` | 15,360 MB | 4,320 min (3d) | 1 device | 5 Mbps | Rp20.000 | **4** | `AVAILABLE` |
| BOT 7 Hari 30 GB | `BOT_7HARI_30GB` | 30,720 MB | 10,080 min (7d) | 1 device | 5 Mbps | Rp30.000 | **4** | `AVAILABLE` |
| BOT 14 Hari 50 GB | `BOT_14HARI_50GB` | 51,200 MB | 20,160 min (14d) | 1 device | 5 Mbps | Rp50.000 | **4** | `AVAILABLE` |
| BOT 30 Hari 80 GB | `BOT_30HARI_80GB` | 81,920 MB | 43,200 min (30d) | 1 device | 5 Mbps | Rp80.000 | **4** | `AVAILABLE` |
| BOT 30 Hari 100 GB | `BOT_30HARI_100GB` | 102,400 MB | 43,200 min (30d) | 1 device | 5 Mbps | Rp100.000 | **4** | `AVAILABLE` |
| BOT 30 Hari 150 GB (1 Device) | `BOT_30HARI_150GB_1HP` | 153,600 MB | 43,200 min (30d) | 1 device | 5 Mbps | Rp135.000 | **4** | `AVAILABLE` |
| BOT 30 Hari 150 GB (2 Devices) | `BOT_2AKUN_150GB` | 153,600 MB | 43,200 min (30d) | 2 devices | 5 Mbps | Rp150.000 | **4** | `AVAILABLE` |
| BOT 30 Hari 200 GB (3 Devices) | `BOT_3AKUN_200GB` | 204,800 MB | 43,200 min (30d) | 3 devices | 5 Mbps | Rp200.000 | **4** | `AVAILABLE` |
| **TOTAL** | | | | | | | **40** | `100% READY` |

---

## 3. Cryptographic & Security Verification

1. **At-Rest Encryption:**
   - Every voucher credential is encrypted with AES-256-GCM.
   - Database storage format: `enc:v2:<nonce_b64>:<ciphertext_b64>:<tag_b64>`.
2. **Blind Indexing:**
   - Uniqueness checking is performed via HMAC-SHA256 (`code_hash`), preventing plaintext disclosure during batch collisions or preflight checks.
3. **Audit Ledger Invariant:**
   - Table `inventory_audit_ledger` contains exactly 40 immutable audit records:
     - `action`: `IMPORT`
     - `operator_id`: `OP-ADMIN-M17-AUTHORIZED`
     - `reason`: `M17 authorized production import`
4. **Zero Plaintext Exposure:**
   - Verified that neither backend logs, error messages, API responses, nor frontend JSON payloads disclose plaintext voucher credentials.
   - Codes are presented only as masked strings (`NX***PT` or `RJ-***-1234`).

---

## 4. Admin API & Interface Acceptance

### 4.1 Backend Endpoint `GET /admin/real-inventory`
Verified authenticated response:
```json
{
  "generated_at": "2026-11-22T02:09:45.123456+00:00",
  "totals": {
    "total": 40,
    "available": 40,
    "reserved": 0,
    "assigned": 0,
    "issued": 0,
    "invalid": 0,
    "quarantined": 0
  },
  "awaiting_stock_count": 0,
  "packages": [
    {
      "code": "BOT_8JAM_2GB",
      "package_code": "BOT_8JAM_2GB",
      "display_name": "BOT 8 Jam 2 GB",
      "price_idr": 5000,
      "quota_mb": 2048,
      "duration_minutes": 480,
      "max_devices": 1,
      "speed_mbps": 5,
      "available": 4,
      "reserved": 0,
      "assigned": 0,
      "issued": 0,
      "invalid": 0,
      "quarantined": 0,
      "total": 4,
      "low_stock_warning": true
    }
  ],
  "batch_history": [
    {
      "batch_id": "BATCH-CB98E9AE",
      "total_count": 40,
      "imported_at": "2026-11-21T08:58:57.365879+00:00"
    }
  ],
  "recent_items": [ ... ],
  "audit_logs": [ ... ]
}
```

### 4.2 Admin Dashboard Frontend (`RealInventory.tsx`)
A dedicated Real Inventory interface was implemented at [admin-dashboard/src/components/RealInventory.tsx](file:///c:/Users/CYBORG/BiConnect/admin-dashboard/src/components/RealInventory.tsx):
- **Safety Banner:** Alerts operator that `STOP_SALE` is active and production stock is locked.
- **KPI Metrics Cards:** Total Inventory (40), Available (40), Reserved (0), Issued (0), Invalid/Quarantined (0).
- **Low-Stock Callout:** Automatically detects packages with available stock < 5 (e.g. 4 vouchers in pilot) and alerts operators to prepare subsequent batch replenishments.
- **10-Package Table:** Comprehensive breakdown of quota, duration, speed profile, max devices, price, available stock, and stock health status.
- **Batch History Panel:** Records batch provenance (`BATCH-CB98E9AE`, 40 vouchers, import timestamp).
- **Audit Ledger Panel:** Chronological immutable record of inventory state changes.
- **Masked View Table:** Displays masked voucher codes with zero secret leakage.

---

## 5. Non-Destructive Stop-Sale Certification

The production application is deployed with:
```bash
BICONNECT_STOP_SALE_ENABLED=true
/var/lib/biconnect/api-co-id-pilot.stop (present)
```
- Attempting to purchase a voucher via customer router immediately returns:
  `"Mohon maaf, saat ini sistem pemesanan voucher sedang dalam pemeliharaan (STOP-SALE AKTIF)."`
- Zero vouchers can be reserved, assigned, or delivered while this policy remains in effect.
