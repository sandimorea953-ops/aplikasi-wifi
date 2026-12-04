"""Fail-closed operator emergency stop for the bounded API.CO.ID pilot."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import Settings  # noqa: E402
from app.integrations.whatsapp.api_co_id_durable_pilot import DurablePilotStore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Persistently disable the API.CO.ID informational pilot.")
    parser.add_argument("--env-file", required=True, help="Protected production environment file path")
    args = parser.parse_args()
    env_file = Path(args.env_file)
    if not env_file.is_file():
        parser.error("environment file does not exist")
    settings = Settings(_env_file=env_file)
    root = Path(__file__).resolve().parents[2]
    stop_path = Path(settings.api_co_id_pilot_stop_file) if settings.api_co_id_pilot_stop_file else root / ".private" / "api-co-id-pilot.stop"
    stop_path.parent.mkdir(parents=True, exist_ok=True)
    stop_path.touch(mode=0o600, exist_ok=True)
    store = DurablePilotStore(settings)
    store.disable("OPERATOR_EMERGENCY_STOP")
    print("API.CO.ID pilot disabled; stop file and persistent control flag are set.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
