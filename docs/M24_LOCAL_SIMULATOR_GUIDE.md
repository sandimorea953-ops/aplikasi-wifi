# BiConnect M24 — Local WhatsApp Simulator & Developer Guide

## 1. Overview

The **BiConnect WhatsApp Commerce Simulator** provides an isolated, full-fidelity testing workbench for developers and hotspot operators. It allows thorough verification of customer journeys, order snapshots, payment simulations, and voucher fulfillment without:
- Sending real WhatsApp messages or incurring Meta/provider messaging costs.
- Creating real vouchers on Ruijie Cloud.
- Touching the production SQLite database on VPS `139.190.99.196`.
- Relying on external webhooks or ngrok tunnels during development.

---

## 2. Accessing the Simulator

### A. Via Admin Dashboard (Visual UI)
1. Open the Admin Dashboard:
   - **Local Development:** `http://127.0.0.1:5174/#whatsapp_simulator`
   - **Production (Staging Admin):** `https://admin.biconnect.click/#whatsapp_simulator`
2. Authenticate with administrator credentials (`administrator`).
3. Click on **WhatsApp Simulator** (icon: MessageSquare) in the sidebar navigation.

### B. Standard Customer Presets
The simulator includes four pre-configured customer personas for convenience:

| Preset Name | Phone Number | Persona & Purpose |
| :--- | :--- | :--- |
| **Operator / QA Lead** | `62895618314660` | Primary developer and test number. Standard single-device testing. |
| **Pelanggan Hotspot A** | `6281234567890` | Regular customer purchasing standard 1-device packages (`BOT_1HARI_5GB` to `BOT_30HARI_100GB`). |
| **Pelanggan Hotspot B** | `6285123456789` | Multi-device customer testing `BOT_2AKUN_150GB` (2 HP) and multi-MAC binding. |
| **Pelanggan Hotspot C** | `6289999999999` | Renewal and repurchase flow testing (active voucher renewal queue). |

You can also input any custom Indonesian phone number (e.g. `081299998888`) into the input field and press **Ganti**.

---

## 3. Step-by-Step Operator Walkthrough

```mermaid
sequenceDiagram
    autonumber
    actor Operator as Developer / Operator
    participant UI as Admin Dashboard (WhatsAppSimulator.tsx)
    participant API as Admin API (/admin/simulator/*)
    participant Router as CustomerSessionRouter
    participant Store as CustomerDataStore (customer_vault.sqlite)

    Operator->>UI: Select Customer & Click "Menu"
    UI->>API: POST /admin/simulator/message {text: "menu"}
    API->>Router: process_inbound(CustomerInboundMessage)
    Router-->>API: CustomerOutboundMessage (MENU_REPLY + 8 Main Menu Rows)
    API-->>UI: Update Chat Thread & State
    
    Operator->>UI: Click "Beli Voucher WiFi" (menu_buy)
    UI->>API: POST /admin/simulator/message {selected_id: "menu_buy"}
    API->>Router: process_inbound(selected_id="menu_buy")
    Router-->>API: CustomerOutboundMessage (PACKAGES_REPLY + 10 BOT Packages)
    API-->>UI: Render Package Catalog in Chat

    Operator->>UI: Click Package (e.g. "pkg_bot_1hari_5gb")
    UI->>API: POST /admin/simulator/message {selected_id: "pkg_bot_1hari_5gb"}
    API->>Router: Stage Package & Create OrderSnapshot
    Router->>Store: save_order(ORD-SBX-...)
    Router-->>API: CustomerOutboundMessage (DETAIL_REPLY + Beli Sekarang button)
    API-->>UI: Display Order Specs & Action Buttons

    Operator->>UI: Click "Beli Sekarang" -> "Konfirmasi" -> "Bayar via QRIS"
    UI->>API: POST /admin/simulator/message
    Router-->>API: CustomerOutboundMessage (WAITING_PAYMENT)
    API-->>UI: State: WAITING_PAYMENT (Show "Simulasi Lunas" button)

    Operator->>UI: Click "Simulasi Lunas (Mock Payment)"
    UI->>API: POST /admin/simulator/simulate-payment {phone, order_id}
    API->>Store: mark_order_paid(ORD-SBX-...)
    API->>Router: fulfill_order(ORD-SBX-...)
    Router->>Store: save_voucher(VC-***-XXXX)
    API-->>UI: Render Voucher Card + Delivery Bubble
```

### 1. Starting a Conversation
- When the page loads, the simulator automatically queries `/admin/simulator/state`.
- If the thread is new, it welcomes the customer with the 8 canonical main menu choices:
  - 1. Beli Voucher WiFi
  - 2. Cek Kuota & Masa Aktif
  - 3. Kelola Perangkat
  - 4. Riwayat Pembelian
  - 5. Beli Lagi / Perpanjang
  - 6. Bantuan Admin
  - 7. Status Jaringan
  - 8. FAQ & Panduan

### 2. Selecting a Package
- Click **"Lihat Menu"** or the shortcut chip **"Katalog"**.
- The bot replies with the official 10 BOT package list.
- Click any package row (e.g., `5 GB / 1 Hari (Rp10.000)`).
- The router transitions to `PACKAGE_DETAIL` and stages a draft `OrderSnapshot`.

### 3. Placing an Order & Payment Selection
- Click **"Beli Sekarang"** (`btn_buy_now`).
- The router creates an order with a unique ID: `ORD-SBX-YYYYMMDD-XXXXXX`.
- Click **"Konfirmasi"** (`btn_confirm_pay`).
- Choose payment channel: **"Bayar via QRIS"**, **"Bayar BRI VA"**, or **"Bayar BJB VA"**.
- The state transitions to `WAITING_PAYMENT`.

### 4. Simulating Payment ("Simulasi Lunas")
- In the right-hand panel, under **Pesanan Saat Ini**, the green action button appears:
  **"Simulasi Lunas (Mock Payment)"**
- Clicking this triggers a simulated bank payment event:
  - The order status updates from `WAITING_PAYMENT` to `PAID`.
  - `VoucherFulfillmentService` performs atomic cross-validation against the canonical catalog.
  - A cryptographically verified voucher snapshot is issued and committed to the customer vault.
  - The chat window displays the official payment confirmation and voucher delivery message.

### 5. Inspecting Voucher Credentials
- Under **Voucher Aktif Terverifikasi** in the side panel, view:
  - **Masked Code:** `VC-***-XXXX`
  - **Raw Code:** Click **"Lihat Raw"** to toggle plaintext voucher code for test connections.
  - **Hotspot Password:** 6-character random alphanumeric password.
  - **Quota & Duration:** Verified matching values (e.g., 5 GB / 1 Hari).
  - **Max Devices:** 1 HP, 2 HP, or 3 HP depending on the package.

### 6. Resetting the Session
- Click the **"Reset Sesi"** button in the top toolbar to clear active draft orders and reset the customer router back to initial `MENU` state.

---

## 4. REST API Reference

All simulator endpoints are authenticated under the `/admin` prefix and require administrator credentials (`HTTP Basic Auth` or Cloudflare Access session).

### 1. `GET /admin/simulator/state`
Returns the current FSM state, active order, active voucher, message history, and packages list.
- **Query Parameter:** `phone` (string, default: `62895618314660`)
- **Response:**
  ```json
  {
    "customer": {
      "phone": "62895618314660",
      "phone_masked": "628***4660"
    },
    "router_state": "MENU",
    "last_selected_package": null,
    "current_order": null,
    "active_voucher": null,
    "thread": [],
    "packages": [...],
    "standard_customers": [...]
  }
  ```

### 2. `POST /admin/simulator/message`
Dispatches a customer action (text or interactive button/row ID) into `CustomerSessionRouter`.
- **Request Body:**
  ```json
  {
    "phone": "62895618314660",
    "text": "menu",
    "selected_id": "menu_buy"
  }
  ```
- **Response:** Updated simulator state object.

### 3. `POST /admin/simulator/simulate-payment`
Simulates verified payment completion for the customer's staged order.
- **Request Body:**
  ```json
  {
    "phone": "62895618314660",
    "order_id": "ORD-SBX-20261123-299BF6",
    "payment_method": "QRIS"
  }
  ```
- **Response:**
  ```json
  {
    "success": true,
    "order_id": "ORD-SBX-20261123-299BF6",
    "package_code": "BOT_1HARI_5GB",
    "amount_idr": 10000,
    "payment_status": "PAID",
    "voucher": "VC-MOCK-299BF6-4A55",
    "voucher_masked": "VC-***-4A55",
    "state": { ... }
  }
  ```

### 4. `POST /admin/simulator/reset`
Resets the conversational router state for the specified phone number.
- **Request Body:**
  ```json
  {
    "phone": "62895618314660"
  }
  ```
- **Response:** Fresh simulator state in `MENU` condition.
