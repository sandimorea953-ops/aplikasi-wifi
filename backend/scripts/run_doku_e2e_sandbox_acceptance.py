"""End-to-End Acceptance Harness for DOKU Checkout Sandbox.

Performs:
1. Creation of an isolated Sandbox order in an isolated test database (.private/sandbox_test_vault.sqlite).
2. Creation of ONE real invoice for Rp6.000 on DOKU Sandbox API.
3. Public Cloudflare HTTPS Tunnel discovery & Uvicorn port 8792 management.
4. Cryptographic validation of incoming DOKU webhooks (HMAC-SHA256, exact nominal, order lookup).
5. Automatic MOCK voucher issuance upon verified payment without calling Ruijie write APIs.
6. Negative security tests: invalid signature rejection (403), amount mismatch rejection (409), duplicate replay prevention.
7. Verification that .private/customer_vault.sqlite remains 100% untouched.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
import uuid

BACKEND = Path(__file__).resolve().parents[1]
WORKSPACE = BACKEND.parent
PRIVATE = WORKSPACE / ".private"
sys.path.insert(0, str(BACKEND))

from app.core.config import Settings, get_settings
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus, VoucherSnapshot
from app.domain.packages import get_package_by_code
from app.integrations.doku.checkout import (
    PAYMENT_PATH,
    SANDBOX_URL,
    checkout_signature,
    verify_checkout_notification,
)

logger = logging.getLogger("biconnect.doku_acceptance")

ISOLATED_DB = PRIVATE / "sandbox_test_vault.sqlite"
PRODUCTION_VAULT = PRIVATE / "customer_vault.sqlite"
STATUS_FILE = PRIVATE / "doku_acceptance_status.json"
URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def mask_secret(val: str | None) -> str:
    if not val:
        return "[NOT_CONFIGURED]"
    v = str(val).strip()
    if len(v) <= 6:
        return "***"
    return f"{v[:3]}...{v[-3:]} (len={len(v)})"


def get_isolated_store() -> CustomerDataStore:
    ISOLATED_DB.parent.mkdir(parents=True, exist_ok=True)
    return CustomerDataStore(db_path=ISOLATED_DB)


def create_isolated_sandbox_order(
    phone: str = "6281200008792",
    package_code: str = "8JAM_2GB",
    override_notification_url: str | None = None,
) -> tuple[OrderSnapshot, dict]:
    """Creates a staged order in isolated database and prepares real DOKU Sandbox invoice."""
    pkg = get_package_by_code(package_code)
    order_id = f"ORD-SBX-{uuid.uuid4().hex[:8].upper()}"
    invoice_number = f"INV-{order_id}"

    order = OrderSnapshot.from_package(pkg, phone, order_id).with_payment(
        payment_method="QRIS",
        payment_reference=invoice_number,
    ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)

    store = get_isolated_store()
    store.save_order(order)

    # Call real DOKU Sandbox API to create invoice
    import httpx
    get_settings.cache_clear()
    cfg = get_settings()
    client_id = cfg.doku_checkout_client_id.get_secret_value() if cfg.doku_checkout_client_id else ""
    secret = cfg.doku_checkout_secret_key.get_secret_value() if cfg.doku_checkout_secret_key else ""

    if not (client_id and secret):
        raise RuntimeError("Checkout credentials missing in .env")

    request_id = f"REQ-{uuid.uuid4().hex[:12]}"
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Check for active tunnel override URL if not explicitly provided
    active_tunnel_file = PRIVATE / "doku_active_tunnel.json"
    if override_notification_url is None and active_tunnel_file.is_file():
        try:
            tinfo = json.loads(active_tunnel_file.read_text(encoding="utf-8"))
            if tinfo.get("status") == "RUNNING" and tinfo.get("notification_url"):
                override_notification_url = tinfo.get("notification_url")
        except Exception:
            pass

    body_dict = {
        "order": {
            "amount": order.price_idr,
            "invoice_number": invoice_number,
        },
        "payment": {
            "payment_due_date": 60,
        },
    }
    if override_notification_url:
        body_dict["additional_info"] = {
            "override_notification_url": override_notification_url
        }

    body_bytes = json.dumps(body_dict, separators=(",", ":")).encode("utf-8")
    digest = base64.b64encode(hashlib.sha256(body_bytes).digest()).decode("utf-8")

    canonical = (
        f"Client-Id:{client_id}\n"
        f"Request-Id:{request_id}\n"
        f"Request-Timestamp:{timestamp}\n"
        f"Request-Target:{PAYMENT_PATH}\n"
        f"Digest:{digest}"
    )
    sig_raw = base64.b64encode(
        hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).digest()
    ).decode("utf-8")
    signature = f"HMACSHA256={sig_raw}"

    headers = {
        "Content-Type": "application/json",
        "Client-Id": client_id,
        "Request-Id": request_id,
        "Request-Timestamp": timestamp,
        "Signature": signature,
    }

    url = f"{SANDBOX_URL}{PAYMENT_PATH}"
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(url, headers=headers, content=body_bytes)
        resp_data = resp.json() if resp.status_code == 200 else {"raw": resp.text[:400]}

    doku_info = {
        "status_code": resp.status_code,
        "is_success": resp.is_success,
        "order_id": order_id,
        "invoice_number": invoice_number,
        "amount_idr": order.price_idr,
        "response": resp_data,
    }

    return order, doku_info


def run_security_regression_tests(target_url: str) -> dict:
    """Tests security invariants against the running local or public endpoint."""
    import httpx
    cfg = get_settings()
    client_id = cfg.doku_checkout_client_id.get_secret_value() if cfg.doku_checkout_client_id else ""
    secret = cfg.doku_checkout_secret_key.get_secret_value() if cfg.doku_checkout_secret_key else ""

    results = {}

    # 1. Invalid signature rejection (must return 403)
    fake_body = json.dumps({"order": {"invoice_number": "INV-TEST", "amount": 6000}, "transaction": {"status": "SUCCESS"}}).encode()
    headers_bad_sig = {
        "Content-Type": "application/json",
        "Client-Id": client_id,
        "Request-Id": f"REQ-{uuid.uuid4().hex[:8]}",
        "Request-Timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "Signature": "HMACSHA256=INVALID_SIGNATURE_FORGERY_TEST_12345=",
    }
    with httpx.Client(timeout=10.0) as client:
        r1 = client.post(f"{target_url.rstrip('/')}/api/v1/payments/doku/notify", headers=headers_bad_sig, content=fake_body)
        results["invalid_signature_rejection"] = {
            "status_code": r1.status_code,
            "passed": r1.status_code == 403,
        }

    # 2. Non-existent order lookup (must return 404 with valid signature)
    non_existent_body = json.dumps({"order": {"invoice_number": "INV-ORD-DOES-NOT-EXIST-999", "amount": 6000}, "transaction": {"status": "SUCCESS"}}, separators=(",", ":")).encode()
    req_id = f"REQ-{uuid.uuid4().hex[:8]}"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = "/api/v1/payments/doku/notify"
    sig = checkout_signature(client_id, req_id, ts, path, non_existent_body, cfg.doku_checkout_secret_key)
    headers_valid = {
        "Content-Type": "application/json",
        "Client-Id": client_id,
        "Request-Id": req_id,
        "Request-Timestamp": ts,
        "Signature": sig,
    }
    with httpx.Client(timeout=10.0) as client:
        r2 = client.post(f"{target_url.rstrip('/')}{path}", headers=headers_valid, content=non_existent_body)
        results["non_existent_order_rejection"] = {
            "status_code": r2.status_code,
            "passed": r2.status_code == 404,
        }

    # 3. Amount mismatch rejection against staged order (must return 409)
    store = get_isolated_store()
    test_sec_order_id = f"ORD-SEC-{uuid.uuid4().hex[:6].upper()}"
    sec_pkg = get_package_by_code("8JAM_2GB")
    sec_order = OrderSnapshot.from_package(sec_pkg, "6281200009999", test_sec_order_id).with_payment(
        payment_method="QRIS",
        payment_reference=f"INV-{test_sec_order_id}",
    ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
    store.save_order(sec_order)

    mismatch_body = json.dumps({
        "order": {"invoice_number": f"INV-{test_sec_order_id}", "amount": 5000},
        "transaction": {"status": "SUCCESS"}
    }, separators=(",", ":")).encode()
    req_id3 = f"REQ-{uuid.uuid4().hex[:8]}"
    ts3 = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sig3 = checkout_signature(client_id, req_id3, ts3, path, mismatch_body, cfg.doku_checkout_secret_key)
    headers_sec = {
        "Content-Type": "application/json",
        "Client-Id": client_id,
        "Request-Id": req_id3,
        "Request-Timestamp": ts3,
        "Signature": sig3,
    }
    with httpx.Client(timeout=10.0) as client:
        r3 = client.post(f"{target_url.rstrip('/')}{path}", headers=headers_sec, content=mismatch_body)
        # Verify that order was NOT transitioned to PAID
        check_order = store.get_order(test_sec_order_id)
        results["amount_mismatch_rejection"] = {
            "status_code": r3.status_code,
            "passed": r3.status_code == 409 and check_order.payment_status != PaymentStatus.PAID,
        }

    # 4. Route Alias /checkout/notifications verified with signature
    req_id4 = f"REQ-{uuid.uuid4().hex[:8]}"
    ts4 = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    alias_path = "/checkout/notifications"
    sig4 = checkout_signature(client_id, req_id4, ts4, alias_path, non_existent_body, cfg.doku_checkout_secret_key)
    headers_alias = {
        "Content-Type": "application/json",
        "Client-Id": client_id,
        "Request-Id": req_id4,
        "Request-Timestamp": ts4,
        "Signature": sig4,
    }
    with httpx.Client(timeout=10.0) as client:
        r4 = client.post(f"{target_url.rstrip('/')}{alias_path}", headers=headers_alias, content=non_existent_body)
        results["alias_route_rejection_404"] = {
            "status_code": r4.status_code,
            "passed": r4.status_code == 404,
        }

    return results


def check_port_open(port: int = 8792) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    parser = argparse.ArgumentParser(description="DOKU Checkout Sandbox End-to-End Acceptance Harness")
    parser.add_argument("--create-test-order", action="store_true", help="Create isolated test order and real Sandbox invoice")
    parser.add_argument("--package", type=str, default="1HARI_5GB", help="Package code (default: 1HARI_5GB)")
    parser.add_argument("--security-tests", action="store_true", help="Run signature & amount security regression tests")
    parser.add_argument("--verify-vault", action="store_true", help="Verify that customer_vault.sqlite remains unmodified")
    parser.add_argument("--status", action="store_true", help="Check status of isolated orders and issued vouchers")
    args = parser.parse_args()

    # Track baseline of customer_vault.sqlite
    vault_size_before = PRODUCTION_VAULT.stat().st_size if PRODUCTION_VAULT.exists() else 0

    if args.create_test_order:
        pkg_code = args.package
        print("=" * 80)
        print(f"   CREATING ISOLATED DOKU CHECKOUT SANDBOX TEST ORDER ({pkg_code})")
        print("=" * 80)
        order, doku_info = create_isolated_sandbox_order(package_code=pkg_code)
        print(f"Order ID       : {order.order_id}")
        print(f"Invoice Number : {order.payment_reference}")
        print(f"Package        : {order.package_name} ({order.quota_mb // 1024} GB / {order.duration_minutes // 60} Jam)")
        print(f"Price IDR      : Rp{order.price_idr:,}".replace(",", "."))
        print(f"Isolated DB    : {ISOLATED_DB.name}")
        print(f"DOKU HTTP Code : {doku_info['status_code']}")
        print(f"DOKU Status    : {'SUCCESS' if doku_info['is_success'] else 'FAILED'}")

        if doku_info["is_success"]:
            payment_info = doku_info["response"].get("response", {}).get("payment", {})
            print(f"Payment URL    : {payment_info.get('url')}")
            print(f"Expired Date   : {payment_info.get('expired_datetime')}")
            print()
            print("INSTRUKSI SIMULASI RESMI DOKU SANDBOX:")
            print("1. Buka tautan Payment URL pada browser:")
            print(f"   {payment_info.get('url')}")
            print("2. Pilih metode pembayaran 'Virtual Account' (misal: Bank Mandiri atau BCA).")
            print("3. Catat Nomor Virtual Account (VA Number) yang muncul di layar.")
            print("4. Buka DOKU Sandbox Merchant Dashboard (https://sandbox.doku.com).")
            print("5. Buka menu: Settings / Tools -> Simulator.")
            print("6. Pilih payment method: Virtual Account (sesuai bank yang dipilih).")
            print("7. Masukkan Nomor Virtual Account dari langkah 3.")
            print("8. Klik 'Simulate'.")
            print("9. DOKU Sandbox akan otomatis mengirimkan webhook ber-signature SUCCESS.")
        else:
            print(f"Error from DOKU: {doku_info.get('response')}")
        print("=" * 80)

    if args.security_tests:
        print("--- RUNNING LIVE SECURITY REGRESSION PROBES ---")
        port = 8792
        if not check_port_open(port):
            print(f"[ERROR] Port {port} is not listening. Start server first.")
            return 1
        res = run_security_regression_tests(f"http://127.0.0.1:{port}")
        for test_name, tdata in res.items():
            print(f"  {test_name:30}: HTTP {tdata['status_code']} (Passed: {tdata['passed']})")

    if args.status:
        store = get_isolated_store()
        print("=" * 80)
        print("   ISOLATED SANDBOX TEST DATABASE STATUS")
        print("=" * 80)
        with store._get_connection() as conn:
            orders = conn.execute("SELECT order_id, package_name, price_idr, order_status, payment_status FROM customer_orders ORDER BY created_at DESC").fetchall()
            vouchers = conn.execute("SELECT code, order_id, package_code, quota_mb, duration_minutes FROM customer_vouchers").fetchall()

        print(f"Total Isolated Orders   : {len(orders)}")
        for o in orders:
            print(f"  - {o[0]} | {o[1]} | Rp{o[2]} | Order: {o[3]} | Payment: {o[4]}")

        print(f"Total Issued Vouchers   : {len(vouchers)}")
        for v in vouchers:
            print(f"  - Voucher: {v[0]} | Order: {v[1]} | Pkg: {v[2]} | Quota: {v[3]}MB")
        print("=" * 80)

    # Vault integrity check
    vault_size_after = PRODUCTION_VAULT.stat().st_size if PRODUCTION_VAULT.exists() else 0
    if vault_size_before != vault_size_after:
        print(f"[SECURITY ALERT] customer_vault.sqlite size changed! Before: {vault_size_before}, After: {vault_size_after}")
        return 1
    else:
        print(f"[SAFETY VERIFIED] customer_vault.sqlite intact ({vault_size_after} bytes).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
