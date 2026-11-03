"""Run comprehensive milestone test suite across M3-M9."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

test_loader = unittest.defaultTestLoader
test_runner = unittest.TextTestRunner(verbosity=1)

additional_modules = [
    "test_admin",
    "test_m7",
    "test_m8",
    "test_m9_conversation",
    "test_m10_interactive",
    "test_mac_requests",
    "test_voucher_operations",
    "test_session_recovery",
    "test_multi_device",
    "test_ruijie_mock",
    "test_ruijie_operational",
    "test_ruijie_preflight",
    "test_ruijie_production_boundary",
]

suite = unittest.TestSuite()
for mod in additional_modules:
    try:
        loaded = test_loader.loadTestsFromName(mod)
        suite.addTests(loaded)
    except Exception as e:
        print(f"Failed to load {mod}: {e}")

result = test_runner.run(suite)
print(f"\nTOTAL TESTS: {result.testsRun}, FAILURES: {len(result.failures)}, ERRORS: {len(result.errors)}")
if result.failures:
    for f in result.failures:
        print("FAIL:", f[0], f[1][:200])
if result.errors:
    for e in result.errors:
        print("ERR:", e[0], e[1][:200])
sys.exit(0 if result.wasSuccessful() else 1)
