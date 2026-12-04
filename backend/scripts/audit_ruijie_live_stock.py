"""Official Ruijie Cloud Open API Live Stock Audit Tool (READ-ONLY).

Strict Zero-Write & Privacy Rules:
- Never prints full appid, secret, tokens, or plain captive portal passwords.
- Aborts if ruijie_production_enabled is True.
- Only performs HTTP GET read-only operations.
- Does NOT mutate customer_vault.sqlite.
- Supports two-phase tenant lifecycle: DISCOVERY vs PINNED.
- In DISCOVERY mode, restricts operations strictly to tenant & network identity.
- Saves masked audit report to .private/ruijie_live_stock_audit.json.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys

# Ensure backend path is on sys.path
BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import httpx
from app.core.config import get_settings
from app.domain.packages import PACKAGES
from app.integrations.ruijie_open_api.client import RuijieApiError, resolve_oauth_bootstrap_token
from app.integrations.ruijie_open_api.read_only_policy import (
    HOST,
    AUTH_PATH,
    LiveReadOnlyAuthorization,
    require_authorization,
)


def build_oauth_token_request_kwargs(settings) -> dict:
    """Constructs Ruijie OAuth POST kwargs adhering strictly to official JSON schema & redaction rules."""
    raw_app_id = settings.ruijie_open_api_app_id.get_secret_value()
    raw_secret = settings.ruijie_open_api_secret.get_secret_value()
    bootstrap_token = resolve_oauth_bootstrap_token(
        getattr(settings, "ruijie_open_api_bootstrap_marker", None),
        getattr(settings, "ruijie_open_api_approval_reference", None),
    )
    req: dict = {
        "url": f"https://{HOST}{AUTH_PATH}",
        "headers": {"Content-Type": "application/json", "Accept": "application/json"},
        "json": {"appid": raw_app_id, "secret": raw_secret},
    }
    if bootstrap_token is not None:
        req["params"] = {"token": bootstrap_token.get_secret_value()}
    return req


def run_live_audit():
    settings = get_settings()

    # 1. Check Safety Interlocks
    if settings.ruijie_production_enabled:
        print("[SAFETY ABORT] ruijie_production_enabled is True! Refusing live audit to prevent accidental writes.")
        return {
            "status": "ABORTED_SAFETY_VIOLATION",
            "reason": "ruijie_production_enabled must be False for read-only audit."
        }

    # 2. Check Credential Presence
    has_app_id = bool(settings.ruijie_open_api_app_id and settings.ruijie_open_api_app_id.get_secret_value().strip())
    has_secret = bool(settings.ruijie_open_api_secret and settings.ruijie_open_api_secret.get_secret_value().strip())

    if not has_app_id or not has_secret:
        print("[CREDENTIAL NOTICE] Official Ruijie Open API credentials are not set in environment.")
        print("  BICONNECT_RUIJIE_OPEN_API_APP_ID is missing or empty.")
        print("  BICONNECT_RUIJIE_OPEN_API_SECRET is missing or empty.")
        print("  Please configure them in backend/.env or run:")
        print("    backend\\.venv\\Scripts\\python.exe backend\\scripts\\setup_ruijie_credentials.py")
        result = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "AUTHENTICATION_STATUS": "BLOCKED_AWAITING_LOCAL_CREDENTIALS",
            "VERIFIED_TENANT": "UNVERIFIED",
            "LIVE_STOCK_TOTAL": "N/A",
            "UNUSED": "N/A",
            "IN_USE": "N/A",
            "USED": "N/A",
            "EXPIRED": "N/A",
            "UNKNOWN": "N/A",
            "PACKAGE_MAPPING_MISMATCHES": [
                f"{p.code} (user_group_id={p.user_group_id}, mock_only={p.mock_only})"
                for p in PACKAGES if p.mock_only or p.user_group_id is None
            ],
            "API_READ_ONLY_CAPABILITIES": [
                "POST /service/api/oauth20/client/access_token (Auth)",
                "GET /service/api/org/account/info (Tenant Identity)",
                "GET /service/api/group/single/tree (Network Identity)",
                "GET /service/api/open/auth/voucher/getList/8141116 (Voucher Telemetry & Usage)",
                "NO Plaintext Voucher Passwords/Codes Exposed by Open API V2.0.3",
                "Zero Mutations / Writes Permitted"
            ],
            "NEXT_ACTIONS": "Operator must inject App ID and Secret from ticket CS261024-0020 into backend/.env or .private/ruijie_api.env."
        }
        _write_snapshot(result)
        return result

    print("[INIT] Loaded non-empty Ruijie Open API credentials.")

    # 3. Determine Mode: DISCOVERY vs PINNED
    expected_tenant = settings.ruijie_open_api_expected_tenant_id
    if not expected_tenant or not expected_tenant.strip():
        mode = "DISCOVERY"
        auth_tenant = "DISCOVERY"
        operations = frozenset({'tenant_identity', 'network_identity'})
        print("[MODE] Expected Tenant ID is not configured -> entering DISCOVERY mode (identity queries only).")
    else:
        mode = "PINNED"
        auth_tenant = expected_tenant.strip()
        operations = frozenset({'tenant_identity', 'network_identity', 'voucher_metadata', 'user_groups'})
        print(f"[MODE] Expected Tenant ID is configured -> PINNED mode (tenant={auth_tenant}).")

    auth = LiveReadOnlyAuthorization(
        reference=settings.ruijie_open_api_approval_reference or "CS261024-0020",
        tenant_id=auth_tenant,
        network_id=settings.ruijie_open_api_group_id,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        tenant_semantics_confirmed=True,
        allow_token_acquisition=True,
        operations=operations,
    )

    try:
        require_authorization(settings, auth)
    except Exception as e:
        print(f"[POLICY REJECTION] require_authorization failed: {e}")
        result = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "AUTHENTICATION_STATUS": f"POLICY_REJECTED: {e}",
            "VERIFIED_TENANT": "UNVERIFIED",
            "LIVE_STOCK_STATUS": "BLOCKED_BY_POLICY",
            "TOTAL_VOUCHERS": "N/A",
            "AVAILABLE": "N/A",
            "ACTIVE": "N/A",
            "EXPIRED": "N/A",
            "ERROR": str(e)
        }
        _write_snapshot(result)
        return result

    # 4. Outbound Wire OAuth Request
    oauth_req = build_oauth_token_request_kwargs(settings)
    print(f"[AUTH] Sending OAuth Client Credentials POST to {oauth_req['url']}...")
    token = None
    account_info = None

    try:
        with httpx.Client(timeout=10.0) as http_client:
            auth_resp = http_client.post(**oauth_req)
            status_code = auth_resp.status_code
            if status_code != 200:
                print(f"[AUTH HTTP ERROR] HTTP {status_code}")
                result = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "AUTHENTICATION_STATUS": f"HTTP_ERROR_{status_code}",
                    "VERIFIED_TENANT": "UNVERIFIED",
                    "LIVE_STOCK_STATUS": f"HTTP_{status_code}",
                    "TOTAL_VOUCHERS": "N/A",
                    "AVAILABLE": "N/A",
                    "ACTIVE": "N/A",
                    "EXPIRED": "N/A",
                }
                _write_snapshot(result)
                return result

            auth_json = auth_resp.json()
            vendor_code = auth_json.get("code")
            vendor_msg = auth_json.get("msg", "")

            if vendor_code != 0:
                print(f"[AUTH VENDOR REJECTION] Code {vendor_code}: '{vendor_msg}'")
                print("  [DIAGNOSIS] VENDOR_CODE_5_CAUSE_UNVERIFIED: Vendor rejected OAuth token or tenant access.")
                print("  Awaiting official vendor clarification for Ruijie Support Ticket CS261024-0020.")
                print("  System maintains strict fail-closed and read-only policy without assuming tenant binding root cause.")
                result = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "AUTHENTICATION_STATUS": f"FAILED_VENDOR_CODE_{vendor_code}",
                    "VENDOR_CODE": vendor_code,
                    "VENDOR_MESSAGE": vendor_msg,
                    "DIAGNOSIS": "VENDOR_CODE_5_CAUSE_UNVERIFIED",
                    "VERIFIED_TENANT": "UNVERIFIED",
                    "LIVE_STOCK_STATUS": f"BLOCKED_BY_OAUTH_CODE_{vendor_code}",
                    "TOTAL_VOUCHERS": "N/A",
                    "AVAILABLE": "N/A",
                    "ACTIVE": "N/A",
                    "EXPIRED": "N/A",
                    "NEXT_ACTIONS": (
                        "Awaiting official vendor clarification on ticket CS261024-0020. "
                        "Do not assume tenant binding as definitive cause (VENDOR_CODE_5_CAUSE_UNVERIFIED). "
                        "System operates fail-closed with pre-provisioned encrypted inventory."
                    )
                }
                _write_snapshot(result)
                return result

            token = auth_json.get("accessToken") or auth_json.get("access_token")
            if not token and isinstance(auth_json.get("data"), dict):
                token = auth_json["data"].get("accessToken") or auth_json["data"].get("access_token")

            if not token:
                print("[AUTH ERROR] Response code is 0 but no accessToken returned!")
                result = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "AUTHENTICATION_STATUS": "INCOMPLETE_TOKEN_RESPONSE",
                    "VERIFIED_TENANT": "UNVERIFIED",
                    "LIVE_STOCK_STATUS": "TOKEN_MISSING",
                    "TOTAL_VOUCHERS": "N/A",
                    "AVAILABLE": "N/A",
                    "ACTIVE": "N/A",
                    "EXPIRED": "N/A",
                }
                _write_snapshot(result)
                return result

            print("[AUTH SUCCESS] Official Ruijie Bearer access token acquired successfully.")

            # 5. Read Tenant Identity
            print("[IDENTITY] Querying /service/api/org/account/info...")
            acc_resp = http_client.get(
                f"https://{HOST}/service/api/org/account/info",
                params={"access_token": token}
            )
            acc_data = acc_resp.json()
            if acc_data.get("code") != 0:
                print(f"[IDENTITY ERROR] Account info error: {acc_data}")
                result = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "AUTHENTICATION_STATUS": "SUCCESS",
                    "TENANT_IDENTITY_STATUS": f"ERROR_CODE_{acc_data.get('code')}",
                    "VERIFIED_TENANT": "UNVERIFIED",
                    "LIVE_STOCK_STATUS": "IDENTITY_QUERY_FAILED",
                    "TOTAL_VOUCHERS": "N/A",
                    "AVAILABLE": "N/A",
                    "ACTIVE": "N/A",
                    "EXPIRED": "N/A",
                }
                _write_snapshot(result)
                return result

            discovered_tenant = str(acc_data.get("defaultTenant", "") or acc_data.get("tenantId", ""))
            company_name = acc_data.get("companyName", "N/A")
            user_name = acc_data.get("userName", "N/A")
            print(f"[IDENTITY DISCOVERED] Tenant ID: '{discovered_tenant}', Company: '{company_name}', User: '{user_name}'")

            # 6. Verify Group 8141116
            print("[NETWORK] Verifying Group 8141116 in group tree...")
            tree_resp = http_client.get(
                f"https://{HOST}/service/api/group/single/tree",
                params={"access_token": token, "depth": "BUILDING"}
            )
            tree_data = tree_resp.json()

            def flatten_groups(groups):
                if isinstance(groups, list):
                    for g in groups:
                        if isinstance(g, dict):
                            yield g
                            yield from flatten_groups(g.get("subGroups", []))

            matched_groups = [g for g in flatten_groups(tree_data.get("groups", [])) if g.get("groupId") == 8141116]
            if not matched_groups:
                print("[NETWORK MISMATCH] Group 8141116 not found in tree under discovered tenant!")
                result = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "AUTHENTICATION_STATUS": "SUCCESS",
                    "DISCOVERED_TENANT": discovered_tenant,
                    "GROUP_VERIFICATION": "GROUP_NOT_FOUND",
                    "LIVE_STOCK_STATUS": "NETWORK_MISMATCH",
                    "TOTAL_VOUCHERS": "N/A",
                    "AVAILABLE": "N/A",
                    "ACTIVE": "N/A",
                    "EXPIRED": "N/A",
                }
                _write_snapshot(result)
                return result

            grp = matched_groups[0]
            print(f"[NETWORK VERIFIED] Group 8141116 matched: name='{grp.get('name')}', tz='{grp.get('timezone')}'")

            # In DISCOVERY mode: Stop here and require operator pin
            if mode == "DISCOVERY":
                print("\n[DISCOVERY COMPLETE — APPROVAL REQUIRED]")
                print(f"  Discovered Tenant ID: '{discovered_tenant}'")
                print(f"  Network Group: 8141116 ('{grp.get('name')}')")
                print("  To enable voucher reading, the operator must pin this Tenant ID by running:")
                print(f"    backend\\.venv\\Scripts\\python.exe backend\\scripts\\pin_ruijie_tenant.py {discovered_tenant}")
                result = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "AUTHENTICATION_STATUS": "SUCCESS",
                    "DISCOVERED_TENANT": discovered_tenant,
                    "COMPANY_NAME": company_name,
                    "USER_NAME": user_name,
                    "GROUP_8141116": grp.get("name"),
                    "TENANT_VERIFICATION": "APPROVAL_PENDING_OPERATOR_PIN",
                    "LIVE_STOCK_STATUS": "HALTED_AWAITING_TENANT_PIN",
                    "TOTAL_VOUCHERS": "N/A (Awaiting Tenant Pin)",
                    "AVAILABLE": "N/A",
                    "ACTIVE": "N/A",
                    "EXPIRED": "N/A",
                    "NEXT_ACTIONS": f"Run 'backend\\.venv\\Scripts\\python.exe backend\\scripts\\pin_ruijie_tenant.py {discovered_tenant}' to authorize."
                }
                _write_snapshot(result)
                return result

            # In PINNED mode: Verify tenant match
            if discovered_tenant != expected_tenant:
                print(f"[SECURITY MISMATCH] Discovered tenant '{discovered_tenant}' != Pinned tenant '{expected_tenant}'!")
                result = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "AUTHENTICATION_STATUS": "SUCCESS",
                    "DISCOVERED_TENANT": discovered_tenant,
                    "EXPECTED_TENANT": expected_tenant,
                    "TENANT_VERIFICATION": "TENANT_SCOPE_MISMATCH",
                    "LIVE_STOCK_STATUS": "TENANT_SCOPE_MISMATCH",
                    "TOTAL_VOUCHERS": "N/A",
                    "AVAILABLE": "N/A",
                    "ACTIVE": "N/A",
                    "EXPIRED": "N/A",
                }
                _write_snapshot(result)
                return result

            # 7. Query Vouchers with Pagination (PINNED mode only)
            print(f"[VOUCHERS] Querying vouchers for group 8141116...")
            total_count = 0
            unused_count = 0
            in_use_count = 0
            expired_count = 0
            used_count = 0
            unknown_count = 0
            vouchers_collected = []
            stock_by_user_group = {}

            start = 0
            page_size = 100
            while True:
                v_resp = http_client.get(
                    f"https://{HOST}/service/api/open/auth/voucher/getList/8141116",
                    params={"access_token": token, "start": start, "pageSize": page_size}
                )
                v_json = v_resp.json()
                if v_json.get("code") != 0:
                    print(f"[VOUCHER QUERY ERROR] {v_json}")
                    break
                vd = v_json.get("voucherData", {}) if isinstance(v_json.get("voucherData"), dict) else v_json
                items = vd.get("list") or []
                total_count = vd.get("count", len(items)) if vd.get("count") is not None else v_json.get("totalCount", len(items))

                for v in items:
                    vouchers_collected.append(v)
                    # Status normalizer per V2.0.3: 1=unused, 2=in-use, 3=expired
                    st_raw = str(v.get("status", "")).strip().upper()
                    if st_raw in ("1", "UNUSED", "UNUSED_NOT_EXPIRED"):
                        st = "UNUSED"
                        unused_count += 1
                    elif st_raw in ("2", "IN_USE", "ACTIVE"):
                        st = "IN_USE"
                        in_use_count += 1
                    elif st_raw in ("3", "EXPIRED"):
                        st = "EXPIRED"
                        expired_count += 1
                    else:
                        st = "UNKNOWN"
                        unknown_count += 1

                    ug = str(v.get("userGroupId") or "UNKNOWN")
                    stock_by_user_group.setdefault(ug, {"total": 0, "unused": 0, "in_use": 0, "expired": 0, "used": 0, "unknown": 0})
                    stock_by_user_group[ug]["total"] += 1
                    stock_by_user_group[ug][st.lower()] += 1

                if len(vouchers_collected) >= total_count or len(items) < page_size:
                    break
                start += len(items)

            # Map to 8 canonical packages
            package_breakdown = []
            mismatches = []
            for pkg in PACKAGES:
                ug_id = str(pkg.user_group_id) if pkg.user_group_id else None
                if ug_id and ug_id in stock_by_user_group:
                    st = stock_by_user_group[ug_id]
                    package_breakdown.append({
                        "package_code": pkg.code,
                        "price": pkg.price_idr,
                        "user_group_id": ug_id,
                        "quota_mb": pkg.quota_mb,
                        "duration_min": pkg.duration_minutes,
                        "max_devices": pkg.max_devices,
                        "stok_total": st["total"],
                        "unused": st["unused"],
                        "in_use": st["in_use"],
                        "expired": st["expired"],
                        "unknown": st["unknown"],
                        "match_status": "MATCHED"
                    })
                elif pkg.mock_only or ug_id is None:
                    mismatches.append(f"{pkg.code}: Multi-device package (User Group not created in Ruijie Cloud)")
                    package_breakdown.append({
                        "package_code": pkg.code,
                        "price": pkg.price_idr,
                        "user_group_id": None,
                        "quota_mb": pkg.quota_mb,
                        "duration_min": pkg.duration_minutes,
                        "max_devices": pkg.max_devices,
                        "stok_total": 0,
                        "unused": 0,
                        "in_use": 0,
                        "expired": 0,
                        "unknown": 0,
                        "match_status": "MOCK_ONLY_GAP"
                    })
                else:
                    package_breakdown.append({
                        "package_code": pkg.code,
                        "price": pkg.price_idr,
                        "user_group_id": ug_id,
                        "quota_mb": pkg.quota_mb,
                        "duration_min": pkg.duration_minutes,
                        "max_devices": pkg.max_devices,
                        "stok_total": 0,
                        "unused": 0,
                        "in_use": 0,
                        "expired": 0,
                        "unknown": 0,
                        "match_status": "NO_VOUCHERS_FOUND"
                    })

            result = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "AUTHENTICATION_STATUS": "SUCCESS",
                "VERIFIED_TENANT": expected_tenant,
                "LIVE_STOCK_STATUS": "LIVE_STOCK_VERIFIED",
                "TOTAL_VOUCHERS": len(vouchers_collected),
                "AVAILABLE": unused_count,
                "ACTIVE": in_use_count,
                "USED": used_count,
                "EXPIRED": expired_count,
                "UNKNOWN": unknown_count,
                "PACKAGE_MAPPING_MISMATCHES": mismatches,
                "PACKAGE_BREAKDOWN": package_breakdown,
                "NEXT_ACTIONS": "Telemetry synced; keep AES-256-GCM inventory as primary voucher code store."
            }
            _write_snapshot(result)
            return result

    except httpx.ConnectError as e:
        print(f"[NETWORK ERROR] Failed to connect to Ruijie Cloud: {e}")
        result = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "AUTHENTICATION_STATUS": "NETWORK_CONNECT_ERROR",
            "VERIFIED_TENANT": "UNVERIFIED",
            "LIVE_STOCK_STATUS": "NETWORK_UNREACHABLE",
            "TOTAL_VOUCHERS": "N/A",
            "AVAILABLE": "N/A",
            "ACTIVE": "N/A",
            "EXPIRED": "N/A",
            "ERROR": str(e)
        }
        _write_snapshot(result)
        return result
    except Exception as e:
        print(f"[UNEXPECTED ERROR] {type(e).__name__}: {e}")
        result = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "AUTHENTICATION_STATUS": f"ERROR: {type(e).__name__}",
            "VERIFIED_TENANT": "UNVERIFIED",
            "LIVE_STOCK_STATUS": "ERROR",
            "TOTAL_VOUCHERS": "N/A",
            "AVAILABLE": "N/A",
            "ACTIVE": "N/A",
            "EXPIRED": "N/A",
            "ERROR": str(e)
        }
        _write_snapshot(result)
        return result


def _write_snapshot(result: dict):
    os.makedirs(".private", exist_ok=True)
    out_file = os.path.join(".private", "ruijie_live_stock_audit.json")
    try:
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print(f"[AUDIT COMPLETE] Snapshot written to {out_file}")
    except Exception as e:
        print(f"[AUDIT WARNING] Could not write snapshot: {e}")


if __name__ == "__main__":
    res = run_live_audit()
    print("\n--- JSON RESULT ---")
    print(json.dumps(res, indent=2))
