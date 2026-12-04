# BiConnect M15.2 Production Deployment Report

**Status:** `M15_2_PRODUCTION_MOCK_DEPLOYED — POST_DEPLOY_VERIFIED`
**Deployment date:** 2026-11-14 (Asia/Jakarta); exact transaction timestamp was not retained in the available local report evidence.
**Provider read-only connectivity:** `PROVIDER_CONNECTIVITY_VERIFIED`
**Live customer activation:** NOT performed

## Release and artifact

- Release: `v2026.11.14-m15.2-20261114T120335Z-13851b8d53`
- Archive: `backend/test-output/releases/v2026.11.14-m15.2-20261114T120335Z-13851b8d53/v2026.11.14-m15.2-20261114T120335Z-13851b8d53.tar.gz`
- SHA-256: `0ebecd5596a71a91ae20ffe6a004a94b5ca5fc92bda8d2b0c5c204a742b3616e`
- Manifest: adjacent `MANIFEST.json`, 163 files; archive has 164 regular members including manifest. SHA, inventory, safe member types/paths, extraction, and file hashes verified.
- Baseline M15.1: `v2026.11.11-m15.1-20261111T151946Z-deca77e946`
- Final active release: M15.2 above. Previous/rollback release: M15.1 above.

## Deployment transaction

The first attempt with the earlier candidate stopped before activation at manifest validation: generated Python bytecode had entered staging and was rejected as unexpected. No symlink switch or service stop occurred. The deployment copy was corrected to exclude `__pycache__`, `*.pyc`, and `*.pyo`; its Linux transaction suite passed 232/232. A fresh artifact was built and full regression passed before the second attempt. The second transaction completed `HEALTHY`; the earlier failed state and all existing releases/backups were retained.

The transaction made no shared virtualenv changes. Requirements and runtime dependencies matched. Nginx configuration was identical, so it was not reloaded; Cloudflared configuration was not changed. Only backend and worker were restarted as part of the tested release procedure.

## Backup and database

- Fresh SQLite backup: `/var/backups/biconnect/m15.2/v2026.11.13-m15.2-20261113T103417Z-0791f73d49/customer_vault_20261114_115435.sqlite.gz`
- SHA-256: `6c776922d79aefa4683baeb70541ae918a8adaa1d551d4b467b966adc90e3caa`
- Owned root:root mode 0600; checksum and isolated restore verified; `PRAGMA integrity_check=ok`; 16 tables. No customer data left the VPS.
- On an isolated restored copy, durable pilot initialization ran twice and was idempotent. Seven pilot tables were added; all 15 pre-existing customer tables and row digests were preserved. SQLite integrity remained `ok`.
- M15.1 read-only compatibility against the migrated copy passed. The temporary copy was discarded after the isolated test; no production customer-vault migration or downgrade occurred. No pilot DB is initialized in MOCK mode.
- PostgreSQL integration was not verified: 222 integration variants were skipped because no PostgreSQL test endpoint was configured.

## Post-deployment checks

- `current` -> M15.2; `previous` -> M15.1.
- Backend, worker, Nginx, Cloudflared active and enabled.
- Backend `/health` and `/ready` HTTP 200; Dashboard port 8793 `/` and `/health` HTTP 200.
- Ports 8792 and 8793 listening; diagnostic port 8795 not listening.
- SQLite integrity `ok`, 16 tables. Worker heartbeat `OK`, age 4 seconds at check, MOCK, zero consecutive errors, no last error. Outbox status counts empty.
- Backend/worker journal error count over checked 10-minute window: 0.
- Nginx syntax passed. Diagnostic unit inactive/disabled; capture ingress absent.
- Transient JSON decode tracebacks appeared during initial health polling; subsequent health/readiness probes passed and deployment ended `HEALTHY`. No corresponding errors appeared in the final journal interval.

## Safety and provider

Verified after deployment: STOP_SALE `true`, API.CO.ID customer mode `MOCK`, native enabled `false`, native webhook mode `OFF`, Ruijie `mock`, DOKU `sandbox`; `/capture` and `/native` callback states inactive. No real WhatsApp message, payment, voucher issuance, or provider LIVE action occurred.

Read-only API.CO.ID phone-number and webhook requests from VPS returned HTTP 200 via HTTPX. Configured phone-number ID matched and provider status was connected. This is API read connectivity only, not webhook delivery or message send verification.

Earlier 403 behavior was tied to the default `urllib` client fingerprint: sanitized response metadata showed Cloudflare; HTTPX and `urllib` with the HTTPX user agent returned 200 using the same key. A one-time HMAC equality challenge established local/VPS key equality without exposing a key or reusable fingerprint. There is no evidence of IP restriction. No attempt was made to bypass provider controls.

The existing API key remains an operator-accepted temporary security exception and is not remediated. Its file is root:root mode 0600. The permanent `/native` webhook secret is missing/unverified. `/native` remains inactive. Capture secret, capture service, and temporary ingress are removed. A protected root receiver and hidden PowerShell installer are prepared; no permanent secret was installed.

## Validation summary

| Suite/check | PASS | FAIL | ERROR | SKIP |
|---|---:|---:|---:|---:|
| Full backend regression | 872 | 0 | 0 | 222 |
| Linux release transaction | 232 | 0 | 0 | 0 |
| Durable WhatsApp focus | 16 | 0 | 0 | 0 |
| M15.1 synthetic read compatibility | 1 | 0 | 0 | 0 |
| Permanent webhook secret receiver unit tests | 5 | 0 | 0 | 0 |
| PowerShell installer parse and Python compile checks | 2 | 0 | 0 | 0 |
| Final artifact validation | PASS | 0 | 0 | 0 |
| VPS post-deployment read-only checks | PASS | 0 | 0 | 0 |

The 222 skips are PostgreSQL tests, not passes. Focused tests overlap the full suite and are not added to its count.

## Rollback readiness

M15.1 remains available as `previous`; hardened rollback state and the failed first-attempt record remain retained. Application/config rollback does not downgrade the customer database. Persistent audit/customer data must not be restored from an older snapshot over newer state. No rollback was needed because post-deploy gates passed.

## Remaining blockers / next milestone

M15.2 is deployed and operating in MOCK mode. Do not activate a Live Pilot yet. Before separately authorized M15.3 pilot: resolve the temporary API-key security exception; securely provision and verify the permanent `/native` secret; configure and validate pilot allowlist, consent/approval references, expiry, queue encryption key, budget/rate limit, and emergency stop; then authorize and perform a bounded test. PostgreSQL validation also remains outstanding if PostgreSQL is part of the production database path.
