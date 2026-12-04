# 07. RUIJIE CLOUD INTEGRATION STATUS REPORT — BICONNECT

**Date:** 2026-11-08  
**Scope:** Ruijie Cloud Open API policy audit, telemetry inspection, and write-mode isolation.  
**Classification:** `[VERIFIED - READ ONLY POLICY]`

---

## 1. Operating Policy & Protection Boundary

BiConnect enforces a strict **Read-Only Operating Policy** for all Ruijie Cloud Hotspot vendor interactions:
- **Active Mode:** `READ_ONLY` / `MOCK_SANDBOX`.
- **Policy Enforcement:** Managed via [`read_only_policy.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/read_only_policy.py).
- **Physical AP Network ID:** `8141116`
- **Host:** `cloud-as.ruijienetworks.com`
- **Total Real Write API Calls Made:** **0** (Zero mutations performed on live network).

---

## 2. API Capability Classification

| Capability | Version | HTTP Method | Path | Status | Operational Meaning |
| :--- | :---: | :---: | :--- | :---: | :--- |
| **tenant_identity** | 2.1.3 | GET | `/service/api/org/account/info` | `PREPARED` | Verifies tenant ID and token scope |
| **network_identity** | 2.2.1 | GET | `/service/api/group/single/tree` | `PREPARED` | Building tree depth, group scope |
| **network_devices** | 2.6.1.1 | GET | `/service/api/maint/devices` | `PREPARED` | Device inventory, online AP status |
| **network_clients** | 3.0 | GET | `/service/api/open/v1/dev/user/current-user` | `PREPARED` | Connected hotspot users & bandwidth |
| **voucher_metadata**| 2.3.3 | GET | `/service/api/open/auth/voucher/getList/{groupId}` | `PREPARED` | Read-only voucher metadata |
| **user_groups** | 2.7.1 | GET | `/service/api/intl/usergroup/list/{groupId}` | `PREPARED` | Hotspot profile groups |
| **account_metadata**| 2.4.3 | GET | `/service/api/open/auth/account/getList/{groupId}` | `BLOCKED` | Contains plaintext passwords; blocked |
| **client_history** | 2.5.1 | POST | `/logbizagent/logbiz/api/sta/sta_users` | `BLOCKED` | POST disallowed by read-only policy |
| **voucher_creation**| - | POST | `/service/api/open/auth/voucher/create` | `BLOCKED` | **Write mutation disallowed in Sandbox** |
| **voucher_unbind** | - | POST | `/service/api/open/auth/voucher/unbind` | `BLOCKED` | Handled via local mock unbind ledger |

---

## 3. Cryptographic Authorization Gate

In [`read_only_policy.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/read_only_policy.py#L34), any network call requires a `LiveReadOnlyAuthorization` object signed with operator approval reference:
```python
def require_authorization(config, authorization, now=None):
    if config.ruijie_open_api_transport_mode != 'LIVE' or not config.ruijie_open_api_readonly_enabled:
        raise RuijieLiveDisabled()
    if not isinstance(authorization, LiveReadOnlyAuthorization):
        raise RuijieLiveDisabled()
...
```
Because `ruijie_open_api_transport_mode` is not set to `LIVE`, the client fails closed (`RuijieLiveDisabled`).
No network packet can be transmitted to Ruijie Cloud without explicit runtime authorization.

---

## 4. Sandbox Hotspot Fulfillment Strategy

During DOKU Sandbox testing and customer WhatsApp pilot:
1. When an order transitions to `PAID`, `VoucherSnapshot.from_order()` creates a deterministic synthetic MOCK voucher.
2. The voucher code uses the canonical format: `VC-<QuotaGB>GB-<HexUUID>` (e.g., `VC-5GB-1819`).
3. Customer-facing WhatsApp messages display a prominent disclaimer:
   > `⚠️ CATATAN PENGUJIAN: Ini adalah transaksi simulasi pengujian. Kode voucher ini adalah VOUCHER MOCK (tidak aktif di perangkat Ruijie Hotspot).`
4. This ensures total transparency: operators and testers understand the voucher is synthetic, preventing false assumptions of live AP connectivity.

---

## 5. Production Activation Roadmap

To enable real voucher provisioning in production:
1. Obtain formal operator written authorization and commercial Ruijie Cloud Open API credentials (`app_id`, `secret`, `group_id`).
2. Implement a dedicated `RuijieProductionVoucherAdapter` implementing the two-phase commit:
   - Prepare voucher on Ruijie Hotspot.
   - Bind voucher to customer snapshot.
   - Rollback / delete voucher if payment settlement fails.
3. Keep the adapter disabled until acceptance criteria in Phase 13 (Production Readiness Checklist) are satisfied.
