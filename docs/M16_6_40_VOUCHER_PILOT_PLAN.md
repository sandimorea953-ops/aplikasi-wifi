# BICONNECT M16.6 — 40-VOUCHER PHYSICAL PILOT PLAN & RUNBOOK

**Target Environment:** Path A Physical Inventory (Pre-provisioned Vault)  
**Scope:** 4 vouchers $\times$ 10 BOT User Groups = **40 Physical Vouchers**  
**Execution Mode:** PLANNING & PROCEDURAL RUNBOOK ONLY (Zero vouchers generated yet)  
**Security Standard:** AES-256-GCM At-Rest Encryption + HMAC-SHA256 Fingerprinting  
**Date:** 20 November 2026  
**Status:** `READY_FOR_OPERATOR_GENERATION`  

---

## 1. OBJECTIVE & PILOT SCOPE

The 40-voucher pilot provides a controlled, end-to-end operational dry-run for BiConnect's **Path A (Physical Vault Inventory)** architecture before customer-facing sales go live.

### Package & Quantity Matrix:
| # | Target User Group | Code Identifier | Target Quantity | Quota | Duration | Max Devices | Price (IDR) |
|---|---|---|---|---|---|---|---|
| 1 | `BOT_8JAM_2GB` | `BOT_8JAM_2GB` | **4** | 2 GB | 8 Jam | 1 | Rp 5.000 |
| 2 | `BOT_1HARI_5GB` | `BOT_1HARI_5GB` | **4** | 5 GB | 24 Jam | 1 | Rp 10.000 |
| 3 | `BOT_3HARI_15GB` | `BOT_3HARI_15GB` | **4** | 15 GB | 3 Hari | 1 | Rp 20.000 |
| 4 | `BOT_7HARI_30GB` | `BOT_7HARI_30GB` | **4** | 30 GB | 7 Hari | 1 | Rp 30.000 |
| 5 | `BOT_14HARI_50GB` | `BOT_14HARI_50GB` | **4** | 50 GB | 14 Hari | 1 | Rp 50.000 |
| 6 | `BOT_30HARI_80GB` | `BOT_30HARI_80GB` | **4** | 80 GB | 30 Hari | 1 | Rp 85.000 |
| 7 | `BOT_30HARI_100GB` | `BOT_30HARI_100GB` | **4** | 100 GB | 30 Hari | 1 | Rp 100.000 |
| 8 | `BOT_30HARI_150GB_1HP`| `BOT_30HARI_150GB_1HP`| **4** | 150 GB | 30 Hari | 1 | Rp 135.000 |
| 9 | `BOT_2AKUN_150GB` | `BOT_2AKUN_150GB` | **4** | 150 GB | 30 Hari | 2 | Rp 150.000 |
| 10| `BOT_3AKUN_200GB` | `BOT_3AKUN_200GB` | **4** | 200 GB | 30 Hari | 3 | Rp 200.000 |
| **TOTAL** | **10 Groups** | — | **40 Vouchers** | — | — | — | — |

---

## 2. REPRODUCIBLE RUIJIE CLOUD GENERATION PROCEDURE (FOR OPERATOR)

When the operator is ready to generate the 40 pilot vouchers in Ruijie Cloud:

### Step-by-Step UI Execution:
1. Navigate to: `Ruijie Cloud -> Proyek: BiConnect -> Autentikasi & Akun -> Manajemen Pengguna -> Tab Voucher`.
2. Click **`Buat Voucher`** (or `+ Voucher Baru`).
3. For each of the 10 groups listed above:
   - **Grup Pengguna:** Select the target BOT group (e.g., `BOT_8JAM_2GB`).
   - **Jumlah Voucher:** Enter `4`.
   - **Panjang Kode Voucher:** `6` karakter (default alphanumeric lowercase/digits).
   - **Catatan / Batch Name:** Enter `PILOT-M16.6-20261120-<GROUP>-B01` (e.g. `PILOT-M16.6-20261120-BOT_8JAM_2GB-B01`).
   - Click **`OK`** or **`Simpan`**.
4. Repeat for all 10 BOT groups until exactly 40 vouchers have been created.
5. In the Voucher management table, click **`Ekspor`** (Export) $\rightarrow$ Choose **`XLSX`** or **`CSV`**.
6. Save the exported file locally to a secure staging path, for example:
   `C:\Vouchers\Ruijie_Pilot_40_Vouchers_20261120.csv`

---

## 3. SECURE INGESTION, ENCRYPTION & VALIDATION WORKFLOW

### Step 3.1: Dry-Run Preflight Verification
Before importing into the live database, run the preflight script to ensure zero duplicate codes, exact parameter matching, and leak-safe format detection:

```powershell
.\backend\scripts\import_ruijie_vouchers.ps1 `
    -FilePath "C:\Vouchers\Ruijie_Pilot_40_Vouchers_20261120.csv" `
    -PreflightOnly
```

**Required Preflight Output:**
```
============================================================
   BICONNECT - RUIJIE REAL VOUCHER INVENTORY IMPORTER       
============================================================
Target Environment : production
Source File        : C:\Vouchers\Ruijie_Pilot_40_Vouchers_20261120.csv
Operator ID        : OP-ADMIN
Mode               : DRY-RUN PREFLIGHT ONLY
Encryption Engine  : AES-256-GCM (NIST SP 800-38D)
------------------------------------------------------------
PREFLIGHT AUDIT SUMMARY:
  Total Rows Detected         : 40
  Valid Rows Ready for Import : 40
  Rejected / Invalid Rows     : 0
  Internal In-File Duplicates : 0
  Existing Database Duplicates: 0
  Contract Status             : REAL_RUIJIE_EXPORT_VERIFIED
>>> PREFLIGHT VERDICT: READY_FOR_IMPORT <<<
```

### Step 3.2: Production Vault Ingestion & Encryption
Once preflight passes with 0 errors:

```powershell
.\backend\scripts\import_ruijie_vouchers.ps1 `
    -FilePath "C:\Vouchers\Ruijie_Pilot_40_Vouchers_20261120.csv" `
    -OperatorId "OP-WAHYU" `
    -Environment "production"
```

**Cryptographic Operations Applied:**
1. **AES-256-GCM Encryption:** Every voucher code is encrypted using the production key from `BICONNECT_VOUCHER_ENCRYPTION_KEY`. Plaintext is erased from memory immediately after encryption.
2. **HMAC-SHA256 Code Hash:** A non-reversible HMAC hash (`code_hash`) is generated for collision-free indexing and duplicate prevention without ever storing plaintext codes.
3. **Audit Ledger Entry:** An immutable ledger entry is written recording the batch ID, operator ID, timestamp, and row count.
4. **Sanitized Logs:** Console logs and error reports display only masked codes (e.g. `RJ-***-8kc8`) to eliminate credential leakage.

---

## 4. ACCEPTANCE CHECKLIST BEFORE LIVE ACTIVATION

Before removing `STOP_SALE=true` or enabling live WhatsApp sales, the following gates must be completed and signed off:

- [ ] **Gate 1: Physical Ingestion Completed**
  - Exactly 40 vouchers imported into `real_voucher_inventory`.
  - Stock breakdown: Exactly 4 available vouchers per package across all 10 BOT groups.
- [ ] **Gate 2: Concurrency & Atomic Reservation Check**
  - Verify CAS reservation updates `status='RESERVED'`, `assigned_order_id`, and `reserved_at`.
  - Verify competing checkouts cannot over-allocate the 4 vouchers.
- [ ] **Gate 3: Paid Order Inventory Protection**
  - Verify `release_reservation_for_order` strictly refuses to release any voucher linked to a verified paid order.
- [ ] **Gate 4: WhatsApp Bot Messaging Formatting**
  - WhatsApp delivery message format tested with 1-device, 2-device, and 3-device templates.
  - Message accurately distinguishes purchased quota from remaining balance and clarifies login instructions.
- [ ] **Gate 5: Controlled Administrative Review**
  - Inspect `/admin/real-inventory` API: verify total 40 available, 0 reserved, 0 invalid.
  - Pre-shared voucher staging file securely wiped or moved to offline cold storage.

---

## 5. PILOT PROTOCOL SIGN-OFF

| Reviewer | Role | Status | Recommendation |
|---|---|---|---|
| Principal Autonomous Agent | Software & Network Architect | **APPROVED** | Ready for operator batch generation in Ruijie Cloud |
| Operator (Wahyu) | Network Admin & Operations | **PENDING** | Awaiting manual voucher generation (40 codes) |
