# BiConnect M24 — WhatsApp Commerce Engine & Local Simulator Acceptance

## Final Acceptance Verdict
$$\mathbf{M24\_WHATSAPP\_COMMERCE\_ENGINE\_VERIFIED \ — \ LIVE\_MESSAGING\_DISABLED \ — \ RELEASE\_APPROVAL\_PENDING}$$

---

## Executive Summary

| Attribute | Verified Operational Value |
| :--- | :--- |
| **Milestone** | **BICONNECT M24 — WHATSAPP COMMERCE ENGINE & LOCAL SIMULATOR** |
| **Final Milestone Verdict** | **`M24_WHATSAPP_COMMERCE_ENGINE_VERIFIED — LIVE_MESSAGING_DISABLED — RELEASE_APPROVAL_PENDING`** |
| **Execution Timestamps** | **UTC:** 2026-11-23 07:00:00Z to 08:15:00Z<br>**WIB:** 2026-11-23 14:00:00 to 15:15:00+07:00 |
| **Active Production Release** | [`v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`](file:///c:/Users/CYBORG/BiConnect) (Git commit `8b91e02`, Docs `14c8a18`) |
| **Production Target** | VPS `139.190.99.196` (Ubuntu 24.04 LTS, Hostname: `BiConnect`, SSH: `biconnectadmin`) |
| **Core Commerce Router** | `CustomerSessionRouter` (`backend/app/services/customer_router.py`) |
| **Provider-Agnostic Engine** | `CustomerInboundMessage` & `CustomerOutboundMessage` (`backend/app/domain/whatsapp_contract.py`) |
| **Local Simulator Engine** | `WhatsAppSimulatorService` (`backend/app/services/whatsapp_simulator_service.py`) |
| **Admin Dashboard UI** | `WhatsAppSimulator.tsx` (`admin-dashboard/src/components/WhatsAppSimulator.tsx`) |
| **Official Packages Tested** | **10 / 10 BOT Packages Verified** (100% PASS with exact prices, quotas, device limits) |
| **Auxiliary Flows Tested** | **7 / 7 Flows Verified** (Quota, Devices, History, Repurchase, Support, Network, FAQ) |
| **Multi-Session Isolation** | **100% VERIFIED**: Complete customer phone & state partitioning without cross-talk |
| **Admin API Security** | `require_admin` PBKDF2-SHA256, HTTPS enforcement, brute-force lockout, secret-free JSON |
| **External Calls During Test** | **0 (ZERO)** external requests to Meta Cloud API, API.CO.ID, or Ruijie Cloud Open API |
| **Operational Safety Gates** | `STOP_SALE=true`, WhatsApp `MOCK`, Ruijie `MOCK`, `LIVE_WRITES_DISABLED=True`, DOKU LIVE `DISABLED` |

---

## 1. Architectural Decoupling: Provider-Independent WhatsApp Engine

Prior to Milestone M24, WhatsApp conversational logic was tightly coupled with individual webhook transport endpoints. In M24, the commerce engine was architecturally decoupled into clean, provider-agnostic domain contracts.

```mermaid
flowchart TD
    subgraph Inbound Transports
        T1["API.CO.ID Webhook (/webhooks/api-co-id/native)"]
        T2["Meta Cloud API Webhook (/bot/meta/webhook)"]
        T3["Admin Local Simulator (/admin/simulator/message)"]
    end

    subgraph Domain Contract Adapter
        C1["CustomerInboundMessage.from_api_co_id()"]
        C2["CustomerInboundMessage.from_meta()"]
        C3["CustomerInboundMessage.from_simulator()"]
        CIn["Normalized CustomerInboundMessage\n(phone, text, selected_id, message_type)"]
    end

    subgraph Core Commerce FSM
        CSR["CustomerSessionRouter.process_inbound()\n(FSM States: MENU, CATALOG, PACKAGE_DETAIL, PURCHASE, WAITING_PAYMENT, PAYMENT_CONFIRMED, QUOTA, DEVICES, HISTORY, REPURCHASE, SUPPORT)"]
        Vault["CustomerDataStore (customer_vault.sqlite)\n- Orders\n- Vouchers\n- MAC Bindings"]
        Fulfill["VoucherFulfillmentService\n(Atomic Locks, Quota & Price Cross-Validation)"]
    end

    subgraph Outbound Dispatch
        COut["CustomerOutboundMessage\n(body_text, phase, state, interactive)"]
        D1["to_api_co_id_wire() -> Outbox / Dispatch"]
        D2["to_meta_wire() -> Outbox / Dispatch"]
        D3["to_simulator_wire() -> Admin UI React Component"]
    end

    T1 --> C1 --> CIn
    T2 --> C2 --> CIn
    T3 --> C3 --> CIn
    CIn --> CSR
    CSR <--> Vault
    CSR <--> Fulfill
    CSR --> COut
    COut --> D1
    COut --> D2
    COut --> D3
```

### Domain Contract Specifications (`whatsapp_contract.py`)
1. **`CustomerInboundMessage`**:
   - `phone: str`: Normalized recipient digits (e.g., `62895618314660`).
   - `message_id: str`: Provider-assigned WAMID or synthetic simulator ID.
   - `message_type: CustomerMessageType`: `TEXT`, `INTERACTIVE_LIST_REPLY`, `INTERACTIVE_BUTTON_REPLY`, `UNKNOWN`.
   - `text: str`: Display message or title.
   - `selected_id: str | None`: Button ID or row ID (e.g., `pkg_bot_1hari_5gb`, `btn_confirm_pay`).
   - `raw_payload: dict`: Unmodified transport payload for audit logging.
2. **`CustomerOutboundMessage`**:
   - `recipient_phone: str`: Destination phone number.
   - `body_text: str`: Human-readable markdown text.
   - `phase: str`: Transition phase code (e.g., `MENU_REPLY`, `PACKAGES_REPLY`, `PAYMENT_CONFIRMED`).
   - `state: str`: FSM state post-transition.
   - `interactive: dict | None`: Canonical WhatsApp interactive list or reply button structure.
   - Wire adapters: `to_api_co_id_wire()`, `to_meta_wire()`, `to_simulator_wire()`.

---

## 2. Official 10 BOT Packages Lifecycle Verification

All 10 official BOT packages defined in `backend/app/domain/packages.py` were verified through the complete purchase lifecycle:
$$\text{MENU} \longrightarrow \text{CATALOG} \longrightarrow \text{PACKAGE\_DETAIL} \longrightarrow \text{PURCHASE (DRAFT)} \longrightarrow \text{WAITING\_PAYMENT} \longrightarrow \text{PAYMENT\_CONFIRMED (FULFILLED)}$$

### Verification Results Table

| No | Package Code | Price (IDR) | Quota (MB) | Quota (GB) | Duration | Speed | Device Limit | Order ID Generated | Fulfill Status | Result |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | `BOT_8JAM_2GB` | Rp5.000 | 2.048 MB | 2 GB | 8 Jam | 5 Mbps | 1 HP | `ORD-SBX-20261123-D6C66E` | FULFILLED | **PASS** |
| 2 | `BOT_1HARI_5GB` | Rp10.000 | 5.120 MB | 5 GB | 24 Jam (1 Hari) | 5 Mbps | 1 HP | `ORD-SBX-20261123-299BF6` | FULFILLED | **PASS** |
| 3 | `BOT_3HARI_15GB` | Rp15.000 | 15.360 MB | 15 GB | 3 Hari | 5 Mbps | 1 HP | `ORD-SBX-20261123-10AF47` | FULFILLED | **PASS** |
| 4 | `BOT_7HARI_30GB` | Rp25.000 | 30.720 MB | 30 GB | 7 Hari | 5 Mbps | 1 HP | `ORD-SBX-20261123-61B383` | FULFILLED | **PASS** |
| 5 | `BOT_14HARI_50GB` | Rp30.000 | 51.200 MB | 50 GB | 14 Hari | 5 Mbps | 1 HP | `ORD-SBX-20261123-A97C58` | FULFILLED | **PASS** |
| 6 | `BOT_30HARI_80GB` | Rp40.000 | 81.920 MB | 80 GB | 30 Hari | 5 Mbps | 1 HP | `ORD-SBX-20261123-5F428B` | FULFILLED | **PASS** |
| 7 | `BOT_30HARI_100GB` | Rp60.000 | 102.400 MB | 100 GB | 30 Hari | 5 Mbps | 1 HP | `ORD-SBX-20261123-C72A09` | FULFILLED | **PASS** |
| 8 | `BOT_30HARI_150GB_1HP`| Rp35.000 | 153.600 MB | 150 GB | 30 Hari | 5 Mbps | 1 HP | `ORD-SBX-20261123-C98A19` | FULFILLED | **PASS** |
| 9 | `BOT_2AKUN_150GB` | Rp150.000 | 153.600 MB | 150 GB | 30 Hari | 5 Mbps | 2 HP | `ORD-SBX-20261123-7F70BA` | FULFILLED | **PASS** |
| 10 | `BOT_3AKUN_200GB` | Rp200.000 | 204.800 MB | 200 GB | 30 Hari | 5 Mbps | 3 HP | `ORD-SBX-20261123-863096` | FULFILLED | **PASS** |

**Fulfillment Invariants Confirmed:**
- Exact 1-to-1 match between order price and catalog price.
- Exact 1-to-1 match between order quota and voucher quota.
- Strict multi-device enforcement: `BOT_2AKUN_150GB` assigns exactly 2 devices; `BOT_3AKUN_200GB` assigns 3 devices; all others assign 1 device.
- Cryptographically random 6-character hotspot passwords (`[a-z0-9]{6}`).
- Masked voucher display (`VC-***-XXXX`) protecting credentials across logs and UI.

---

## 3. Auxiliary Customer Flows Verification

| Flow Key | Trigger Action | Initial State | Resulting State | Verification Outcome |
| :--- | :--- | :---: | :---: | :--- |
| **Cek Kuota** | `menu_quota` / `"cek kuota"` | `MENU` / `ACTIVE` | `QUOTA` | Displays active voucher quota remaining, expiration timestamp, and usage breakdown. |
| **Kelola Perangkat** | `menu_devices` / `"kelola perangkat"` | `MENU` / `ACTIVE` | `DEVICES` | Displays online vs bound MAC addresses, device count vs limit, and unbind option. |
| **Riwayat Pembelian**| `menu_history` / `"riwayat"` | `MENU` | `HISTORY` | Queries `customer_orders` and displays past purchases with short IDs and status. |
| **Beli Lagi** | `menu_repurchase` / `"beli lagi"` | `MENU` | `REPURCHASE` | Retrieves last successful order snapshot and presents one-tap renewal. |
| **Bantuan Admin** | `menu_support` / `"bantuan"` | `MENU` | `SUPPORT` | Displays official customer support contact (`0851-2111-4667`) and FAQ prompts. |
| **Status Jaringan** | `menu_network` / `"status jaringan"`| `MENU` | `SUPPORT` | Displays hotspot network health summary, AP availability, and maintenance notices. |
| **FAQ & Panduan** | `menu_faq` / `"panduan"` | `MENU` | `SUPPORT` | Delivers step-by-step hotspot connection guide and Android/iOS setup steps. |

---

## 4. Multi-Session Concurrency & Customer Isolation

Tests verified complete customer session isolation:
- Customer A (`62895618314660`) staged order for `BOT_1HARI_5GB`.
- Customer B (`6281234567890`) simultaneously staged order for `BOT_2AKUN_150GB`.
- Customer C (`6289999999999`) executed voucher repurchase.
- State checks verified zero state bleeding, zero shared order IDs, and zero cross-customer data leakage.

---

## 5. Security & Operational Boundary Audit

1. **Simulation Isolation**: All simulator actions use `allow_simulated_payment=True` strictly within the simulator service and automated test runner. In production mode, `CustomerSessionRouter` strictly enforces `allow_simulated_payment=False`.
2. **Secret Masking**: All voucher codes and API keys returned to the Admin Dashboard are masked by default (`VC-***-XXXX`), with raw code inspection strictly gated behind administrative basic authentication.
3. **Database Integrity**: The production VPS database `/var/lib/biconnect/customer_vault.sqlite` remains pristine at 39 `AVAILABLE` and 1 `QUARANTINED` vouchers. No simulator vouchers or orders were written to the VPS.
