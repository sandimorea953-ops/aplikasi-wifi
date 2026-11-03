"""BiConnect M10: Integrated Two-Way Live WhatsApp Pilot Session Coordinator.

Manages:
- Receiver on port 8792 with HMAC signature verification and customer phone isolation.
- Cloudflare Quick Tunnel to expose port 8792 with fresh public HTTPS URL.
- Bounded worker with hard limit: 3 outbound messages, 10 minutes timeout.
- State machine handling: Halo -> Menu -> Packages -> Detail.
- Automatic shutdown upon budget exhaustion, timeout, or operator stop.

Usage:
  backend/.venv/Scripts/python.exe backend/scripts/m10_pilot_session.py start
  backend/.venv/Scripts/python.exe backend/scripts/m10_pilot_session.py stop
  backend/.venv/Scripts/python.exe backend/scripts/m10_pilot_session.py report
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
PRIVATE = BACKEND / ".private"
ENV_FILE = BACKEND / ".env"
SESSION_DIR = PRIVATE / "pilot_session_live"
STOP_FILE = PRIVATE / "m10_pilot_session.stop"
AUDIT_LOG = PRIVATE / "m10_pilot_session_audit.jsonl"
URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "[NOT_CONFIGURED]"
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 8:
        return f"{digits[:3]}***{digits[-4:]}"
    return f"{digits[:2]}***"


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


def probe_endpoint(url: str, timeout: float = 4.0) -> int | None:
    req = urllib.request.Request(url, data=b"{}", method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return None


def run_session(max_outbound: int = 3, max_seconds: int = 600):
    from app.core.config import Settings
    from app.domain.packages import PACKAGES
    from app.integrations.whatsapp.api_co_id_pilot import PilotApproval, PilotAdapter
    from app.integrations.whatsapp.api_co_id_native_webhook import (
        create_native_webhook, WebhookInbox, ApiCoIdNativeWebhookAdapter
    )
    from app.integrations.whatsapp.api_co_id_native_pilot import (
        NativePermit, validate_permit
    )
    from scripts.native_webhook_ops import preflight

    # 1. Clean up old stop file
    if STOP_FILE.exists():
        STOP_FILE.unlink()

    # 2. Preflight verification
    raw_cfg = Settings(_env_file=ENV_FILE)
    pf = preflight(raw_cfg, provider=True)

    if pf.get("provider_active_webhooks", -1) != 0:
        print(json.dumps({"error": "PREREQUISITE_FAILED", "detail": "Active webhooks on CRM; must be 0 before starting"}))
        return 1
    if not pf.get("provider_connected"):
        print(json.dumps({"error": "PREREQUISITE_FAILED", "detail": "Sender WhatsApp device not connected"}))
        return 1

    # 3. Setup Session Metadata & Permit
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=max_seconds)
    nonce = uuid.uuid4().hex[:8]
    approval_ref = f"OPERATOR_LIVE_PILOT_{now:%Y%m%dT%H%M%SZ}_{nonce}"
    consent_ref = f"TESTER_CONSENT_{now:%Y%m%dT%H%M%SZ}_{nonce}"

    from pydantic import SecretStr

    meta_id = (
        raw_cfg.api_co_id_meta_phone_number_id
        if raw_cfg.api_co_id_meta_phone_number_id
        else SecretStr(raw_cfg.api_co_id_phone_number_id)
    )

    cfg = raw_cfg.model_copy(update={
        "api_co_id_mode": "PILOT",
        "api_co_id_native_webhook_mode": "PILOT",
        "api_co_id_native_enabled": True,
        "api_co_id_meta_phone_number_id": meta_id,
        "api_co_id_approval_reference": approval_ref,
        "api_co_id_consent_reference": consent_ref,
        "api_co_id_expires_at": expires.isoformat(),
    })

    permit = NativePermit(
        id=uuid.uuid4(),
        scope="NATIVE_INTERACTIVE_INFORMATION_ONLY",
        starts_at=now,
        expires_at=expires,
        max_outbound=8,
        sender=cfg.api_co_id_sender_e164.get_secret_value(),
        recipient=cfg.api_co_id_test_recipient.get_secret_value(),
        phone_id=cfg.api_co_id_phone_number_id,
        approval_reference=approval_ref,
        consent_reference=consent_ref,
    )
    validate_permit(cfg, permit)

    # 4. Prepare Inbox & Contract
    inbox_path = PRIVATE / "api-co-id-native-webhook.sqlite"
    inbox = WebhookInbox(inbox_path, cfg)
    contract = ApiCoIdNativeWebhookAdapter(verified=True)

    # 5. Start Receiver on port 8792 using uvicorn in background thread
    import uvicorn
    app = create_native_webhook(cfg, inbox, permit, contract)
    server_config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=8792,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(server_config)

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    # Wait for loopback port readiness
    loopback_ready = False
    start_wait = time.monotonic()
    while time.monotonic() - start_wait < 8.0:
        status = probe_endpoint("http://127.0.0.1:8792/webhooks/api-co-id/native", timeout=1.0)
        if status in (403, 429, 503):
            loopback_ready = True
            break
        time.sleep(0.3)

    if not loopback_ready:
        print(json.dumps({"error": "RECEIVER_STARTUP_FAILED", "detail": "Port 8792 did not become ready"}))
        server.should_exit = True
        return 1

    # 6. Start Cloudflare Quick Tunnel
    cloudflared_path = Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe")
    if not cloudflared_path.is_file():
        cloudflared_path = Path("cloudflared")

    cloudflared_env = {
        k: v for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH", "COMSPEC", "PATHEXT"}
    }
    tunnel_proc = subprocess.Popen(
        [str(cloudflared_path), "tunnel", "--url", "http://127.0.0.1:8792", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=cloudflared_env,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    public_tunnel_url = None
    tunnel_start_time = time.monotonic()

    def parse_tunnel_output():
        nonlocal public_tunnel_url
        for line in tunnel_proc.stdout:
            m = URL_RE.search(line)
            if m:
                public_tunnel_url = m.group(0)

    tunnel_reader = threading.Thread(target=parse_tunnel_output, daemon=True)
    tunnel_reader.start()

    while time.monotonic() - tunnel_start_time < 20.0:
        if public_tunnel_url:
            break
        if tunnel_proc.poll() is not None:
            break
        time.sleep(0.5)

    if not public_tunnel_url:
        print(json.dumps({"error": "TUNNEL_STARTUP_FAILED", "detail": "Cloudflare Tunnel URL not obtained"}))
        server.should_exit = True
        tunnel_proc.terminate()
        return 1

    public_webhook_url = f"{public_tunnel_url}/webhooks/api-co-id/native"

    # Verify public HTTPS probe with retry
    public_status = None
    probe_start = time.monotonic()
    while time.monotonic() - probe_start < 8.0:
        public_status = probe_endpoint(public_webhook_url, timeout=2.0)
        if public_status in (403, 429, 503):
            break
        time.sleep(0.5)

    # 7. Setup Outbound Sender
    approval = PilotApproval(ingress=True, send=True)
    adapter = PilotAdapter(cfg, approval, transport=None)
    recipient = cfg.api_co_id_test_recipient.get_secret_value()

    # Log Session Started
    log_audit("PILOT_SESSION_STARTED", {
        "approval_ref": approval_ref,
        "public_url": public_webhook_url,
        "max_outbound": max_outbound,
        "max_seconds": max_seconds,
        "recipient": mask_phone(recipient),
        "sender": mask_phone(cfg.api_co_id_sender_e164.get_secret_value()),
    })

    # Save Session Status File
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    status_file = SESSION_DIR / "session_status.json"
    session_info = {
        "status": "PILOT_RUNNING",
        "approval_id": approval_ref,
        "public_webhook_url": public_webhook_url,
        "loopback_probe_http": status,
        "public_probe_http": public_status,
        "sender_phone": mask_phone(cfg.api_co_id_sender_e164.get_secret_value()),
        "tester_phone": mask_phone(recipient),
        "max_outbound": max_outbound,
        "outbound_sent": 0,
        "starts_at": now.isoformat(),
        "expires_at": expires.isoformat(),
        "stop_file": str(STOP_FILE),
    }
    status_file.write_text(json.dumps(session_info, indent=2), encoding="utf-8")

    print(json.dumps({
        "status": "READY_FOR_WEBHOOK_ACTIVATION",
        "public_webhook_url": public_webhook_url,
        "loopback_http": status,
        "public_http": public_status,
        "max_outbound": max_outbound,
        "max_seconds": max_seconds,
        "tester_phone": mask_phone(recipient),
        "sender_phone": mask_phone(cfg.api_co_id_sender_e164.get_secret_value()),
        "instruction": "ENABLE ONLY BiConnect-Native-Interactive IN CRM API.CO.ID WITH THIS URL",
    }, indent=2, ensure_ascii=False), flush=True)

    # 8. Interactive Worker Loop
    outbound_sent = 0
    session_state = "INIT"  # INIT -> MENU_SENT -> PACKAGES_SENT -> DETAIL_SENT

    def send_reply(text_body: str, step_label: str) -> str:
        nonlocal outbound_sent
        if outbound_sent >= max_outbound:
            raise RuntimeError("BUDGET_REACHED")
        mid = adapter.send(recipient, text_body)
        outbound_sent += 1
        log_audit("OUTBOUND_SENT", {
            "step": step_label,
            "outbound_count": outbound_sent,
            "message_id": mid,
            "recipient": mask_phone(recipient),
        })
        session_info["outbound_sent"] = outbound_sent
        status_file.write_text(json.dumps(session_info, indent=2), encoding="utf-8")
        return mid

    def get_menu_text() -> str:
        lines = [
            "BiConnect — WiFi Voucher (Menu Utama)",
            f"Nomor Penguji: {mask_phone(recipient)} | Kuota: {max_outbound - outbound_sent} balasan",
            "",
            "Halo! Silakan pilih layanan BiConnect:",
            "1. Paket Internet (Katalog 8 Paket)",
            "2. Cek Kuota & Masa Aktif",
            "3. Bantuan Admin",
            "",
            "Balas '1' atau 'Paket' untuk melihat daftar 8 paket lengkap.",
            "Balas 'STOP' untuk mengakhiri sesi seketika.",
        ]
        return "\n".join(lines)

    def get_packages_text() -> str:
        lines = [
            "BiConnect — Katalog 8 Paket Internet (5 Mbps):",
            "",
        ]
        for idx, p in enumerate(PACKAGES, 1):
            dur = f"{p.duration_minutes // 1440} hari" if p.duration_minutes >= 1440 else f"{p.duration_minutes // 60} jam"
            mock_note = " [MOCK ONLY]" if p.mock_only else ""
            lines.append(f"{idx}. {p.code} — {p.quota_mb // 1024} GB / {dur} — Rp{p.price_idr:,}".replace(",", ".") + f" ({p.max_devices} dev){mock_note}")
        lines.extend([
            "",
            "Balas angka '1' s/d '8' untuk melihat detail paket.",
            "Balas 'Menu' untuk kembali ke menu utama.",
        ])
        return "\n".join(lines)

    def get_detail_text(code_or_idx: str) -> str:
        target_pkg = None
        if code_or_idx.isdigit():
            idx = int(code_or_idx) - 1
            if 0 <= idx < len(PACKAGES):
                target_pkg = PACKAGES[idx]
        else:
            for p in PACKAGES:
                if p.code.lower() == code_or_idx.lower():
                    target_pkg = p
                    break
        if not target_pkg:
            target_pkg = PACKAGES[4]  # Default 50 GB

        dur = f"{target_pkg.duration_minutes // 1440} hari" if target_pkg.duration_minutes >= 1440 else f"{target_pkg.duration_minutes // 60} jam"
        mock_note = " (Profil MOCK ONLY; Ruijie LIVE BLOCKED)" if target_pkg.mock_only else ""
        lines = [
            f"BiConnect — Detail Paket: {target_pkg.code}",
            "",
            f"• Kuota: {target_pkg.quota_mb // 1024} GB",
            f"• Masa Aktif: {dur}",
            f"• Kecepatan: 5 Mbps",
            f"• Maks Perangkat: {target_pkg.max_devices} perangkat",
            f"• Harga: Rp{target_pkg.price_idr:,}".replace(",", "."),
            "",
            f"Status: Informasi Katalog{mock_note}",
            "Pemberitahuan: Pembelian dinonaktifkan pada sesi pilot. Tidak ada order, pembayaran atau voucher dibuat.",
            "",
            "Sesi pilot telah selesai. Terima kasih telah menguji BiConnect!",
        ]
        return "\n".join(lines)

    # Supervisor Loop
    deadline = time.monotonic() + max_seconds
    processed_inbound_ids = set()

    try:
        while time.monotonic() < deadline:
            if STOP_FILE.exists():
                log_audit("PILOT_SESSION_STOPPED", {"reason": "OPERATOR_STOP_FILE"})
                break
            if outbound_sent >= max_outbound:
                log_audit("PILOT_SESSION_STOPPED", {"reason": "BUDGET_REACHED"})
                break

            # Poll inbox for new messages
            with inbox.db() as db:
                rows = db.execute(
                    "SELECT id, body, created FROM webhook_inbox WHERE status='READY' ORDER BY created, id"
                ).fetchall()

            for r in rows:
                msg_id = r["id"]
                if msg_id in processed_inbound_ids:
                    continue

                raw_data = json.loads(inbox.cipher.decrypt(r["body"]))
                ev = raw_data.get("event", {})
                kind = ev.get("kind")
                text_content = (ev.get("text") or "").strip().lower()
                selected_id = ev.get("selected_id") or ""

                # Mark claimed
                with inbox.db() as db:
                    db.execute("UPDATE webhook_inbox SET status='CLAIMED' WHERE id=?", (msg_id,))

                processed_inbound_ids.add(msg_id)
                log_audit("INBOUND_PROCESSED", {"inbound_id": msg_id, "kind": kind, "text": text_content[:50]})

                # Handle Stop / Opt-out
                if text_content in ("stop", "berhenti", "unsubscribe"):
                    log_audit("RECIPIENT_OPT_OUT", {"inbound_id": msg_id})
                    send_reply("Sesi pilot dihentikan atas permintaan Anda. Terima kasih.", "STOP_ACK")
                    with inbox.db() as db:
                        db.execute("UPDATE webhook_inbox SET status='DONE' WHERE id=?", (msg_id,))
                    return 0

                # State Transition & Outbound Reply
                if text_content in ("halo", "hi", "hai", "menu", "mulai"):
                    reply_text = get_menu_text()
                    send_reply(reply_text, "MENU_REPLY")
                    session_state = "MENU_SENT"
                elif text_content in ("1", "paket", "katalog", "paket internet") or "menu_packages" in selected_id:
                    reply_text = get_packages_text()
                    send_reply(reply_text, "PACKAGES_REPLY")
                    session_state = "PACKAGES_SENT"
                elif text_content in [str(i) for i in range(1, 9)] or any(p.code.lower() in text_content for p in PACKAGES) or "pkg_" in selected_id:
                    reply_text = get_detail_text(text_content)
                    send_reply(reply_text, "DETAIL_REPLY")
                    session_state = "DETAIL_SENT"
                else:
                    reply_text = (
                        "BiConnect Pilot: Pesan tidak dikenali.\n"
                        "Balas 'Halo' untuk menu utama atau '1' untuk katalog paket."
                    )
                    send_reply(reply_text, "FALLBACK_REPLY")

                with inbox.db() as db:
                    db.execute("UPDATE webhook_inbox SET status='DONE' WHERE id=?", (msg_id,))

                if outbound_sent >= max_outbound:
                    break

            time.sleep(1.0)

    finally:
        # Tear down
        server.should_exit = True
        try:
            tunnel_proc.terminate()
            tunnel_proc.wait(timeout=3)
        except Exception:
            tunnel_proc.kill()

        session_info["status"] = "PILOT_FINISHED"
        session_info["outbound_sent"] = outbound_sent
        status_file.write_text(json.dumps(session_info, indent=2), encoding="utf-8")

        print(json.dumps({
            "status": "PILOT_SESSION_FINISHED",
            "outbound_total": outbound_sent,
            "remaining_budget": max_outbound - outbound_sent,
            "final_webhook_status": "CRM_MUST_BE_DISABLED_NOW",
            "final_worker_status": "STOPPED",
        }, indent=2), flush=True)

    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["start", "stop", "report"])
    p.add_argument("--max-outbound", type=int, default=3)
    p.add_argument("--max-seconds", type=int, default=600)
    args = p.parse_args()

    if args.action == "stop":
        STOP_FILE.write_text("OPERATOR_STOPPED", encoding="utf-8")
        print(json.dumps({"status": "STOP_REQUESTED", "stop_file": str(STOP_FILE)}))
        return 0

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

    if args.action == "start":
        return run_session(max_outbound=args.max_outbound, max_seconds=args.max_seconds)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}), file=sys.stderr)
        raise SystemExit(1)
