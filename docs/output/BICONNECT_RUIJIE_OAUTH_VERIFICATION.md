# BICONNECT — RUIJIE CLOUD OPEN API OAUTH VERIFICATION REPORT

**Workspace:** `C:\Users\CYBORG\BiConnect`  
**Scope:** Configuration Audit, Credential Flow Trace, Bootstrap Token (`?token=`) Remediation, Request Schema Validation, Mock Integration & Security Boundary Verification  
**Live Authentication Executed in Session:** `NONE` (Strict read-only/local verification policy enforced; zero live vendor OAuth requests, zero voucher minting, zero router mutations).

---

## 1. Executive Summary

A full source-to-transport audit of BiConnect's Ruijie Cloud Open API integration identified six concrete local configuration, OAuth request construction, script, and telemetry flaws—including hardcoded injection of Ruijie support ticket **`CS261024-0020`** as an HTTP `?token=` query parameter, inverted `.env` file tuple precedence in `Settings`, an `"appId"` camelCase mismatch plus a literal `SyntaxError` in `audit_ruijie_live_stock.py`, dropped snake-case/nested token fields in `AuthenticationHttpTransport`, and an unverified `TENANT_NOT_APPROVED` / wrong endpoint path assertion in `capabilities.py`.

All local defects have been repaired cleanly with minimal, non-breaking patches and verified against **85 backend test modules (`1025` evaluated, `805` executed/passed, `0` failed, `0` errored, `220` PostgreSQL skipped)** including **117 targeted Ruijie tests (`109` executed/passed, `8` PostgreSQL skipped)**. Real credentials in `.private/ruijie_api.env` load cleanly with zero leakage, while external vendor resolution of Ruijie HTTP 200 `code: 5` (`VENDOR_CODE_5_CAUSE_UNVERIFIED`) remains an external blocker requiring operator verification / Ruijie support action.

---

## 2. Original Issue

1. **Prior Live Rejection (`2026-11-09T07:36:05Z`, `.private/ruijie_live_stock_audit.json` lines 1–13):** An earlier probe from `backend/scripts/audit_ruijie_live_stock.py` sent `POST https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token` and received HTTP `200` with JSON body `{"code": 5, "msg": "You do not have permission to perform this operation."}`.
2. **Insecure Bootstrap Fallback (`client.py`):** `RuijieTokenManager` previously defaulted missing/empty `bootstrap_marker` to `SecretStr('CS261024-0020')`—a customer support ticket number—and unconditionally attached `?token=CS261024-0020`. Meanwhile, `setup_ruijie_credentials.py` also prompted `CS261024-0020` as default for `BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER`.
3. **Rigid Policy/Transport Mismatch:** Removing `bootstrap_marker` per Ruijie Support ("Kyrie") guidance caused `require_authorization()` and `AuthenticationHttpTransport` to fail locally with `INCOMPLETE_CONFIGURATION` / `AUTH_PARAMETER_MISSING` / `AttributeError`.
4. **Script & Diagnostic Bugs:** `audit_ruijie_live_stock.py` bypassed `AuthenticationHttpTransport`, sent camelCase `"appId"`, printed credential lengths, and contained a broken duplicate dict closing brace (`SyntaxError`).

---

## 3. Credential Configuration Audit (Phase 1 — Redacted Output)

Safe format & load audit executed via Python (`UTF-8` decoding, zero secret values/lengths/hashes printed):

| Check | Observed Result |
| :--- | :--- |
| **`APP_ID_PRESENT`** (`.private/ruijie_api.env`) | `YES` (`SET_NON_PLACEHOLDER`, UTF-8 CRLF, zero parse warnings) |
| **`APP_SECRET_PRESENT`** (`.private/ruijie_api.env`) | `YES` (`SET_NON_PLACEHOLDER`, UTF-8 CRLF, zero parse warnings) |
| **`APP_ID_LOADED`** (`Settings()`) | `YES` (matches `.private/ruijie_api.env` cleanly in both root & `backend/` CWD) |
| **`APP_SECRET_LOADED`** (`Settings()`) | `YES` (matches `.private/ruijie_api.env` cleanly in both root & `backend/` CWD) |
| **`SETTINGS_SOURCE`** | `C:\Users\CYBORG\BiConnect\.private\ruijie_api.env` |
| **`ENV_OVERRIDE_STATUS`** | `.env` & `backend/.env` & OS process env contain zero conflicting `APP_ID`/`SECRET` entries (`NO_OVERRIDE`) |
| **`CONFIGURATION_CONFLICT`** | `NONE` between `.env` files on `APP_ID`/`SECRET`; note `.private/ruijie_api.env` carries `BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER=CS261024-0020` (handled safely in runtime without mutating `.private/ruijie_api.env`) |
| **Hardcoded Credentials / Git Tracking** | `0` hardcoded credentials in codebase; `git ls-files .private/ backend/.env .env` returns empty |
| **`VERDICT`** | `PASS` (Valid non-placeholder credentials present privately and loaded identically across CWD entrypoints) |

---

## 4. Settings Loader Audit (Phase 1 & 2)

- **File Checked:** `backend/app/core/config.py` lines 10–46.
- **Finding:** Empirical verification with `pydantic-settings==2.16.1` (`env_file=(first, second)`) confirmed that **later elements in `env_file` override earlier elements**. Originally, `config.py` placed `.private/ruijie_api.env` at index `0` and `.env` / `backend/.env` at indices `2` and `3`, which allowed placeholder or old keys in `.env` / `backend/.env` to silently overwrite `.private/ruijie_api.env`.
- **Fix Applied (`config.py:10-20`):** Reordered tuple to `(.env, backend/.env, backend/.private/ruijie_api.env, .private/ruijie_api.env)` so `.private/ruijie_api.env` has the highest `.env`-file precedence while OS process environment variables remain highest overall.

---

## 5. OAuth Client & Transport Trace Audit (Phase 2)

End-to-end local trace confirmed identical behavior across `Settings` -> `RuijieReadOnlyHttpClient` -> `RuijieTokenManager` -> `AuthenticationHttpTransport` -> HTTP request construction:

1. `backend/app/core/config.py:10-46`: Loads `ruijie_open_api_app_id`, `ruijie_open_api_secret`, `ruijie_open_api_bootstrap_marker`, `ruijie_open_api_approval_reference` as `SecretStr`/config fields.
2. `backend/app/integrations/ruijie_open_api/read_only_client.py:10-37`: Enforces `require_authorization()` in `LIVE` mode, enforces origin `https://cloud-as.ruijienetworks.com` (`line 12-13`), injects strictly synthetic `fixture-only-*` strings in `MOCK` mode (`line 24-26`) so real credentials are never reused during tests, resolves bootstrap marker safely via `resolve_oauth_bootstrap_token()` (`line 28`), and constructs `RuijieTokenManager` (`line 30`).
3. `backend/app/integrations/ruijie_open_api/client.py:110-143`: `RuijieTokenManager` caches tokens thread-safely behind `threading.Lock`, constructs `POST /service/api/oauth20/client/access_token`, JSON `{"appid": ..., "secret": ...}`, and omits `?token=` unless a verified non-ticket handshake token is provided (`line 125`).
4. `backend/app/integrations/ruijie_open_api/http_transport.py:108-190`: `AuthenticationHttpTransport` verifies `operation_for` path allowlist (`read_only_policy.py:58-89`), enforces JSON schema `set(body) == {'appid', 'secret'}`, sets `Content-Type: application/json` & `Accept: application/json` (`line 151`), redacts secrets via `SecretRedactor`, never retries ambiguous `POST` on 5xx/timeout (`lines 166, 192`), and extracts token/TTL safely (`lines 178-189`).

---

## 6. Bootstrap Token Investigation (Phase 3)

- **Previous Defective Behavior:** `client.py` substituted `SecretStr('CS261024-0020')` whenever `bootstrap_marker` was empty, and `setup_ruijie_credentials.py` defaulted interactive input to `'CS261024-0020'`. `.private/ruijie_api.env` itself still held `CS261024-0020` in `BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER`.
- **Root Cause:** Conflation between support case identifier (`BICONNECT_RUIJIE_OPEN_API_APPROVAL_REFERENCE=CS261024-0020`) and official Open API manual example query token (`?token=...`).
- **Resolution Without Mutating Credentials:** Added `is_support_ticket_reference()` and `resolve_oauth_bootstrap_token()` (`client.py:10-33`). Support ticket references (`^CS\d{6}-\d{3,}$` or matching `approval_reference`) are ignored as auth query parameters, cleanly resulting in **tokenless** OAuth `POST /service/api/oauth20/client/access_token` (`query_params={}`). Meanwhile, explicit non-ticket protocol handshake tokens remain supported and strictly verified via `hmac.compare_digest` in `LIVE` mode (`http_transport.py:121-137`).

---

## 7. Official Documentation Comparison (Phase 4)

| Request / Response Field | Ruijie Open API V2.0.3 & Vendor Docs | Prior Code State | Repaired Local State | Agreement Status |
| :--- | :--- | :--- | :--- | :--- |
| **Host Origin** | `https://cloud-as.ruijienetworks.com` (Asia cluster) | Locked to `cloud-as.ruijienetworks.com` | Unchanged (`read_only_policy.py:8`) | **MATCH (Region unverified live)** |
| **HTTP Method & Path** | `POST /service/api/oauth20/client/access_token` | Correct in `client.py`; typo `/service/api/oauth2/token` in `capabilities.py:17` | Aligned everywhere (`AUTH_PATH`) | **MATCH** |
| **Headers** | `Content-Type: application/json`, `Accept: application/json` | `AuthenticationHttpTransport` set both; legacy `RuijieOpenApiClient` lacked `Accept`; script lacked both | Set explicitly in `client.py:42-45` & `audit_ruijie_live_stock.py:45` | **MATCH** |
| **JSON Body Keys** | Lowercase `{"appid": "...", "secret": "..."}` | `client.py` used lowercase `appid`; `audit_ruijie_live_stock.py:136` used wrong camelCase `appId` | Both use lowercase `appid` & `secret` (`audit_ruijie_live_stock.py:46`) | **MATCH** |
| **Query Parameter `?token=`** | Manual example shows static `?token=<doc_token>`; Kyrie guidance says no extra token required | Forced `CS261024-0020` ticket as `?token=` | Dual clean contract: omitted (`params=None`) by default & when marker is a ticket; optional non-ticket handshake token supported cleanly | **`UNVERIFIED_VENDOR_TOKEN_PARAM` (Explicitly isolated)** |
| **Response Parsing** | `{"code": 0, "accessToken": "..."}` (`access_token` / nested `data` variants handled defensively; optional `expiresIn`) | `client.py` supported variants & nested `data`; `AuthenticationHttpTransport:163` dropped `access_token`, nested `data`, and `expiresIn` | `AuthenticationHttpTransport:178-189` normalizes & redacts all variants + optional integer `expiresIn` | **MATCH** |
| **Error & Retry Policy** | Fail-closed on `code != 0`, 401/403, bounded 429, never auto-replay uncertain POST | Generic `API_REJECTED` discarded numeric vendor code | `RuijieApiError.vendor_code` records integer `code` (e.g. `5`) without leaking raw body strings (`client.py:36-40`, `http_transport.py:177`); POST retries disabled (`client.py:127`) | **MATCH** |

---

## 8. Implemented Fixes Summary

1. **`backend/app/core/config.py:10-20`**: Corrected `env_file` tuple precedence so `.private/ruijie_api.env` overrides `.env` & `backend/.env`.
2. **`backend/app/integrations/ruijie_open_api/client.py:10-46, 65-91, 110-138`**: Removed `'CS261024-0020'` hardcoded default fallback; added `is_support_ticket_reference()`, `resolve_oauth_bootstrap_token()`, `vendor_code` on `RuijieApiError`, explicit JSON headers, `retry=False` on token POST, and safe `expiresIn` TTL parsing.
3. **`backend/app/integrations/ruijie_open_api/read_only_policy.py:6, 51-55`**: Stopped requiring `bootstrap_marker` in `require_authorization()` (requiring only non-empty `app_id` & `secret`), keeping query params allowlisted cleanly.
4. **`backend/app/integrations/ruijie_open_api/http_transport.py:14, 111-140, 177-189`**: Made `?token=` conditional on resolved non-ticket marker (rejecting unexpected/mismatched `?token=` in `LIVE` mode), captured `vendor_code`, normalized `access_token`/`data.accessToken`/`expiresIn`, and added extracted tokens to `SecretRedactor`.
5. **`backend/app/integrations/ruijie_open_api/read_only_client.py:4, 24-30`**: Passed `resolve_oauth_bootstrap_token()` + `approval_reference` cleanly to `RuijieTokenManager`.
6. **`backend/scripts/audit_ruijie_live_stock.py:26-50, 101, 145-197`**: Fixed `SyntaxError` on removed lines 198–206, removed secret length logging (`line 101`), added `build_oauth_token_request_kwargs(settings)` emitting lowercase `"appid"` + headers + ticketless `?token=` handling.
7. **`backend/scripts/setup_ruijie_credentials.py:38-64`**: Stopped prompting/writing `'CS261024-0020'` into `BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER`.
8. **`backend/app/services/network_controller/capabilities.py:13-18` & `backend/app/services/ruijie_readiness.py:3, 41-42`**: Corrected endpoint path to `/service/api/oauth20/client/access_token`, replaced unproven `TENANT_NOT_APPROVED` with `VENDOR_CODE_5_CAUSE_UNVERIFIED`, and fixed `bootstrap_marker_present` to exclude ticket IDs.
9. **`backend/tests/test_ruijie_oauth_hardening.py` (NEW)**: Added 8 comprehensive unit/integration tests covering Phase 7 criteria.

---

## 9. Mock HTTP Request Verification (Phase 2 & 7 Trace Proof)

Executed against actual workspace `get_settings()` (loading `.private/ruijie_api.env` without printing secrets) into `RuijieReadOnlyHttpClient` + `httpx.MockTransport`:
- **`audit_ruijie_live_stock.build_oauth_token_request_kwargs`:**
  - `url`: `https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`
  - `headers`: `{'Content-Type': 'application/json', 'Accept': 'application/json'}`
  - `json_keys`: `['appid', 'secret']` (`matches_appid=True`, `matches_secret=True`), `has_params=False`
- **`RuijieReadOnlyHttpClient` + `AuthenticationHttpTransport` + `MockTransport`:**
  - `method`: `'POST'`, `url`: `https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token`, `query_params`: `{}` (`CS261024-0020` cleanly omitted), `content_type`: `'application/json'`, `accept`: `'application/json'`, `json_keys`: `['appid', 'secret']`, `body_matches_loaded_appid=True`, `body_matches_loaded_secret=True`, `token_acquired=True`.

---

## 10. Security Controls Verification

- Live socket transport (`httpx.HTTPTransport` & `socket.socket.connect`) remains strictly disabled in default/test paths (`test_05`, `test_read_only_transport`).
- Mutating HTTP methods (`POST`/`PUT`/`PATCH`/`DELETE`) blocked unconditionally on `ReadOnlyHttpTransport` (`READ_ONLY_METHOD_DENIED`).
- `SecretRedactor` scrubs `appid`, `secret`, `token`, `access_token`, `accessToken` from `httpx` / `httpcore` loggers (`test_06`, `test_10`).
- Zero timeouts/5xx auto-replays on auth `POST` (`TOKEN_OUTCOME_UNCERTAIN` after 1 call, `test_07`).
- Primary customer database `.private/customer_vault.sqlite` verified unchanged (`106,496` bytes, SHA-256 `E7E3111735297D5F41D5D7E7A7D69981FEECCE9E7FDE89F535FE4A6FE332F404`, `PRAGMA integrity_check == ok`).

---

## 11. Regression Results (Post-Final Edit)

| Suite / Verification | Command | Observed Result |
| :--- | :--- | :--- |
| **Targeted Ruijie OAuth & Transport Suite** | `unittest test_ruijie_oauth_hardening test_read_only_transport test_ruijie_open_api test_ruijie_preflight test_ruijie_gate test_ruijie_production_boundary test_ruijie_tenant_discovery_and_auth test_ruijie_stock_integration` | `117` tests evaluated (`109` executed & PASSED, `8` PostgreSQL skipped), `0.708s`, Exit `0` |
| **Full Backend Audited Suite** | `backend\.venv\Scripts\python.exe scratch/run_all_audited_tests.py` | **85 / 85 modules `[PASS]`** (`EVALUATED: 1025`, `EXECUTED: 805`, `PASSED: 805`, `FAILED: 0`, `ERRORED: 0`, `SKIPPED: 220` unconfigured PostgreSQL), Exit `0` |
| **12 Deterministic E2E Acceptance Scenarios** | `backend/scripts/run_e2e_acceptance_scenarios.py` | `12 / 12 PASS` (Scenarios A–L), Exit `0` |
| **Ubuntu 24.04 VPS Dry-Run** | `deploy/scripts/dry_run_ubuntu_vps.py` | `14 / 14 CHECKS PASSED`, Exit `0` |
| **Frontends Unit Suites** | `admin-dashboard`, `public-web`, `whatsapp-bot` `npm run test:unit` | `31/31`, `4/4`, `7/7` PASS, Exit `0` |

---

## 12. Remaining Vendor Blockers (Phase 5 Classification)

| Classification | Item | Detail |
| :--- | :--- | :--- |
| **`CONFIRMED_LOCAL_ISSUE`** / **`FIXED_LOCAL_ISSUE`** | Support-ticket fallback, schema/syntax bugs, precedence | All 6 local issues fixed & unit-tested (see Section 8). |
| **`UNVERIFIED_VENDOR_ISSUE`** | Ruijie HTTP `200` `{"code": 5, "msg": "You do not have permission to perform this operation."}` (`VENDOR_CODE_5_CAUSE_UNVERIFIED`) | Earlier failed call used `"appId"` (wrong casing) + no `?token=`, while official server may also have ungranted Open API permission, region mismatch (`cloud-as` vs another host), or account/Group `8141116` ownership mismatch. Exact vendor cause cannot be proven offline without a permitted live check or vendor response. |
| **`UNVERIFIED_VENDOR_ISSUE`** | Exact requirement on query `?token=` | Ambiguity between manual V2.0.3 example (`?token=...`) and Kyrie's tokenless statement remains open until live vendor test/clarification. |
| **`VENDOR_ACTION_REQUIRED`** | Controlled 1-request OAuth check & Ruijie Support ticket `CS261024-0020` follow-up | Operator must authorize running 1 controlled probe via fixed `audit_ruijie_live_stock.py` (using lowercase `"appid"`, zero ticket `?token=`) and verify App ID activation/group scope `8141116` in Ruijie Cloud Console (`System Settings -> Open API`), escalating to Ruijie Support if `code: 5` persists. |

---

## 13. Final Readiness Verdict

- **Ruijie OAuth Local Implementation:** **VERIFIED_OFFLINE / LOCAL_FIXES_COMPLETE**
- **Live Ruijie Cloud Connection:** **BLOCKED_EXTERNAL (`VENDOR_CODE_5_CAUSE_UNVERIFIED`, Awaiting Operator/Vendor Live Verification)**
- **Commercial Voucher Go-Live Impact:** Zero blocker for **Path A** (Pre-Provisioned Encrypted Ruijie CSV/TSV/JSON Voucher Inventory) — `READY_WITH_VENDOR_BLOCKER` (Local BiConnect stack ready for VPS rollout; live Ruijie Open API telemetry remains disabled/optional).
