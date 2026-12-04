"""Local Operator CLI for BiConnect M32 Pilot Observability & Emergency Stop.

Usage:
  python backend/scripts/pilot_console.py --status
  python backend/scripts/pilot_console.py --json
  python backend/scripts/pilot_console.py --emergency-stop "Operator requested halt"
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
VENV_SITE = BACKEND / ".venv" / "Lib" / "site-packages"
for p in (BACKEND, VENV_SITE):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.api.admin import build_pilot_console_snapshot  # noqa: E402
from app.core.config import get_settings  # noqa: E402


def activate_emergency_stop(reason: str) -> Path:
    stop_file = ROOT / ".private" / "api-co-id-pilot.stop"
    stop_file.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat()
    stop_file.write_text(f"OPERATOR_EMERGENCY_STOP: {ts} | {reason}\n", encoding="utf-8")
    return stop_file


def main() -> int:
    parser = argparse.ArgumentParser(description="BiConnect M32 Local Operator Pilot Console")
    parser.add_argument("--status", action="store_true", help="Print formatted read-only pilot console status")
    parser.add_argument("--json", action="store_true", help="Print raw JSON pilot console status")
    parser.add_argument("--probe-adapter", action="store_true", help="Probe local loopback direct adapter /health")
    parser.add_argument("--emergency-stop", metavar="REASON", help="Immediately activate pilot emergency stop file")
    args = parser.parse_args()

    if args.emergency_stop:
        path = activate_emergency_stop(args.emergency_stop)
        print(f"EMERGENCY_STOP_ACTIVATED: {path}")
        return 0

    cfg = get_settings()
    snap = build_pilot_console_snapshot(cfg, probe_adapter=args.probe_adapter)

    if args.json:
        print(json.dumps(snap, indent=2))
        return 0

    print("=" * 68)
    print(" BICONNECT M32 LOCAL OPERATOR PILOT CONSOLE (READ-ONLY)")
    print("=" * 68)
    print(f"Environment     : {snap['backend_health']['environment']} (STOP_SALE={snap['backend_health']['stop_sale_enabled']}, LIVE_WRITES_DISABLED={snap['backend_health']['live_writes_disabled']})")
    print(f"Payment Sandbox : {snap['payment_sandbox_status']['doku_mode']} (prod={snap['payment_sandbox_status']['doku_production_enabled']})")
    print(f"Ruijie Mode     : {snap['ruijie_mock_status']['ruijie_mode']} (prod={snap['ruijie_mock_status']['ruijie_production_enabled']})")
    print(f"Adapter Mode    : {snap['adapter_health']['mode']} (enabled={snap['adapter_health']['enabled']})")
    print(f"Emergency Stop  : {snap['emergency_stop_active']} ({snap['emergency_stop_reason'] or 'clear'})")
    print(f"M30.4 Historical: EXHAUSTED ({', '.join(snap['trial_authorization']['historical_m30_4']['ids'])})")
    print(f"M32 Pilot Auth  : {snap['trial_authorization']['active_m32_pilot'] or 'NONE (REQUIRES_FRESH_OPERATOR_APPROVAL)'}")
    print(f"Outbound Budget : {snap['consumed_outbound_messages']} / {snap['max_outbound_messages']}")
    print(f"Vault Orders    : {snap['database_health']['vault_orders_count']} | Dialect={snap['database_health']['primary_dialect']}")
    print(f"Outbox Stats    : {snap['outbound_processing']['outbox_stats']}")
    print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
