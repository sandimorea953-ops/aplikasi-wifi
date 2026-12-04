"""M35 interactive mock end-to-end coverage; never uses live WhatsApp or payment transports."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import secrets
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from fastapi import HTTPException
import httpx
from pydantic import SecretStr

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"
import sys

for _path in (_BACKEND_DIR, _APP_DIR, _VENV_PACKAGES):
    if _path.exists() and str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from app.api.doku_webhook import process_checkout_notification  # noqa: E402
from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.domain.packages import BOT_PACKAGE_BY_CODE, BOT_PACKAGES  # noqa: E402
from app.integrations.doku.checkout import checkout_signature  # noqa: E402
from app.services.baileys_catalog_lifecycle import BaileysCatalogLifecycleManager  # noqa: E402
from app.services.whatsapp_catalog_bot import (  # noqa: E402
    SandboxCheckoutAuthorization,
    WhatsAppInteractiveCatalogBot,
)


class M35InteractiveMockE2ETests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.vault_path = self.root / "vault.sqlite"
        self.stop_file = self.root / "emergency.stop"
        self.stop_file.write_text("M35_MOCK_TEST_STOP_REMAINS_ACTIVE", encoding="utf-8")
        self.client_id = "M35-DOKU-SANDBOX-CLIENT"
        self.checkout_secret = SecretStr(secrets.token_urlsafe(32))
        self.settings = Settings(
            _env_file=None,
            environment="test",
            catalog_mode="BOT",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=True,
            live_writes_disabled=True,
            use_voucher_inventory=False,
            doku_mode="sandbox",
            doku_production_enabled=False,
            doku_checkout_client_id=SecretStr(self.client_id),
            doku_checkout_secret_key=self.checkout_secret,
            doku_checkout_access_confirmed=True,
            doku_checkout_enabled=True,
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            experimental_baileys_enabled=True,
            baileys_bot_catalog_enabled=True,
            baileys_live_outbound_authorized=False,
            direct_adapter_enabled=True,
            direct_adapter_test_sender=BOT_NUMBER_E164,
            api_co_id_pilot_stop_file=str(self.stop_file),
        )
        self.store = CustomerDataStore(db_path=self.vault_path)
        self.sandbox_auth = SandboxCheckoutAuthorization(
            authorized=True,
            authorization_ref="M35-TEMPORARY-MOCK-TEST",
            sandbox_only=True,
            allowlisted_phones=(APPROVED_TEST_CUSTOMER_E164,),
        )
        self.manager = BaileysCatalogLifecycleManager(
            settings=self.settings,
            store=self.store,
            repo_root=_ROOT_DIR,
            stop_file_path=self.stop_file,
            sandbox_auth=self.sandbox_auth,
        )
        self.manager.handle_connection_update(
            connection_status="open",
            authenticated_account=f"{BOT_NUMBER_E164}:7@s.whatsapp.net",
            session_valid=True,
            session_id="m35-temp-session",
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def _doku_callback(self, order_id: str, amount: int, *, valid_signature: bool) -> dict:
        body = json.dumps(
            {
                "order": {
                    "invoice_number": f"INV-{order_id}",
                    "amount": amount,
                    "currency": "IDR",
                },
                "transaction": {"status": "SUCCESS"},
            },
            separators=(",", ":"),
        ).encode("utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request_id = "M35-MOCK-CALLBACK-001"
        signature = checkout_signature(
            client_id=self.client_id,
            request_id=request_id,
            timestamp=timestamp,
            request_target="/api/v1/payments/doku/notify",
            body=body,
            secret=self.checkout_secret,
        )
        if not valid_signature:
            signature = "HMACSHA256=invalid"
        return process_checkout_notification(
            raw_body=body,
            headers={
                "client-id": self.client_id,
                "request-id": request_id,
                "request-timestamp": timestamp,
                "signature": signature,
                "content-type": "application/json",
            },
            target_path="/api/v1/payments/doku/notify",
            settings=self.settings,
            store=self.store,
        )

    def _mock_doku_checkout(
        self,
        url: str,
        *,
        headers: dict[str, str],
        content: bytes,
    ) -> httpx.Response:
        self.assertEqual(url, "https://api-sandbox.doku.com/checkout/v1/payment")
        self.assertEqual(headers["Client-Id"], self.client_id)
        self.assertTrue(headers["Signature"].startswith("HMACSHA256="))
        request_payload = json.loads(content)
        invoice = request_payload["order"]["invoice_number"]
        amount = request_payload["order"]["amount"]
        return httpx.Response(
            status_code=200,
            json={
                "message": ["SUCCESS"],
                "response": {
                    "order": {"amount": str(amount), "invoice_number": invoice},
                    "payment": {
                        "url": f"https://staging.doku.com/checkout-link-v2/mock_{invoice}",
                        "expired_datetime": (
                            datetime.now(timezone.utc).replace(microsecond=0)
                            + timedelta(minutes=60)
                        ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                },
            },
            request=httpx.Request("POST", url),
        )

    def test_interactive_catalog_checkout_signed_sandbox_callback_and_mock_voucher(self):
        self.assertEqual(len(BOT_PACKAGES), 10)
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_30HARI_150GB_1HP"].price_idr, 35000)
        self.assertTrue(self.settings.stop_sale_enabled)
        self.assertTrue(self.settings.live_writes_disabled)
        self.assertEqual(self.settings.doku_mode, "sandbox")
        self.assertEqual(self.settings.ruijie_mode, "mock")
        self.assertFalse(self.settings.baileys_live_outbound_authorized)

        greeting = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-halo",
            text="Halo",
        )
        self.assertEqual(greeting["state"], "MENU")
        self.assertEqual(greeting["baileys_message"]["interactive"]["kind"], "list")
        self.assertFalse(greeting["outbound_permitted"])
        self.assertEqual(greeting["outbound_block_reason"], "EMERGENCY_STOP_ACTIVE")

        catalog = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-menu-catalog",
            selected_id="menu_view_packages",
        )
        self.assertEqual(catalog["state"], "CATALOG")
        self.assertEqual(
            sum(len(section["rows"]) for section in catalog["baileys_message"]["interactive"]["sections"]),
            10,
        )
        self.assertIn("BOT_30HARI_150GB_1HP", catalog["baileys_message"]["text"])
        self.assertIn("Rp35.000", catalog["baileys_message"]["text"])

        choose_catalog = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-pilih-paket",
            text="Pilih Paket",
        )
        self.assertEqual(choose_catalog["state"], "CATALOG")
        katalog = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-katalog",
            text="Katalog",
        )
        self.assertEqual(katalog["state"], "CATALOG")

        package_detail = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-select-package",
            selected_id="sku:BOT_30HARI_150GB_1HP",
        )
        self.assertEqual(package_detail["state"], "DETAIL")
        self.assertEqual(package_detail["normalized"]["metadata"]["sku"], "BOT_30HARI_150GB_1HP")
        self.assertEqual(package_detail["normalized"]["metadata"]["price_idr"], 35000)
        self.assertEqual(package_detail["baileys_message"]["interactive"]["kind"], "button")

        detail_repeat = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-detail-paket",
            text="Detail Paket",
        )
        self.assertEqual(detail_repeat["state"], "DETAIL")
        self.assertEqual(detail_repeat["normalized"]["metadata"]["sku"], "BOT_30HARI_150GB_1HP")

        back_to_catalog = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-back-to-catalog",
            selected_id="nav:back",
        )
        self.assertEqual(back_to_catalog["state"], "CATALOG")
        self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-reselect-package",
            selected_id="sku:BOT_30HARI_150GB_1HP",
        )

        with patch("httpx.Client.post", side_effect=self._mock_doku_checkout) as checkout_post:
            checkout = self.manager.handle_customer_message(
                sender_phone=APPROVED_TEST_CUSTOMER_E164,
                message_id="m35-buy-package",
                selected_id="buy:BOT_30HARI_150GB_1HP",
            )
        order_id = checkout["normalized"]["metadata"]["order_id"]
        self.assertEqual(checkout["state"], "WAITING_PAYMENT")
        self.assertEqual(checkout["normalized"]["metadata"]["price_idr"], 35000)
        self.assertEqual(checkout["baileys_message"]["interactive"]["kind"], "button")
        self.assertTrue(checkout["normalized"]["metadata"]["checkout_url_available"])
        self.assertIn("https://staging.doku.com/checkout-link-v2/mock_INV-", checkout["baileys_message"]["text"])
        self.assertEqual(self.store.get_order(order_id).payment_status.value, "WAITING_CONFIRMATION")
        self.assertTrue(self.store.get_order(order_id).payment_expired_at)
        checkout_post.assert_called_once()

        stale_confirmation = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-stale-confirm",
            selected_id=f"confirm_pay:{order_id}",
        )
        self.assertEqual(stale_confirmation["state"], "WAITING_PAYMENT")
        self.assertEqual(stale_confirmation["normalized"]["metadata"]["phase"], "PAYMENT_PENDING")
        self.assertEqual(self.store.get_order(order_id).payment_status.value, "WAITING_CONFIRMATION")
        self.assertIsNone(self.store.get_voucher_by_order_id(order_id))

        with patch("httpx.Client.post", side_effect=AssertionError("reused checkout must not create another DOKU intent")):
            repeated_checkout = self.manager.handle_customer_message(
                sender_phone=APPROVED_TEST_CUSTOMER_E164,
                message_id="m35-buy-package-again",
                text="Beli",
            )
        self.assertEqual(repeated_checkout["normalized"]["metadata"]["order_id"], order_id)
        self.assertTrue(repeated_checkout["normalized"]["metadata"]["reused_existing_order"])
        self.assertEqual(len(self.store.get_orders_for_customer(APPROVED_TEST_CUSTOMER_E164, limit=20)), 1)

        barrier = Barrier(8)

        def concurrent_checkout(index: int) -> dict:
            barrier.wait()
            return self.manager.handle_customer_message(
                sender_phone=APPROVED_TEST_CUSTOMER_E164,
                message_id=f"m35-concurrent-buy-{index}",
                selected_id="buy:BOT_30HARI_80GB",
            )

        with patch("httpx.Client.post", side_effect=self._mock_doku_checkout) as checkout_post:
            with ThreadPoolExecutor(max_workers=8) as executor:
                concurrent_results = list(executor.map(concurrent_checkout, range(8)))
            checkout_post.assert_called_once()
        concurrent_order_ids = {
            result["normalized"]["metadata"]["order_id"]
            for result in concurrent_results
        }
        self.assertEqual(len(concurrent_order_ids), 1)
        self.assertEqual(len(self.store.get_orders_for_customer(APPROVED_TEST_CUSTOMER_E164, limit=20)), 2)

        concurrent_order = self.store.get_order(next(iter(concurrent_order_ids)))
        self.store.save_order(
            concurrent_order.with_payment(
                payment_method="DOKU_CHECKOUT",
                payment_expired_at="2000-01-01T00:00:00+00:00",
            )
        )
        with self.assertRaises(HTTPException) as expired_callback:
            self._doku_callback(
                concurrent_order.order_id,
                concurrent_order.price_idr,
                valid_signature=True,
            )
        self.assertEqual(expired_callback.exception.status_code, 409)
        self.assertEqual(self.store.get_order(concurrent_order.order_id).payment_status.value, "EXPIRED")
        self.assertIsNone(self.store.get_voucher_by_order_id(concurrent_order.order_id))

        with self.assertRaises(HTTPException) as invalid:
            self._doku_callback(order_id, 35000, valid_signature=False)
        self.assertEqual(invalid.exception.status_code, 403)
        self.assertIsNone(self.store.get_voucher_by_order_id(order_id))

        paid = self._doku_callback(order_id, 35000, valid_signature=True)
        self.assertEqual(paid["status"], "SUCCESS")
        voucher = self.store.get_voucher_by_order_id(order_id)
        self.assertIsNotNone(voucher)
        self.assertEqual(self.store.get_order(order_id).customer_phone, APPROVED_TEST_CUSTOMER_E164)
        self.assertEqual(voucher.package_code, "BOT_30HARI_150GB_1HP")
        self.assertEqual(voucher.status, "ACTIVE")
        self.assertEqual(self.store.get_order(order_id).order_status.value, "FULFILLED")

        replay = self._doku_callback(order_id, 35000, valid_signature=True)
        self.assertEqual(replay["message"], "Already processed")
        self.assertEqual(self.store.get_voucher_by_order_id(order_id).code, voucher.code)

        order_status = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-check-order",
            text="Cek Pesanan",
        )
        self.assertIn(order_id, order_status["baileys_message"]["text"])

        voucher_status = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-check-voucher",
            text="Cek Voucher",
        )
        self.assertIn(voucher.code, voucher_status["baileys_message"]["text"])

        help_reply = self.manager.handle_customer_message(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-help",
            text="Bantuan",
        )
        self.assertEqual(help_reply["normalized"]["metadata"]["phase"], "HELP")

        isolated_lookup = WhatsAppInteractiveCatalogBot(
            settings=self.settings,
            store=self.store,
            repo_root=_ROOT_DIR,
            sandbox_auth=self.sandbox_auth,
            allowlisted_recipients=(APPROVED_TEST_CUSTOMER_E164,),
            enforce_recipient_allowlist=False,
        )
        owner_reply = isolated_lookup.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m35-shared-provider-id",
            selected_id="menu_check_voucher",
        )
        self.assertIn(voucher.code, owner_reply["normalized"]["body_text"])
        foreign_reply = isolated_lookup.handle_inbound(
            sender_phone="6289998887776",
            message_id="m35-shared-provider-id",
            selected_id="menu_check_voucher",
        )
        self.assertFalse(foreign_reply["accepted"])
        self.assertEqual(foreign_reply["reason"], "MESSAGE_ID_COLLISION")
        self.assertNotIn(voucher.code, json.dumps(foreign_reply))

        health = self.manager.get_whatsapp_health()
        self.assertTrue({
            "Halo",
            "Katalog",
            "Pilih Paket",
            "Detail Paket",
            "Beli",
            "Cek Pesanan",
            "Cek Voucher",
            "Bantuan",
        }.issubset(set(health["commands_registered"])))
        self.assertTrue(health["emergency_stop_active"])
        self.assertFalse(health["outbound_messaging_enabled"])
        self.assertFalse(health["states"]["LIVE_MESSAGING_AUTHORIZED"])
        self.assertFalse(health["states"]["LIVE_MESSAGING_ACTIVE"])
