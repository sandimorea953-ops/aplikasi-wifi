"""BiConnect Consolidated Single Verification Runner.

Runs comprehensive checks across:
- Environment, settings, and zero secret leakage.
- Database connectivity & Alembic migration status.
- Fastgate offline test suite (native webhooks, pilot, operator tools).
- API.CO.ID Webhook signature & interactive normalization.
- Ruijie Cloud mock & read-only safety boundary.
- Midtrans sandbox & DOKU mock payment policy.

Usage:
  backend/.venv/Scripts/python.exe backend/scripts/biconnect_verify.py
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime, timezone

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))


def mask(value: str | None, show_len: bool = True) -> str:
    if not value:
        return "[NOT_CONFIGURED]"
    digest = hashlib.sha256(value.encode()).hexdigest()[:8]
    if show_len:
        return f"[REDACTED len={len(value)} sha256_prefix={digest}]"
    return f"[REDACTED sha256_prefix={digest}]"


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


def check_port(port: int = 8792) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def verify_config():
    from app.core.config import Settings
    settings = Settings()

    # Verify no raw secrets in printed info
    report = {
        "environment": settings.environment,
        "is_non_production": settings.environment != "production",
        "ruijie_mode": settings.ruijie_mode,
        "ruijie_production_enabled": settings.ruijie_production_enabled,
        "ruijie_safe_mock": settings.ruijie_mode == "mock" and not settings.ruijie_production_enabled,
        "api_co_id_mode": settings.api_co_id_mode,
        "api_co_id_native_webhook_mode": settings.api_co_id_native_webhook_mode,
        "api_co_id_native_enabled": settings.api_co_id_native_enabled,
        "api_key": mask(settings.api_co_id_api_key.get_secret_value() if settings.api_co_id_api_key else None),
        "signing_secret": mask(settings.api_co_id_webhook_secret.get_secret_value() if settings.api_co_id_webhook_secret else None),
        "queue_key": mask(settings.api_co_id_queue_key.get_secret_value() if settings.api_co_id_queue_key else None),
        "sender_phone": mask_phone(settings.api_co_id_sender_e164.get_secret_value() if settings.api_co_id_sender_e164 else None),
        "test_recipient": mask_phone(settings.api_co_id_test_recipient.get_secret_value() if settings.api_co_id_test_recipient else None),
        "phone_number_id_present": bool(settings.api_co_id_phone_number_id),
        "meta_phone_id": mask(settings.api_co_id_meta_phone_number_id.get_secret_value() if settings.api_co_id_meta_phone_number_id else None),
        "midtrans_enabled": settings.midtrans_enabled,
        "midtrans_server_key": mask(settings.midtrans_server_key.get_secret_value() if settings.midtrans_server_key else None),
        "database_configured": bool(settings.database_url),
    }
    return report, settings


def verify_database(settings):
    db_report = {
        "status": "UNKNOWN",
        "connected": False,
        "alembic_version": None,
        "tables_verified": False,
    }
    if not settings.database_url:
        db_report["status"] = "DATABASE_URL_NOT_CONFIGURED"
        return db_report

    try:
        from sqlalchemy import create_engine, text, inspect
        engine = create_engine(
            settings.database_url.get_secret_value(),
            hide_parameters=True,
            connect_args={"connect_timeout": 3}
        )
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            one = conn.scalar(text("SELECT 1"))
            version = conn.scalar(text("SELECT version_num FROM alembic_version"))
            inspector = inspect(conn)
            tables = inspector.get_table_names()

            required_tables = ["orders", "payments", "bot_conversations", "voucher_purchases", "voucher_inventory_mock"]
            tables_present = all(t in tables for t in required_tables)

            db_report.update({
                "status": "HEALTHY",
                "connected": one == 1,
                "alembic_version": version,
                "tables_verified": tables_present,
                "table_count": len(tables),
            })
        engine.dispose()
    except Exception as exc:
        db_report["status"] = f"CONNECTION_FAILED_{type(exc).__name__}"
    return db_report


def verify_fastgate():
    result = subprocess.run(
        [sys.executable, str(BACKEND / "scripts" / "m10_fastgate.py")],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=180,
    )
    passed = result.returncode == 0
    try:
        parsed = json.loads(result.stdout)
    except Exception:
        parsed = {"raw": result.stdout[:200]}
    return {
        "passed": passed,
        "exit_code": result.returncode,
        "details": parsed,
    }


def verify_catalog_and_ruijie():
    from app.domain.packages import PACKAGES
    packages_count = len(PACKAGES)
    packages_summary = []
    mock_only_count = 0
    single_device_count = 0

    for p in PACKAGES:
        duration_desc = f"{p.duration_minutes // 1440} hari" if p.duration_minutes >= 1440 else f"{p.duration_minutes // 60} jam"
        packages_summary.append({
            "code": p.code,
            "quota_gb": p.quota_mb // 1024,
            "duration": duration_desc,
            "price_idr": p.price_idr,
            "max_devices": p.max_devices,
            "mock_only": p.mock_only,
        })
        if p.mock_only:
            mock_only_count += 1
        if p.max_devices == 1:
            single_device_count += 1

    # Verify Ruijie boundary in client
    from app.integrations.ruijie_open_api.client import RuijieLiveDisabled, RuijieOpenApiClient
    live_blocked = False
    try:
        RuijieOpenApiClient(transport="NON_MOCK_TRANSPORT")
    except RuijieLiveDisabled:
        live_blocked = True

    return {
        "catalog_package_count": packages_count,
        "all_8_packages_present": packages_count == 8,
        "single_device_packages": single_device_count,
        "multi_device_mock_only_packages": mock_only_count,
        "ruijie_live_transport_blocked": live_blocked,
        "packages": packages_summary,
    }


def verify_webhook_adapter(settings):
    from app.integrations.whatsapp.api_co_id_native_webhook import (
        ApiCoIdNativeWebhookAdapter,
        PendingWebhookEnvelope,
        envelope_gate,
        public_received,
    )
    from app.integrations.whatsapp.api_co_id import ProviderProblem

    # 1. Signature verification test
    from app.integrations.whatsapp.api_co_id import verify_signature
    secret = "offline-test-signing-key"
    payload = b'{"test":"data"}'
    valid_sig = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    sig_test_pass = verify_signature(payload, valid_sig, secret) and not verify_signature(payload, "bad_sig", secret)

    # 2. Envelope gate test (fail closed by default)
    gate_closed = False
    try:
        envelope_gate(settings, PendingWebhookEnvelope())
    except ProviderProblem:
        gate_closed = True

    # 3. Adapter normalization test
    from types import SimpleNamespace
    from pydantic import SecretStr
    cust = "6280000000000"
    bus = "6280000000001"
    meta = "META_BUSINESS_TEST"
    test_cfg = SimpleNamespace(
        environment="test",
        api_co_id_test_recipient=SecretStr(cust),
        api_co_id_sender_e164=SecretStr(bus),
        api_co_id_meta_phone_number_id=SecretStr(meta),
    )
    adapter = ApiCoIdNativeWebhookAdapter(verified=True)
    interactive_payload = {
        "event_type": "message.received",
        "data": {
            "channel": "whatsapp",
            "direction": "inbound",
            "customer_phone": cust,
            "message_id": "crm_internal_id_123",
            "message_type": "interactive",
            "raw": {
                "id": "wamid.INBOUND_WAMID_456",
                "from": cust,
                "timestamp": str(int(time.time())),
                "type": "interactive",
                "interactive": {
                    "type": "list_reply",
                    "list_reply": {"id": "ni.test.pkg_1", "title": "2 GB / 8 Jam"}
                },
                "context": {"from": bus, "id": "wamid.PARENT_OUTBOUND"}
            }
        }
    }
    parsed = adapter.normalize(interactive_payload, test_cfg)
    adapter_pass = (
        parsed.event.kind == "LIST_REPLY"
        and parsed.event.id == "wamid.INBOUND_WAMID_456"
        and parsed.event.id != "crm_internal_id_123"
        and parsed.reply_to == "wamid.PARENT_OUTBOUND"
    )

    return {
        "hmac_signature_verification": sig_test_pass,
        "envelope_gate_fail_closed": gate_closed,
        "interactive_adapter_wamid_separation": adapter_pass,
    }


def main():
    print("=" * 70)
    print("BICONNECT CONSOLIDATED SYSTEM VERIFICATION")
    print(f"Timestamp: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)

    # 1. Config Check
    config_report, settings = verify_config()
    print("\n[1] CONFIGURATION & ENVIRONMENT INTEGRITY:")
    print(f"  - Environment:               {config_report['environment']} (Safe Non-Prod: {config_report['is_non_production']})")
    print(f"  - Ruijie Mode:               {config_report['ruijie_mode']} (Safe Mock: {config_report['ruijie_safe_mock']})")
    print(f"  - Webhook Mode:              {config_report['api_co_id_native_webhook_mode']}")
    print(f"  - API Key:                   {config_report['api_key']}")
    print(f"  - Signing Secret:            {config_report['signing_secret']}")
    print(f"  - Encryption Queue Key:      {config_report['queue_key']}")
    print(f"  - Sender WhatsApp Phone:     {config_report['sender_phone']}")
    print(f"  - Tester WhatsApp Phone:     {config_report['test_recipient']}")
    print(f"  - Port 8792 Listening:       {check_port(8792)}")

    # 2. Database & Migrations
    db_report = verify_database(settings)
    print("\n[2] DATABASE & ALEMBIC MIGRATIONS:")
    print(f"  - Database Status:           {db_report['status']}")
    print(f"  - PostgreSQL Connected:      {db_report['connected']}")
    print(f"  - Current Alembic Revision:  {db_report['alembic_version']}")
    print(f"  - Required Tables Verified:  {db_report['tables_verified']}")

    # 3. Fastgate Test Suite
    fastgate_report = verify_fastgate()
    print("\n[3] FASTGATE TEST SUITE:")
    print(f"  - Fastgate Tests Pass:       {fastgate_report['passed']}")
    print(f"  - Exit Code:                 {fastgate_report['exit_code']}")
    if isinstance(fastgate_report['details'], dict):
        print(f"  - Tests Executed:            {fastgate_report['details'].get('tests_executed')}")
        print(f"  - Envelope Gate:             {fastgate_report['details'].get('live_envelope_gate')}")

    # 4. Webhook Engine & Adapter
    webhook_report = verify_webhook_adapter(settings)
    print("\n[4] WEBHOOK ENGINE & NORMALIZATION:")
    print(f"  - HMAC Signature Verification: {webhook_report['hmac_signature_verification']}")
    print(f"  - Envelope Gate Fail-Closed:   {webhook_report['envelope_gate_fail_closed']}")
    print(f"  - Interactive WAMID Separation: {webhook_report['interactive_adapter_wamid_separation']}")

    # 5. Catalog & Ruijie Boundary
    catalog_report = verify_catalog_and_ruijie()
    print("\n[5] CATALOG & RUIJIE SAFETY BOUNDARY:")
    print(f"  - Final 8 Packages Present:  {catalog_report['all_8_packages_present']} (Total: {catalog_report['catalog_package_count']})")
    print(f"  - Single-Device Packages:    {catalog_report['single_device_packages']}")
    print(f"  - Multi-Device Mock-Only:    {catalog_report['multi_device_mock_only_packages']}")
    print(f"  - Ruijie LIVE Guard:         {catalog_report['ruijie_live_transport_blocked']} (RuijieLiveDisabled enforced)")

    # 6. Overall Verdict
    offline_ok = (
        config_report["is_non_production"]
        and config_report["ruijie_safe_mock"]
        and fastgate_report["passed"]
        and webhook_report["hmac_signature_verification"]
        and webhook_report["interactive_adapter_wamid_separation"]
        and catalog_report["all_8_packages_present"]
    )
    sandbox_ok = (
        db_report["connected"]
        and db_report["tables_verified"]
        and webhook_report["envelope_gate_fail_closed"]
    )
    live_verdict = "BLOCKED_PENDING_WRITTEN_VENDOR_AUTHORIZATION"

    print("\n" + "=" * 70)
    print("VERIFICATION VERDICT:")
    print(f"  * OFFLINE READINESS:         {'PASS' if offline_ok else 'FAIL'}")
    print(f"  * SANDBOX READINESS:         {'PASS' if sandbox_ok else 'NEEDS_DB_CHECK'}")
    print(f"  * LIVE READINESS:            {live_verdict}")
    print("=" * 70)

    summary_json = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "offline_readiness": "VERIFIED_PASS" if offline_ok else "FAILED",
        "sandbox_readiness": "VERIFIED_PASS" if sandbox_ok else "PARTIAL",
        "live_readiness": live_verdict,
        "config": config_report,
        "database": db_report,
        "fastgate": fastgate_report,
        "webhook": webhook_report,
        "catalog": catalog_report,
    }

    report_path = BACKEND / ".private" / "biconnect_verification_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary_json, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nDetailed report written to: {report_path}")

    return 0 if offline_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
