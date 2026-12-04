#!/usr/bin/env python3
"""CLI wrapper for M32.2 Read-Only Official WhatsApp Channel Readiness Checker."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
VENV_SITE_PACKAGES = BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (BACKEND_DIR, VENV_SITE_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.config import Settings  # noqa: E402
from app.services.official_channel_readiness import evaluate_official_channel_readiness  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="BiConnect Official Channel Read-Only Readiness Checker")
    parser.add_argument("--probe-external", action="store_true", help="Run read-only GET probes against Meta & API.CO.ID")
    parser.add_argument("--env-file", default=str(BACKEND_DIR / ".env"), help="Optional env file path to evaluate")
    args = parser.parse_args()

    env_path = Path(args.env_file) if args.env_file else None
    settings = Settings(_env_file=env_path if (env_path and env_path.exists()) else None)
    report = evaluate_official_channel_readiness(
        settings,
        env_mapping=os.environ,
        probe_external=args.probe_external,
    )
    print(json.dumps(report, indent=2, sort_keys=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
