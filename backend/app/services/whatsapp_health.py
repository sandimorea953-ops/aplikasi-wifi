"""BiConnect 24/7 WhatsApp Reliability & Provider Health Monitor (M15.1).

Provides read-only operational visibility across:
- API.CO.ID webhook configuration & fail-closed security gates
- Durable SQLite WAMID dedup, customer session recovery, and notification outbox backlog
- Outbox systemd worker heartbeat freshness
- Optional read-only provider status probe (device connection/QR state & registered webhook health)

Never exposes secrets, API keys, webhook secrets, or unmasked phone numbers.
Never triggers outbound WhatsApp messages or undocumented reconnect calls.
"""
from __future__ import annotations

import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore, get_customer_store

logger = logging.getLogger("biconnect.whatsapp_health")

DEFAULT_PROD_WEBHOOK_URL = "https://api.biconnect.click/webhooks/api-co-id/native"

_PROVIDER_PROBE_CACHE: dict[str, Any] = {
    "ts": 0.0,
    "result": None,
}


def mask_phone(phone: str | None) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    if digits:
        return f"{digits[:2]}***"
    return "[NONE]"


def mask_opaque_id(value: str | None) -> str:
    s = str(value or "")
    if len(s) >= 8:
        return f"{s[:3]}***{s[-3:]}"
    if s:
        return "***"
    return "[NONE]"


def reset_provider_probe_cache() -> None:
    _PROVIDER_PROBE_CACHE["ts"] = 0.0
    _PROVIDER_PROBE_CACHE["result"] = None


class WhatsAppReliabilityMonitor:
    """Evaluates 24/7 operational readiness of WhatsApp webhook, worker, and API.CO.ID channel."""

    def __init__(
        self,
        settings: Settings | None = None,
        store: CustomerDataStore | None = None,
        transport: httpx.BaseTransport | None = None,
    ):
        self.settings = settings or get_settings()
        self.store = store or get_customer_store()
        self._transport = transport

    def probe_provider_readonly(
        self,
        *,
        expected_webhook_url: str = DEFAULT_PROD_WEBHOOK_URL,
        cache_ttl_seconds: float = 30.0,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        cfg = self.settings
        mode_upper = (cfg.api_co_id_mode or "MOCK").upper()
        api_key = cfg.api_co_id_api_key.get_secret_value() if cfg.api_co_id_api_key else ""
        sender_e164 = cfg.api_co_id_sender_e164.get_secret_value() if cfg.api_co_id_sender_e164 else ""
        phone_id = cfg.api_co_id_phone_number_id or ""

        if not api_key:
            return {"checked": False, "reason": "API_KEY_MISSING"}
        if mode_upper == "MOCK" and self._transport is None:
            return {"checked": False, "reason": "MOCK_MODE_NO_LIVE_PROBE"}
        if cfg.environment == "test" and self._transport is None:
            return {"checked": False, "reason": "TEST_ENV_NETWORK_GUARD"}

        now_mono = time.monotonic()
        if (
            not force_refresh
            and self._transport is None
            and _PROVIDER_PROBE_CACHE["result"] is not None
            and (now_mono - float(_PROVIDER_PROBE_CACHE["ts"] or 0.0)) < cache_ttl_seconds
        ):
            cached = dict(_PROVIDER_PROBE_CACHE["result"])
            cached["cached"] = True
            return cached

        sender_digits = re.sub(r"\D", "", sender_e164)
        probe_out: dict[str, Any] = {
            "checked": True,
            "cached": False,
            "probed_at": datetime.now(timezone.utc).isoformat(),
            "device_http": None,
            "device_found": False,
            "device_connected": False,
            "connection_status": "unknown",
            "qr_reconnect_required": False,
            "device_phone_masked": "[NONE]",
            "device_id_masked": "[NONE]",
            "webhooks_http": None,
            "webhook_found": False,
            "webhook_is_active": False,
            "webhook_status": "unknown",
            "webhook_url_matches_prod": False,
            "webhook_failure_count": 0,
            "webhook_disable_reason": None,
            "probe_error": None,
        }

        try:
            with httpx.Client(
                timeout=6.0,
                follow_redirects=False,
                trust_env=False,
                transport=self._transport,
            ) as client:
                r_phone = client.get(
                    "https://chat.api.co.id/api/v1/public/phone-numbers",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                probe_out["device_http"] = r_phone.status_code
                if r_phone.status_code == 200:
                    items = r_phone.json().get("data") or []
                    matched = None
                    for item in items:
                        item_id = str(item.get("id") or "")
                        item_digits = re.sub(r"\D", "", str(item.get("display_phone_number") or ""))
                        if (phone_id and item_id == phone_id) or (sender_digits and item_digits == sender_digits):
                            matched = item
                            break
                    if matched is None and items:
                        matched = items[0]
                    if matched is not None:
                        conn_status = str(matched.get("connection_status") or matched.get("status") or "unknown").lower()
                        probe_out["device_found"] = True
                        probe_out["connection_status"] = conn_status
                        probe_out["device_connected"] = conn_status == "connected"
                        probe_out["qr_reconnect_required"] = conn_status in (
                            "disconnected",
                            "logged_out",
                            "qr_required",
                            "qr_needed",
                            "unpaired",
                            "inactive",
                            "offline",
                        ) or (conn_status != "connected")
                        probe_out["device_phone_masked"] = mask_phone(matched.get("display_phone_number"))
                        probe_out["device_id_masked"] = mask_opaque_id(matched.get("id"))

                r_wh = client.get(
                    "https://chat.api.co.id/api/v1/public/webhooks",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                probe_out["webhooks_http"] = r_wh.status_code
                if r_wh.status_code == 200:
                    hooks = r_wh.json().get("data") or []
                    prod_match = next((h for h in hooks if h.get("url") == expected_webhook_url), None)
                    native_match = prod_match or next(
                        (h for h in hooks if "/webhooks/api-co-id/native" in str(h.get("url") or "")),
                        hooks[0] if hooks else None,
                    )
                    if native_match is not None:
                        probe_out["webhook_found"] = True
                        probe_out["webhook_id"] = native_match.get("id")
                        probe_out["webhook_url_matches_prod"] = native_match.get("url") == expected_webhook_url
                        probe_out["webhook_is_active"] = bool(native_match.get("is_active"))
                        probe_out["webhook_status"] = str(native_match.get("status") or "unknown")
                        probe_out["webhook_failure_count"] = int(native_match.get("failure_count") or 0)
                        probe_out["webhook_disable_reason"] = native_match.get("disable_reason")
        except Exception as exc:
            probe_out["probe_error"] = type(exc).__name__

        if self._transport is None:
            _PROVIDER_PROBE_CACHE["ts"] = now_mono
            _PROVIDER_PROBE_CACHE["result"] = dict(probe_out)

        return probe_out

    def get_readiness_report(
        self,
        *,
        probe_provider: bool = False,
        force_refresh: bool = False,
        expected_webhook_url: str = DEFAULT_PROD_WEBHOOK_URL,
        worker_stale_threshold_seconds: float = 120.0,
    ) -> dict[str, Any]:
        cfg = self.settings
        mode_upper = (cfg.api_co_id_mode or "MOCK").upper()
        api_key_ok = bool(cfg.api_co_id_api_key and cfg.api_co_id_api_key.get_secret_value().strip())
        secret_ok = bool(cfg.api_co_id_webhook_secret and cfg.api_co_id_webhook_secret.get_secret_value().strip())
        sender_raw = cfg.api_co_id_sender_e164.get_secret_value().strip() if cfg.api_co_id_sender_e164 else ""
        sender_ok = bool(sender_raw)
        phone_id_ok = bool(cfg.api_co_id_phone_number_id and str(cfg.api_co_id_phone_number_id).strip())
        recipient_raw = cfg.api_co_id_test_recipient.get_secret_value().strip() if cfg.api_co_id_test_recipient else ""
        recipient_ok = bool(recipient_raw)

        embedded_worker = os.getenv("BICONNECT_EMBEDDED_WORKER", "true").lower() == "true"

        outbox_stats = self.store.get_outbox_stats()
        heartbeat = self.store.get_worker_heartbeat("outbox_worker")
        worker_alive: bool | None
        if heartbeat is None:
            worker_alive = False if (cfg.environment == "production" and not embedded_worker) else None
        else:
            worker_alive = float(heartbeat.get("age_seconds", 9999.0)) <= worker_stale_threshold_seconds

        provider_info = (
            self.probe_provider_readonly(
                expected_webhook_url=expected_webhook_url,
                force_refresh=force_refresh,
            )
            if probe_provider
            else {"checked": False, "reason": "ON_DEMAND_ONLY"}
        )

        alerts: list[dict[str, str]] = []

        if mode_upper in ("PILOT", "LIVE"):
            if not secret_ok:
                alerts.append({
                    "severity": "CRITICAL",
                    "code": "WEBHOOK_SECRET_MISSING",
                    "message": "BICONNECT_API_CO_ID_WEBHOOK_SECRET belum terpasang; webhook fail-closed menolak seluruh request.",
                })
            if not (api_key_ok and sender_ok and phone_id_ok):
                alerts.append({
                    "severity": "CRITICAL",
                    "code": "API_CO_ID_CREDENTIALS_INCOMPLETE",
                    "message": "Kredensial API.CO.ID (API key / sender E164 / phone_number_id) belum lengkap.",
                })
        if mode_upper == "PILOT" and not recipient_ok:
            alerts.append({
                "severity": "CRITICAL",
                "code": "PILOT_ALLOWLIST_MISSING",
                "message": "Mode PILOT aktif tetapi BICONNECT_API_CO_ID_TEST_RECIPIENT belum diatur; outbound diblokir.",
            })

        if worker_alive is False:
            alerts.append({
                "severity": "CRITICAL" if mode_upper in ("PILOT", "LIVE") else "WARNING",
                "code": "OUTBOX_WORKER_OFFLINE_OR_STALE",
                "message": (
                    "Heartbeat worker outbox tidak aktif atau kedaluwarsa "
                    "(periksa unit systemd biconnect-worker)."
                ),
            })

        failed_count = int(outbox_stats.get("FAILED", 0))
        if failed_count > 0:
            alerts.append({
                "severity": "WARNING",
                "code": "OUTBOX_DELIVERY_FAILED",
                "message": f"{failed_count} pesan outbox WhatsApp berstatus FAILED setelah batas retry.",
            })

        pending_count = int(outbox_stats.get("PENDING", 0))
        if pending_count >= 10:
            alerts.append({
                "severity": "WARNING",
                "code": "OUTBOX_BACKLOG_HIGH",
                "message": f"Antrean notifikasi WhatsApp menumpuk ({pending_count} PENDING).",
            })

        if provider_info.get("checked"):
            if provider_info.get("probe_error"):
                alerts.append({
                    "severity": "WARNING",
                    "code": "PROVIDER_PROBE_UNREACHABLE",
                    "message": f"Probe API.CO.ID gagal sementara: {provider_info['probe_error']}.",
                })
            else:
                if provider_info.get("device_http") != 200 or not provider_info.get("device_found"):
                    alerts.append({
                        "severity": "CRITICAL",
                        "code": "WA_DEVICE_STATUS_UNAVAILABLE",
                        "message": f"Status perangkat API.CO.ID tidak dapat diverifikasi (HTTP {provider_info.get('device_http')}).",
                    })
                elif not provider_info.get("device_connected"):
                    alerts.append({
                        "severity": "CRITICAL",
                        "code": "WA_DEVICE_DISCONNECTED_QR_REQUIRED",
                        "message": (
                            f"Perangkat WhatsApp API.CO.ID berstatus '{provider_info.get('connection_status')}'. "
                            "Login ulang / scan QR manual di dashboard API.CO.ID diperlukan."
                        ),
                    })

                if not provider_info.get("webhook_found") or not provider_info.get("webhook_url_matches_prod"):
                    alerts.append({
                        "severity": "CRITICAL",
                        "code": "WA_WEBHOOK_URL_MISMATCH",
                        "message": f"Webhook API.CO.ID belum mengarah ke {expected_webhook_url}.",
                    })
                if not provider_info.get("webhook_is_active"):
                    reason = provider_info.get("webhook_disable_reason") or provider_info.get("webhook_status")
                    alerts.append({
                        "severity": "CRITICAL",
                        "code": "WA_WEBHOOK_DISABLED",
                        "message": f"Webhook di portal API.CO.ID berstatus nonaktif ({reason}).",
                    })
                elif int(provider_info.get("webhook_failure_count") or 0) >= 3:
                    alerts.append({
                        "severity": "WARNING",
                        "code": "WA_WEBHOOK_DELIVERY_FAILURES",
                        "message": f"Webhook API.CO.ID mencatat {provider_info.get('webhook_failure_count')} kegagalan pengiriman.",
                    })

        has_critical = any(a["severity"] == "CRITICAL" for a in alerts)
        has_warning = any(a["severity"] == "WARNING" for a in alerts)
        overall_status = "CRITICAL" if has_critical else ("DEGRADED" if has_warning else "READY")

        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "read_only": True,
            "overall_status": overall_status,
            "config": {
                "environment": cfg.environment,
                "mode": mode_upper,
                "native_enabled": bool(cfg.api_co_id_native_enabled),
                "native_webhook_mode": cfg.api_co_id_native_webhook_mode,
                "outbound_limit_mode": cfg.api_co_id_outbound_limit_mode,
                "stop_sale_enabled": bool(cfg.stop_sale_enabled),
                "api_key_configured": api_key_ok,
                "webhook_secret_configured": secret_ok,
                "sender_configured": sender_ok,
                "sender_masked": mask_phone(sender_raw),
                "phone_number_id_configured": phone_id_ok,
                "test_recipient_configured": recipient_ok,
                "test_recipient_masked": mask_phone(recipient_raw),
            },
            "worker": {
                "embedded_worker": embedded_worker,
                "worker_alive": worker_alive,
                "heartbeat": heartbeat,
                "outbox_stats": outbox_stats,
            },
            "provider": provider_info,
            "recovery_capabilities": {
                "persistent_wamid_dedup": True,
                "persistent_customer_sessions": True,
                "persistent_outbox_retry_backoff": True,
                "auto_qr_reconnect_supported_by_provider": False,
            },
            "alerts": alerts,
        }
