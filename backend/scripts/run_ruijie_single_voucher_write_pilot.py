"""CLI runner for Ruijie Cloud Single-Voucher Write Pilot (Milestone M20)."""
import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.core.config import get_settings
from app.services.ruijie_write_pilot import (
    RuijieSingleVoucherWritePilot,
    RuijieWritePreflight,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("biconnect.m20_runner")


def main():
    parser = argparse.ArgumentParser(description="Ruijie Single Voucher Write Pilot (M20)")
    parser.add_argument("--preflight-only", action="store_true", help="Run Phase 0 preflight only")
    parser.add_argument("--dry-run", action="store_true", help="Run write pilot in dry run mode")
    parser.add_argument("--execute", action="store_true", help="Execute real voucher creation if preflight passes")
    args = parser.parse_args()

    settings = get_settings()
    preflight = RuijieWritePreflight(settings)

    if args.preflight_only or not args.execute:
        logger.info("Executing M20 Phase 0 Safety Preflight...")
        res = preflight.run_preflight()
        print("\n" + "=" * 60)
        print("M20 MANDATORY INVENTORY SAFETY PREFLIGHT RESULT")
        print("=" * 60)
        print(f"Passed:                {res.passed}")
        print(f"Status Code:           {res.status_code}")
        print(f"Message:               {res.message}")
        print(f"Cloud Voucher Present: {res.cloud_voucher_present} (status={res.cloud_voucher_status})")
        print(f"Local Voucher Status:  {res.local_voucher_status}")
        print(f"User Group Verified:   {res.user_group_verified}")
        print(f"Auth Profile Verified: {res.auth_profile_verified}")
        print("=" * 60)

        if not res.passed:
            print("\n[VERDICT]: M20_BLOCKED — STALE_PROVIDER_VOUCHER_RECONCILIATION_REQUIRED")
            return 1
        print("\n[VERDICT]: PREFLIGHT_PASSED — READY FOR AUTHORIZED WRITE PILOT")
        return 0

    # Real pilot execution requested
    pilot = RuijieSingleVoucherWritePilot(settings, preflight=preflight)
    exec_res = pilot.execute_pilot(quantity=1, dry_run=args.dry_run)
    print("\n" + "=" * 60)
    print("M20 WRITE PILOT EXECUTION RESULT")
    print("=" * 60)
    print(f"Success:            {exec_res.success}")
    print(f"Verdict:            {exec_res.verdict}")
    print(f"Operation ID:       {exec_res.operation_id}")
    print(f"POST Attempted:     {exec_res.post_attempted}")
    print(f"Provider UUID:      {exec_res.provider_uuid}")
    print(f"Masked Code:        {exec_res.masked_code}")
    print(f"Code Hash:          {exec_res.code_hash}")
    print(f"Staging Recorded:   {exec_res.staging_recorded}")
    print(f"Error:              {exec_res.error}")
    print("=" * 60)
    return 0 if exec_res.success else 1


if __name__ == "__main__":
    sys.exit(main())
