"""Comprehensive Automated Test Runner with Exact Per-Suite Counting."""
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

MODULES = [
    # Priority P0 - P8 Dedicated Suites
    ("tests.test_all_package_integrity", "Full 8-Package & 64-Transition Matrix Integrity"),
    ("tests.test_package_integrity", "P0: Package Integrity & Anti-Bug 190GB"),
    ("tests.test_payment_separation", "P1: Payment Flow & Order Separation"),
    ("tests.test_kelola_perangkat", "P2: Unified Kelola Perangkat & Unbind Queue"),
    ("tests.test_simple_voucher_unbind", "Simple Voucher Code Unbind Workflow"),
    ("tests.test_universal_whatsapp", "P3: Universal Text & Order Context Guard"),
    ("tests.test_reminders_and_templates", "P5-P7: Reminder Evaluation & Templates"),
    ("tests.test_reminder_worker_e2e", "P5-P7: Background Polling Worker E2E"),
    ("tests.test_repurchase_flow", "P8: Repurchase & Dynamic Pricing"),
    
    # Core Architecture & Regression Suites
    ("tests.test_packages_contract", "Package Domain & Canonical Values"),
    ("tests.test_biconnect_navigation", "Customer Navigation & Breadcrumb FSM"),
    ("tests.test_api_co_id_webhook_endpoint", "API.CO.ID Native Webhook Ingress"),
    ("tests.test_whatsapp_interactive_end_to_end", "Native Interactive List & Button Wire"),
    ("tests.test_unlimited_whatsapp_mode", "Unlimited Outbound Guardrails"),
    ("tests.test_ai_policy_engine", "Security & AI Prompt Injection Policy"),
    ("tests.test_ruijie_gate", "Ruijie Gate & Read-Only Safety"),
    ("tests.test_doku_crypto", "DOKU HMAC-SHA256 Sandbox Crypto"),
    ("tests.test_data_contracts", "Database & Pydantic Data Contracts"),
    ("tests.test_foundation", "System Foundations & Config"),
    ("tests.test_meta_whatsapp_e2e", "Meta WhatsApp E2E Verification"),
    ("tests.test_admin", "Admin Operations & Security Boundaries"),
    ("tests.test_migration_schema_parity", "SQLite to PostgreSQL Schema Parity"),
    ("tests.test_master_e2e_acceptance", "Phase F: Deterministic Master E2E 21-Step Journey"),
    ("tests.test_independent_price_integrity", "Critical Price Decoupling & Payment Safety"),
]

def run_suite():
    loader = unittest.defaultTestLoader
    runner = unittest.TextTestRunner(verbosity=0)
    
    table_rows = []
    grand_total = 0
    grand_passed = 0
    grand_failures = 0
    grand_errors = 0
    
    start_time = time.time()
    
    for mod_name, description in MODULES:
        try:
            suite = loader.loadTestsFromName(mod_name)
            count = suite.countTestCases()
            res = runner.run(suite)
            passed = count - len(res.failures) - len(res.errors)
            grand_total += count
            grand_passed += passed
            grand_failures += len(res.failures)
            grand_errors += len(res.errors)
            status = "PASS" if res.wasSuccessful() else "FAIL"
            
            clean_name = mod_name.replace("tests.", "")
            table_rows.append((clean_name, count, passed, len(res.failures), len(res.errors), status))
        except Exception as exc:
            clean_name = mod_name.replace("tests.", "")
            table_rows.append((clean_name, 0, 0, 0, 1, f"ERROR: {exc}"))
            grand_errors += 1
            
    elapsed = time.time() - start_time
    
    # Output formatting
    print("\n" + "=" * 90)
    print(f"{'TEST MODULE':<38} | {'TESTS':<6} | {'PASS':<6} | {'FAIL':<6} | {'ERR':<5} | {'STATUS'}")
    print("-" * 90)
    for name, cnt, p, f, e, s in table_rows:
        print(f"{name:<38} | {cnt:<6} | {p:<6} | {f:<6} | {e:<5} | {s}")
    print("=" * 90)
    print(f"GRAND TOTAL: {grand_total} TESTS RUN | {grand_passed} PASSED | {grand_failures} FAILED | {grand_errors} ERRORS | TIME: {elapsed:.2f}s")
    print("=" * 90 + "\n")
    
    return grand_failures == 0 and grand_errors == 0

if __name__ == "__main__":
    success = run_suite()
    sys.exit(0 if success else 1)
