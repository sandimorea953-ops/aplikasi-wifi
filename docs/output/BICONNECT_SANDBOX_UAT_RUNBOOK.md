# BICONNECT — SANDBOX UAT OPERATOR RUNBOOK (UAT-A)

**Document ID:** BICONNECT-RUNBOOK-UAT-A-001  
**Target Environment:** DOKU Sandbox & Synthetic WhatsApp Sandbox  
**Risk Level:** **ZERO FINANCIAL RISK (100% Simulated)**  
**Target Package for Test:** `1HARI_5GB` (Canonical Price: **Rp11.000**)  

---

## 1. OBJECTIVE & PREREQUISITES

### 1.1 Purpose
Verify the complete end-to-end purchasing, payment notification, and voucher delivery flow without spending real money, touching real Ruijie cloud vouchers, or altering the production database.

### 1.2 System Prerequisites
- Backend virtual environment active: `backend\.venv`
- DOKU Sandbox Client ID and Secret Key configured in environment.
- Primary vault `.private/customer_vault.sqlite` remains closed and untouched; test runs against an isolated SQLite test database.

---

## 2. ARCHITECTURE OF UAT-A (SANDBOX)

```mermaid
sequenceDiagram
    autonumber
    actor Tester as Operator Tester (WhatsApp / CLI)
    participant Bot as BiConnect Bot Service (:8792)
    participant DokuSbx as DOKU Sandbox API
    participant TestDB as Isolated Test DB
    participant MockInv as Sandbox Mock Inventory

    Tester->>Bot: Kirim "Menu"
    Bot-->>Tester: Tampilkan 8 Paket (1HARI_5GB: Rp11.000, 8JAM_2GB: Rp6.000)
    Tester->>Bot: Pilih Paket "1HARI_5GB"
    Bot->>DokuSbx: Request Checkout URL (Amount: 11000)
    DokuSbx-->>Bot: Return Payment URL & QRIS Code
    Bot-->>Tester: Kirim Invoice INV-ORD-SBX-... (Rp11.000) & Link Pembayaran
    Note over Tester,DokuSbx: Simulasi Pembayaran Sandbox (Zero Money)
    Tester->>Bot: Trigger Simulated DOKU Webhook Notification
    Bot->>Bot: Verify HMAC-SHA256 Signature & Amount (11000)
    Bot->>TestDB: Transition Order Status to PAID
    Bot->>MockInv: Request SANDBOX_MOCK Voucher for 1HARI_5GB
    MockInv-->>Bot: Voucher Credentials (Code: SBX-1H5G-XXXX)
    Bot->>TestDB: Record VoucherSnapshot & Outbox Notification
    Bot-->>Tester: Kirim Pesan Voucher & Detail Kuota 5GB (1 Hari)
```

---

## 3. STEP-BY-STEP EXECUTION PROCEDURES

### Step 1: Launch the Isolated Sandbox Test Service
Open a PowerShell terminal and launch the isolated sandbox test server:
```powershell
cd C:\Users\CYBORG\BiConnect
backend\.venv\Scripts\python.exe backend/scripts/run_doku_uvicorn_isolated.py
```
*Expected log output:*
```text
INFO: Uvicorn running on http://127.0.0.1:8792 (Press CTRL+C to quit)
INFO: DOKU mode: sandbox (Strict fail-closed production safety verified)
```

### Step 2: Simulate Customer Interaction (Package Selection)
Simulate customer browsing packages and selecting `1HARI_5GB`:
```powershell
backend\.venv\Scripts\python.exe -c "
from app.services.customer_router import CustomerSessionRouter
from app.domain.customer_store import SQLiteCustomerStore

store = SQLiteCustomerStore(':memory:')
router = CustomerSessionRouter(store)
session, text = router.handle_message('62895618314660', 'Menu')
print('=== MENU RESPONSE ===\n', text)

session, text = router.handle_message('62895618314660', '1HARI_5GB')
print('=== SELECTION RESPONSE ===\n', text)
"
```
*Verification Checkpoint:*
- Menu displays all 8 packages.
- `1HARI_5GB` displays price **Rp11.000** (NOT Rp6.000).
- `8JAM_2GB` displays price **Rp6.000**.
- Order confirmation requests Rp11.000.

### Step 3: Generate Dynamic DOKU Sandbox Payment Request
Generate a sandbox checkout URL:
```powershell
backend\.venv\Scripts\python.exe -c "
from app.integrations.doku.checkout_adapter import DokuCheckoutAdapter
from app.core.config import get_settings

settings = get_settings()
adapter = DokuCheckoutAdapter(settings)
result = adapter.create_payment_intent(
    order_id='ORD-SBX-UATA-001',
    amount=11000,
    customer_name='Operator Sandbox Tester',
    customer_phone='62895618314660'
)
print('Payment URL:', result.get('payment_url'))
print('Invoice Number:', result.get('invoice_number'))
"
```
*Verification Checkpoint:*
- Invoice number matches `INV-ORD-SBX-UATA-001`.
- Payment URL points to `https://api-sandbox.doku.com/...`.

### Step 4: Simulate DOKU Webhook Notification
Simulate successful payment completion via official sandbox notification endpoint:
```powershell
backend\.venv\Scripts\python.exe backend/scripts/run_doku_e2e_sandbox_acceptance.py
```
*Verification Checkpoint:*
- Response status: HTTP 200 OK.
- Order transitions to `PAID`.
- `SANDBOX_MOCK` voucher generated with 5,120 MB quota and 1,440 minutes validity.
- Delivery outbox records message to `62895618314660`.

### Step 5: Test Customer Inquiry Commands
Simulate customer follow-up commands in WhatsApp:
1. **"Status":** Returns active voucher code, remaining quota (5,120 MB), and expiry date.
2. **"Riwayat":** Returns purchase history showing invoice `INV-ORD-SBX-UATA-001` with amount `Rp11.000`.
3. **"Bantuan":** Returns customer support guidance and escalation instructions.

---

## 4. VERIFICATION SCORECARD & ACCEPTANCE CRITERIA

| Test Step | Expected Result | Pass / Fail |
|:---|:---|:---:|
| **Package Price** | `1HARI_5GB` displays as Rp11.000; `8JAM_2GB` displays as Rp6.000 | [ ] PASS |
| **DOKU Signature** | Sandbox HMAC-SHA256 signature generated and verified | [ ] PASS |
| **Amount Matching**| DOKU notification with Rp11.000 accepted; wrong amount rejected | [ ] PASS |
| **Voucher Type** | Voucher allocated is strictly tagged `SANDBOX_MOCK` | [ ] PASS |
| **Vault Safety** | `.private/customer_vault.sqlite` hash unmodified after test | [ ] PASS |
| **Outbox Delivery**| Outbox notification queued with complete hotspot credentials | [ ] PASS |

---

## 5. TEARDOWN & RECOVERY
1. Terminate the isolated sandbox test server (Press `CTRL+C`).
2. Verify checksum of primary customer vault:
   ```powershell
   Get-FileHash -Algorithm SHA256 .private\customer_vault.sqlite
   ```
   *Expected SHA256:* `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`.
