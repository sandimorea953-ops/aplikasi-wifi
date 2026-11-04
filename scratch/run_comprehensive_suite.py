"""Comprehensive Automated Test Runner with Exact Per-Suite Counting & Isolation."""
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))

# Strict Isolation: ensure unit test runs NEVER touch or wipe production vault!
ISOLATED_VAULT = BACKEND / "tests" / "test_isolated_vault.sqlite"
os.environ["BICONNECT_VAULT_DB_PATH"] = str(ISOLATED_VAULT)

MODULES = [
    # Priority P0 - P8 Dedicated Suites
    ("tests.test_payment_authorization_boundary", "P0: Payment Authorization & Bypass Prevention"),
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
    if ISOLATED_VAULT.exists():
        ISOLATED_VAULT.unlink(missing_ok=True)

    loader = unittest.defaultTestLoader
    runner = unittest.TextTestRunner(verbosity=0)
    
    table_rows = []
    grand_discovered = 0
    grand_executed = 0
    grand_passed = 0
    grand_failures = 0
    grand_errors = 0
    grand_skipped = 0
    
    start_time = time.time()
    
    for mod_name, description in MODULES:
        try:
            suite = loader.loadTestsFromName(mod_name)
            discovered = suite.countTestCases()
            res = runner.run(suite)
            
            skipped = len(res.skipped)
            failures = len(res.failures)
            errors = len(res.errors)
            executed = res.testsRun - skipped
            passed = res.testsRun - failures - errors - skipped
            
            grand_discovered += discovered
            grand_executed += executed
            grand_passed += passed
            grand_failures += failures
            grand_errors += errors
            grand_skipped += skipped
            
            status = "PASS" if (failures == 0 and errors == 0) else "FAIL"
            clean_name = mod_name.replace("tests.", "")
            table_rows.append((clean_name, discovered, executed, passed, failures, errors, skipped, status))
        except Exception as exc:
            clean_name = mod_name.replace("tests.", "")
            table_rows.append((clean_name, 0, 0, 0, 0, 1, 0, f"ERROR: {exc}"))
            grand_errors += 1
            
    elapsed = time.time() - start_time
    
    # Cleanup isolated test vault
    if ISOLATED_VAULT.exists():
        ISOLATED_VAULT.unlink(missing_ok=True)

    # Output formatting
    print("\n" + "=" * 105)
    print(f"{'TEST MODULE':<38} | {'DISC':<5} | {'EXEC':<5} | {'PASS':<5} | {'FAIL':<5} | {'ERR':<4} | {'SKIP':<5} | {'STATUS'}")
    print("-" * 105)
    for name, disc, exc, p, f, e, sk, s in table_rows:
        print(f"{name:<38} | {disc:<5} | {exc:<5} | {p:<5} | {f:<5} | {e:<4} | {sk:<5} | {s}")
    print("=" * 105)
    print(f"GRAND TOTALS: DISCOVERED: {grand_discovered} | EXECUTED: {grand_executed} | PASSED: {grand_passed} | FAILED: {grand_failures} | ERRORS: {grand_errors} | SKIPPED: {grand_skipped} | TIME: {elapsed:.2f}s")
    print("=" * 105 + "\n")
    
    return grand_failures == 0 and grand_errors == 0

if __name__ == "__main__":
    success = run_suite()
    sys.exit(0 if success else 1)
