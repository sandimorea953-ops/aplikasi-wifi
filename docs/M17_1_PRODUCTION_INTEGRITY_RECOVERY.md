# BICONNECT M17.1 — PRODUCTION INTEGRITY RECOVERY REPORT

**Document ID:** DOC-M17-1-RECOVERY-001  
**Timestamp:** 2026-11-22T02:15:00Z  
**Classification:** Production Integrity & Reliability Audit  
**Status:** `M17_1_PRODUCTION_INTEGRITY_VERIFIED`  
**Host Target:** VPS `139.190.99.196`  
**Active Production Release:** `v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec`  

---

## 1. Executive Summary

During Milestone M17, after the successful importation of exactly 40 authentic Ruijie Cloud BOT vouchers into `/var/lib/biconnect/customer_vault.sqlite`, a diagnostic CLI query (`inventory_cli.py summary`) reported 0 stock across all packages. An emergency hotfix script (`patch_vps_summary.py`) was applied directly to `customer_store.py` in the active VPS release directory (`/opt/biconnect/releases/v2026.11.21-m16.9-20261121T083859Z-99b86e0e48`).

While this restored the CLI stock visibility, it introduced release manifest drift:
```
Release manifest verification FAILED:
  backend/app/domain/customer_store.py: expected 766c488f8c..., actual 1a4d3cfe52...
```

Milestone M17.1 successfully investigated, isolated, permanently fixed, tested, built, and atomically deployed a clean official release, eliminating all manifest drift and achieving **100% manifest parity (0 drift, 166/166 files matching SHA-256)** without compromising the 40 imported vouchers.

---

## 2. Deep Root Cause Diagnosis

### 2.1 The Defect in `customer_store.py`
The method `CustomerDataStore.get_inventory_summary()` was originally written to support the initial 8 legacy packages:
```python
# DEFECTIVE ORIGINAL IMPLEMENTATION:
def get_inventory_summary(self) -> dict[str, dict[str, int]]:
    from app.domain.packages import PACKAGES
    summary = {p.code: {"AVAILABLE": 0, "RESERVED": 0, "ASSIGNED": 0, "INVALID": 0} for p in PACKAGES}
    with self._get_connection() as conn:
        rows = conn.execute("SELECT package_code, status, COUNT(*) as count FROM real_voucher_inventory GROUP BY package_code, status").fetchall()
        for r in rows:
            code = r["package_code"]
            stat = r["status"]
            cnt = r["count"]
            if code in summary:           # <-- SILENT FILTER BUG!
                summary[code][stat] = cnt
    return summary
```

### 2.2 Mechanism of Failure
1. `PACKAGES` only contained the 8 legacy packages (`8JAM_2GB`, `1HARI_5GB`, `3HARI_12GB`, `7HARI_25GB`, `14HARI_50GB`, `30HARI_80GB`, `30HARI_140GB_2HP`, `30HARI_190GB_3HP`).
2. The 10 dedicated BOT packages (`BOT_8JAM_2GB`, `BOT_1HARI_5GB`, ..., `BOT_3AKUN_200GB`) were stored in `BOT_PACKAGES` and merged into `ALL_PACKAGES`.
3. When the 40 BOT vouchers were imported, the SQL query successfully grouped rows by `BOT_*`.
4. However, the guard `if code in summary:` evaluated to `False` for all 10 BOT packages because `summary` only had keys from `PACKAGES`.
5. As a result, all 40 imported vouchers were silently dropped from the summary dictionary, reporting 0 available stock across the board.

### 2.3 Permanent Clean Architecture Resolution
The method was corrected in the source repository:
1. Pre-populates from `ALL_PACKAGES` (all 18 packages: 10 BOT + 8 legacy).
2. Uses dynamic dictionary entry insertion if any unexpected package code or status is encountered, guaranteeing that no physical database inventory row is ever dropped from accounting.
3. Added comprehensive automated regression tests reproducing the defect and verifying its resolution.

---

## 3. Comprehensive Regression Test Suite

A permanent regression test module was created at [backend/tests/test_inventory_summary_regression.py](file:///c:/Users/CYBORG/BiConnect/backend/tests/test_inventory_summary_regression.py).

| Test Method | Objective | Result |
|---|---|---|
| `test_01_root_cause_demonstration_and_resolution` | Reproduce the defect using legacy `PACKAGES` vs `ALL_PACKAGES` and confirm fix. | **PASS** |
| `test_02_all_10_bot_packages_full_batch_accounting` | Import 4 vouchers across each of 10 BOT packages (40 total) and verify full accounting. | **PASS** |
| `test_03_reservation_and_assignment_lifecycle` | Verify `AVAILABLE` -> `RESERVED` -> `ASSIGNED` transitions and rollback in summary. | **PASS** |
| `test_04_ten_package_customer_router_catalog_and_prices` | Verify `CustomerSessionRouter` dynamically presents and matches all 10 BOT packages. | **PASS** |
| `test_05_bot_30hari_80gb_price_consistency` | Enforce Rp80.000 price consistency for `BOT_30HARI_80GB` across all interfaces. | **PASS** |
| `test_06_stop_sale_blocks_checkout_progression` | Enforce `STOP_SALE=true` blocks checkout non-destructively on BOT packages. | **PASS** |
| `test_07_admin_real_inventory_endpoint_acceptance` | Verify authenticated `GET /admin/real-inventory` returns exact 40 stats and 0 secrets. | **PASS** |

**Full Audited Backend Test Suite Results:**
- **Total Evaluated:** 1,162
- **Total Executed:** 940
- **Total Passed:** 940 (100% pass rate)
- **Total Failed:** 0
- **Total Errored:** 0
- **Total Skipped:** 222 (PostgreSQL integration tests requiring external database)

---

## 4. Official Atomic Deployment & Verification

### 4.1 Release Provenance
- **Tag:** `v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec`
- **Tarball SHA-256:** `3f3b2a8aa35e952bcca90006c67758b2b9def25c023b7750536e9a9ab94231f8`
- **Manifest:** `MANIFEST.json` (166 files)
- **Deployment Script:** `deploy/scripts/deploy_release.sh`

### 4.2 Runtime Manifest Audit on VPS (`/opt/biconnect/current`)
```
Checked manifest files: 166/166
Missing files: 0
Mismatched checksums: 0
Extra non-pyc files: 0
>>> ZERO RUNTIME DRIFT CONFIRMED! EXACT 100% MATCH WITH OFFICIAL M17.1 MANIFEST! <<<
```

---

## 5. Invariant Protection Summary

1. **Production Vault:** `/var/lib/biconnect/customer_vault.sqlite` is intact with `PRAGMA integrity_check: ok`.
2. **Real Inventory:** Exactly 40 vouchers in `AVAILABLE` status across 10 packages (4 per package).
3. **Customer Orders:** 0 orders, 0 vouchers modified.
4. **Safety Policy:** `STOP_SALE=true` remains actively enforced.
