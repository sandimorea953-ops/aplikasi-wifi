# 03. Feature Completion & Traceability Matrix

| Feature ID | Feature Name | Implementation File(s) | Dependencies | Verification Suite | Status | Gap / Notes |
|---|---|---|---|---|---|---|
| F-01 | 8 Canonical Packages Catalog | `backend/app/domain/packages.py` | Pydantic v2 | `test_all_package_integrity.py` | **COMPLETE** | Invariant enforced across all layers |
| F-02 | WhatsApp 8 Menus Navigation | `backend/app/services/customer_router.py` | `MAIN_MENU_ROWS` | `test_biconnect_navigation.py` | **COMPLETE** | Interactive List & Reply Buttons with fallback |
| F-03 | DOKU Checkout URL Integration | `backend/app/integrations/doku/checkout.py` | `httpx`, HMAC-SHA256 | `test_doku_checkout_url_flow.py` | **COMPLETE** | Real payment URL generated and stored persistently |
| F-04 | DOKU Webhook Notification | `backend/app/api/doku_webhook.py` | FastAPI, `CustomerDataStore` | `test_doku_notification_webhook.py` | **COMPLETE** | HMAC signature, exact nominal matching |
| F-05 | Active DOKU Reconciliation | `backend/app/services/doku_reconciliation.py` | Check Status API, `httpx` | `test_doku_reconciliation.py` | **COMPLETE** | Recovers delayed callbacks, checks on-demand |
| F-06 | Unified Voucher Fulfillment | `backend/app/services/voucher_fulfillment.py` | `CustomerDataStore` | `test_voucher_fulfillment_service.py` | **COMPLETE** | Decoupled engine; exactly-once guarantee |
| F-07 | 6-Char Secure Hotspot Password | `backend/app/domain/order_snapshot.py` | `secrets` module | `test_voucher_fulfillment_service.py` | **COMPLETE** | Lowercase a-z and 0-9 cryptographically secure |
| F-08 | Package Renewal Queue | `backend/app/domain/customer_store.py` | SQLite Vault | `test_voucher_fulfillment_service.py` | **COMPLETE** | Prevents premature overwriting of active vouchers |
| F-09 | Notification Outbox Pattern | `backend/app/domain/customer_store.py` | SQLite Vault | `test_voucher_fulfillment_service.py` | **COMPLETE** | Queues notifications for resilient dispatch |
| F-10 | Quota & Expiry Telemetry View | `backend/app/services/customer_router.py` | `VoucherSnapshot` | `test_kelola_perangkat.py` | **COMPLETE** | Formatted in WIB, remaining quota calculated |
| F-11 | Device Unbind Workflow | `backend/app/services/customer_router.py` | `device_unbind_requests` | `test_simple_voucher_unbind.py` | **COMPLETE** | Captures MAC, validates status, operator audited |
| F-12 | Low Quota (10%) & H-1 Reminders | `backend/app/services/reminder_service.py` | Background Scheduler | `test_reminders_and_templates.py` | **COMPLETE** | Deduplication ledger and opt-out consent |
| F-13 | Ruijie Cloud Read-Only Telemetry | `backend/app/integrations/ruijie_open_api/` | Ruijie Reyee Open API | `test_ruijie_gate.py` | **COMPLETE** | Reads group tree, clients, and voucher list |
| F-14 | Ruijie Real Voucher Creation | `backend/app/integrations/ruijie_production.py` | Reyee Cloud Gateway | `test_ruijie_production_boundary.py` | **EXTERNAL_BLOCKED** | Reyee Open API lacks write endpoint; gated |
| F-15 | Real Pre-Provisioned Voucher Inventory | `backend/app/domain/voucher_inventory.py`, `backend/app/domain/customer_store.py` | SQLite, HMAC-SHA256, XOR cipher | `test_real_voucher_inventory.py` | **COMPLETE** | CSV/JSON import, atomic concurrency reservation, `PAID_AWAITING_STOCK`, restock & refund resolution |
| F-16 | Permanent Domain Deployment | `deploy/cloudflared/`, `deploy/systemd/` | Cloudflare Named Tunnel | `deploy/scripts/dry_run_deploy.ps1` | **COMPLETE** | `api.biconnect.id` configs ready for DNS activation |
