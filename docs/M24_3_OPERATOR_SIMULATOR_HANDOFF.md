# BiConnect M24.3 — Operator Simulator Handoff Runbook

**Document Revision:** 1.0.0  
**Milestone:** M24.3 — Final Simulator Integration & Operator Handoff  
**Release Target:** WhatsApp Commerce Engine & Integrated Simulator  
**Date:** 2026-11-23  
**Status:** **OPERATOR_READY — PRODUCTION_UNCHANGED**  
**Author:** Principal Software Architect, Senior Backend Engineer & QA Automation Lead  

---

## 1. Executive Summary

This runbook provides the definitive operational documentation for launching, operating, and verifying the **BiConnect WhatsApp Commerce Simulator**. 

Unlike prior development phases that utilized client-side mock intercepts (`page.route()`), M24.3 delivers a **fully integrated, real-stack execution environment**:
$$\text{Browser UI (Port 4175)} \xrightarrow{\text{Reverse Proxy}} \text{FastAPI Origin (Port 8795)} \xrightarrow{\text{CustomerSessionRouter}} \text{Isolated SQLite Vault (.private/staging\_vault.sqlite)}$$

The operator can simulate real customer interactions across the complete WhatsApp commerce lifecycle—including menu navigation, interactive list actions, catalog browsing, order staging, mock payment confirmation, synthetic voucher issuance, quota monitoring, and device unbind requests—with **strict air-gapped isolation from live commercial operations**.

---

## 2. Strict Safety Guarantees & Operational Invariants

The simulator stack operates under permanent fail-closed safety guards:

| Safety Control | Staging Value | Production Invariant | Enforcement Mechanism |
| :--- | :--- | :--- | :--- |
| **WhatsApp Transport** | `MOCK` | MOCK / PENDING META REVIEW | `API_CO_ID_MODE=MOCK`, zero live external network sockets dispatched. |
| **Ruijie Cloud Writes** | `mock` / `disabled` | DISABLED (`BICONNECT_LIVE_WRITES_DISABLED=true`) | `ruijie_mode=mock`, zero write calls to Ruijie Open API. |
| **Stop-Sale Enforcement** | `ACTIVE` | ACTIVE (`BICONNECT_STOP_SALE_ENABLED=true`) | Production commercial sales remain halted; simulator isolates synthetic transactions via `allow_simulated_payment=True`. |
| **Database Target** | `.private/staging_vault.sqlite` | `/var/lib/biconnect/customer_vault.sqlite` | Fail-closed path guard (`SecurityViolationError` triggered if production DB path attached). |
| **Voucher ID Prefix** | `VC-***-XXXX` (Synthetic) | Real 40 Ruijie Vouchers (39 AVAILABLE, 1 QUARANTINED) | Separate keyrings and cryptographic namespaces (`staging-k1`). |
| **Production VPS Integrity** | **UNTOUCHED** | Commit `8b91e02` (M21.1) | 39 `AVAILABLE` + 1 `QUARANTINED` (`INV-388279CFE5E1`) preserved identically. |

---

## 3. Single-Command Operator Launcher

The entire integrated stack can be launched via a single command from PowerShell or Python.

### Option A: Windows PowerShell Launcher (Recommended)

From the project root (`c:\Users\CYBORG\BiConnect`):

```powershell
.\scripts\launch_simulator.ps1 -OpenBrowser
```

The launcher performs automated pre-flight checks:
1. Detects Node.js runtime and validates dependencies.
2. Locates the validated Python 3.11+ interpreter.
3. Verifies frontend build assets in `admin-dashboard/dist/index.html` (auto-builds if missing).
4. Configures isolated staging environment variables from `.private/staging.env`.
5. Starts the FastAPI backend origin on `http://127.0.0.1:8795`.
6. Starts the Node.js preview proxy server on `http://127.0.0.1:4175`.
7. Automatically launches your default web browser to the dashboard URL.

### Option B: Cross-Platform Python Stack Runner

For headless environments or cross-platform execution:

```bash
python backend/scripts/run_simulator.py --backend-port 8795 --frontend-port 4175
```

### Shutdown

Press `Ctrl+C` in the terminal. The launcher captures the interrupt signal and performs a clean, graceful shutdown of both the backend Uvicorn worker and the frontend Node proxy process.

---

## 4. Operator Access Credentials & Endpoints

| Resource | URL / Address | Credentials | Notes |
| :--- | :--- | :--- | :--- |
| **Admin Dashboard UI** | [http://127.0.0.1:4175](http://127.0.0.1:4175) | — | Serves compiled static frontend with reverse proxy to backend. |
| **Direct Simulator URL** | [http://127.0.0.1:4175/#whatsapp_simulator](http://127.0.0.1:4175/#whatsapp_simulator) | — | Deep-link directly into the WhatsApp Simulator workspace. |
| **Administrator Login** | Login form at `/` | **Username:** `administrator`<br>**Password:** Configured dynamically in `.private/staging_admin_credentials.json` | Authenticates via HTTP Basic Auth against `/api/admin/me`. |
| **Backend API Origin** | `http://127.0.0.1:8795` | Basic Auth | Direct FastAPI origin (loopback-only). |
| **Staging SQLite Vault** | `.private/staging_vault.sqlite` | Keyring: `staging-k1` | Staging database containing customer sessions, orders, and vouchers. |

---

## 5. End-to-End Operator Walkthrough

### Step 1: Authentication & Navigation
1. Open [http://127.0.0.1:4175](http://127.0.0.1:4175) in your browser.
2. In the login modal, enter:
   - **Nama pengguna:** `administrator`
   - **Password admin:** Credentials stored in `.private/staging_admin_credentials.json` (or set in `.private/staging.env`)
3. Click **Masuk ke Dashboard**.
4. In the left sidebar navigation, click **WhatsApp Simulator** (or navigate to `#whatsapp_simulator`).

### Step 2: Selecting Customer Profile & Resetting State
1. Under **Pilih Pelanggan Uji**, select one of the predefined profiles:
   - `Operator / QA Lead (62895618314660)`: Default primary operator account.
   - `Pelanggan Hotspot A (6281234567890)`: Standard single-device customer.
   - `Pelanggan Hotspot B (6285123456789)`: Multi-device customer (e.g. 2 HP package).
   - `Pelanggan Hotspot C (6289999999999)`: Renewal queue scenario test customer.
   - Or enter a custom phone number (e.g. `628000000001`) in the input box and click **Ganti**.
2. Click **Reset Sesi** to clear active in-memory conversation state and reset the customer router to the initial `MENU` state.

### Step 3: Simulating Inbound Customer Messages
1. **Interactive Buttons/Lists:** Click on any interactive action presented by the bot inside the chat bubbles (e.g. `Beli Voucher WiFi`, `Cek Kuota`, `Kelola Perangkat`).
2. **Text Input Bar:** Type natural language messages in the bottom input bar (e.g. `menu`, `katalog`, `1`, `beli`, `bantuan`) and click **Kirim** (or press Enter).
3. **Quick Shortcut Chips:** Click the shortcut chips below the input bar for instant commands (`Menu`, `Katalog`, `Cek Kuota`, `Riwayat`, `Kelola Perangkat`).

### Step 4: Purchasing a Voucher (Full Commerce Flow)
1. In the chat, send `menu` or click `Beli Voucher WiFi`. The bot responds with the official catalog of 10 BOT packages.
2. Select package `BOT_1HARI_5GB` (click interactive list row or send `BOT_1HARI_5GB`).
3. The bot transitions to `PACKAGE_DETAIL`, displaying:
   - Quota: **5 GB**
   - Active duration: **1 Hari (24 Jam)**
   - Speed: **5 Mbps**
   - Price: **Rp10.000**
4. Click **Beli Sekarang** (`btn_buy_now`).
5. Notice the **Pesanan Saat Ini (Order Snapshot)** card in the right sidebar updates immediately:
   - Order ID: `#ORD-SIM-XXXXXXXXXXXX`
   - Status: `DRAFT` / `WAITING_PAYMENT`
   - Price: `Rp 10.000`
   - Status Bayar: `UNPAID`
6. Click the green button: **Simulasi Lunas (Mock Payment)** (`.pay-sim-btn`).
7. Watch the simulator instantly fulfill the order:
   - Order status transitions to `FULFILLED` / `PAID` in SQLite.
   - A synthetic voucher code (`VC-5GB-XXXX`) is minted with hotspot credentials.
   - The WhatsApp chat thread receives the official delivery message:
     `🧪 *[SIMULASI / MOCK DEMO] SIMULASI PEMBAYARAN BERHASIL (MOCK)*`
     displaying the masked voucher code, validity expiration date, and hotspot connection guide.
   - The **Voucher Aktif Terverifikasi** card displays the voucher details, with a toggle to inspect the raw vs masked code.

### Step 5: Checking History & Managing Devices
1. Click the **Riwayat** shortcut chip. The bot replies with `📜 *RIWAYAT TRANSAKSI VOUCHER*` showing your completed `ORD-SIM-*` orders.
2. Click the **Kelola Perangkat** shortcut chip. The bot displays connected devices and provides options for MAC unbind self-service.

---

## 6. Troubleshooting & Diagnostics

| Symptom | Cause | Solution |
| :--- | :--- | :--- |
| **503 Backend Unavailable** | FastAPI backend on port 8795 is not running. | Run `.\scripts\launch_simulator.ps1` or `python backend/scripts/run_simulator.py`. |
| **401 Invalid Credentials** | Incorrect admin password hash or username. | Check `.private/staging_admin_credentials.json` or `.private/staging.env`. |
| **403 Loopback Access Only** | Request originates from external non-loopback IP. | Access via `http://127.0.0.1:4175` exclusively. Direct external access is blocked by `api_security.py`. |
| **Stop-Sale Warning in Chat** | Attempting live checkout without simulator mode. | In simulator UI, click "Beli Sekarang" and "Simulasi Lunas (Mock Payment)". The simulator bypasses stop-sale for synthetic orders. |
| **Port Conflict (EADDRINUSE)** | Another process is already holding port 8795 or 4175. | Run `Get-NetTCPConnection -LocalPort 8795, 4175` in PowerShell and terminate stale processes before relaunching. |

---

## 7. Verification Checklist for Operator Handoff

- [x] Single-command launcher script `scripts/launch_simulator.ps1` tested and functional.
- [x] Cross-platform stack runner `backend/scripts/run_simulator.py` verified with `--backend-only` support.
- [x] Reverse proxy in `admin-dashboard/scripts/preview.mjs` transparently forwards `/api/admin/*` to backend `/admin/*`.
- [x] 100% of Playwright integrated browser E2E tests passing without mock intercepts.
- [x] Production VPS `139.190.99.196` remains completely unchanged (39 AVAILABLE, 1 QUARANTINED).
- [x] Staged pilot voucher `ba2ae3bc6feb45f8b17d3d0317201f4a` preserved in `.private/staged_vouchers.json`.
- [x] All customer phone numbers and voucher credentials masked in UI output.
