# BiConnect — Production Readiness Matrix

This matrix evaluates every functional and non-functional requirement across BiConnect to determine production readiness.

## Status Legend
- `LIVE_VERIFIED`: Verified in live production with actual external services.
- `READ_ONLY_VERIFIED`: Verified with live read-only external API calls.
- `SANDBOX_VERIFIED`: Verified in provider sandbox environment (e.g. DOKU sandbox).
- `MOCK_VERIFIED`: Verified against local mock engine / contract fixtures with automated tests.
- `DEPLOYED_MOCK`: Safely deployed to VPS production in mock/safe mode.
- `BLOCKED_EXTERNAL`: Blocked by external third-party restriction.
- `READINESS_VERIFIED`: All engineering, security, and validation tasks verified and accepted.
- `DEFERRED_BY_OPERATOR`: Formally deferred by operator instruction; code preserved.

---

## 1. Functional Capabilities Matrix

| Domain | Feature | Implementation File | Verification Status | Notes |
|---|---|---|---|---|
| **Ruijie Integration** | Ruijie Cloud Integration & Voucher Management (M19–M19.2) | `docs/M19_*`, `ruijie_readiness.py`, `smart_fup.py`, `customer_router.py` | `READ_ONLY_VERIFIED` | Full hardware and Open API audit (`EG310GH-P-E`, Group `8141116`, Tenant `UCZbyokCQcxpACFggXKAbCnmsiCeRmOx`). In Milestone M19.2, mandatory query parameter `?token=d63dss0a81e4415a889ac5b78fsc904a` resolved Code 5 with `code: 0`, `msg: 'OK.'`, returning active 30-day token. Read-only verification succeeded across all 4 endpoints (Account Info, Network Tree, 19 User Groups with 10/10 BOT catalog alignment, and 5,713 live cloud vouchers). Path A (pre-provisioned encrypted inventory with 40 vouchers on VPS) and Path B (Open API telemetry) fully aligned. Status: `RUIJIE_AUTHENTICATION_VERIFIED — ALL_READ_ONLY_APIS_ACCEPTED`. |
| **Ruijie Integration** | Controlled Single-Voucher Write Pilot (M20) | `ruijie_write_pilot.py`, `test_ruijie_write_pilot.py`, `docs/M20_*` | `READINESS_VERIFIED` | Production-grade write pilot engine created with strict quantity=1 limit, concurrency lock, AES-256-GCM secure staging, and Phase 0 inventory safety preflight. Live preflight detected stale voucher `f152e95ddaa841899c59dbb09a5125e3` remains active in Ruijie Cloud (`status: "2"`, clients=1), safely suppressing `POST /voucher/create` dispatch. Status: `M20_BLOCKED — STALE_PROVIDER_VOUCHER_RECONCILIATION_REQUIRED`. |
| **Ruijie Integration** | Write Pilot Safety Gate Correction (M20.1) | `ruijie_write_pilot.py`, `test_ruijie_write_pilot.py`, `docs/M20_1_*` | `PREFLIGHT_CORRECTED` | Preflight safety gate decoupled: active cloud voucher safely excluded from customer sales via local `QUARANTINED` status without requiring cloud deletion or hardware client disconnection. Atomic quarantine SQL & `execute_exact_record_quarantine` targeting `INV-2883BB16AFAB` prepared with isolated rehearsal (40 -> 39 available, 1 quarantined, allocation exclusion verified). 10/10 test scenarios passing. Zero provider writes, zero prod mutations. Status: `M20_1_PREFLIGHT_CORRECTED — PRODUCTION_QUARANTINE_APPROVAL_PENDING`. |
| **Ruijie Integration** | Production Quarantine & Single-Voucher Write Pilot (M20.2) | `ruijie_write_pilot.py`, `docs/M20_2_*` | `STAGE_B_VERIFIED` | Both Stage A and Stage B fully executed and verified under explicit operator authorization. Stage A: Record `INV-388279CFE5E1` (`BOT_7HARI_30GB`, code hash `3c1e8e49c587...`) atomically quarantined on VPS `139.190.99.196` in `/var/lib/biconnect/customer_vault.sqlite` with ledger entry `LED-Q-40D36C99352A`. Stage B: Official retail price correction applied (`BOT_30HARI_150GB_1HP` IDR 35,000, `BOT_2AKUN_150GB` IDR 150,000). Controlled single-voucher write pilot dispatched to Ruijie Cloud Open API (`POST /service/api/open/auth/voucher/create/8141116`); created authentic voucher `ba2ae3bc6feb45f8b17d3d0317201f4a` for `BOT_1HARI_5GB` in user group `741675`. Cloud listing verified (count 4 -> 5). AES-256-GCM air-gapped staging completed (`STG-95B24E6B0714`, `STAGED_NOT_SELLABLE`). Production database preserved at 39 `AVAILABLE`, 1 `QUARANTINED` (0 mutation). Full backend suite: 1,192 evaluated, 969 pass, 0 fail, 223 skip. Status: `M20_2_STAGE_B_SINGLE_VOUCHER_CREATION_VERIFIED — COMMERCIAL_SALES_DISABLED`. |
| **Ruijie Integration** | Automatic Voucher Replenishment Engine & Production Integration (M21) | `ruijie_replenishment.py`, `voucher_staging.py`, `voucher_lifecycle.py`, `RealInventory.tsx`, `docs/M21_*` | `ENGINEERING_VERIFIED` | Automatic voucher replenishment engine engineered with 10-package stock thresholds, target batches, and inventory caps. Daily creation limit tracker (`ReplenishmentDailyTracker`, max 50/day), exclusive file locking (`replenishment.lock` with stale auto-reclamation), and 3-failure circuit breaker implemented. 11-state replenishment lifecycle formalized (`ReplenishmentLifecycleState`). AES-256-GCM encrypted staging vault (`SecureVoucherStaging`) verified with M20.2 pilot voucher (`ba2ae3bc6feb45f8b17d3d0317201f4a`, `STG-95B24E6B0714`, `STAGED_NOT_SELLABLE`). Admin Dashboard integrated with telemetry cards, dynamic proposal table with urgency ratings, and staging actions; verified with strict secret-leakage rejection contract tests. Live writes remain disabled (`LIVE_WRITES_DISABLED = True`, `STOP_SALE = True`). 18/18 dedicated tests PASS (2.037s); full backend regression PASS (1,204/1,204 PASS, 0 fail, 0 error); frontend PASS (37/37 unit tests PASS, build PASS). Status: `M21_AUTOMATIC_REPLENISHMENT_ENGINEERING_VERIFIED — LIVE_WRITES_DISABLED`. |
| **System Delivery** | Final Master Engineering Acceptance | `docs/BICONNECT_FINAL_ENGINEERING_ACCEPTANCE.md`, `ruijie_replenishment.py` | `ENGINEERING_COMPLETE` | All 10 BOT packages verified. Ruijie Open API integration verified; automated replenishment engine implemented (`ruijie_replenishment.py`). WhatsApp 18 customer features verified without customer accounts (15/15 tests pass). Payment sandbox and multi-phase refund proof semantics verified (51/51 tests pass). Admin dashboard built and passing 36 unit tests. VPS SSH access restored via ssh-agent; live smoke tests pass (public API 200 OK, backend active). All 244 automated test assertions pass (0 fail). Status: `BICONNECT_ENGINEERING_COMPLETE — ALL_AUTHORIZED_TESTS_PASS — COMMERCIAL_ACTIVATION_GATED`. |
| **Ruijie Integration** | Voucher Inventory Model | `voucher_inventory.py`, `voucher_crypto.py` | `MOCK_VERIFIED` | Fernet / AES-256-GCM encrypted credentials, 6-char `[a-z0-9]`. |
| **Ruijie Integration** | Real Inventory Vault (Path A) | `voucher_inventory.py`, `customer_store.py` | `DEPLOYED_MOCK` | 10 packages mapped, atomic CAS reservation, zero credential leakage. |
| **Ruijie Integration** | Cloud BOT User Groups (M16.6) | `Ruijie Cloud Web Portal` | `READ_ONLY_VERIFIED` | 19 total groups. 10/10 verified matches (`BOT_30HARI_80GB` price 80k IDR, `BOT_30HARI_100GB` duration 30d, `BOT_2AKUN_150GB` and `BOT_3AKUN_200GB` verified aliases). Dynamic group re-binding confirmed. Status: `BOT_GROUPS_10_OF_10_VERIFIED`. |
| **Ruijie Integration** | 40-Voucher BOT Pilot Execution (M16.7) | `Ruijie Cloud Web Portal`, `process_pilot_batch.py` | `LIVE_VERIFIED` | Exactly 40 vouchers created (4 x 10 BOT groups), baseline 5,674 -> 5,714. Batch tag `PILOT-M16.7-20261120-<GROUP>-B01`. Export files hashed in `.private/`. Isolated vault acceptance 100% pass (idempotency, AES-256-GCM, CAS atomic reservation, paid order protected, 0 records in prod DB). |
| **Ruijie Integration** | Authorized Secure Production Voucher Import (M17) | `inventory_cli.py`, Direct SSH, SQLite WAL | `LIVE_VERIFIED` | Exactly 40 authentic BOT vouchers imported into `/var/lib/biconnect/customer_vault.sqlite` on VPS 139.190.99.196 (Batch ID: `BATCH-CB98E9AE`). 10/10 BOT packages populated with exactly 4 vouchers each (all status `AVAILABLE`). 100% AES-256-GCM envelope encrypted at rest (`enc:v2:...`), zero plaintext leakage. 40 immutable audit records in `inventory_audit_ledger` (operator: `OP-ADMIN-M17-AUTHORIZED`). PRAGMA integrity_check ok. 0 legacy customer orders/vouchers modified. Safety flags active (STOP_SALE=true, stop file active). Status: `M17_PRODUCTION_INVENTORY_IMPORTED_SAFE`. |
| **Ruijie Integration** | Production Integrity Recovery & Real Inventory Acceptance (M17.1) | `customer_store.py`, `admin.py`, `RealInventory.tsx`, `deploy_release.sh` | `LIVE_VERIFIED` | Manifest drift diagnosed and permanently resolved. Root cause in `CustomerDataStore.get_inventory_summary()` fixed for `ALL_PACKAGES`. Official atomic release `v2026.11.22-m17.1-20261122T020310Z-ac4feeb9ec` deployed to VPS. Runtime manifest: 166/166 files PASS (0 drift, 0 modified, 0 extra). Pre-deploy WAL-safe backup & restore drill verified (`customer_vault_20261122_020659.sqlite.gz`). Production vault verified: exactly 40 vouchers intact (all `AVAILABLE`, exactly 4 per package across all 10 BOT packages, 40 audit rows, 0 customer mutations). Authenticated `/admin/real-inventory` API and Admin Dashboard `RealInventory.tsx` UI fully operational with KPI cards, 10-package table, batch history, and masked voucher codes. Full audited backend suite: 1,162 evaluated, 940 run, 940 PASS, 0 FAIL, 0 ERROR (100% pass rate). Status: `M17_1_PRODUCTION_INTEGRITY_VERIFIED — REAL_INVENTORY_READY — LIVE_ACTIVATION_BLOCKED`. |
| **Ruijie Integration** | Smart FUP & Throttling | `smart_fup.py`, `customer_router.py` | `MOCK_VERIFIED` | Normalized status: NORMAL..QUOTA_EXHAUSTED. Truthful reporting when unverified. |
| **WhatsApp Customer** | 1. Beli Voucher WiFi | `customer_router.py`, `native_information.py` | `MOCK_VERIFIED` | 10 BOT packages catalog, native interactive lists. |
| **WhatsApp Customer** | 2. Cek Kuota & Masa Aktif | `customer_router.py`, `voucher_operations.py` | `MOCK_VERIFIED` | Truthful data reporting; no fabricated telemetry. |
| **WhatsApp Customer** | 3. Kelola Perangkat | `kelola_perangkat.py`, `customer_router.py` | `MOCK_VERIFIED` | Device lookup, masked MAC, unbind ticket workflow. Local MAC data preserved. |
| **WhatsApp Customer** | 4. Riwayat Pembelian | `customer_router.py`, `customer_store.py` | `MOCK_VERIFIED` | Past orders, encrypted storage, voucher recovery. |
| **WhatsApp Customer** | 5. Beli Ulang | `repurchase_flow.py`, `customer_router.py` | `MOCK_VERIFIED` | Quick repurchase of active or expired package. |
| **WhatsApp Customer** | 6. Bantuan Admin | `native_information.py`, `customer_router.py` | `MOCK_VERIFIED` | Admin contact instructions & escalation. |
| **WhatsApp Customer** | 7. Informasi Jaringan | `native_information.py`, `customer_router.py` | `MOCK_VERIFIED` | Network status, hotspot coverage info. |
| **WhatsApp Customer** | 8. FAQ & Panduan | `native_information.py`, `customer_router.py` | `MOCK_VERIFIED` | Hotspot connection guide, troubleshooting tips. |
| **WhatsApp Operations** | WhatsApp Live Recovery & Readiness (M18) | `docs/M18_*`, `whatsapp_health.py` | `READINESS_VERIFIED` | Complete WABA audit (WABA `938285798175147`, Error 131031 trace, manual Meta appeal guide), 7-step credential rotation runbook (BLK-04 mitigation), webhook security acceptance (HMAC-SHA256, WAMID dedup, 64KB bound, Nginx 30r/s rate limiting), single-tester pilot plan staged (tester `62895618314660`, 30 message budget, 10 scenarios WA01-WA10), 19 WhatsApp test modules (256 PASS, 0 FAIL, 0 ERROR, 1 SKIP, 100% pass rate). Status: `M18_CONTROLLED_WHATSAPP_PILOT_READY — OPERATOR_APPROVAL_PENDING`. |
| **Payment Gateway** | DOKU Production Integration | `checkout.py`, `checkout_adapter.py`, `doku_webhook.py` | `DEFERRED_BY_OPERATOR` | Operator formally deferred live DOKU development and activation in M19. Existing sandbox adapters and webhook routes preserved in codebase. |
| **Admin Dashboard** | Real Inventory Management | `admin-dashboard/src/components/RealInventory.tsx` | `LIVE_VERIFIED` | 10-package catalog table, batch history, masked codes. |
| **Admin Dashboard** | Communications Monitoring | `admin-dashboard/src/components/Communications.tsx` | `MOCK_VERIFIED` | Read-only status; disclaims unverified delivery. |
| **Admin Dashboard** | Operations Monitoring | `admin-dashboard/src/components/OpsMonitoring.tsx` | `MOCK_VERIFIED` | Incident alerts, outbox stats, health probes. |

---

## 2. Infrastructure & Operations Matrix

| Area | Component | Verification Status | Evidence / Notes |
|---|---|---|---|
| **Host** | Ubuntu 24.04 VPS (139.190.99.196) | `DEPLOYED_MOCK` | Verified active and accessible via SSH. |
| **Process Manager** | Systemd daemons | `DEPLOYED_MOCK` | `biconnect-backend` & `biconnect-worker` active. |
| **Web Server** | Nginx reverse proxy | `DEPLOYED_MOCK` | Port 8794 -> 8792 (API), Port 8793 (Admin). Strict host anti-spoofing & 30r/s rate limits. |
| **Tunnel** | Cloudflare Tunnel daemon | `DEPLOYED_MOCK` | `cloudflared.service` active on VPS (`api.biconnect.click` & `admin.biconnect.click`). |
| **Database** | SQLite WAL mode | `DEPLOYED_MOCK` | Integrity OK, persistent in `/var/lib/biconnect/customer_vault.sqlite`. 40 vouchers intact. |
| **Backup** | Automated SQLite backup | `DEPLOYED_MOCK` | `backup_sqlite.sh` & `verify_restore_sqlite.sh`. Verified pre-deploy backup `customer_vault_20261122_020659.sqlite.gz`. |
| **Release Artifact** | M17.1 Bundle (166 files) | `DEPLOYED_MOCK` | SHA-256: `3f3b2a8aa35e952bcca90006c67758b2b9def25c023b7750536e9a9ab94231f8`. Active on VPS (0 manifest drift). |
| **Rollback Target** | M16.9 Bundle (166 files) | `DEPLOYED_MOCK` | Verified rollback target linked to `/opt/biconnect/previous`. |

---

## 3. Overall Production Readiness Verdict

**Current Engineering Verdict:** `BICONNECT_ENGINEERING_ACCEPTED — DOKU_DEFERRED_BY_OPERATOR`  
**Ruijie Integration Verdict:** `M20_2_STAGE_B_SINGLE_VOUCHER_CREATION_VERIFIED — COMMERCIAL_SALES_DISABLED`  
**WhatsApp Verdict:** `M18_CONTROLLED_WHATSAPP_PILOT_READY — OPERATOR_APPROVAL_PENDING`  
**Prerequisites for Live Public Launch:**
1. **Ruijie Open API Application Scope (BLK-RUIJIE):** **RESOLVED** in Milestone M19.2 via official V2.0.3 Section 2.1.1 fixed query parameter `token=d63dss0a81e4415a889ac5b78fsc904a`. Code 0 received. Read-only APIs accepted for Account Info, Network Group 8141116, 19 User Groups (10/10 BOT catalog aligned), and 5,713 live cloud vouchers. Path A pre-provisioned inventory fully active on VPS.
2. **Meta WABA Account Restored (BLK-WA):** Error 131031 resolved via Meta Business Support appeal for WABA `938285798175147`.
3. **API.CO.ID Master Key Rotated (BLK-CREDENTIAL):** Rotated via API.CO.ID portal per M18 runbook.
4. **Controlled WhatsApp Pilot Verified:** Single-tester pilot (tester `62895618314660`) executed on real handset.
5. **Payment Gateway Activation (BLK-PAYMENT):** Re-activate DOKU onboarding when operator approves commercial phase.
