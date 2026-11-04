"""Run backend test suite with proper path setup."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

test_loader = unittest.defaultTestLoader
test_runner = unittest.TextTestRunner(verbosity=1)

# Select key test files across milestones
test_modules = [
    # New priority P0-P11 test suites
    "tests.test_package_integrity",
    "tests.test_payment_separation",
    "tests.test_kelola_perangkat",
    "tests.test_universal_whatsapp",
    "tests.test_reminders_and_templates",
    "tests.test_repurchase_flow",
    # Core regression suites
    "tests.test_packages_contract",
    "tests.test_biconnect_navigation",
    "tests.test_api_co_id_webhook_endpoint",
    "tests.test_whatsapp_interactive_end_to_end",
    "tests.test_unlimited_whatsapp_mode",
    "tests.test_ai_policy_engine",
    "tests.test_ruijie_gate",
    "tests.test_doku_crypto",
    "tests.test_data_contracts",
    "tests.test_foundation",
]

suite = unittest.TestSuite()
for mod in test_modules:
    try:
        loaded = test_loader.loadTestsFromName(mod)
        suite.addTests(loaded)
    except Exception as e:
        print(f"Failed to load {mod}: {e}")

result = test_runner.run(suite)
print(f"\nTOTAL TESTS: {result.testsRun}, FAILURES: {len(result.failures)}, ERRORS: {len(result.errors)}")
sys.exit(0 if result.wasSuccessful() else 1)
