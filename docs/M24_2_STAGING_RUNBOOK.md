# BICONNECT M24.2 — STAGING SIMULATOR OPERATOR RUNBOOK

## 1. Overview & Purpose

This runbook instructs engineers and operators on how to launch, interact with, test, and reset the **BiConnect WhatsApp Commerce Simulator** in an isolated local or staging environment.

---

## 2. Prerequisites & Environment Setup

### 2.1 File System & Environment File
Ensure `.private/staging.env` exists with mock provider configurations:
```ini
ENVIRONMENT=staging
DATABASE_URL=sqlite:///.private/staging_vault.sqlite
BICONNECT_VAULT_DB_PATH=.private/staging_vault.sqlite
STOP_SALE=true
API_CO_ID_MODE=MOCK
RUIJIE_MODE=mock
DOKU_MODE=MOCK
ADMIN_SIMULATOR_ENABLED=true
ACTIVE_KEY_ID=staging-k1
ENCRYPTION_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=
```

---

## 3. Launching the Simulator Staging Frontend

### 3.1 Build the Production Assets
From the repository root:
```powershell
cd admin-dashboard
npm run build
```

### 3.2 Start the Preview HTTP Server
To start the static preview server on port `4175`:
```powershell
node scripts/preview.mjs
```
The server will log:
```
Serving C:\Users\CYBORG\BiConnect\admin-dashboard\dist on http://127.0.0.1:4175
```

---

## 4. Running the Automated Playwright E2E Suite

To run the full multi-viewport acceptance test suite across Desktop, Mobile, and Tablet:
```powershell
cd admin-dashboard
npx playwright test whatsapp_simulator.spec.ts
```

To run all 78 admin and simulator tests:
```powershell
npx playwright test
```

### Inspecting Generated Screenshots
Screenshots are automatically captured to `docs/screenshots/`:
- `01_simulator_initial.png` — Greeting and safety badges
- `02_catalog_10_packages.png` — 10 BOT packages catalog
- `03_order_checkout_snapshot.png` — Order snapshot in WAITING_PAYMENT
- `04_payment_confirmed_and_voucher.png` — Verified payment & voucher
- `05_auxiliary_flows.png` — Quota, devices, history, support
- `06_session_reset.png` — Session reset to MENU
- `07_multi_customer_switch.png` — Multi-customer switching
- `08_mobile_responsive_view.png` — Responsive view on mobile

---

## 5. Running the Backend Concurrency Verification Suite

To execute the backend concurrency, state isolation, and persistence suite:
```powershell
python -m unittest backend/tests/test_m24_2_staging_concurrency.py
```
Expected output:
```
Ran 7 tests in ~2.5s
OK
```

---

## 6. Manual Operator Drills & Verification

### 6.1 Accessing the UI
1. Open a browser to `http://127.0.0.1:4175`.
2. Enter staging admin credentials:
   - **Username:** `administrator`
   - **Password:** Stored in `.private/staging_admin_credentials.json` (dynamic PBKDF2-SHA256 credentials)
3. Select **WhatsApp Simulator** from the navigation sidebar.

### 6.2 Customer Journey Walkthrough
1. **Choose Customer:** Select a customer preset (e.g., `Operator / QA Lead`) or input a custom E.164 phone (`628...`).
2. **Browse Catalog:** Click the `Katalog 10 Paket` tab or click the `Katalog` shortcut chip.
3. **Select Package:** Click `Pilih` on any package (e.g., `Paket 7 Hari 30 GB`).
4. **Inspect Order:** Observe the `Pesanan Saat Ini` card showing Order ID (`ORD-SIM-...`) and status `WAITING_PAYMENT`.
5. **Simulate Payment:** Click `Simulasi Lunas (Mock Payment)`.
6. **Inspect Voucher:** Verify that the `Voucher Aktif Terverifikasi` card displays a masked voucher code (`VC-***-XXXX`).
7. **Toggle Mask:** Click `Lihat Raw` to inspect the full mock voucher code, then click `Sembunyikan` to re-mask.
8. **Auxiliary Queries:** Click `Cek Kuota`, `Kelola Perangkat`, `Riwayat`, or `Bantuan` to test customer inquiry handling.
9. **Reset Conversation:** Click `Reset Sesi`, confirm the dialog, and verify that the session returns to `MENU`.

---

## 7. Troubleshooting & Recovery

| Issue | Likely Cause | Remediation |
| :--- | :--- | :--- |
| **Port 4175 already in use** | Stray Node process running | Run `Get-Process node \| Stop-Process` in PowerShell |
| **Playwright `spawn UNKNOWN`** | esbuild process restrictions | Use `node scripts/preview.mjs` as configured in `playwright.config.ts` |
| **403 Forbidden on Simulator API** | `ADMIN_SIMULATOR_ENABLED=false` | Ensure environment has `ADMIN_SIMULATOR_ENABLED=true` |
| **`SecurityViolationError`** | Simulator pointed to production DB | Ensure database path is `.private/staging_vault.sqlite`, not production path |
