#!/usr/bin/env python3
"""Run all BiConnect backend regression test suites with comprehensive metrics."""
import os
import sys
import time
import unittest
from pathlib import Path

repo_root = Path(__file__).resolve().parents[2]
backend_dir = repo_root / "backend"
site_packages = backend_dir / ".venv" / "Lib" / "site-packages"

if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))
test_dir_path = backend_dir / "tests"
if str(test_dir_path) not in sys.path:
    sys.path.insert(0, str(test_dir_path))
if site_packages.is_dir() and str(site_packages) not in sys.path:
    sys.path.insert(0, str(site_packages))

# Environment safety configuration
os.environ["BICONNECT_ENVIRONMENT"] = "test"
os.environ.pop("BICONNECT_API_CO_ID_MODE", None)
os.environ["BICONNECT_DOKU_MODE"] = "sandbox"
os.environ["BICONNECT_RUIJIE_MODE"] = "mock"
os.environ["BICONNECT_LIVE_WRITES_DISABLED"] = "true"
import tempfile
temp_dir = tempfile.mkdtemp(prefix="biconnect_test_vault_")
os.environ["BICONNECT_VAULT_DB_PATH"] = str(Path(temp_dir) / "test_runner.sqlite")

def run_tests():
    start_time = time.time()
    test_files = sorted([f.stem for f in test_dir_path.glob("test_*.py") if f.is_file()])
    total_modules = len(test_files)
    
    print(f"Discovered {total_modules} test modules in {test_dir_path}")
    sys.stdout.flush()
    
    total_discovered = 0
    total_executed = 0
    total_passed = 0
    total_failures = 0
    total_errors = 0
    total_module_import_errors = 0
    total_skipped = 0
    all_failure_details = []
    all_error_details = []
    
    loader = unittest.TestLoader()
    
    for idx, mod_name in enumerate(test_files, 1):
        mod_start = time.time()
        # Reset environment safety defaults for each module
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        os.environ.pop("BICONNECT_API_CO_ID_MODE", None)
        os.environ["BICONNECT_DOKU_MODE"] = "sandbox"
        os.environ["BICONNECT_RUIJIE_MODE"] = "mock"
        os.environ["BICONNECT_LIVE_WRITES_DISABLED"] = "true"
        try:
            from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
            WhatsAppSimulatorService.reset_instance()
        except Exception:
            pass
        
        try:
            suite = loader.loadTestsFromName(mod_name)
        except Exception as e:
            print(f"[{idx:3d}/{total_modules}] {mod_name} ... IMPORT_ERROR: {e}")
            sys.stdout.flush()
            total_module_import_errors += 1
            all_error_details.append((mod_name, str(e)))
            continue
            
        stream = open(os.devnull, "w")
        runner = unittest.TextTestRunner(stream=stream, verbosity=0)
        result = runner.run(suite)
        mod_elapsed = time.time() - mod_start
        
        m_executed = result.testsRun
        m_skipped = len(result.skipped)
        m_failures = len(result.failures)
        m_errors = len(result.errors)
        m_passed = m_executed - m_skipped - m_failures - m_errors
        m_discovered = m_executed
        
        total_discovered += m_discovered
        total_executed += m_executed - m_skipped
        total_passed += m_passed
        total_skipped += m_skipped
        total_failures += m_failures
        total_errors += m_errors
        
        status_tag = "PASS"
        if m_failures > 0 or m_errors > 0:
            status_tag = f"FAIL (F:{m_failures}, E:{m_errors})"
            for t, trace in result.failures:
                all_failure_details.append((f"{mod_name}::{t}", trace))
            for t, trace in result.errors:
                all_error_details.append((f"{mod_name}::{t}", trace))
                
        print(f"[{idx:3d}/{total_modules}] {mod_name} ... {status_tag} ({m_passed} passed, {m_skipped} skipped, {m_failures} failed, {m_errors} errors in {mod_elapsed:.2f}s)")
        sys.stdout.flush()

    total_elapsed = time.time() - start_time
    print("\n" + "=" * 60)
    print(" BICONNECT BACKEND REGRESSION TEST SUMMARY")
    print("=" * 60)
    print(f" MODULES:     {total_modules}")
    print(f" DISCOVERED:  {total_discovered}")
    print(f" EXECUTED:    {total_executed}")
    print(f" PASSED:      {total_passed}")
    print(f" FAILED:      {total_failures}")
    print(f" ERRORS:      {total_errors}")
    print(f" IMPORT ERRORS: {total_module_import_errors}")
    print(f" SKIPPED:     {total_skipped}")
    print(f" ELAPSED:     {total_elapsed:.2f} seconds")
    print("=" * 60)
    sys.stdout.flush()

    if total_failures > 0 or total_errors > 0 or total_module_import_errors > 0:
        print("\nFAILURES / ERRORS:")
        for test, trace in all_failure_details:
            print(f"[FAIL] {test}:\n{trace}\n")
        for test, trace in all_error_details:
            print(f"[ERROR] {test}:\n{trace}\n")
        sys.stdout.flush()
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(run_tests())
