# BiConnect — Consolidated Release Candidate Manifest (M27)

**Document Version:** 1.0.0-M27  
**Build Date:** 2026-11-25 09:22:15 WIB (2026-11-25T02:22:15Z)  
**Status:** `RELEASE_CANDIDATE_BUILT — DEPLOYMENT_DEFERRED`  
**Git HEAD:** `c47414aea5e343acdd0899255f8cf3a4e301fb82`  
**Active Baseline Production:** `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f` (`8b91e02`)  
**Previous Replaced Candidate:** `v2026.11.24-m26-20261124T055101Z-047e40bac5`  

---

## 1. Release Identification

| Attribute | Authoritative Value |
| :--- | :--- |
| **Release Tag** | `v2026.11.25-m27-20261125T022215Z-09cb94fc6d` |
| **Milestone** | M27 — Final Release Candidate Hardening & Deployment Readiness |
| **Archive Relative Path** | `backend/test-output/releases/v2026.11.25-m27-20261125T022215Z-09cb94fc6d/v2026.11.25-m27-20261125T022215Z-09cb94fc6d.tar.gz` |
| **Archive SHA-256** | `985213d6889ae05365f79a4282bd7fa5ead021d62f15e65011c4c2411d6828b7` |
| **Source Digest (SHA-256)** | `09cb94fc6d66dd5929a93d8b60638b6d69d7b2c64ec30ea6a48bdea6dbe384d7` |
| **File Count** | 174 files (code, configs, migrations, admin static build, manifest) |
| **Archive Size** | 609,876 bytes (~595 KB compressed) |
| **Text Normalization** | Strict UNIX LF line endings across all text/code files |
| **Timestamp Normalization** | Deterministic `mtime = 0` (epoch) |

---

## 2. Invariant Production Safety Flags

The release bundle strictly requires the following runtime configuration invariants when deployed to production:

```ini
BICONNECT_STOP_SALE_ENABLED=true
BICONNECT_AUTO_REPLENISHMENT_ENABLED=false
BICONNECT_LIVE_WRITES_DISABLED=true
BICONNECT_API_CO_ID_MODE=MOCK
BICONNECT_RUIJIE_MODE=mock
BICONNECT_DOKU_MODE=sandbox
BICONNECT_MAYAR_ENABLED=false
```

---

## 3. Inventory Constraints & Preservation

The release candidate preserves existing production database state without mutations:
- **Available Sellable Stock:** Exactly 39 vouchers.
- **Quarantined Legacy Voucher:** `INV-388279CFE5E1` strictly preserved in `QUARANTINED` status.
- **Segregated Pilot Voucher:** `STG-95B24E6B0714` held in segregated staging table.
- **Canonical Packages:** 10 catalog packages (including BOT variants: `BOT_30HARI_150GB_1HP` @ Rp35.000, `BOT_2AKUN_150GB` @ Rp150.000).

---

## 4. Subsystem Inclusions (M21.1 through M27.4 + Mayar)

| Subsystem | Included Components | Status |
| :--- | :--- | :--- |
| **WhatsApp Commerce Engine** | `whatsapp_simulator_service.py`, `whatsapp_contract.py`, `customer_router.py`, `packages.py`, `channel_registry.py` | Built & Tested |
| **API.CO.ID Durable Transport** | `api_co_id_durable_pilot.py`, `whatsapp-transports.sqlite` permissions fix (0660), lease recovery | Built & Tested |
| **Mayar Payment Adapter** | `app/integrations/mayar/adapter.py`, `app/api/mayar_webhook.py` with timing-safe HMAC token verification & exact IDR matching | Built & Tested |
| **DOKU Payment Gateway** | `checkout_adapter.py`, `bri_va_adapter.py`, `bjb_va_adapter.py`, `doku_webhook.py` | Built & Tested |
| **Ruijie Hotspot & Inventory** | `voucher_fulfillment.py`, `ruijie_stock_service.py`, `ruijie_replenishment.py` | Built & Tested |
| **Admin Dashboard UI** | Freshly built Vite distribution in `admin-dashboard/dist/` (assets, CSS, JS, HTML) | Built & Tested |
| **AI Network Controller** | Telemetry ingestion, detector, simulator, policy engine, fail-closed loop | Built & Tested |
| **Security & Reverse Proxy** | `api_security.py` (fail-closed OriginBoundaryMiddleware), `biconnect-api.conf`, `biconnect-admin.conf` | Built & Tested |
| **Database Migrations** | Alembic revisions `0001` through `0014` (`backend/alembic/`) & meta alembic | Built & Tested |
| **Deployment Automation** | `deploy_release.sh`, `rollback.sh`, `healthcheck.sh`, `verify_release_manifest.py`, systemd units | Built & Tested |

---

## 5. Security & Hygiene Audit

- **Zero Private Keys:** No SSH, TLS, RSA, EC, or OpenSSH private keys embedded in bundle.
- **Zero Raw Tokens:** No hardcoded JWTs, API.CO.ID tokens, Meta tokens, or live vendor credentials.
- **Zero Local Environment Files:** `.env`, `.env.example`, `.env.*.local`, `.private` excluded.
- **Zero SQLite Databases:** All `.sqlite`, `.sqlite-wal`, `.sqlite-shm` excluded from bundle.
- **Zero Test Artifacts:** `tests/`, `test-output/`, `scratch/`, and temporary scripts excluded.

---

## 6. Verification Proof

- **Local Manifest Verification:** `verify_release_manifest.py` passed with 174/174 files matching cryptographic hashes.
- **Isolated VPS Staging Rehearsal:** Extracted in `/tmp/biconnect_rehearsal`, manifest verified, `/health` returned `{"status": "ok"}`, `/ready` returned `{"status": "ready"}`.
- **Active VPS Symlink Check:** `/opt/biconnect/current` remained untouched at `v2026.11.23-m21.1-20261123T033835Z-efa96e8f4f`.
- **Active Services Check:** `biconnect-backend.service` and `biconnect-worker.service` remained running without interruption or state disruption.
