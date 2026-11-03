"""M3B preflight rehearsal. No LIVE switch, configuration loading or database I/O."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.integrations.ruijie_open_api.preflight import run_mock_preflight


def main():
    argparse.ArgumentParser(description='Ruijie OFFLINE MOCK preflight; never activates LIVE.').parse_args()
    report = run_mock_preflight()
    print(report.model_dump_json(indent=2))
    return 0 if report.status == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
