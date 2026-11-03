"""Run all backend tests with proper sys.path configuration."""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
os.environ["PYTHONPATH"] = str(BACKEND)

loader = unittest.defaultTestLoader
suite = loader.discover(start_dir=str(BACKEND / "tests"), pattern="test_*.py")

runner = unittest.TextTestRunner(verbosity=1)
result = runner.run(suite)

print(f"\n=======================================================")
print(f"TOTAL TESTS RUN : {result.testsRun}")
print(f"FAILURES        : {len(result.failures)}")
print(f"ERRORS          : {len(result.errors)}")
print(f"SKIPPED         : {len(result.skipped)}")
print(f"WAS SUCCESSFUL  : {result.wasSuccessful()}")
print(f"=======================================================")

if result.failures:
    print("\nFAILURES DETAIL:")
    for test, trace in result.failures:
        print(f"--- {test} ---")
        print(trace)

if result.errors:
    print("\nERRORS DETAIL:")
    for test, trace in result.errors:
        print(f"--- {test} ---")
        print(trace)

sys.exit(0 if result.wasSuccessful() else 1)

