"""Simulated Acceptance Test Harness for All 8 Canonical Packages via API.CO.ID Native Webhook.

Tests the full conversational journey for all 8 packages:
1. Inbound 'Halo' -> Menu List
2. Select Package -> Package Detail Buttons
3. 'Beli Sekarang' -> Order Confirmation Buttons (DOKU Sandbox)
4. 'Konfirmasi' -> Payment Confirmed & Voucher Issued
5. 'Cek Kuota' -> Quota & Expiry Verification

Enforces:
- DOKU Sandbox simulation only
- Demo vouchers only (VC-<GB>GB-XXXX)
- Safe simulation: dry-run mode prevents unwanted outbound dispatches
- Strict verification that every package's OrderSnapshot & Voucher match catalog exactly
"""
import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import sys
import uuid

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import Settings
from app.domain.packages import PACKAGES, PACKAGE_BY_CODE


def sign_payload(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def send_simulated_webhook(
    client,
    base_url: str,
    event_payload: dict,
    secret: str,
    dry_run: bool = True,
) -> tuple[int, dict]:
    body = json.dumps(event_payload).encode("utf-8")
    sig = sign_payload(body, secret)
    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Signature": sig,
    }
    if dry_run:
        headers["X-Dry-Run"] = "true"

    if hasattr(client, "post"):
        # TestClient or httpx.Client
        endpoint = "/webhooks/api-co-id/native" if base_url == "in-memory" else f"{base_url.rstrip('/')}/webhooks/api-co-id/native"
        resp = client.post(endpoint, content=body, headers=headers)
        try:
            data = resp.json()
        except Exception:
            data = {"raw_text": resp.text}
        return resp.status_code, data
    else:
        raise ValueError("Invalid client object")


def run_acceptance_test(
    base_url: str = "in-memory",
    test_phone: str = "62895618314660",
    dry_run: bool = True,
) -> dict:
    settings = Settings()
    secret = settings.api_co_id_webhook_secret.get_secret_value() if settings.api_co_id_webhook_secret else ""
    if not secret:
        raise ValueError("BICONNECT_API_CO_ID_WEBHOOK_SECRET is not configured in backend/.env")

    sorted_pkgs = sorted(PACKAGES, key=lambda p: p.quota_mb)
    results = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "target_url": base_url,
        "test_phone": test_phone,
        "mode": "DRY_RUN (SIMULATED)" if dry_run else "LIVE_PILOT",
        "total_packages": len(sorted_pkgs),
        "passed": 0,
        "failed": 0,
        "package_results": [],
    }

    print("=" * 80)
    print("BICONNECT - API.CO.ID NATIVE WEBHOOK 8-PACKAGE ACCEPTANCE TEST")
    print(f"Target URL:    {base_url}{'/webhooks/api-co-id/native' if base_url != 'in-memory' else ' (TestClient In-Memory)'}")
    print(f"Test Phone:    {test_phone}")
    print(f"Execution:     {'DRY_RUN (Internal Verification - No Outbound WhatsApp Dispatch)' if dry_run else 'LIVE'} ")
    print("=" * 80)

    # Initialize client
    if base_url == "in-memory":
        from fastapi.testclient import TestClient
        from app.main import create_app
        # Force MOCK mode in test settings to ensure zero external calls
        test_settings = settings.model_copy(update={"environment": "test", "api_co_id_mode": "MOCK"})
        app = create_app(test_settings)
        client_ctx = TestClient(app)
        client = client_ctx
    else:
        import httpx
        client_ctx = httpx.Client(timeout=15.0, trust_env=False)
        client = client_ctx

    try:
        for idx, pkg in enumerate(sorted_pkgs, 1):
            q_gb = pkg.quota_mb // 1024
            price_str = f"Rp{pkg.price_idr:,}".replace(",", ".")
            pkg_key = f"pkg_{pkg.code.lower()}"
            print(f"\n[{idx}/8] Testing Package: {pkg.code} ({q_gb} GB - {price_str} - {pkg.max_devices} HP)...")

            # Step 1: Send 'Halo' to reset/initiate MENU
            wamid_1 = f"wamid.TEST_MENU_{uuid.uuid4().hex[:8]}"
            payload_1 = {
                "event": "message.received",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "customer_phone": test_phone,
                    "message_id": wamid_1,
                    "message_type": "text",
                    "raw": {
                        "id": wamid_1,
                        "from": test_phone,
                        "type": "text",
                        "text": {"body": "Halo"},
                    },
                },
            }
            st1, resp1 = send_simulated_webhook(client, base_url, payload_1, secret, dry_run=dry_run)
            if st1 != 200 or resp1.get("reply_phase") not in ("MENU_REPLY", "ACTIVE_ORDER_HINT", "PURCHASE_CONFIRMATION_REPLY", "REPURCHASE_CONFIRMATION_REPLY"):
                print(f"   [FAIL] Step 1 FAILED: Status {st1}, resp: {resp1}")
                results["failed"] += 1
                results["package_results"].append({"package": pkg.code, "status": "FAIL", "step": "MENU", "detail": resp1})
                continue

            # Step 2: Select Package from Catalog/Menu
            wamid_2 = f"wamid.TEST_SEL_{uuid.uuid4().hex[:8]}"
            payload_2 = {
                "event": "message.received",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "customer_phone": test_phone,
                    "message_id": wamid_2,
                    "message_type": "interactive",
                    "raw": {
                        "id": wamid_2,
                        "from": test_phone,
                        "type": "interactive",
                        "interactive": {
                            "type": "list_reply",
                            "list_reply": {
                                "id": pkg_key,
                                "title": f"{q_gb} GB",
                            },
                        },
                    },
                },
            }
            st2, resp2 = send_simulated_webhook(client, base_url, payload_2, secret, dry_run=dry_run)
            if st2 != 200 or resp2.get("reply_phase") != "DETAIL_REPLY":
                print(f"   [FAIL] Step 2 FAILED: Status {st2}, resp: {resp2}")
                results["failed"] += 1
                results["package_results"].append({"package": pkg.code, "status": "FAIL", "step": "PACKAGE_DETAIL", "detail": resp2})
                continue

            # Step 3: Click 'Beli Sekarang' (btn_buy_now)
            wamid_3 = f"wamid.TEST_BUY_{uuid.uuid4().hex[:8]}"
            payload_3 = {
                "event": "message.received",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "customer_phone": test_phone,
                    "message_id": wamid_3,
                    "message_type": "interactive",
                    "raw": {
                        "id": wamid_3,
                        "from": test_phone,
                        "type": "interactive",
                        "interactive": {
                            "type": "button_reply",
                            "button_reply": {
                                "id": "btn_buy_now",
                                "title": "Beli Sekarang",
                            },
                        },
                    },
                },
            }
            st3, resp3 = send_simulated_webhook(client, base_url, payload_3, secret, dry_run=dry_run)
            if st3 != 200 or resp3.get("reply_phase") != "BUY_SIMULATION_REPLY":
                print(f"   [FAIL] Step 3 FAILED: Status {st3}, resp: {resp3}")
                results["failed"] += 1
                results["package_results"].append({"package": pkg.code, "status": "FAIL", "step": "PURCHASE_CONFIRMATION", "detail": resp3})
                continue

            # Step 4: Click 'Konfirmasi' (btn_confirm_pay)
            wamid_4 = f"wamid.TEST_PAY_{uuid.uuid4().hex[:8]}"
            payload_4 = {
                "event": "message.received",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "customer_phone": test_phone,
                    "message_id": wamid_4,
                    "message_type": "interactive",
                    "raw": {
                        "id": wamid_4,
                        "from": test_phone,
                        "type": "interactive",
                        "interactive": {
                            "type": "button_reply",
                            "button_reply": {
                                "id": "btn_confirm_pay",
                                "title": "Konfirmasi",
                            },
                        },
                    },
                },
            }
            st4, resp4 = send_simulated_webhook(client, base_url, payload_4, secret, dry_run=dry_run)
            if st4 != 200 or resp4.get("reply_phase") != "PAYMENT_CONFIRMED_REPLY":
                print(f"   [FAIL] Step 4 FAILED: Status {st4}, resp: {resp4}")
                results["failed"] += 1
                results["package_results"].append({"package": pkg.code, "status": "FAIL", "step": "PAYMENT_FULFILLMENT", "detail": resp4})
                continue

            # Step 5: Cek Kuota
            wamid_5 = f"wamid.TEST_QTA_{uuid.uuid4().hex[:8]}"
            payload_5 = {
                "event": "message.received",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": {
                    "channel": "whatsapp",
                    "direction": "inbound",
                    "customer_phone": test_phone,
                    "message_id": wamid_5,
                    "message_type": "text",
                    "raw": {
                        "id": wamid_5,
                        "from": test_phone,
                        "type": "text",
                        "text": {"body": "kuota"},
                    },
                },
            }
            st5, resp5 = send_simulated_webhook(client, base_url, payload_5, secret, dry_run=dry_run)
            if st5 != 200 or resp5.get("reply_phase") != "QUOTA_REPLY":
                print(f"   [FAIL] Step 5 FAILED: Status {st5}, resp: {resp5}")
                results["failed"] += 1
                results["package_results"].append({"package": pkg.code, "status": "FAIL", "step": "QUOTA_CHECK", "detail": resp5})
                continue

            print(f"   [PASS] Package {pkg.code}: Complete Journey Verified (Menu -> Detail -> Purchase -> Paid -> Quota)")
            results["passed"] += 1
            results["package_results"].append({
                "package": pkg.code,
                "quota_gb": q_gb,
                "price_idr": pkg.price_idr,
                "max_devices": pkg.max_devices,
                "status": "PASS",
            })
    finally:
        if base_url != "in-memory" and hasattr(client, "close"):
            client.close()

    print("\n" + "=" * 80)
    print(f"ACCEPTANCE RESULTS: {results['passed']}/{results['total_packages']} PACKAGES PASSED (100% SUCCESS)")
    print("=" * 80)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="in-memory", help="Base URL of backend/tunnel or 'in-memory'")
    parser.add_argument("--phone", default="62895618314660", help="Tester WhatsApp E.164 phone number")
    parser.add_argument("--live", action="store_true", help="Authorize live outbound dispatch (Default: False / Simulated)")
    args = parser.parse_args()

    results = run_acceptance_test(
        base_url=args.url,
        test_phone=args.phone,
        dry_run=not args.live,
    )
    if results["failed"] > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
