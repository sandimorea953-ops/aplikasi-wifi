# 08. Ruijie Networks Cloud Open API Capability Audit

## 1. Cloud Infrastructure & Scope
- **Vendor Platform:** Ruijie Networks Reyee Cloud (Asia Region)
- **Base URL:** `https://cloud-as.ruijienetworks.com`
- **Network Scope Group ID:** `8141116` (`BiConnect`, Timezone `Asia/Jakarta`)
- **Transport Security:** HTTPS TLS 1.2 / 1.3
- **Authentication:** OAuth 2.0 Client Access Token (`POST /service/api/oauth20/client/access_token`)

---

## 2. API Capability Matrix

| Capability | Method | Endpoint Path | Official Support | Permission Level | BiConnect Status | Production Readiness |
|---|---|---|---|---|---|---|
| Tenant Identity | GET | `/service/api/org/account/info` | Documented | Account Read | **VERIFIED** | Active in Read-Only |
| Network Identity | GET | `/service/api/group/single/tree` | Documented | Group Read | **VERIFIED** | Active in Read-Only |
| Network Devices | GET | `/service/api/maint/devices` | Documented | Device Read | **VERIFIED** | Active in Read-Only |
| Connected Clients | GET | `/service/api/open/v1/dev/user/current-user` | Documented | User Read | **VERIFIED** | Active in Read-Only |
| Voucher Listing | GET | `/service/api/open/auth/voucher/getList/{groupId}` | Documented | Voucher Read | **VERIFIED** | Active in Read-Only |
| User Groups | GET | `/service/api/intl/usergroup/list/{groupId}` | Documented | Group Read | **VERIFIED** | Active in Read-Only |
| Live Voucher Creation | POST | `/service/api/open/auth/voucher/add` | **UNAVAILABLE** | Write Mutation | **BLOCKED** | Not Exposed on Reyee Open API |
| Device Kick / Disconnect | POST | `/service/api/open/v1/dev/user/kick` | Undocumented / Restricted | Gateway Control | **BLOCKED** | Operator Approval Required |
| MAC Unbind API | POST | `/service/api/open/auth/voucher/unbind` | **UNAVAILABLE** | Gateway Mutation | **BLOCKED** | Manual / Captive Portal Only |

---

## 3. Critical Architectural Reality on Reyee Cloud Open API
Ruijie Reyee Cloud Open API provides robust read-only telemetry for monitoring groups, devices, online users, and existing voucher metadata. However, Reyee Cloud's public Open API does not expose dynamic programmatic voucher creation endpoints on standard cloud tiers. Voucher generation on Reyee hardware is natively performed via:
1. Batch generation in the Ruijie Cloud Web Portal.
2. Local gateway RADIUS server integration.
3. Pre-provisioned voucher inventory import.

---

## 4. Production Architectural Implementation: Pre-Provisioned Inventory
To achieve 100% stable, authorized production operation without relying on undocumented or unauthorized endpoints:
- **Inventory Engine (`voucher_inventory.py` & `customer_store.py`):**
  1. Operator generates an official batch of vouchers in the Ruijie Cloud Hotspot dashboard and exports as CSV/JSON.
  2. The voucher batch is imported via `store.import_inventory_batch()` with HMAC-SHA256 duplicate code rejection and encrypted at-rest storage.
  3. When customer payment is confirmed via DOKU, `VoucherFulfillmentService` atomically allocates an authentic, pre-generated Ruijie voucher from the inventory.
  4. **Stock Depletion Invariant:** If inventory stock is 0, the order transitions to `PAID_AWAITING_STOCK`. The system strictly prohibits fabricating fake vouchers in production.
  5. **Post-Restock Fulfillment:** Once restocked, `fulfill_awaiting_stock_order(order_id)` seamlessly provisions the voucher to the customer.
  6. This provides instant fulfillment, 100% compatibility with Ruijie captive portals, and zero risk of unauthorized API calls.
