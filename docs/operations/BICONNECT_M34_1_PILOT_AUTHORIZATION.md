# BICONNECT M34.1 — CONTROLLED LIVE PILOT AUTHORIZATION REQUEST (`PILOT-M34-1-CATALOG-001`)

**Date:** 2026-12-02  
**Authorization Status:** **`BLOCKED / PENDING_FRESH_OPERATOR_APPROVAL`**  
**Outbound Live Messages Sent:** **`0`**

---

## 1. Proposed Pilot Parameters (Section 8 Specification)

| Parameter | Scoped Value | Enforcement Guard Verified |
|---|---|---|
| `PILOT_ID` | `PILOT-M34-1-CATALOG-001` | Historical `TRIAL-M30-4*` & `PILOT-M32*` references rejected (`HISTORICAL_APPROVAL_CANNOT_BE_REUSED`) |
| `BOT` | `6285121114667` | Verified active paired account required before activation |
| `CUSTOMER` | `6285899221961` | Allowlist must contain strictly `["6285899221961"]` |
| `ALLOWED_COMMANDS` | `Halo`, `Katalog` | Purchase (`Beli`), payment, voucher, & bulk commands blocked (`PILOT_COMMAND_OUT_OF_SCOPE_NO_PURCHASE`) |
| `MAX_OUTBOUND_REPLIES` | `2` | Atomic SQLite reservation (`m34_outbound_budget` & `pilot_authorizations`); 3rd attempt rejected & auto-locked |
| `MAX_DURATION` | `10 minutes` | Server UTC expiry auto-locks pilot (`PILOT_EXPIRED`) |
| Purchase / Payment / Voucher / Bulk | **PROHIBITED** | `STOP_SALE=true`, `LIVE_WRITES_DISABLED=true`, `DOKU_MODE=sandbox`, `RUIJIE_MODE=mock` retained |

---

## 2. Activation Requirements (Cannot Start Until Operator Completes Both)

1. Operator completes hands-on QR scan on `085121114667` (`GET /health/whatsapp/catalog` returns `authenticated_bot_number=6285121114667` and `catalog_initialized=true`).
2. Operator issues a **fresh explicit written approval** referencing `PILOT-M34-1-CATALOG-001` (bounded to customer `6285899221961`, commands `Halo` & `Katalog`, max `2` outbound replies, max `10` minutes) before clearing the emergency stop for that 10-minute pilot window.
