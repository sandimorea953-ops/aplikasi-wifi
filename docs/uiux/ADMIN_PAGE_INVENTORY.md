# BiConnect Admin Dashboard — Full Page & Route Inventory

**Document Version:** 2.0.0  
**Audit Baseline Date:** 2026-11-25  
**Target Environment:** Local Admin Dashboard (`admin-dashboard/`), Production Baseline M21.1, Git HEAD `9451a1d`  
**Security Model:** HTTP Basic Auth / Header Bearer (`admin_credentials`), Role: `administrator`, Access: `read_only: true` (with isolated mock-operator capabilities for test staging)

---

## 1. Executive Summary

This inventory documents all 15 active operational routes, their underlying React components, backend FastAPI endpoints, data contracts, and UI characteristics in the BiConnect Admin Dashboard.

The application is structured as a client-side Single Page Application (SPA) driven by hash routing (`#<section>`), built with React 19, TypeScript 5.9, Vite 7, TailwindCSS 4, and Lucide React icons.

---

## 2. Global Navigation Architecture

The sidebar navigation provides 15 dedicated operational sections organized into 4 functional groups:

| ID | Label | Category | React Component | Backend Endpoint(s) | Primary Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `overview` | **Overview** | Operasional Utama | `Overview` in `App.tsx` | `GET /overview`<br>`GET /orders?page=1&page_size=5` | Executive summary, 14-day transaction trend, mock vs. real revenue, recent orders. |
| `orders` | **Pesanan** | Operasional Utama | `Records kind="orders"` | `GET /orders`<br>`GET /orders/{id}` | Order transaction records, status filtering, customer package details, fulfillment history. |
| `payments` | **Pembayaran** | Operasional Utama | `Records kind="payments"` | `GET /payments` | Payment verification events, gateway attribution (DOKU Mock, Midtrans Sandbox, Mayar), raw statuses. |
| `real_inventory`| **Real Inventory** | Operasional Utama | `RealInventory.tsx` | `GET /real-inventory`<br>`GET /replenishment/overview`<br>`GET /replenishment/proposals` | 10-package BOT real vault inventory, AES-256-GCM encryption status, STOP-SALE enforcement, replenishment. |
| `vouchers` | **Voucher Hotspot** | Operasional Utama | `Records kind="vouchers"`<br>`InventoryAudit`<br>`Outboxes`<br>`RecoveryReview` | `GET /vouchers`<br>`GET /vouchers/{id}/devices`<br>`GET /provisioning-jobs`<br>`GET /deliveries`<br>`GET /voucher-recovery`<br>`GET /inventory` | Voucher credentials table (MOCK vs. PRODUCTION), device association inspection, outbox queues, recovery audit. |
| `network_ai` | **AI Network Controller** | Jaringan & Otomasi | `NetworkAiController.tsx` | `GET /network-ai/state`<br>`GET /network-ai/capabilities`<br>`GET /network-ai/history`<br>`POST /network-ai/simulate`<br>`POST /network-ai/emergency`<br>`POST /network-ai/rollback` | Telemetry monitoring, AI policy engine, Starlink rain fade dry-run simulation, emergency switch, rollback. |
| `intelligence` | **Network Intelligence** | Jaringan & Otomasi | `NetworkIntelligence.tsx` | `GET /m7/overview`<br>`POST /commands`<br>`POST /mock-scheduler/tick`<br>`POST /network/mock-snapshot` | M7 network telemetry fixture, online clients count, AP/Gateway/Switch health, scheduled alert ticks. |
| `ruijie` | **Ruijie Readiness** | Jaringan & Otomasi | `RuijieReadiness` in `App.tsx` | `GET /ruijie-readiness` | Ruijie Cloud OpenAPI v2 integration status, tenant verification, 10-package userGroupId mapping, endpoint audit. |
| `whatsapp_simulator`| **WhatsApp Simulator**| Komunikasi & Simulasi | `WhatsAppSimulator.tsx` | `GET /simulator/state`<br>`POST /simulator/message`<br>`POST /simulator/simulate-payment`<br>`POST /simulator/reset`<br>`GET /simulator/customer/{phone}/vouchers`<br>`GET /simulator/provider-health` | Full multi-turn WhatsApp conversation tester, phone switcher, interactive list menu runner, order staging. |
| `communications` | **Status WhatsApp** | Komunikasi & Simulasi | `Communications.tsx`<br>`AdminNativeMenu.tsx` | `GET /whatsapp-status`<br>`GET /customers`<br>`POST /interactive/menu`<br>`POST /interactive/select` | WhatsApp connector health, Meta WABA 131031 containment status, message queue counts, customer list. |
| `mac` | **Permohonan MAC** | Komunikasi & Simulasi | `MacRequests.tsx` | `GET /mac-requests`<br>`POST /mac-requests/{id}/decision` | Review customer MAC unbind requests, verify ownership, approve or reject MOCK unbind with operator key. |
| `financial_analysis`| **Analisis Finansial & Harga** | Analisis & Sistem | `FinancialAnalysis.tsx` (New) | Local catalog calculation + `GET /packages` | Read-only unit economics, cost per GB, gateway fee comparisons (DOKU vs. Mayar vs. Midtrans), break-even modeling. |
| `ops_monitoring`| **DOKU & Audit** | Analisis & Sistem | `OpsMonitoring.tsx` | `GET /ops-health-panel` | DOKU gateway configuration status, durable notification outbox stats, incident alerts, refund audit ledger. |
| `operations` | **Operasi Voucher** | Analisis & Sistem | `Operations.tsx` | `GET /operations`<br>`GET /operations/events`<br>`POST /operations/{id}/action` | Order stage reconciliation, retry mock delivery, mark manual attention, operator audit trail. |
| `packages` | **Paket Internet** | Analisis & Sistem | `Packages` in `App.tsx` | `GET /packages` | Read-only display of official internet package catalog (BOT packages: 8 Jam 2GB to 30 Hari 200GB 3HP). |
| `settings` | **Pengaturan** | Analisis & Sistem | `SettingsView` in `App.tsx` | `GET /settings` | Service area metadata, official WhatsApp number, provider flags (Midtrans, DOKU, Ruijie, Mayar), gateway expectations. |

---

## 3. Detailed Route Specifications

### 3.1 Overview (`#overview`)
- **Component:** `Overview` (`admin-dashboard/src/App.tsx`)
- **Backend Endpoints:**
  - `GET /overview` -> `OverviewResponse` (`total_orders`, `pending_orders`, `verified_payments`, `real_revenue_idr`, `simulation_revenue_idr`, `revenue_note`, `mock_vouchers`, `production_credential_records`, `pending_deliveries`, `generated_at`, `chart`)
  - `GET /orders?page=1&page_size=5` -> `DatabasePage[OrderProjection]`
- **Access / Role:** Administrator (Read-Only)
- **Data Dependencies:** Requires valid `/me` authentication. Re-fetches on `refresh` prop change.
- **Key UI Elements:**
  - 6 KPI metric cards: Total Pesanan, Menunggu Pembayaran, Pembayaran Terverifikasi, Pendapatan Nyata, Voucher Mock, Antrean Pengiriman.
  - 14-day interactive SVG line chart comparing Orders vs. Verified Payments.
  - Simulation Revenue callout panel with cryptographic/provenance disclaimer.
  - Compact 5-row recent orders table.
- **Responsive Breakpoints:**
  - Desktop (>1600px): 6 KPI columns.
  - Desktop (1151px - 1599px): 3 KPI columns.
  - Tablet (801px - 1150px): 2 KPI columns, chart full width, sidebar collapsed to 210px.
  - Mobile (<800px): Off-canvas mobile menu, 2-column KPI grid, compact table view.

### 3.2 Pesanan (`#orders`)
- **Component:** `Records kind="orders"` (`admin-dashboard/src/App.tsx`)
- **Backend Endpoints:**
  - `GET /orders?page={p}&page_size={ps}&q={q}&status={s}&package={pkg}&provider={pr}` -> `DatabasePage[OrderProjection]`
  - `GET /orders/{order_id}` -> `OrderDetailResponse`
- **Access / Role:** Administrator (Read-Only)
- **Data Filtering:** Full-text search (Order ID prefix, package code), Status filter (`PENDING_PAYMENT`, `PAID`, `PROVISIONING`, `COMPLETED`, `FAILED`, `CANCELLED`, `EXPIRED`, `SETTLEMENT_VERIFICATION_PENDING`), Package filter (10 BOT packages + legacy), Provider filter.
- **Modal Dialog (`OrderDetail`):**
  - Displays UUID, Package Code, IDR Amount, Current Status badge.
  - Fulfillment stages: Flow, Stage, Provisioning Status, Delivery Status.
  - Payment records with verification proof count.
  - Chronological audit timeline.

### 3.3 Pembayaran (`#payments`)
- **Component:** `Records kind="payments"` (`admin-dashboard/src/App.tsx`)
- **Backend Endpoints:**
  - `GET /payments?page={p}&page_size={ps}&q={q}&status={s}&provider={pr}` -> `DatabasePage[PaymentProjection]`
- **Access / Role:** Administrator (Read-Only)
- **Data Columns:** Transaksi / Order ID, Provider (`doku_mock`, `midtrans_sandbox`, `mayar`), Nominal (IDR), Status (`PENDING`, `PAID`, `FAILED`, `EXPIRED`, `CANCELLED`), Verification Status (with event count), External Reference.

### 3.4 Real Inventory (`#real_inventory`)
- **Component:** `RealInventory` (`admin-dashboard/src/components/RealInventory.tsx`)
- **Backend Endpoints:**
  - `GET /real-inventory` -> `RealInventoryResponse`
  - `GET /replenishment/overview`
  - `GET /replenishment/proposals`
  - `GET /emergency-stop`
- **Access / Role:** Administrator (Read-Only, Vault AES-256-GCM encrypted)
- **Key UI Sections:**
  - Stop-Sale enforcement banner.
  - 5 KPI cards: Total Real Inventory, Stok Tersedia (AVAILABLE), Dialokasikan (RESERVED), Diterbitkan (ISSUED), Karantina (QUARANTINED).
  - 10-Package BOT catalog breakdown table with threshold badges (AVAILABLE vs. STOK PILOT vs. HABIS).
  - Automated Replenishment & Staging management controls.
  - Cryptographic batch import history ledger.
  - Quarantined vouchers table with isolation reasons.

### 3.5 Voucher Hotspot (`#vouchers`)
- **Component:** `Records kind="vouchers"`, `InventoryAudit`, `Outboxes`, `RecoveryReview`
- **Backend Endpoints:**
  - `GET /vouchers?page={p}&page_size={ps}&mode={MOCK|PRODUCTION}` -> `DatabasePage[VoucherProjection]`
  - `GET /vouchers/{voucher_id}/devices` -> `DeviceSnapshot`
  - `GET /provisioning-jobs`
  - `GET /deliveries`
  - `GET /voucher-recovery`
  - `GET /inventory`
- **Access / Role:** Administrator (Read-Only)
- **Security Guardrails:** Passwords and plaintext PINs are strictly excluded by the backend projection. Production credentials namespace is labeled with explicit non-verified disclaimer.

### 3.6 AI Network Controller (`#network_ai`)
- **Component:** `NetworkAiController` (`admin-dashboard/src/components/NetworkAiController.tsx`)
- **Backend Endpoints:**
  - `GET /network-ai/state`
  - `GET /network-ai/capabilities`
  - `GET /network-ai/history`
  - `POST /network-ai/simulate`
  - `POST /network-ai/emergency`
  - `POST /network-ai/rollback`
- **Access / Role:** Administrator (Simulations execute in DRY_RUN mode; Emergency switch toggles local mock circuit breaker).

### 3.7 Network Intelligence (`#intelligence`)
- **Component:** `NetworkIntelligence` (`admin-dashboard/src/components/NetworkIntelligence.tsx`)
- **Backend Endpoints:**
  - `GET /m7/overview?page={p}`
  - `POST /commands`
  - `POST /mock-scheduler/tick`
  - `POST /network/mock-snapshot`
- **Access / Role:** Administrator (Snapshot data is synthetic fixture; LIVE calls hard-disabled).

### 3.8 Ruijie Readiness (`#ruijie`)
- **Component:** `RuijieReadiness` (`admin-dashboard/src/App.tsx`)
- **Backend Endpoints:**
  - `GET /ruijie-readiness` -> `ReadinessResponse`
- **Access / Role:** Administrator (Read-Only)
- **Key UI Sections:**
  - Document V2.0.3 version and configuration flags.
  - 10-Package userGroupId and authProfileId mapping audit.
  - Endpoint implementation and documentation status table.
  - Fixture dry-run reconciliation table.

### 3.9 WhatsApp Simulator (`#whatsapp_simulator`)
- **Component:** `WhatsAppSimulator` (`admin-dashboard/src/components/WhatsAppSimulator.tsx`)
- **Backend Endpoints:**
  - `GET /simulator/state`
  - `POST /simulator/message`
  - `POST /simulator/simulate-payment`
  - `POST /simulator/reset`
  - `GET /simulator/customer/{phone}/vouchers`
  - `GET /simulator/provider-health`
- **Access / Role:** Developer / Operator isolated testing.
- **Key UI Sections:**
  - Customer preset switcher (Operator, Single-device, Multi-device, Renewal).
  - WhatsApp chat message thread with inbound/outbound bubbles.
  - Native list and button preview chips.
  - Staged order card with instant simulated payment action.
  - Active voucher inspector with unbind trigger.

### 3.10 Status WhatsApp & Komunikasi (`#communications`)
- **Component:** `Communications` (`admin-dashboard/src/components/Communications.tsx`) & `AdminNativeMenu`
- **Backend Endpoints:**
  - `GET /whatsapp-status`
  - `GET /customers?page={p}`
  - `POST /interactive/menu`
  - `POST /interactive/select`
- **Access / Role:** Administrator (Read-Only)
- **Key UI Sections:**
  - Connector state: `MOCK_READY`, `API_CO_ID_MOCK`, Meta WABA Error 131031 containment status.
  - Customer conversation database table.
  - Interactive WhatsApp list menu runner.

### 3.11 Permohonan MAC (`#mac`)
- **Component:** `MacRequests` (`admin-dashboard/src/components/MacRequests.tsx`)
- **Backend Endpoints:**
  - `GET /mac-requests?page={p}`
  - `POST /mac-requests/{id}/decision`
- **Access / Role:** Administrator with mock operator capability key.
- **Security Guardrails:** Unbind decisions require explicit operator key (min 32 chars), audit note (min 5 chars), and confirmation checkbox.

### 3.12 Analisis Finansial & Harga (`#financial_analysis`) [NEW]
- **Component:** `FinancialAnalysis` (`admin-dashboard/src/components/FinancialAnalysis.tsx`)
- **Data Source:** Official package catalog (`GET /packages`), documented gateway fees, and operating cost parameters.
- **Access / Role:** Administrator (Read-Only)
- **Key Calculations:**
  - Unit margin by package (Price - Gateway Fee - Variable Bandwidth Cost).
  - Cost per GB across all 10 packages.
  - Gateway fee matrix comparison (DOKU QRIS 0.7%, Mayar 1.5% + IDR 1,500, Midtrans 0.7%).
  - Starlink break-even subscription volume modeling.
  - Clear provenance indicators: `CONFIGURED`, `ESTIMATED`, `SIMULATED`, `REQUIRED_INPUT`.

### 3.13 DOKU & Audit (`#ops_monitoring`)
- **Component:** `OpsMonitoring` (`admin-dashboard/src/components/OpsMonitoring.tsx`)
- **Backend Endpoints:**
  - `GET /ops-health-panel` -> `OpsHealthPanelResponse`
- **Access / Role:** Administrator (Read-Only)
- **Key Sections:**
  - DOKU mode & credentials presence.
  - Durable notification outbox queue depths.
  - Automated incident detection alerts.
  - Refund audit ledger.
  - Operator command execution log.

### 3.14 Operasi Voucher (`#operations`)
- **Component:** `Operations` (`admin-dashboard/src/components/Operations.tsx`)
- **Backend Endpoints:**
  - `GET /operations?page={p}&stage={s}`
  - `GET /operations/events`
  - `POST /operations/{id}/action`
- **Access / Role:** Administrator with local mock capability key.
- **Actions:** `RETRY_MOCK`, `REDELIVER`, `MANUAL_ATTENTION`.

### 3.15 Paket Internet (`#packages`)
- **Component:** `Packages` (`admin-dashboard/src/App.tsx`)
- **Backend Endpoints:**
  - `GET /packages` -> `list[InternetPackage]`
- **Access / Role:** Administrator (Read-Only)
- **Display:** 10 official BOT package cards with price, quota, duration, speed profile, device limit, userGroupId, and authProfileId.

### 3.16 Pengaturan (`#settings`)
- **Component:** `SettingsView` (`admin-dashboard/src/App.tsx`)
- **Backend Endpoints:**
  - `GET /settings` -> `SettingsResponse`
- **Access / Role:** Administrator (Read-Only)
- **Display:** Service identity, official WhatsApp number, service area name, backend environment, provider flags (Midtrans, DOKU, Ruijie, Mayar), expected gateway model.
