# BICONNECT M32 — RELEASE READINESS & DEPLOYMENT PACKAGE

**Document Identifier:** `BICONNECT_M32_RELEASE_READINESS.md`  
**Milestone:** `M32 — Phase L Release Engineering & Provenance`  
**Release Tag:** **`v0.32.0-rc1`**  
**Final Verdict:** **`M32_INTERNAL_E2E_VERIFIED_LIVE_PILOT_READY`**  
**Production Deployment:** **`NOT_EXECUTED`** *(Staging/local only; zero VPS mutations)*

---

## 1. Release Candidate Provenance (`v0.32.0-rc1`)

| Attribute | Observed Value |
|---|---|
| **Archive Path** | [`biconnect-v0.32.0-rc1.tar.gz`](file:///C:/Users/CYBORG/BiConnect/backend/test-output/releases/v0.32.0-rc1/biconnect-v0.32.0-rc1.tar.gz) (`1,173,376` bytes) |
| **Archive SHA-256** | `8eea55cacf2eafc865ae37d4b5e8ffdfe853575af97163d8a48e707bd1916ad9` |
| **Bundled File Count** | `219` files + `MANIFEST.json` = `220` tar entries |
| **Manifest Integrity Check** | `verify_release_manifest.verify(..., 'v0.32.0-rc1')`: **`EXTRACTED_MANIFEST_PASS=219`** |
| **Workspace Git Provenance** | Base commit `b1091f150a261cfbb805df72d301af8a1c8fb343` (`master`, dirty workspace recorded honestly in `MANIFEST.json`) |
| **Prior Release Preservation** | `v0.30.1-rc1`..`v0.31.6-rc1` checksums and tarballs preserved completely untouched |

---

## 2. Scoped Git Commit Proposal *(Not Executed)*

`git add -A` is **forbidden** (`docs/screenshots/*.png`, `.private/`, and `backend/test-output/` must stay uncommitted). Recommended clean commit sequence:

1. **Commit 1 — Core Domain, Checkout & Bot Catalog Alignment:** `backend/app/domain/{packages.py,conversation_intents.py,customer_store.py,order_snapshot.py}`, `backend/app/core/{config.py,voucher_crypto.py}`, `backend/app/api/{customer_checkout.py,orders.py,admin.py,direct_adapter_webhook.py}`, `backend/app/main.py`, `backend/app/services/{customer_router.py,voucher_fulfillment.py,outbox_worker.py}`
2. **Commit 2 — WhatsApp Direct Adapter Inbound Bridge & Pilot Ledger:** `whatsapp-direct-adapter/src/{types.ts,config.ts,store.ts,server.ts,transport/baileys_transport.ts}`, `whatsapp-direct-adapter/tests/m32_inbound_and_pilot_auth.test.ts`
3. **Commit 3 — Public Web & Admin Dashboard M31.6–M32 UI:** `public-web/src/**`, `public-web/scripts/check-catalog.mjs`, `public-web/tests/website.spec.ts`, `admin-dashboard/src/**`
4. **Commit 4 — Release Scripts, CLI & Staging Env Template:** `deploy/vps.safe-staging.env.example`, `deploy/scripts/{build_m31_6_release.py,build_m32_0_release.py}`, `backend/scripts/pilot_console.py`
5. **Commit 5 — Regression & M32 Acceptance Tests:** `backend/tests/test_m31_6_approved_catalog_migration.py`, `backend/tests/test_m32_complete_e2e_and_pilot.py`, updated contract tests
6. **Commit 6 — M32 Operations Documentation:** `docs/operations/BICONNECT_M32_*.md`
- **Exclude Permanently:** `.private/`, `docs/screenshots/*.png`, `backend/test-output/`, scratch files.

---

## 3. Rollback Procedure

1. Activate pilot emergency stop immediately: `python backend/scripts/pilot_console.py --emergency-stop "Rollback triggered"` (writes `.private/api-co-id-pilot.stop`).
2. Keep `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`, `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false`, `BICONNECT_DIRECT_ADAPTER_MODE=MOCK`.
3. Re-extract verified fallback candidate `v0.31.6-rc1` (`4ab5f81b3e1ded72544ca58bfc31dba75bbf75e9b94fddb602d61469354667c5`) if needed while preserving historical database records untouched.
