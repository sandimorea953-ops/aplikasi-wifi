#!/usr/bin/env python3
"""BiConnect M34.1 — Non-Destructive Pre-Pairing Preflight & Operator QR Environment Prep CLI."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
VENV_SITE_PACKAGES = BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (BACKEND_DIR, VENV_SITE_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.services.m34_1_preflight import (  # noqa: E402
    prepare_non_destructive_m34_1_env,
    run_m34_1_preflight,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="BiConnect M34.1 Baileys Pre-Pairing Preflight CLI")
    parser.add_argument(
        "--prepare-env",
        action="store_true",
        help="Non-destructively generate .private/whatsapp-direct-adapter/m34_1_adapter.env without touching M30.4 state",
    )
    args = parser.parse_args()

    if args.prepare_env:
        prepare_non_destructive_m34_1_env(ROOT_DIR)

    report = run_m34_1_preflight(ROOT_DIR)
    print(json.dumps(report, indent=2))
    return 0 if report["ready_for_operator_qr_launch"] else 2


if __name__ == "__main__":
    sys.exit(main())
