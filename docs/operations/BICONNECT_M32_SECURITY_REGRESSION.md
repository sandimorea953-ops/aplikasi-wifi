# BICONNECT M32 — SECURITY & HARDENING REGRESSION REPORT

**Document Identifier:** `BICONNECT_M32_SECURITY_REGRESSION.md`  
**Milestone:** `M32 — Phase E, G, I & K Security & Secret Hygiene Verification`  
**Verification Status:** **`VERIFIED`** *(Automated Python + Node + Playwright + Release Tarball Scans)*

---

## 1. Security Invariants Verified After Final Code Changes

| Control Domain | Verification Evidence | Result |
|---|---|---|
| **Production Safety Locks** | `BICONNECT_STOP_SALE_ENABLED=true`, `BICONNECT_LIVE_WRITES_DISABLED=true`, `BICONNECT_DOKU_MODE=sandbox`, `BICONNECT_RUIJIE_MODE=mock`, `BICONNECT_DIRECT_ADAPTER_MODE=MOCK`, `BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false` | **`VERIFIED`** |
| **Historical M30.4 Kill-Switch** | `.private/api-co-id-pilot.stop` (`M30_4_TRIAL_COMPLETED: 2026-11-30T09:44:40.126Z`) preserved intact | **`VERIFIED`** |
| **Payment Gate & Webhook Auth** | Unpaid orders blocked from voucher release; tampered DOKU HMAC rejected (`403`); underpayment (`409`), overpayment (`409`), expired (`409`), tampered snapshot (`FulfillmentMismatchError`) | **`MOCK_VERIFIED`** |
| **Catalog Integrity** | Deprecated legacy (`8JAM_2GB`..`7HARI_25GB`..`30HARI_80GB`), `MOCK_ONLY`, `BLOCKED_PACKAGES`, and non-existent SKUs rejected (`400`) on customer checkout & `BOT` `/orders` | **`VERIFIED`** |
| **Direct Adapter Inbound Security** | Loopback-only, Bearer + HMAC-SHA256 + timestamp drift (`<=60s`) + replay nonce (`409`), echo rejection (`fromMe`/self-sender), revoked sender block, recipient allowlist, durable `inbound_events` dedup, media fail-closed, `FAILED_UNKNOWN` lock | **`MOCK_VERIFIED`** |
| **Admin & Pilot Console Auth** | Unauthenticated requests rejected (`401`); Cloudflare Access `302` redirect never followed; zero secrets in `/admin/pilot-console`, `/v1/pilot/status`, or Playwright tests | **`VERIFIED`** |
| **Source & Tarball Secret Scan** | Python regex scan (`462` source files): **`MATCH_COUNT=0`**; extracted `v0.32.0-rc1` tarball (`220` entries): **`SECRET_HITS=[]`**, zero live `.env`/`.sqlite`/`.db` files | **`VERIFIED`** |
| **Pinned Runtime Dependencies** | `deploy/scripts/verify_runtime_dependencies.py backend/requirements.txt`: **`Exact runtime dependency verification PASS: 9 distributions`** | **`VERIFIED`** |
