"""BiConnect M10: Live WhatsApp Outbound Pilot Runner.

Strict boundaries enforced:
- Maximum duration: 10 minutes (600 seconds).
- Maximum outbound budget: 3 messages.
- Single recipient strictly enforced: config.api_co_id_test_recipient.
- Ruijie LIVE strictly BLOCKED (mock only).
- Midtrans real charge strictly BLOCKED.
- Masked PII and zero secret leakage.

Usage:
  backend/.venv/Scripts/python.exe backend/scripts/m10_pilot_live.py send-test
  backend/.venv/Scripts/python.exe backend/scripts/m10_pilot_live.py report
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import socket
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
PRIVATE = BACKEND / ".private"
AUDIT_LOG = PRIVATE / "m10_pilot_audit.jsonl"
STOP_FILE = PRIVATE / "m10_pilot.stop"
ENV_FILE = BACKEND / ".env"


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


def mask_secret(value: str | None) -> str:
    if not value:
        return "[EMPTY]"
    h = hashlib.sha256(value.encode()).hexdigest()[:8]
    return f"[REDACTED len={len(value)} sha256={h}]"


def log_audit(event: str, details: dict):
    PRIVATE.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "details": details,
    }
    with AUDIT_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def check_port(port: int = 8792) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def verify_prerequisites():
    from app.core.config import Settings
    from scripts.native_webhook_ops import preflight

    cfg = Settings(_env_file=ENV_FILE)
    pf = preflight(cfg, provider=True)

    # Validate fail-closed guards
    if pf.get("provider_active_webhooks", -1) != 0:
        raise RuntimeError("PREREQUISITE_FAILED: Active webhooks found on CRM; must be 0")
    if not pf.get("provider_connected"):
        raise RuntimeError("PREREQUISITE_FAILED: Sender WhatsApp device not connected")
    if not pf.get("sender_e164_match"):
        raise RuntimeError("PREREQUISITE_FAILED: Sender phone number mismatch")
    if cfg.ruijie_mode != "mock" or cfg.ruijie_production_enabled:
        raise RuntimeError("PREREQUISITE_FAILED: Ruijie LIVE guard not intact")
    if cfg.midtrans_enabled:
        raise RuntimeError("PREREQUISITE_FAILED: Midtrans must be disabled")

    return cfg, pf


def check_guardrails_status(cfg):
    from app.integrations.whatsapp.api_co_id_native_pilot import (
        contract_gate, PendingProviderContract
    )
    from app.integrations.whatsapp.api_co_id import ProviderProblem

    interactive_supported = False
    block_reason = None
    try:
        contract = PendingProviderContract()
        contract_gate(cfg, contract, transport=None)
        interactive_supported = True
    except ProviderProblem as exc:
        block_reason = str(exc)

    return {
        "interactive_supported_by_guardrails": interactive_supported,
        "guardrail_status": "OPEN" if interactive_supported else "BLOCKED_AS_DESIGNED",
        "block_reason": block_reason,
    }


def send_outbound_1(cfg):
    from app.integrations.whatsapp.api_co_id_pilot import PilotApproval, PilotAdapter
    from app.domain.packages import PACKAGES

    now = datetime.now(timezone.utc)
    expires = (now + timedelta(minutes=10)).isoformat()
    approval_ref = f"OPERATOR_LIVE_PILOT_{now:%Y%m%dT%H%M%SZ}"
    consent_ref = f"TESTER_CONSENT_{now:%Y%m%dT%H%M%SZ}"

    # Verify session budget
    if STOP_FILE.exists():
        raise RuntimeError("PILOT_STOP_FILE_PRESENT: Session already terminated")

    # Read previous audit count
    outbound_count = 0
    if AUDIT_LOG.exists():
        for line in AUDIT_LOG.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                if item.get("event") == "OUTBOUND_SENT":
                    outbound_count += 1
            except Exception:
                pass

    if outbound_count >= 3:
        raise RuntimeError("PILOT_BUDGET_EXHAUSTED: 3 outbound messages already reached")

    # Initialize Pilot Settings
    pilot_cfg = cfg.model_copy(update={
        "api_co_id_mode": "PILOT",
        "api_co_id_approval_reference": approval_ref,
        "api_co_id_consent_reference": consent_ref,
        "api_co_id_expires_at": expires,
    })

    recipient = pilot_cfg.api_co_id_test_recipient.get_secret_value()
    approval = PilotApproval(ingress=True, send=True)
    adapter = PilotAdapter(pilot_cfg, approval, transport=None)

    # Format Pilot Outbound 1 Text Menu
    lines = [
        "BiConnect — WiFi Voucher (Pilot Terbatas)",
        f"Penerima: {mask_phone(recipient)} | Durasi: 10 Menit",
        "",
        "Halo! Selamat datang di BiConnect.",
        "Jalur outbound live WhatsApp terverifikasi aktif.",
        "",
        "Menu Layanan BiConnect:",
        "1. Paket Internet (Katalog 8 Paket)",
        "2. Cek Kuota & Masa Aktif",
        "3. Bantuan Admin",
        "",
        "Katalog Singkat Paket BiConnect (5 Mbps):",
    ]
    for idx, p in enumerate(PACKAGES, 1):
        dur = f"{p.duration_minutes // 1440} hari" if p.duration_minutes >= 1440 else f"{p.duration_minutes // 60} jam"
        mock_tag = " [MOCK ONLY]" if p.mock_only else ""
        lines.append(f"  {idx}. {p.code} — {p.quota_mb // 1024} GB / {dur} — Rp{p.price_idr:,}".replace(",", ".") + f" ({p.max_devices} dev){mock_tag}")

    lines.extend([
        "",
        "Balas '1' atau 'Paket' untuk melihat detail paket.",
        "Balas 'STOP' untuk menghentikan sesi pilot seketika.",
        "Pemberitahuan: Pilot informasi; transaksi & voucher nyata dinonaktifkan.",
    ])

    body_text = "\n".join(lines)

    log_audit("OUTBOUND_ATTEMPT", {
        "outbound_number": outbound_count + 1,
        "recipient": mask_phone(recipient),
        "sender": mask_phone(pilot_cfg.api_co_id_sender_e164.get_secret_value()),
        "length": len(body_text),
    })

    # Real HTTP POST to API.CO.ID
    start_time = time.monotonic()
    message_id = adapter.send(recipient, body_text)
    latency_ms = int((time.monotonic() - start_time) * 1000)

    log_audit("OUTBOUND_SENT", {
        "outbound_number": outbound_count + 1,
        "message_id": message_id,
        "recipient": mask_phone(recipient),
        "latency_ms": latency_ms,
    })

    return {
        "status": "SENT",
        "outbound_number": outbound_count + 1,
        "message_id": message_id,
        "recipient": mask_phone(recipient),
        "latency_ms": latency_ms,
        "remaining_budget": 3 - (outbound_count + 1),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["verify", "guardrails", "send-1", "report", "stop"])
    args = p.parse_args()

    if args.action == "report":
        count = 0
        events = []
        if AUDIT_LOG.exists():
            for line in AUDIT_LOG.read_text(encoding="utf-8").splitlines():
                try:
                    ev = json.loads(line)
                    events.append(ev)
                    if ev.get("event") == "OUTBOUND_SENT":
                        count += 1
                except Exception:
                    pass
        print(json.dumps({
            "outbound_total": count,
            "events_count": len(events),
            "stop_file_present": STOP_FILE.exists(),
            "latest_events": events[-5:],
        }, indent=2, ensure_ascii=False))
        return 0

    if args.action == "stop":
        STOP_FILE.write_text("OPERATOR_STOPPED", encoding="utf-8")
        log_audit("PILOT_STOPPED", {"reason": "OPERATOR_STOP_COMMAND"})
        print(json.dumps({"status": "STOPPED", "stop_file": str(STOP_FILE)}))
        return 0

    cfg, pf = verify_prerequisites()

    if args.action == "verify":
        print(json.dumps({
            "prerequisites": "ALL_PASSED",
            "crm_active_webhooks": pf.get("provider_active_webhooks"),
            "sender_connected": pf.get("provider_connected"),
            "sender_mask": pf.get("sender_mask"),
            "tester_mask": pf.get("tester_mask"),
            "port_8792_in_use": check_port(8792),
        }, indent=2))
        return 0

    if args.action == "guardrails":
        status = check_guardrails_status(cfg)
        print(json.dumps(status, indent=2))
        return 0

    if args.action == "send-1":
        res = send_outbound_1(cfg)
        print(json.dumps(res, indent=2))
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}), file=sys.stderr)
        raise SystemExit(1)

