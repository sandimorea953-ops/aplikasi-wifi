# BICONNECT — RUIJIE CLOUD OPENAPI FINAL CAPABILITY MATRIX
## Authoritative Telemetry, Write Gating, Terminal Lifecycle, and Hardware Boundaries

**Document ID:** `DOC-BICONNECT-RUIJIE-CAPABILITY-01`  
**Milestone:** M26 Master Final Execution  
**Date:** 2026-11-24  
**Status:** `AUDITED_AND_VERIFIED — HARDWARE_BOUNDARIES_CONFIRMED`  
**Target Hardware:** Ruijie Gateway `EG310GH-P-E` (Firmware: ReyeeOS 2.430.1.2128)  
**Ruijie Cloud Group:** `8141116`  
**Tenant ID:** `UCZbyokCQcxpACFggXKAbCnmsiCeRmOx`  
**Mandatory Query Token:** `d63dss0a81e4415a889ac5b78fsc904a`  

---

## 1. Executive Summary & Architectural Overview

The integration between BiConnect and Ruijie Reyee Cloud Open API (v2.0.3) is designed with zero-trust defensive boundaries. All interaction points are categorized into three verified operational states:

1. **`READ_ONLY_VERIFIED`:** Fully operational in production; authenticated via cached 30-day bearer tokens passed via mandatory query parameters; read-only telemetry.
2. **`WRITE_CAPABLE_BUT_DISABLED`:** Complete production-quality write clients implemented and verified during controlled M20 pilots; strictly locked behind `BICONNECT_LIVE_WRITES_DISABLED=true` and `BICONNECT_AUTO_REPLENISHMENT_ENABLED=false` in production.
3. **`MOCK_ONLY`:** Features with hardware architectural limits (such as direct captive portal MAC detachment or multi-account simulated packages) coordinated via audited software tickets.

---

## 2. Definitive Ruijie OpenAPI Capability Matrix

| Endpoint / Capability | HTTP / Path | Status Classification | Operational Enforcement & Description |
| :--- | :--- | :---: | :--- |
| **OAuth Token Access** | `POST /service/api/oauth20/client/access_token?token={queryToken}` | `READ_ONLY_VERIFIED` | Mandatory query parameter `?token=...` required. Single-flight caching with 30-day TTL. Refreshed safely with zero token leakage. |
| **Terminal Query** | `POST /service/api/public/queryTerminalList?token={accessToken}` | `READ_ONLY_VERIFIED` | Returns client device telemetry (online status, IP, SSID, AP serial, upload/download traffic). Read-only; cannot modify associations. |
| **Voucher Query** | `POST /service/api/public/queryVoucherList?token={accessToken}` | `READ_ONLY_VERIFIED` | Queries live voucher state, remaining quota, expiry, and binding status on cloud tenant `8141116`. |
| **User Group Query** | `POST /service/api/public/queryUserGroupList?token={accessToken}` | `READ_ONLY_VERIFIED` | Verified against group `8141116` and 10 BOT user groups (`741674`, `741675`, `741676`, `741679`, `430316`, `430305`, `430317`, `613337`, `656991`, `430320`). |
| **Voucher Provisioning** | `POST /service/api/public/createVoucher?token={accessToken}` | `WRITE_CAPABLE_BUT_DISABLED` | Quantity=1 invariant, single-flight lock file, zero auto-retry. Verified during M20.2 pilot. Disabled in production (`LIVE_WRITES_DISABLED=true`). |
| **Automated Stock Replenishment** | Internal Daemon (`ruijie_replenishment.py`) | `WRITE_CAPABLE_BUT_DISABLED` | Generates bounded batch proposals with inventory caps and circuit breaker. Gated behind `BICONNECT_AUTO_REPLENISHMENT_ENABLED=false`. |
| **Hardware MAC Unbinding** | N/A (Captive portal captive radio binding) | `MOCK_ONLY` | Ruijie Cloud OpenAPI provides no direct REST endpoint to force-unbind MACs. BiConnect creates audited `UNBIND_REQUESTED` tickets in production. |
| **Multi-Account Packages** | `BOT_2AKUN_150GB` (2 HP) & `BOT_3AKUN_200GB` (3 HP) | `READ_ONLY_VERIFIED` (Telemetry) / `MOCK_ONLY` (Simulated Detach) | Multi-device hotspot sessions tracked via software association ledger; simulator enables instant developer unbind (`auto_unbind_simulated=True`). |

---

## 3. Terminal Lifecycle & Why Hardware MAC Unbind Cannot Be Invoked via Cloud REST

### The ReyeeOS Hotspot Portal Mechanism:
1. **Captive Portal Gateway Binding:**
   When a user inputs a voucher code on the local gateway captive portal (`http://192.168.110.1:8080`), the `EG310GH-P-E` router binds the hardware radio MAC address to the local session tables.
2. **Absence of Cloud OpenAPI Force-Ejection:**
   Ruijie Cloud Open API provides `/service/api/public/queryTerminalList`, which reports whether a terminal is connected, but **deliberately provides no cloud endpoint to unbind or delete captive portal bindings**. This is an intentional security control by Ruijie Networks to prevent remote session hijacking or denial-of-service across cloud tenants.
3. **BiConnect Dual Coordination Architecture:**
   - **Production Mode (`auto_unbind_simulated=False`):**
     Customer files unbind request via WhatsApp. BiConnect creates an audited unbind ticket in `UNBIND_REQUESTED` status with target MAC and voucher code. The operator performs MAC reset via Ruijie Cloud portal or gateway console, and BiConnect verifies detachment via telemetry before marking the ticket `COMPLETED_VERIFIED`.
   - **Simulator Mode (`auto_unbind_simulated=True`):**
     BiConnect software instantly detaches the MAC from the local voucher snapshot and completes the ticket, allowing full testing of customer self-service journeys without hardware dependencies.

---

## 4. Voucher Inventory Identity & Segregation Evidence

To guarantee zero corruption of real production records, the identities of real vouchers in the database are strictly audited:

### 1. Production Quarantined Voucher:
- **Inventory ID:** `INV-388279CFE5E1`
- **Ruijie Provider UUID:** `f152e95ddaa841899c59dbb09a5125e3`
- **Package Code:** `BOT_7HARI_30GB`
- **Status:** `QUARANTINED`
- **Location:** Production SQLite Database on VPS `139.190.99.196`
- **Origin:** M20.2 Stage A real voucher write pilot on live Ruijie Cloud.
- **Invariant:** Must remain permanently in `QUARANTINED` status. Never sellable; never allocated to customers.

### 2. M20.2 Stage B Staged Pilot Voucher:
- **Staging Identifier:** `STG-95B24E6B0714`
- **Ruijie Provider UUID:** `ba2ae3bc6feb45f8b17d3d0317201f4a`
- **Package Code:** `BOT_1HARI_5GB`
- **Status:** `STAGED_PILOT`
- **Location:** Offline encrypted staging vault (`.private/staging_vault.sqlite`)
- **Origin:** M20.2 Stage B single-voucher write verification.
- **Invariant:** Completely segregated from production inventory. Never included in sellable inventory counts.

### 3. Production Sellable Inventory:
- Exactly **39 AVAILABLE** vouchers exist on VPS `139.190.99.196`.
- Combined inventory: $39\text{ AVAILABLE} + 1\text{ QUARANTINED} = 40\text{ TOTAL}$.
- Zero inventory records were added, deleted, or updated during Milestone M26.

---

## 5. Security & Circuit Breaker Verification

1. **`BICONNECT_STOP_SALE_ENABLED=true`:** Evaluated in `CustomerSessionRouter` prior to any order confirmation.
2. **`BICONNECT_LIVE_WRITES_DISABLED=true`:** Hardcoded guard in `VoucherFulfillmentService` preventing live cloud voucher creation.
3. **`BICONNECT_AUTO_REPLENISHMENT_ENABLED=false`:** Hardcoded circuit breaker in `RuijieReplenishmentDaemon`.
4. **Single-Flight Lock:** Ruijie write commands require exclusive file lock acquisition (`.private/ruijie_write.lock`), preventing concurrency hazards.
