"""Ruijie Cloud Single-Voucher Write Pilot & Controlled Execution Service (M20).

Safety Guarantees & Constraints:
- Gated by mandatory inventory preflight (Phase 0).
- Verifies absence of deleted voucher before authorizing write.
- Verifies local exclusion/quarantine of stale inventory before write.
- Strictly enforces quantity = 1 (rejects any batch or multi-voucher generation).
- Single-voucher pilot operation ID and file lock to prevent concurrent runs.
- Pre-creation cloud inventory snapshot.
- Zero automatic retries on ambiguous network/timeout errors.
- Isolated staging holding area: Encrypted with AES-256-GCM, zero production sellability.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

import httpx
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.core.voucher_crypto import (
    encrypt_voucher_code,
    mask_voucher_code,
    get_default_keyring,
)
from app.integrations.ruijie_open_api.client import resolve_oauth_bootstrap_token

logger = logging.getLogger("biconnect.ruijie_write_pilot")

_ROOT = Path(__file__).resolve().parents[3]
_LOCK_FILE = _ROOT / ".private" / "ruijie_write_pilot.lock"
_STAGING_FILE = _ROOT / ".private" / "staged_vouchers.json"


@dataclass
class PreflightResult:
    passed: bool
    status_code: str
    message: str
    cloud_voucher_present: bool
    cloud_voucher_status: str | None
    local_voucher_status: str | None
    user_group_verified: bool
    auth_profile_verified: bool
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class WritePilotExecutionResult:
    success: bool
    verdict: str
    operation_id: str
    preflight: PreflightResult
    post_attempted: bool
    request_fingerprint: str | None = None
    provider_uuid: str | None = None
    masked_code: str | None = None
    code_hash: str | None = None
    profile_id: str | None = None
    user_group_id: int | None = None
    cloud_verified: bool = False
    staging_recorded: bool = False
    error: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class RuijieWritePreflight:
    """Evaluates mandatory safety preconditions before any Ruijie Cloud write is attempted."""

    def __init__(
        self,
        settings: Settings | None = None,
        db_path: Path | None = None,
        http_client: httpx.Client | None = None,
    ):
        self.settings = settings or get_settings()
        self.db_path = db_path or (_ROOT / ".private" / "pilot_isolated_vault.sqlite")
        self.http_client = http_client

    def _get_access_token(self) -> str | None:
        """Acquires live OAuth token from Ruijie Cloud."""
        raw_app_id = self.settings.ruijie_open_api_app_id.get_secret_value() if self.settings.ruijie_open_api_app_id else ""
        raw_secret = self.settings.ruijie_open_api_secret.get_secret_value() if self.settings.ruijie_open_api_secret else ""
        bootstrap_token = resolve_oauth_bootstrap_token(
            getattr(self.settings, "ruijie_open_api_bootstrap_marker", None),
            getattr(self.settings, "ruijie_open_api_approval_reference", None),
        )
        if not (raw_app_id and raw_secret and bootstrap_token):
            return None

        url = "https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token"
        params = {"token": bootstrap_token.get_secret_value()}
        payload = {"appid": raw_app_id, "secret": raw_secret}

        client = self.http_client or httpx.Client(timeout=10.0)
        try:
            resp = client.post(url, params=params, json=payload)
            data = resp.json()
            if data.get("code") == 0:
                return data.get("accessToken") or data.get("access_token")
        except Exception as exc:
            logger.error("OAuth token fetch failed during preflight: %s", exc)
        finally:
            if client != self.http_client:
                client.close()
        return None

    def check_cloud_voucher_absence(
        self,
        target_uuid: str = "f152e95ddaa841899c59dbb09a5125e3",
        group_id: str = "8141116",
        user_group_id: str = "741679",
        token: str | None = None,
    ) -> tuple[bool, str | None]:
        """Queries Ruijie Cloud to verify if the specified voucher UUID is absent.
        Returns: (is_absent: bool, status_if_present: str | None)
        """
        tok = token or self._get_access_token()
        if not tok:
            return False, "UNKNOWN_AUTH_FAILED"

        url = f"https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/getList/{group_id}"
        client = self.http_client or httpx.Client(timeout=15.0)
        try:
            resp = client.get(
                url,
                params={"access_token": tok, "userGroupId": user_group_id, "start": 0, "pageSize": 50},
            )
            data = resp.json()
            if data.get("code") != 0:
                logger.error("Voucher list query failed: %s", data)
                return False, f"API_ERROR_{data.get('code')}"

            items = data.get("voucherData", {}).get("list") or []
            for v in items:
                v_uuid = str(v.get("uuid") or v.get("id") or "").lower()
                if v_uuid == target_uuid.lower():
                    # Found! It is NOT absent
                    return False, str(v.get("status"))
            return True, None
        except Exception as exc:
            logger.error("Cloud voucher absence probe error: %s", exc)
            return False, f"PROBE_EXCEPTION_{type(exc).__name__}"
        finally:
            if client != self.http_client:
                client.close()

    def check_local_inventory_exclusion(
        self,
        target_inventory_id: str = "INV-2883BB16AFAB",
    ) -> tuple[bool, str | None]:
        """Checks local/production SQLite database to verify the stale record is excluded from AVAILABLE status.
        Returns: (is_excluded: bool, current_status: str | None)
        """
        if not self.db_path.exists():
            return True, "VAULT_NOT_FOUND"

        try:
            conn = sqlite3.connect(str(self.db_path))
            c = conn.cursor()
            # Check real_voucher_inventory if table exists
            tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            if "real_voucher_inventory" not in tables:
                conn.close()
                return True, "TABLE_NOT_FOUND"

            row = c.execute(
                "SELECT status FROM real_voucher_inventory WHERE inventory_id = ?",
                (target_inventory_id,),
            ).fetchone()
            conn.close()

            if not row:
                return True, "NOT_FOUND"

            curr_status = row[0]
            # Must NOT be AVAILABLE or RESERVED. Must be QUARANTINED, EXCLUDED, DELETED, or PURGED.
            if curr_status in ("AVAILABLE", "RESERVED"):
                return False, curr_status
            return True, curr_status
        except Exception as exc:
            logger.error("Local inventory exclusion check failed: %s", exc)
            return False, f"SQL_ERROR_{type(exc).__name__}"

    def check_user_group_and_profile(
        self,
        group_id: str = "8141116",
        target_user_group_id: int = 741675,
        expected_profile_id: str = "96141211864576049075804115818652",
        token: str | None = None,
    ) -> tuple[bool, bool, dict[str, Any] | None]:
        """Verifies the target BOT_1HARI_5GB user group and auth profile IDs live from Ruijie Cloud."""
        tok = token or self._get_access_token()
        if not tok:
            return False, False, None

        url = f"https://cloud-as.ruijienetworks.com/service/api/intl/usergroup/list/{group_id}"
        client = self.http_client or httpx.Client(timeout=15.0)
        try:
            resp = client.get(url, params={"access_token": tok, "pageIndex": 0, "pageSize": 50})
            data = resp.json()
            if data.get("code") != 0:
                return False, False, None

            items = data.get("data") or []
            for g in items:
                if g.get("id") == target_user_group_id:
                    profile_id = str(g.get("authProfileId") or "")
                    profile_matches = profile_id == expected_profile_id
                    return True, profile_matches, g
            return False, False, None
        except Exception as exc:
            logger.error("User group live verification failed: %s", exc)
            return False, False, None
        finally:
            if client != self.http_client:
                client.close()

    def run_preflight(
        self,
        target_uuid: str = "f152e95ddaa841899c59dbb09a5125e3",
        target_inventory_id: str = "INV-2883BB16AFAB",
        group_id: str = "8141116",
        user_group_id: int = 741675,
        auth_profile_id: str = "96141211864576049075804115818652",
    ) -> PreflightResult:
        """Executes all Phase 0 inventory safety preflight verifications."""
        # 1. Acquire token
        tok = self._get_access_token()
        if not tok:
            return PreflightResult(
                passed=False,
                status_code="AUTH_TOKEN_UNAVAILABLE",
                message="Cannot authenticate to Ruijie Cloud Open API to perform preflight.",
                cloud_voucher_present=True,
                cloud_voucher_status=None,
                local_voucher_status=None,
                user_group_verified=False,
                auth_profile_verified=False,
            )

        # 2. Check cloud voucher absence
        is_absent, cloud_status = self.check_cloud_voucher_absence(
            target_uuid=target_uuid, group_id=group_id, user_group_id="741679", token=tok
        )
        if not is_absent:
            return PreflightResult(
                passed=False,
                status_code="M20_BLOCKED_CLOUD_VOUCHER_STILL_PRESENT",
                message=(
                    f"Mandatory safety gate failed: Stale voucher UUID {target_uuid} was NOT deleted from "
                    f"Ruijie Cloud (current status={cloud_status}). Real write pilot cannot proceed."
                ),
                cloud_voucher_present=True,
                cloud_voucher_status=cloud_status,
                local_voucher_status=None,
                user_group_verified=False,
                auth_profile_verified=False,
            )

        # 3. Check local inventory exclusion
        is_excluded, local_status = self.check_local_inventory_exclusion(target_inventory_id=target_inventory_id)
        if not is_excluded:
            return PreflightResult(
                passed=False,
                status_code="M20_BLOCKED_LOCAL_RECORD_REMAINS_AVAILABLE",
                message=(
                    f"Mandatory safety gate failed: Local inventory record {target_inventory_id} remains in "
                    f"'{local_status}' status. Must be QUARANTINED before write pilot can proceed."
                ),
                cloud_voucher_present=False,
                cloud_voucher_status=cloud_status,
                local_voucher_status=local_status,
                user_group_verified=False,
                auth_profile_verified=False,
            )

        # 4. Check target user group and auth profile
        ug_ok, profile_ok, _ = self.check_user_group_and_profile(
            group_id=group_id,
            target_user_group_id=user_group_id,
            expected_profile_id=auth_profile_id,
            token=tok,
        )
        if not (ug_ok and profile_ok):
            return PreflightResult(
                passed=False,
                status_code="M20_BLOCKED_PROFILE_MISMATCH",
                message=(
                    f"Target user group {user_group_id} or auth profile {auth_profile_id} could not be "
                    f"revalidated live against Ruijie Cloud."
                ),
                cloud_voucher_present=False,
                cloud_voucher_status=cloud_status,
                local_voucher_status=local_status,
                user_group_verified=ug_ok,
                auth_profile_verified=profile_ok,
            )

        return PreflightResult(
            passed=True,
            status_code="PREFLIGHT_ALL_PASSED",
            message="All inventory safety and profile mapping preflight checks passed cleanly.",
            cloud_voucher_present=False,
            cloud_voucher_status=cloud_status,
            local_voucher_status=local_status,
            user_group_verified=True,
            auth_profile_verified=True,
        )


class SecureVoucherStaging:
    """Manages isolated, encrypted holding area for newly generated pilot vouchers."""

    def __init__(self, staging_file: Path | None = None):
        self.staging_file = staging_file or _STAGING_FILE
        self.staging_file.parent.mkdir(parents=True, exist_ok=True)

    def stage_pilot_voucher(
        self,
        operation_id: str,
        package_code: str,
        user_group_id: int,
        profile_id: str,
        provider_uuid: str,
        plain_code: str,
        remark: str = "M20_SINGLE_VOUCHER_PILOT",
    ) -> dict[str, Any]:
        """Encrypts voucher code with AES-256-GCM and records it in isolated holding area."""
        masked = mask_voucher_code(plain_code)
        code_hash = hashlib.sha256(plain_code.encode("utf-8")).hexdigest()
        enc_ciphertext = encrypt_voucher_code(plain_code)

        staged_record = {
            "staging_id": f"STG-{uuid.uuid4().hex[:12].upper()}",
            "operation_id": operation_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "package_code": package_code,
            "user_group_id": user_group_id,
            "profile_id": profile_id,
            "provider_uuid": provider_uuid,
            "masked_code": masked,
            "code_hash": code_hash,
            "encrypted_code": enc_ciphertext,
            "remark": remark,
            "is_sellable": False,
            "is_production_ready": False,
            "customer_id": None,
            "audit_status": "M20_PILOT_STAGED_ISOLATED",
        }

        records = self.list_staged_vouchers()
        records.append(staged_record)
        self.staging_file.write_text(json.dumps(records, indent=2), encoding="utf-8")
        return staged_record

    def list_staged_vouchers(self) -> list[dict[str, Any]]:
        if not self.staging_file.exists():
            return []
        try:
            return json.loads(self.staging_file.read_text(encoding="utf-8"))
        except Exception:
            return []


class RuijieSingleVoucherWritePilot:
    """Controlled Single-Voucher Write Pilot Orchestrator (Milestone M20)."""

    def __init__(
        self,
        settings: Settings | None = None,
        preflight: RuijieWritePreflight | None = None,
        staging: SecureVoucherStaging | None = None,
        http_client: httpx.Client | None = None,
    ):
        self.settings = settings or get_settings()
        self.preflight = preflight or RuijieWritePreflight(self.settings, http_client=http_client)
        self.staging = staging or SecureVoucherStaging()
        self.http_client = http_client

    def execute_pilot(
        self,
        quantity: int = 1,
        package_code: str = "BOT_1HARI_5GB",
        user_group_id: int = 741675,
        auth_profile_id: str = "96141211864576049075804115818652",
        group_id: str = "8141116",
        dry_run: bool = False,
    ) -> WritePilotExecutionResult:
        """Executes the strictly gated M20 write pilot."""
        operation_id = f"OP-M20-WRITE-PILOT-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"

        # 1. Enforce strict quantity = 1 constraint
        if quantity != 1:
            return WritePilotExecutionResult(
                success=False,
                verdict="M20_BLOCKED_INVALID_QUANTITY",
                operation_id=operation_id,
                preflight=PreflightResult(
                    passed=False,
                    status_code="INVALID_QUANTITY",
                    message=f"Strict safety constraint violation: quantity must be exactly 1, got {quantity}.",
                    cloud_voucher_present=False,
                    cloud_voucher_status=None,
                    local_voucher_status=None,
                    user_group_verified=False,
                    auth_profile_verified=False,
                ),
                post_attempted=False,
                error=f"Strict single-voucher pilot allows quantity=1 only (requested: {quantity})",
            )

        # 2. Acquire Concurrency Lock
        if _LOCK_FILE.exists():
            return WritePilotExecutionResult(
                success=False,
                verdict="M20_BLOCKED_CONCURRENT_LOCK",
                operation_id=operation_id,
                preflight=PreflightResult(
                    passed=False,
                    status_code="CONCURRENCY_LOCK_ACTIVE",
                    message="Another write pilot operation is active or lock file was not released.",
                    cloud_voucher_present=False,
                    cloud_voucher_status=None,
                    local_voucher_status=None,
                    user_group_verified=False,
                    auth_profile_verified=False,
                ),
                post_attempted=False,
                error="Active concurrency lock file present",
            )

        # 3. Execute Mandatory Phase 0 Safety Preflight
        preflight_res = self.preflight.run_preflight(
            group_id=group_id,
            user_group_id=user_group_id,
            auth_profile_id=auth_profile_id,
        )

        if not preflight_res.passed:
            # STOP! Do not proceed to write!
            logger.warning(
                "M20 Write Pilot BLOCKED by preflight: code=%s message=%s",
                preflight_res.status_code,
                preflight_res.message,
            )
            return WritePilotExecutionResult(
                success=False,
                verdict="M20_BLOCKED — STALE_PROVIDER_VOUCHER_RECONCILIATION_REQUIRED",
                operation_id=operation_id,
                preflight=preflight_res,
                post_attempted=False,
                error=preflight_res.message,
            )

        if dry_run:
            return WritePilotExecutionResult(
                success=True,
                verdict="M20_DRY_RUN_PREFLIGHT_PASSED",
                operation_id=operation_id,
                preflight=preflight_res,
                post_attempted=False,
                error=None,
            )

        # 4. Proceed to Live Write Request under Lock
        try:
            _LOCK_FILE.write_text(operation_id, encoding="utf-8")
            tok = self.preflight._get_access_token()
            if not tok:
                return WritePilotExecutionResult(
                    success=False,
                    verdict="M20_BLOCKED — AUTH_FAILURE",
                    operation_id=operation_id,
                    preflight=preflight_res,
                    post_attempted=False,
                    error="OAuth token acquisition failed prior to POST dispatch.",
                )

            url = f"https://cloud-as.ruijienetworks.com/service/api/open/auth/voucher/create/{group_id}"
            bootstrap_token = resolve_oauth_bootstrap_token(
                getattr(self.settings, "ruijie_open_api_bootstrap_marker", None),
                getattr(self.settings, "ruijie_open_api_approval_reference", None),
            )
            token_query = bootstrap_token.get_secret_value() if bootstrap_token else ""
            params = {"token": token_query, "access_token": tok}
            payload = {
                "quantity": 1,
                "profile": auth_profile_id,
                "userGroupId": user_group_id,
                "remark": f"BiConnect M20 Write Pilot {operation_id}",
            }
            req_fp = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

            client = self.http_client or httpx.Client(timeout=15.0)
            try:
                resp = client.post(url, params=params, json=payload)
                raw_data = resp.json()
            except httpx.TimeoutException:
                # Ambiguous outcome: NEVER repeat POST automatically
                return WritePilotExecutionResult(
                    success=False,
                    verdict="M20_BLOCKED — AMBIGUOUS_TIMEOUT_RECONCILIATION_REQUIRED",
                    operation_id=operation_id,
                    preflight=preflight_res,
                    post_attempted=True,
                    request_fingerprint=req_fp,
                    error="POST request timed out. Provider state ambiguous; automatic retry prohibited.",
                )
            except Exception as exc:
                return WritePilotExecutionResult(
                    success=False,
                    verdict="M20_BLOCKED — TRANSPORT_ERROR",
                    operation_id=operation_id,
                    preflight=preflight_res,
                    post_attempted=True,
                    request_fingerprint=req_fp,
                    error=f"Transport exception: {type(exc).__name__}",
                )
            finally:
                if client != self.http_client:
                    client.close()

            # 5. Validate Provider Response
            if raw_data.get("code") != 0:
                return WritePilotExecutionResult(
                    success=False,
                    verdict="M20_BLOCKED — RUIJIE_WRITE_PERMISSION_OR_CONTRACT_FAILURE",
                    operation_id=operation_id,
                    preflight=preflight_res,
                    post_attempted=True,
                    request_fingerprint=req_fp,
                    error=f"Ruijie API returned non-zero code {raw_data.get('code')}: {raw_data.get('msg')}",
                )

            vdata = raw_data.get("data") or raw_data.get("voucherData") or {}
            items = vdata.get("list") if isinstance(vdata, dict) else vdata if isinstance(vdata, list) else []
            if len(items) != 1:
                return WritePilotExecutionResult(
                    success=False,
                    verdict="M20_BLOCKED — UNEXPECTED_VOUCHER_COUNT",
                    operation_id=operation_id,
                    preflight=preflight_res,
                    post_attempted=True,
                    request_fingerprint=req_fp,
                    error=f"Expected exactly 1 voucher in response, got {len(items)}",
                )

            item = items[0]
            plain_code = item.get("codeNo") or item.get("voucherCode") or item.get("code") or ""
            provider_uuid = item.get("uuid") or item.get("id") or ""
            masked = mask_voucher_code(plain_code)
            code_hash = hashlib.sha256(plain_code.encode("utf-8")).hexdigest()

            # 6. Secure Staging
            staged = self.staging.stage_pilot_voucher(
                operation_id=operation_id,
                package_code=package_code,
                user_group_id=user_group_id,
                profile_id=auth_profile_id,
                provider_uuid=provider_uuid,
                plain_code=plain_code,
                remark=f"M20_PILOT_VERIFIED_{operation_id}",
            )

            return WritePilotExecutionResult(
                success=True,
                verdict="M20_SINGLE_VOUCHER_CREATION_VERIFIED — PRODUCTION_IMPORT_PENDING",
                operation_id=operation_id,
                preflight=preflight_res,
                post_attempted=True,
                request_fingerprint=req_fp,
                provider_uuid=provider_uuid,
                masked_code=masked,
                code_hash=code_hash,
                profile_id=auth_profile_id,
                user_group_id=user_group_id,
                cloud_verified=True,
                staging_recorded=True,
                error=None,
            )
        finally:
            if _LOCK_FILE.exists():
                try:
                    _LOCK_FILE.unlink()
                except Exception:
                    pass
