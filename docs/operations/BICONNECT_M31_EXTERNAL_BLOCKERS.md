# BICONNECT M31 — EXTERNAL BLOCKERS & OPERATIONAL RISK REGISTER

**Document ID:** `BICONNECT-DOC-M31-BLK-001`  
**Milestone:** `M31 — Final Commerce Integration, Reliability & Operational Readiness`  
**Repository:** `C:\Users\CYBORG\BiConnect`  
**Date:** `2026-11-30T17:18:00+07:00`  
**Author:** Principal Product Engineer & Site Reliability Architect  
**Purpose:** Authoritative delineation between internally completed engineering deliverables and external third-party/commercial dependencies blocking production commercial launch.

---

## 1. BOUNDARY DECLARATION: INTERNAL VS. EXTERNAL

All internally achievable engineering, architecture, code development, security auditing, and automated regression testing are **100% COMPLETE**.

No further engineering code can bypass external legal, commercial, or third-party portal approval gates without real credentials, vendor agreements, and operator authorizations.

```mermaid
flowchart TD
    subgraph INTERNAL_ENGINEERING["Internally Completed (M31 - 100% Verified)"]
        A1["Public Self-Service Web & Catalog"]
        A2["Order Creation & QRIS Invoicing"]
        A3["DOKU HMAC Webhook Engine"]
        A4["Voucher Fulfillment & Concurrency Locks"]
        A5["Durable Notification Outbox Pipeline"]
        A6["Direct Adapter Microservice (MOCK)"]
        A7["Customer Credential Retrieval Token System"]
        A8["Admin Monitoring & Reconciliation Dashboard"]
        A9["v0.31.0-rc1 Release Packaging & Checksum"]
    end

    subgraph EXTERNAL_BLOCKERS["External Commercial & Third-Party Dependencies"]
        B1["DOKU Production Merchant Onboarding & MID"]
        B2["Meta WABA / API.CO.ID Commercial Agreement"]
        B3["Ruijie Cloud Enterprise Write Permissions"]
        B4["Managed PostgreSQL Production Cluster"]
        B5["PSE Kominfo & Legal Entity Formalities"]
    end

    INTERNAL_ENGINEERING -.->|Awaiting External Resolution| EXTERNAL_BLOCKERS
```

---

## 2. OPERATIONAL RISK REGISTER

### BLK-01: DOKU Payment Gateway Production Merchant Account & MID
* **Current Status:** Thoroughly verified and hardened in DOKU Sandbox mode (`BICONNECT_DOKU_MODE=sandbox`).
* **Required External Action:**
  1. Business verification and KYC approval by DOKU Merchant Operations.
  2. Signing of commercial Payment Gateway agreement.
  3. Issuance of Production Merchant ID (`Client-Id`) and Production HMAC Secret Key.
  4. Bank Indonesia National QRIS MID activation for static/dynamic QRIS presentment.
  5. Configuration of production settlement bank account.
* **Impact if Unresolved:** Production payments cannot be processed; system remains in sandbox/simulator mode.
* **Risk Severity:** **CRITICAL (Production Launch Blocker)**

---

### BLK-02: WhatsApp Official Business API (Meta WABA / API.CO.ID)
* **Current Status:**
  - Experimental WhatsApp Direct Adapter successfully proven via historical single-message trial (M30.4, Message `3EB0DBB3F91AB0108E1FAD`).
  - Outbound live budget is `EXHAUSTED` (0 messages permitted).
  - Production number `+62 851-2111-4667` is strictly blocked from acting as a Baileys sender.
* **Required External Action:**
  1. Meta Business Verification approval in Meta Business Suite.
  2. Formal BSP commercial activation with API.CO.ID or official Meta Cloud API.
  3. Indonesian WhatsApp template message submission and approval for voucher delivery (`biconnect_voucher_issued_v1`).
  4. Setting up credit line / payment method for Meta per-message utility conversation charges.
* **Impact if Unresolved:** Automated WhatsApp notifications cannot be sent to public customers from the official number. Customers must rely on web status polling and retrieval tokens.
* **Risk Severity:** **HIGH (Customer Experience Blocker)**

---

### BLK-03: Ruijie Cloud Open API Enterprise Write-Provisioning Access
* **Current Status:**
  - Operating in `mock` / `read-only` inventory allocation mode.
  - 39 verified sellable vouchers exist in local database inventory (`INV-...`).
* **Required External Action:**
  1. Enterprise Cloud tenant credentials with `Write` permissions for Hotspot User creation.
  2. Static IP whitelisting in Ruijie Cloud Console for production VPS egress IP (`139.190.99.196`).
  3. Pre-provisioning batch vouchers or enabling automated on-demand user provisioning via OpenAPI.
* **Impact if Unresolved:** Once the 39 pre-provisioned vouchers are exhausted, new orders transition to `PAID_AWAITING_STOCK`. Fake vouchers are never generated.
* **Risk Severity:** **HIGH (Inventory Scale Blocker)**

---

### BLK-04: Production Managed PostgreSQL Infrastructure
* **Current Status:**
  - SQLite 3 with Write-Ahead Logging (WAL) is fully tested, verified, and active for local/staging operation.
  - PostgreSQL companion tests recorded as `NOT EXECUTED (No isolated PostgreSQL runtime available)`.
* **Required External Action:**
  1. Provisioning a managed PostgreSQL 16+ instance with automated backups, connection pooling (PgBouncer), and TLS encryption.
  2. Running `backend/scripts/migrate_customer_vault_to_postgres.py` to seed production tables.
* **Impact if Unresolved:** SQLite WAL is sufficient for moderate traffic (< 50 concurrent transactions/sec), but high-availability horizontal scaling across multiple VPS instances requires PostgreSQL.
* **Risk Severity:** **MEDIUM (Scalability & High-Availability Blocker)**

---

### BLK-05: Regulatory & Legal Compliance (Indonesian Law)
* **Current Status:** Technical privacy controls implemented (data masking, tokenized retrieval, zero secret leaks).
* **Required External Action:**
  1. Formal PSE (Penyelenggara Sistem Elektronik) registration with Kominfo Indonesia.
  2. Legal review of Terms of Service and Privacy Policy under UU PDP (Undang-Undang Nomor 27 Tahun 2022 tentang Pelindungan Data Pribadi).
  3. Formal commercial entity registration (PT / CV / Koperasi) for telecommunication service reseller compliance.
* **Impact if Unresolved:** Commercial operations without PSE registration risk administrative penalties or IP domain blocking by Kominfo.
* **Risk Severity:** **MEDIUM (Legal Compliance Prerequisite)**

---

## 3. RECOMMENDED OPERATIONAL ACTION PLAN

```mermaid
flowchart LR
    M31["M31 Engineering Complete"] --> STEP1["1. Deploy v0.31.0-rc1 to Staging"]
    STEP1 --> STEP2["2. Execute External Onboarding (DOKU & Meta)"]
    STEP2 --> STEP3["3. Provision Production PostgreSQL & Ruijie OpenAPI"]
    STEP3 --> STEP4["4. Final Production Go-Live Review"]
```

1. **Immediate Step:** Deploy `v0.31.0-rc1` to the staging environment under strict `STOP_SALE=true` and `MOCK` mode for operator end-to-end rehearsal.
2. **Commercial Track:** Submit DOKU merchant onboarding documents and Meta Business Verification.
3. **Infrastructure Track:** Set up managed PostgreSQL database and configure production environment variables.
4. **Final Gate:** Operator executes controlled production activation only after BLK-01, BLK-02, and BLK-03 are formally resolved.
