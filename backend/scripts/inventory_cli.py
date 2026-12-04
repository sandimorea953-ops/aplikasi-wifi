"""BiConnect Voucher Inventory CLI Helper.

Supports:
1. Importing Ruijie Reyee Cloud CSV/JSON exports into real_voucher_inventory.
2. Checking inventory summary and available stock per package.
3. Viewing inventory items with strict code masking (RJ-***-1234) and zero secret leaks.
4. Validating stock before production switchover.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

# Ensure backend directory is in sys.path
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.config import get_settings
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.packages import PACKAGES, BOT_PACKAGES, ALL_PACKAGES, get_package_by_code
from app.domain.voucher_inventory import (
    InventoryStatus,
    VoucherImportRow,
    compute_code_hash,
    mask_voucher_code,
    parse_ruijie_csv_export,
    parse_ruijie_json_export,
)


def get_store(environment: str | None = None, db_path: str | Path | None = None) -> CustomerDataStore:
    if db_path:
        return CustomerDataStore(db_path=Path(db_path))
    vault_env = os.getenv("BICONNECT_VAULT_DB_PATH")
    if vault_env:
        return CustomerDataStore(db_path=Path(vault_env))
    env = (environment or os.getenv("ENVIRONMENT") or "production").lower()
    if env == "production":
        target = Path(__file__).resolve().parents[2] / ".private" / "customer_vault.sqlite"
    elif env == "sandbox":
        target = Path(__file__).resolve().parents[2] / ".private" / "sandbox_vault.sqlite"
    else:
        target = Path(__file__).resolve().parents[1] / "tests" / "test_isolated_vault.sqlite"
    return CustomerDataStore(db_path=target)


def cmd_import(args: argparse.Namespace) -> int:
    file_path = Path(args.file)
    if not file_path.exists():
        print(f"[ERROR] File not found: {file_path}", file=sys.stderr)
        return 1

    content = file_path.read_text(encoding="utf-8")
    ext = file_path.suffix.lower()

    if ext == ".json" or (args.format and args.format.lower() == "json"):
        rows, errs = parse_ruijie_json_export(content)
    elif ext in (".csv", ".tsv") or (args.format and args.format.lower() in ("csv", "tsv")):
        rows, errs = parse_ruijie_csv_export(content)
    else:
        # Auto-detect
        stripped = content.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            rows, errs = parse_ruijie_json_export(content)
        else:
            rows, errs = parse_ruijie_csv_export(content)

    print(f"[*] Parsed {len(rows)} valid vouchers from {file_path.name}")
    if errs:
        print(f"[!] Validation Warnings/Rejections ({len(errs)}):")
        for e in errs[:10]:
            print(f"    - {e}")
        if len(errs) > 10:
            print(f"    ... and {len(errs) - 10} more errors")

    if not rows:
        print("[ERROR] No valid voucher rows found to import.", file=sys.stderr)
        return 1

    store = get_store(args.environment, getattr(args, "db_path", None))
    result = store.import_inventory_batch(
        items=rows,
        operator_id=args.operator_id or "CLI_OPERATOR",
    )

    print("\n" + "=" * 60)
    print("IMPORT BATCH RESULT:")
    print(f"  Target DB       : {store.db_path.name}")
    print(f"  Batch ID        : {result.batch_id}")
    print(f"  Total Submitted : {result.total_submitted}")
    print(f"  Imported Count  : {result.imported_count}")
    print(f"  Duplicate Count : {result.duplicate_count}")
    print(f"  Invalid Count   : {result.invalid_count}")
    print("=" * 60)
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    store = get_store(args.environment, getattr(args, "db_path", None))
    summary = store.get_inventory_summary()

    print("\n" + "=" * 70)
    print(f"BICONNECT REAL VOUCHER INVENTORY SUMMARY ({store.db_path.name})")
    print("=" * 70)
    print(f"{'Package Code':<16} | {'Package Name':<20} | {'Price':<10} | {'Avail':<6} | {'Resv':<6} | {'Assigned':<8}")
    print("-" * 70)

    total_avail = 0
    total_resv = 0
    total_asgn = 0

    for pkg in ALL_PACKAGES:
        stats = summary.get(pkg.code, {"AVAILABLE": 0, "RESERVED": 0, "ASSIGNED": 0, "INVALID": 0})
        avail = stats.get("AVAILABLE", 0)
        resv = stats.get("RESERVED", 0)
        asgn = stats.get("ASSIGNED", 0)

        total_avail += avail
        total_resv += resv
        total_asgn += asgn

        print(f"{pkg.code:<16} | {pkg.display_name[:20]:<20} | Rp{pkg.price_idr:<8,} | {avail:<6} | {resv:<6} | {asgn:<8}")

    print("-" * 70)
    print(f"{'TOTAL':<16} | {'':<20} | {'':<10} | {total_avail:<6} | {total_resv:<6} | {total_asgn:<8}")
    print("=" * 70)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    store = get_store(args.environment, getattr(args, "db_path", None))
    pkg_filter = args.package_code.strip() if args.package_code else None
    status_filter = args.status.strip().upper() if args.status else None

    with store._get_connection() as conn:
        query = "SELECT inventory_id, package_code, voucher_code, status, assigned_order_id, created_at FROM real_voucher_inventory"
        conditions = []
        params = []
        if pkg_filter:
            conditions.append("package_code = ?")
            params.append(pkg_filter)
        if status_filter:
            conditions.append("status = ?")
            params.append(status_filter)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(args.limit or 50)

        rows = conn.execute(query, params).fetchall()

    print("\n" + "=" * 80)
    print(f"REAL VOUCHER INVENTORY LIST [MASKED] ({store.db_path.name})")
    print("=" * 80)
    print(f"{'Inventory ID':<16} | {'Package':<14} | {'Masked Code':<16} | {'Status':<10} | {'Order ID'}")
    print("-" * 80)

    for r in rows:
        masked = mask_voucher_code(r["voucher_code"])
        order_str = r["assigned_order_id"] or "-"
        print(f"{r['inventory_id']:<16} | {r['package_code']:<14} | {masked:<16} | {r['status']:<10} | {order_str}")

    print("-" * 80)
    print(f"Total Rows Displayed: {len(rows)}")
    print("=" * 80)
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    file_path = Path(args.file)
    if not file_path.exists():
        print(f"[ERROR] Preflight Failed: File not found: {file_path}", file=sys.stderr)
        return 1

    content = file_path.read_text(encoding="utf-8")
    ext = file_path.suffix.lower()

    if ext == ".json" or (args.format and args.format.lower() == "json"):
        rows, errs = parse_ruijie_json_export(content)
        detected_fmt = "JSON"
    elif ext in (".csv", ".tsv") or (args.format and args.format.lower() in ("csv", "tsv")):
        rows, errs = parse_ruijie_csv_export(content)
        detected_fmt = "TSV" if (ext == ".tsv" or (args.format and args.format.lower() == "tsv")) else "CSV"
    else:
        stripped = content.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            rows, errs = parse_ruijie_json_export(content)
            detected_fmt = "JSON (Auto-detected)"
        else:
            rows, errs = parse_ruijie_csv_export(content)
            detected_fmt = "CSV (Auto-detected)"

    store = get_store(args.environment, getattr(args, "db_path", None))

    print("\n" + "=" * 70)
    print("   BICONNECT - RUIJIE REAL VOUCHER EXPORT PREFLIGHT VALIDATION   ")
    print("=" * 70)
    print(f"  Target Environment : {args.environment} ({store.db_path.name})")
    print(f"  Source File        : {file_path.name}")
    print(f"  Detected Format    : {detected_fmt}")
    print(f"  Total Valid Rows   : {len(rows)}")
    print(f"  Total Syntax Errors: {len(errs)}")
    print("-" * 70)

    # 1. Package breakdown and duplicate checking
    pkg_counts: dict[str, int] = {}
    seen_codes: set[str] = set()
    internal_duplicates = 0

    for r in rows:
        pkg_counts[r.package_code] = pkg_counts.get(r.package_code, 0) + 1
        if r.voucher_code in seen_codes:
            internal_duplicates += 1
        else:
            seen_codes.add(r.voucher_code)

    # 2. Check for database duplicates using HMAC-SHA256 fingerprint
    db_duplicates = 0
    with store._get_connection() as conn:
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='real_voucher_inventory'"
        ).fetchone()
        if table_exists:
            for r in rows:
                code_h = compute_code_hash(store.store_secret, r.voucher_code)
                row = conn.execute("SELECT 1 FROM real_voucher_inventory WHERE code_hash = ?", (code_h,)).fetchone()
                if row:
                    db_duplicates += 1

    # 3. Check for official Ruijie Portal headers
    is_official_format = False
    if "csv" in detected_fmt.lower() or "tsv" in detected_fmt.lower():
        first_line = content.splitlines()[0].lower() if content.splitlines() else ""
        if ("voucher" in first_line or "pin" in first_line) and ("package" in first_line or "profile" in first_line or "user group" in first_line):
            is_official_format = True

    contract_status = "REAL_RUIJIE_EXPORT_VERIFIED" if is_official_format and len(rows) > 0 and len(errs) == 0 else "REAL_RUIJIE_EXPORT_UNVERIFIED"

    print("PREFLIGHT AUDIT SUMMARY:")
    print(f"  Internal In-File Duplicates : {internal_duplicates}")
    print(f"  Existing Database Duplicates: {db_duplicates}")
    print(f"  Contract Status             : {contract_status}")
    print("-" * 70)
    print("VALID VOUCHERS PER PACKAGE:")
    for pkg in ALL_PACKAGES:
        c = pkg_counts.get(pkg.code, 0)
        if c > 0 or pkg.code.startswith("BOT_"):
            print(f"  * {pkg.code:<22} ({pkg.display_name[:20]}): {c} vouchers")

    if errs:
        print("\n[!] VALIDATION WARNINGS & REJECTIONS:")
        for e in errs[:15]:
            print(f"  - {e}")
        if len(errs) > 15:
            print(f"  ... and {len(errs) - 15} more warnings")

    print("\n" + "=" * 70)
    if errs or internal_duplicates > 0:
        print(">>> PREFLIGHT VERDICT: WARNINGS_FOUND (Review errors before importing) <<<")
    else:
        print(">>> PREFLIGHT VERDICT: READY_FOR_IMPORT <<<")
    print("=" * 70 + "\n")
    return 0


def main():
    parser = argparse.ArgumentParser(description="BiConnect Voucher Inventory Operator CLI")
    parser.add_argument("--environment", choices=["production", "sandbox", "test"], default="production", help="Target vault environment")
    parser.add_argument("--db-path", help="Explicit path to SQLite customer vault database")

    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: preflight
    p_preflight = subparsers.add_parser("preflight", help="Validate Ruijie CSV/TSV/JSON file without importing")
    p_preflight.add_argument("--file", "-f", required=True, help="Path to Ruijie CSV/TSV/JSON file")
    p_preflight.add_argument("--format", choices=["csv", "tsv", "json", "auto"], default="auto", help="File format")

    # Subcommand: import
    p_import = subparsers.add_parser("import", help="Import vouchers from CSV, TSV, or JSON file")
    p_import.add_argument("--file", "-f", required=True, help="Path to Ruijie CSV/TSV/JSON file")
    p_import.add_argument("--operator-id", "-o", default="OP-ADMIN", help="Operator ID for audit ledger")
    p_import.add_argument("--format", choices=["csv", "tsv", "json", "auto"], default="auto", help="File format")

    # Subcommand: summary
    subparsers.add_parser("summary", help="Show stock count per package")

    # Subcommand: list
    p_list = subparsers.add_parser("list", help="List vouchers with masked codes")
    p_list.add_argument("--package-code", "-p", help="Filter by package code")
    p_list.add_argument("--status", "-s", choices=["AVAILABLE", "RESERVED", "ASSIGNED", "INVALID"], help="Filter by status")
    p_list.add_argument("--limit", "-n", type=int, default=50, help="Max items to list")

    args = parser.parse_args()

    if args.command == "preflight":
        sys.exit(cmd_preflight(args))
    elif args.command == "import":
        sys.exit(cmd_import(args))
    elif args.command == "summary":
        sys.exit(cmd_summary(args))
    elif args.command == "list":
        sys.exit(cmd_list(args))


if __name__ == "__main__":
    main()
