# BICONNECT — M13 RUIJIE CLOUD & PROVISIONING ADAPTER REPORT

**Status:** `M13_RUIJIE_ADAPTER_VERIFIED`  
**Live Provisioning Status:** `BLOCKED_BY_PROVIDER_AUTHORIZATION` (`FAILED_VENDOR_CODE_5` / `MOCK` Active on VPS)  
**Deployment Status:** `BICONNECT_M11_M14_SAFE_PRODUCTION_DEPLOYED` (`v2026.11.11-m11-m14-safe-r2`)  
**Date:** 2026-11-11  
**Workspace:** `C:\Users\CYBORG\BiConnect`

---

## 1. Live Ruijie Cloud Status & Production Isolation

Live evidence (`.private/ruijie_live_stock_audit.json`, `2026-11-09T07:36:05Z`) and active VPS `/etc/biconnect/biconnect.env` confirm strict fail-closed isolation:
- `AUTHENTICATION_STATUS`: `"FAILED_VENDOR_CODE_5"` (`"You do not have permission to perform this operation."`)
- `LIVE_STOCK_STATUS`: `"BLOCKED_BY_OAUTH_CODE_5"`
- VPS runtime flags preserved on `v2026.11.11-m11-m14-safe-r2`: `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_RUIJIE_PRODUCTION_ENABLED=false`, `BICONNECT_RUIJIE_OPEN_API_READONLY_ENABLED=false`, `BICONNECT_RUIJIE_OPEN_API_TRANSPORT_MODE=MOCK`, `BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false`.
- Live/production orders cannot fabricate mock vouchers (`PAID_AWAITING_STOCK` when inventory is 0) and `mock_only=True` packages (`30HARI_140GB_2HP`, `30HARI_190GB_3HP`) are blocked in production (`PACKAGE_UNAVAILABLE_MOCK_ONLY`) and tagged `PROFILE_NOT_AVAILABLE`.

---

## 2. Hardening Deployed in M13

1. **Stale Reservation Reaper (`customer_store.py::release_stale_reserved_inventory`):** Reclaims expired `RESERVED` inventory rows (default `1800s` TTL) back to `AVAILABLE` with `'RELEASE_STALE'` ledger entries.
2. **Deferred Validity Renewal Queue (`voucher_fulfillment.py`, `customer_store.py`, `customer_router.py`):**
   - Stores queued follow-up vouchers with `status='QUEUED'` while an `ACTIVE` voucher is running.
   - `activate_next_queued_renewal()` / `process_due_renewal_activations()` promotes the oldest queued voucher when the active one is exhausted/expired, computing fresh WIB expiry from activation time and enqueueing `RENEWAL_ACTIVATED`.
   - `_format_queued_renewals_section()` caps queued summary lines cleanly to preserve WhatsApp's `1024`-char button body limit across all `64` package transitions.

---

## 3. Verification Evidence

- `verify_ruijie_gate.py`: `PASS`, `source: "MOCK"`, `network_requests: 0`, `live_authorized: false`.
- `run_e2e_acceptance_scenarios.py` (re-run post-final-edit): `12/12 PASS` including `SCENARIO_B`, `SCENARIO_D`, `SCENARIO_E`, `SCENARIO_H` (`FAILED_VENDOR_CODE_5`), and `SCENARIO_K` (`PROFILE_NOT_AVAILABLE`).
- Live VPS production `/var/lib/biconnect/customer_vault.sqlite`: `real_voucher_inventory` count `0`, `customer_vouchers` count `0` (zero live vouchers issued).
