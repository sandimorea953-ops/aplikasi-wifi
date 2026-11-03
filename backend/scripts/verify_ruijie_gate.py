"""Offline-only authorization rehearsal with a persistent local audit file."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import Settings
from app.integrations.ruijie_open_api.offline_gate import (
    AppendOnlyAudit, OfflineAuthority, execute_offline_gate, smoke_plan,
)


def main():
    parser = argparse.ArgumentParser(description='TEST-ONLY fake authorization. No LIVE support.')
    parser.add_argument('--audit-log', required=True, type=Path, help='Private local append-only audit path')
    args = parser.parse_args()
    try:
        config = Settings.model_construct(environment='test', ruijie_open_api_transport_mode='MOCK')
        authority = OfflineAuthority(config, AppendOnlyAudit(args.audit_log))
        plan = smoke_plan()
        permit = authority.issue_fixture(plan)
        report = execute_offline_gate(config, authority, permit, plan)
        print(report.model_dump_json(indent=2))
        return 0 if report.status == 'PASS' else 1
    except Exception:
        print('{"status":"BLOCKED","source":"MOCK","live_verified":false}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
