# BICONNECT — M11 WHATSAPP CUSTOMER WORKFLOW REPORT

**Status:** `M11_WHATSAPP_VERIFIED`  
**Deployment Status:** `BICONNECT_M11_M14_SAFE_PRODUCTION_DEPLOYED` (`v2026.11.11-m11-m14-safe-r2`)  
**Business Status:** `BICONNECT_SANDBOX_COMPLETE_LIVE_ACTIVATION_BLOCKED`  
**Date:** 2026-11-11  
**Workspace:** `C:\Users\CYBORG\BiConnect`

---

## 1. Scope & Architecture

BiConnect uses a voucher-only conversational FSM (`CustomerSessionRouter` in `backend/app/services/customer_router.py`) exposed over dual webhook controllers:
- **API.CO.ID Native Webhook** (`backend/app/api/api_co_id_webhook.py`): `/webhooks/api-co-id/native` (and aliases `/webhooks/api-co-id`, `/webhook/api-co-id/native`, `/bot/webhooks/api-co-id/native`) supporting interactive `list`/`button` payloads with automatic text fallback.
- **Meta WhatsApp Cloud API Webhook** (`backend/app/api/meta_webhook.py`): `/webhooks/meta`, `/bot/meta/webhook`, honoring `meta_interactive_enabled` for native `send_interactive_list` / `send_interactive_buttons` with automatic `send_text` fallback.

Canonical journey preserved across interactive and plain-text fallbacks:
`Halo/Menu -> Menu Utama (8 Layanan) -> Beli Voucher -> Katalog 8 Paket -> Detail Paket -> Konfirmasi Pembelian -> Pembayaran / Menunggu Pembayaran -> Voucher / Self-Service (Kuota, Masa Aktif, Perangkat Masked MAC, Unbind, Riwayat, Beli Lagi, Bantuan)`

---

## 2. Bugs Found & Hardened in M11

1. **`/stok` and `/ruijie status` AttributeError (`customer_router.py`):** Fixed `self.customer_phone` reference to `self.recipient`, eliminating `AttributeError` crashes on operator stock commands.
2. **Stale `DRAFT` Orders Left Open (`customer_router.py`):** Added `_cancel_current_order_in_store()` so cancelling (`batal`/`btn_cancel`), returning via `menu`, or re-staging any package cleanly marks prior `DRAFT`/`CONFIRMED`/`WAITING_PAYMENT` orders as `OrderStatus.CANCELLED` in `customer_orders`.
3. **`STOP_SALE` & `mock_only` Bypass / Zero-Draft Guarantee (`customer_router.py`, webhooks):**
   - `api_co_id_webhook.py` and `meta_webhook.py` forward live request `Settings` into `get_or_create_router(..., settings=settings)`.
   - Browsing catalog/detail (including `get_detail_interactive`) under `stop_sale_enabled=True` or attempting `btn_repurchase_same` NEVER stages orphan `DRAFT` rows into SQLite; purchase progression immediately returns `STOP_SALE_BLOCKED`. (Initial candidate release `v2026.11.11-m11-m14-safe` was superseded by `v2026.11.11-m11-m14-safe-r2` when VPS post-deploy smoke caught `get_detail_interactive()` unconditionally calling `stage_package()`.)
   - Packages tagged `mock_only=True` (`30HARI_140GB_2HP`, `30HARI_190GB_3HP`) are explicitly blocked in production (`PACKAGE_UNAVAILABLE_MOCK_ONLY`) via `_is_mock_only_blocked()`.
4. **Spurious `UNBIND` Idle Expiry (`customer_router.py`):** Entering `UNBIND` from `MENU` or `DEVICES` refreshes `self.last_activity_time = time.time()`, while retaining strict `900s` idle expiry inside `UNBIND*` states.
5. **Fake Device Placeholders Removed (`customer_router.py`):** `get_devices_interactive()` and `get_devices_text()` render actual masked MACs from `v.bound_devices` or honest unbound state instead of hardcoded `"00:1A:***:3C:EF"` / `"VC-DEMO-01"`.
6. **PII Phone Masking (`customer_router.py`, `reminder_service.py`):** Masked customer phones in payment bypass warnings and reminder error logs.
7. **Unbind Ticket Collision Safety & Token Redaction (`customer_store.py`, `admin.py`):** `create_unbind_request` deduplicates open tickets and avoids same-day PK collisions; `/admin/unbind-tickets*` redacts `action_token` (`"***REDACTED***"`) and masks `customer_phone`.
8. **Meta Native Interactive Support (`config.py`, `meta_webhook.py`):** Opt-in `meta_interactive_enabled: bool = False` dispatches native WhatsApp interactive lists/buttons with `send_text` fallback.

---

## 3. Verification Evidence (Pre- & Post-Deploy `v2026.11.11-m11-m14-safe-r2`)

- Local full backend suite (`825` executed PASS, `0` FAIL, `220` PostgreSQL tests skipped cleanly).
- Deployed VPS `test_m11_m14_workflow_hardening.py` on `/opt/biconnect/current`: `6/6 PASS` (`7.516s`).
- Isolated VPS release smoke (`ISOLATED_RELEASE_SMOKE: PASS`): `Menu` -> `pkg_1hari_5gb` -> `beli` under `stop_sale_enabled=True` returned `STOP_SALE_BLOCKED` with `latest_order is None` (zero `DRAFT` pollution) and HTTP `403` on unsigned `/webhooks/api-co-id/native`.
- Production VPS stays safely on `BICONNECT_API_CO_ID_MODE=MOCK`, `BICONNECT_STOP_SALE_ENABLED=true`; Cloudflare `26/26 PASS`.
