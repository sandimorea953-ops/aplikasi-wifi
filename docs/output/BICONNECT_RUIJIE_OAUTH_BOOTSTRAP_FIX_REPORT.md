# BICONNECT — RUIJIE OAUTH BOOTSTRAP TOKEN & SCHEMA FIX REPORT

**Document Purpose:** Detailed technical analysis of the `bootstrap_marker` (`CS261024-0020`) defect, the `"appId"` vs `"appid"` script mismatch, and the hardened dual-contract solution.  
**Verification Ref:** [`BICONNECT_RUIJIE_OAUTH_VERIFICATION.md`](file:///C:/Users/CYBORG/BiConnect/docs/output/BICONNECT_RUIJIE_OAUTH_VERIFICATION.md)

---

## 1. Root Cause Timeline & Evidence

1. **Historical Design (`client.py` baseline):** Ruijie Open API Reference Manual V2.0.3 (Section `2.1.1`) documented `POST /service/api/oauth20/client/access_token?token=<static_doc_token>` with JSON body `{"appid": "...", "secret": "..."}`. Early integration (`Milestone 13`) modeled `?token=` via `bootstrap_marker: SecretStr`.
2. **Defective Fallback Introduction:** Uncommitted edits to `client.py` added:
   ```python
   if bootstrap_marker is None or not bootstrap_marker.get_secret_value():
       bootstrap_marker = SecretStr('CS261024-0020')
   ```
   while `backend/scripts/setup_ruijie_credentials.py` set `CS261024-0020` as the interactive default for `BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER`.
3. **Why This Was Wrong:** `CS261024-0020` is BiConnect's **Ruijie Support ticket ID**, NOT a protocol authentication token or documented handshake string. Injecting it into `?token=CS261024-0020` risked confusing support references with credentials and broke tokenless requests requested by Ruijie Support ("Kyrie").
4. **Confounding Script Defect (`audit_ruijie_live_stock.py`):** Separately, `audit_ruijie_live_stock.py` bypassed `RuijieTokenManager` / `AuthenticationHttpTransport`, used camelCase `"appId"` instead of `"appid"`, leaked credential character lengths to stdout, and carried a duplicate dictionary closing brace (`SyntaxError`).

---

## 2. Clean Contract Resolution Implemented

Because live vendor testing was excluded from this offline engineering pass, the code separates **verified specification** from **unverified vendor `?token=` ambiguity** without hardcoding fake/doc tokens or mutating `.private/ruijie_api.env`:

| Component | Before | After | Exact Location |
| :--- | :--- | :--- | :--- |
| **Ticket Detection & Sanitizer** | Not present | Added `is_support_ticket_reference()` (`^CS\d{6}-\d{3,}$` or matching `approval_reference`) and `resolve_oauth_bootstrap_token()` | [`client.py:10-33`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/client.py#L10-L33) |
| **Token Manager Query Params** | Forced `'CS261024-0020'` fallback; passed `retry=True` | Never injects ticket IDs; omits `?token=` (`params=None`) by default or when ticket ref detected; `retry=False` on auth `POST`; extracts `expiresIn`/`expires_in` safely | [`client.py:110-138`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/client.py#L110-L138) |
| **Policy Precheck** | `require_authorization` failed without `bootstrap_marker` | Only valid `app_id` and `secret` are mandatory | [`read_only_policy.py:51-55`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/read_only_policy.py#L51-L55) |
| **Auth Transport Gate** | `AUTH_PARAMETER_MISSING` whenever `?token=` absent; crashed on `None` in `LIVE` mode; stripped `access_token` / `expiresIn` | Tokenless allowed cleanly when no non-ticket marker is set; rejects unexpected/mismatched `?token=` (`AUTH_PARAMETER_MISMATCH`); forwards normalized token + `expiresIn` + `vendor_code` | [`http_transport.py:111-189`](file:///C:/Users/CYBORG/BiConnect/backend/app/integrations/ruijie_open_api/http_transport.py#L111-L189) |
| **Audit Script Builder** | `SyntaxError`, camelCase `"appId"`, printed secret lengths | Clean syntax, no lengths printed, `build_oauth_token_request_kwargs` emits lowercase `"appid"` & headers without `CS261024-0020` | [`audit_ruijie_live_stock.py:35-50`](file:///C:/Users/CYBORG/BiConnect/backend/scripts/audit_ruijie_live_stock.py#L35-L50) |
| **Interactive Env Setup** | Defaulted prompt to `'CS261024-0020'` | Leaves `BICONNECT_RUIJIE_OPEN_API_BOOTSTRAP_MARKER` empty/omitted unless operator provides a genuine protocol handshake token | [`setup_ruijie_credentials.py:38-64`](file:///C:/Users/CYBORG/BiConnect/backend/scripts/setup_ruijie_credentials.py#L38-L64) |
| **Settings Tuple Precedence** | `.private/ruijie_api.env` had lowest file precedence (index 0) | `.private/ruijie_api.env` placed last in `env_file` tuple (highest `.env`-file precedence) | [`config.py:10-20`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/config.py#L10-L20) |

---

## 3. Verification Matrix

All invariants proven in [`backend/tests/test_ruijie_oauth_hardening.py`](file:///C:/Users/CYBORG/BiConnect/backend/tests/test_ruijie_oauth_hardening.py) (`8/8 PASS`) and full Ruijie suite (`117` tests evaluated, `109` passed, `8` PostgreSQL skipped):
- Ticket string `CS261024-0020` is **never** sent on `POST /service/api/oauth20/client/access_token`, even when present in `.private/ruijie_api.env` (without modifying `.private/ruijie_api.env`).
- Explicit non-ticket handshake tokens (`SecretStr('doc-handshake-token')`) continue to pass `?token=...` with constant-time validation.
- Undocumented query params (`?extra=1`), mismatched `?token=WRONG-MARKER`, missing/empty credentials, and non-zero vendor `code` responses fail closed with zero retry storms and zero secret leakage.
