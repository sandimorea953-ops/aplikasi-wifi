"""BiConnect M32.2 — Read-Only Official WhatsApp Channel Readiness Checker.

Evaluates both local fail-closed configuration invariants and optional read-only
provider probes (Meta Graph API GET + API.CO.ID GET) without ever leaking secrets,
mutating state, or sending live WhatsApp messages.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
from typing import Any, Mapping
from urllib.parse import urlsplit

import httpx

from app.core.config import (
    APPROVED_TEST_CUSTOMER_E164,
    BOT_NUMBER_E164,
    REVOKED_TEST_CUSTOMERS_E164,
    Settings,
)


PRODUCTION_API_CO_ID_WEBHOOK_URL = "https://api.biconnect.click/webhooks/api-co-id/native"


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _validate_staging_webhook_url(url: str | None) -> tuple[bool, str]:
    if not url or not url.strip():
        return False, "MISSING"
    clean = url.strip()
    if clean.rstrip("/") == PRODUCTION_API_CO_ID_WEBHOOK_URL.rstrip("/"):
        return False, "CONFLICTS_WITH_PRODUCTION"
    parsed = urlsplit(clean)
    if parsed.scheme != "https" or not parsed.netloc:
        return False, "HTTPS_REQUIRED"
    if parsed.hostname in ("localhost", "127.0.0.1", "::1"):
        return False, "LOOPBACK_NOT_ROUTABLE"
    return True, "CONFIGURED"


def probe_meta_readonly(settings: Settings, *, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    """Performs a strictly read-only Meta Graph API phone lookup."""
    phone_id = (settings.meta_phone_number_id or "").strip()
    token = settings.meta_access_token.get_secret_value().strip() if settings.meta_access_token else ""
    version = (settings.meta_graph_api_version or "v18.0").strip()
    if not phone_id or not token:
        return {
            "checked": False,
            "token_status": "NOT_VERIFIED",
            "waba_status": "NOT_VERIFIED",
            "phone_status": "NOT_VERIFIED",
            "reason": "META_CREDENTIALS_MISSING",
        }
    if settings.environment == "test" and transport is None:
        return {
            "checked": False,
            "token_status": "NOT_VERIFIED",
            "waba_status": "NOT_VERIFIED",
            "phone_status": "NOT_VERIFIED",
            "reason": "TEST_MODE_NO_LIVE_NETWORK",
        }

    url = f"https://graph.facebook.com/{version}/{phone_id}"
    try:
        with httpx.Client(timeout=6.0, transport=transport, follow_redirects=False, trust_env=False) as client:
            resp = client.get(
                url,
                params={"fields": "id,display_phone_number,verified_name,quality_rating"},
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as exc:
        return {
            "checked": True,
            "http_status": None,
            "token_status": "NOT_VERIFIED",
            "waba_status": "NOT_VERIFIED",
            "phone_status": "NOT_VERIFIED",
            "error": type(exc).__name__,
        }

    if resp.status_code == 200:
        data = resp.json() if resp.content else {}
        display_digits = _digits(data.get("display_phone_number"))
        phone_matches_bot = display_digits == BOT_NUMBER_E164
        return {
            "checked": True,
            "http_status": 200,
            "token_status": "VERIFIED",
            "waba_status": "NOT_VERIFIED",  # Separate WABA restriction check still required
            "phone_status": "VERIFIED" if phone_matches_bot else "NOT_VERIFIED",
            "display_phone_masked": ("***" + display_digits[-4:]) if len(display_digits) >= 4 else "UNKNOWN",
            "quality_rating": data.get("quality_rating"),
        }

    err = (resp.json().get("error") or {}) if resp.headers.get("content-type", "").startswith("application/json") else {}
    code = err.get("code")
    if resp.status_code == 401 or code == 190:
        return {
            "checked": True,
            "http_status": resp.status_code,
            "error_code": code,
            "token_status": "EXPIRED_OR_INVALID",
            "waba_status": "NOT_VERIFIED",
            "phone_status": "NOT_VERIFIED",
        }
    return {
        "checked": True,
        "http_status": resp.status_code,
        "error_code": code,
        "token_status": "NOT_VERIFIED",
        "waba_status": "NOT_VERIFIED",
        "phone_status": "NOT_VERIFIED",
    }


def probe_api_co_id_readonly(settings: Settings, *, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    """Performs strictly read-only GET probes against API.CO.ID phone-numbers and webhooks."""
    api_key = settings.api_co_id_api_key.get_secret_value().strip() if settings.api_co_id_api_key else ""
    if not api_key:
        return {
            "checked": False,
            "license_status": "NOT_VERIFIED",
            "device_status": "NOT_VERIFIED",
            "reason": "API_CO_ID_KEY_MISSING",
        }
    if settings.environment == "test" and transport is None:
        return {
            "checked": False,
            "license_status": "NOT_VERIFIED",
            "device_status": "NOT_VERIFIED",
            "reason": "TEST_MODE_NO_LIVE_NETWORK",
        }

    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        with httpx.Client(timeout=8.0, transport=transport, follow_redirects=False, trust_env=False) as client:
            p_resp = client.get("https://chat.api.co.id/api/v1/public/phone-numbers", headers=headers)
            w_resp = client.get("https://chat.api.co.id/api/v1/public/webhooks", headers=headers)
    except httpx.HTTPError as exc:
        return {
            "checked": True,
            "license_status": "NOT_VERIFIED",
            "device_status": "NOT_VERIFIED",
            "error": type(exc).__name__,
        }

    if p_resp.status_code != 200:
        return {
            "checked": True,
            "phone_http": p_resp.status_code,
            "license_status": "NOT_VERIFIED",
            "device_status": "NOT_VERIFIED",
        }

    devices = p_resp.json().get("data") or []
    target_id = (settings.api_co_id_phone_number_id or "").strip()
    dev = next((d for d in devices if d.get("id") == target_id), None) or (devices[0] if devices else None)
    if not dev:
        return {
            "checked": True,
            "phone_http": 200,
            "license_status": "NOT_VERIFIED",
            "device_status": "NOT_VERIFIED",
            "reason": "DEVICE_NOT_FOUND",
        }

    license_obj = dev.get("license") or {}
    raw_lic_status = str(license_obj.get("status") or "UNKNOWN").upper()
    conn_status = str(dev.get("connection_status") or "unknown").lower()
    display_digits = _digits(dev.get("display_phone_number"))
    device_ok = conn_status == "connected" and display_digits == BOT_NUMBER_E164

    webhooks = (w_resp.json().get("data") or []) if w_resp.status_code == 200 else []
    active_urls = [str(w.get("url") or "") for w in webhooks if str(w.get("status") or "").lower() == "active"]

    return {
        "checked": True,
        "phone_http": 200,
        "webhooks_http": w_resp.status_code,
        "device_id": dev.get("id"),
        "waba_id": dev.get("waba_id"),
        "meta_phone_number_id": dev.get("phone_number_id"),
        "connection_status": conn_status,
        "device_status": "VERIFIED" if device_ok else "NOT_VERIFIED",
        "license_status": "VERIFIED" if raw_lic_status == "ACTIVE" else f"BLOCKED_{raw_lic_status}",
        "license_end_date": license_obj.get("end_date"),
        "license_grace_ends_at": license_obj.get("grace_ends_at"),
        "quality_rating": dev.get("quality_rating"),
        "active_webhook_urls": active_urls,
        "production_webhook_only": (
            len(active_urls) > 0 and all(u.rstrip("/") == PRODUCTION_API_CO_ID_WEBHOOK_URL for u in active_urls)
        ),
    }


def evaluate_official_channel_readiness(
    settings: Settings,
    *,
    env_mapping: Mapping[str, str] | None = None,
    stop_file_path: Path | None = None,
    probe_external: bool = False,
    meta_transport: httpx.BaseTransport | None = None,
    api_co_id_transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Evaluates fail-closed safety and real official-channel live send readiness."""
    root_dir = Path(__file__).resolve().parents[3]
    stop_path = stop_file_path or (
        Path(settings.api_co_id_pilot_stop_file)
        if settings.api_co_id_pilot_stop_file
        else root_dir / ".private" / "api-co-id-pilot.stop"
    )
    emergency_stop_file_present = stop_path.is_file()
    effective_stop = bool(settings.stop_sale_enabled) or emergency_stop_file_present

    safety_ok, safety_issues = settings.validate_safe_staging_posture(
        env_mapping=env_mapping,
        require_explicit_env=(settings.environment in ("staging", "production")),
    )

    # Customer allowlist validation for corrected role model
    api_recipient_digits = _digits(
        settings.api_co_id_test_recipient.get_secret_value() if settings.api_co_id_test_recipient else ""
    )
    meta_allowlist_digits = [_digits(p) for p in (settings.meta_test_recipient_allowlist or []) if _digits(p)]
    pilot_allowlist_digits = [_digits(p) for p in (settings.pilot_customer_allowlist or []) if _digits(p)]

    has_revoked = (
        api_recipient_digits in REVOKED_TEST_CUSTOMERS_E164
        or any(p in REVOKED_TEST_CUSTOMERS_E164 for p in meta_allowlist_digits)
        or any(p in REVOKED_TEST_CUSTOMERS_E164 for p in pilot_allowlist_digits)
    )
    has_bot_as_customer = (
        api_recipient_digits == BOT_NUMBER_E164
        or BOT_NUMBER_E164 in meta_allowlist_digits
        or BOT_NUMBER_E164 in pilot_allowlist_digits
    )
    customer_only_approved = (
        not has_revoked
        and not has_bot_as_customer
        and api_recipient_digits == APPROVED_TEST_CUSTOMER_E164
        and (not meta_allowlist_digits or meta_allowlist_digits == [APPROVED_TEST_CUSTOMER_E164])
        and (not pilot_allowlist_digits or pilot_allowlist_digits == [APPROVED_TEST_CUSTOMER_E164])
    )
    allowlist_status = "VERIFIED" if customer_only_approved else "BLOCKED_INVALID_OR_LEGACY_ALLOWLIST"

    staging_url_ok, staging_url_reason = _validate_staging_webhook_url(settings.api_co_id_staging_webhook_url)

    meta_probe = (
        probe_meta_readonly(settings, transport=meta_transport)
        if probe_external
        else {"checked": False, "token_status": "NOT_VERIFIED", "waba_status": "NOT_VERIFIED", "phone_status": "NOT_VERIFIED"}
    )
    api_probe = (
        probe_api_co_id_readonly(settings, transport=api_co_id_transport)
        if probe_external
        else {"checked": False, "license_status": "NOT_VERIFIED", "device_status": "NOT_VERIFIED"}
    )

    staging_webhook_remote_active = False
    if api_probe.get("checked") and staging_url_ok:
        target = (settings.api_co_id_staging_webhook_url or "").strip().rstrip("/")
        staging_webhook_remote_active = any(
            u.rstrip("/") == target for u in (api_probe.get("active_webhook_urls") or [])
        )

    webhook_staging_status = (
        "VERIFIED"
        if (staging_url_ok and staging_webhook_remote_active)
        else ("NOT_VERIFIED_PRODUCTION_ONLY" if api_probe.get("production_webhook_only") else f"NOT_VERIFIED_{staging_url_reason}")
    )

    payment_sandbox_verified = settings.doku_mode == "sandbox" and not settings.doku_production_enabled
    mock_voucher_verified = (
        settings.ruijie_mode == "mock"
        and not settings.ruijie_production_enabled
        and settings.ruijie_open_api_transport_mode == "MOCK"
        and settings.live_writes_disabled
    )

    inbound_ready = webhook_staging_status == "VERIFIED" and bool(settings.api_co_id_webhook_secret)
    outbound_ready = (
        (meta_probe.get("token_status") == "VERIFIED" and meta_probe.get("phone_status") == "VERIFIED" and meta_probe.get("waba_status") == "VERIFIED")
        or (api_probe.get("license_status") == "VERIFIED" and api_probe.get("device_status") == "VERIFIED")
    ) and customer_only_approved and not emergency_stop_file_present

    statuses = {
        "META_TOKEN_STATUS": meta_probe.get("token_status", "NOT_VERIFIED"),
        "META_WABA_STATUS": meta_probe.get("waba_status", "NOT_VERIFIED"),
        "META_PHONE_STATUS": meta_probe.get("phone_status", "NOT_VERIFIED"),
        "API_CO_ID_LICENSE_STATUS": api_probe.get("license_status", "NOT_VERIFIED"),
        "API_CO_ID_DEVICE_STATUS": api_probe.get("device_status", "NOT_VERIFIED"),
        "WEBHOOK_STAGING_STATUS": webhook_staging_status,
        "CUSTOMER_ALLOWLIST_STATUS": allowlist_status,
        "INBOUND_READINESS": "VERIFIED" if inbound_ready else "NOT_VERIFIED",
        "OUTBOUND_READINESS": "VERIFIED" if outbound_ready else "NOT_VERIFIED",
        "PAYMENT_SANDBOX_STATUS": "VERIFIED" if payment_sandbox_verified else "BLOCKED",
        "MOCK_VOUCHER_STATUS": "VERIFIED" if mock_voucher_verified else "BLOCKED",
        "EMERGENCY_STOP_STATUS": "ACTIVE_STOPPED" if effective_stop else "DISARMED",
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "bot_number": BOT_NUMBER_E164,
        "approved_customer_number": APPROVED_TEST_CUSTOMER_E164,
        "statuses": statuses,
        "safety_posture": {
            "ok": safety_ok,
            "issues": safety_issues,
            "experimental_baileys_enabled": bool(settings.experimental_baileys_enabled),
            "stop_sale_enabled": bool(settings.stop_sale_enabled),
            "live_writes_disabled": bool(settings.live_writes_disabled),
            "emergency_stop_file_present": emergency_stop_file_present,
        },
        "probes": {
            "meta": meta_probe,
            "api_co_id": api_probe,
        },
    }
