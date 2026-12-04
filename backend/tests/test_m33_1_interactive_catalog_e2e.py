"""BiConnect M33.1 — Comprehensive Interactive Catalog, Adapter, Checkout & Security E2E Tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import httpx
from pydantic import SecretStr

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_ROOT_DIR = _BACKEND_DIR.parent
_APP_DIR = _BACKEND_DIR / "app"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"
for p in (_BACKEND_DIR, _APP_DIR, _VENV_PACKAGES):
    if p.exists() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings, get_settings  # noqa: E402
from app.domain.customer_store import CustomerDataStore  # noqa: E402
from app.domain.packages import BOT_PACKAGE_BY_CODE, BOT_PACKAGES, CANONICAL_CATALOG_REGISTRY  # noqa: E402
from app.integrations.meta_catalog.policy import evaluate_meta_commerce_policy  # noqa: E402
from app.integrations.whatsapp.gateway import MetaCloudAdapter  # noqa: E402
from app.integrations.whatsapp.normalized_messages import (  # noqa: E402
    NormalizedListRow,
    NormalizedListSection,
    NormalizedMessageType,
    NormalizedReplyButton,
    NormalizedWhatsAppMessage,
    ProviderContractError,
    build_whatsapp_image_hosting_plan,
    evaluate_m33_1_provider_readiness,
    render_provider_payload,
)
from app.services.whatsapp_catalog_bot import (  # noqa: E402
    PACKAGE_CATEGORIES,
    SandboxCheckoutAuthorization,
    WhatsAppInteractiveCatalogBot,
)


class TestM331InteractiveCatalogE2E(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.vault_path = Path(self.temp_dir.name) / "m33_1_vault.sqlite"
        self._prev_vault = os.environ.get("BICONNECT_VAULT_DB_PATH")
        self._prev_env = os.environ.get("BICONNECT_ENVIRONMENT")
        os.environ["BICONNECT_VAULT_DB_PATH"] = str(self.vault_path)
        os.environ["BICONNECT_ENVIRONMENT"] = "test"
        get_settings.cache_clear()
        self.store = CustomerDataStore(db_path=self.vault_path)

    def tearDown(self):
        if self._prev_vault is None:
            os.environ.pop("BICONNECT_VAULT_DB_PATH", None)
        else:
            os.environ["BICONNECT_VAULT_DB_PATH"] = self._prev_vault
        if self._prev_env is None:
            os.environ.pop("BICONNECT_ENVIRONMENT", None)
        else:
            os.environ["BICONNECT_ENVIRONMENT"] = self._prev_env
        get_settings.cache_clear()
        self.temp_dir.cleanup()

    def _make_settings(self, **overrides) -> Settings:
        params = dict(
            _env_file=None,
            environment="test",
            catalog_mode="BOT",
            vault_db_path=str(self.vault_path),
            stop_sale_enabled=True,
            live_writes_disabled=True,
            use_voucher_inventory=False,
            doku_mode="sandbox",
            doku_production_enabled=False,
            ruijie_mode="mock",
            ruijie_production_enabled=False,
            experimental_baileys_enabled=False,
            api_co_id_phone_number_id="cmvua5domzxbljk9gl7u598tx",
            meta_phone_number_id="632034683334775",
            meta_waba_id="938285798175147",
        )
        params.update(overrides)
        return Settings(**params)

    def _sandbox_auth(self, authorized: bool = True) -> SandboxCheckoutAuthorization:
        return SandboxCheckoutAuthorization(
            authorized=authorized,
            authorization_ref="STAGE-M33-1-SANDBOX-ONLY",
            sandbox_only=True,
            allowlisted_phones=(APPROVED_TEST_CUSTOMER_E164,),
        )

    def test_01_all_ten_packages_grouped_selectable_with_verified_prices_and_images(self):
        bot = WhatsAppInteractiveCatalogBot(
            settings=self._make_settings(),
            store=self.store,
            repo_root=_ROOT_DIR,
            sandbox_auth=self._sandbox_auth(False),
        )
        # Main menu ("Halo")
        r_menu = bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m-halo-1", text="Halo")
        self.assertTrue(r_menu["accepted"])
        menu_wire = r_menu["provider_payloads"]["meta_cloud"]["interactive"]
        self.assertEqual(menu_wire["type"], "list")
        menu_rows = [r["id"] for s in menu_wire["action"]["sections"] for r in s["rows"]]
        self.assertEqual(
            menu_rows,
            ["menu_view_packages", "menu_buy_voucher", "menu_check_order", "menu_check_voucher", "menu_help"],
        )
        self.assertIn("Welcome to BiConnect.", r_menu["normalized"]["fallback_text"])
        self.assertIn("1. Lihat Paket WiFi", r_menu["normalized"]["fallback_text"])

        # Select "Lihat Paket WiFi" -> 4 logical sections, 10 rows total (Meta max 10)
        r_cat = bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m-cat-1",
            selected_id="menu_view_packages",
        )
        cat_wire = r_cat["provider_payloads"]["meta_cloud"]["interactive"]
        sections = cat_wire["action"]["sections"]
        self.assertEqual(
            [s["title"] for s in sections],
            ["Paket Harian", "Paket Mingguan", "Paket Bulanan", "Paket Multi-Perangkat"],
        )
        all_rows = [r for s in sections for r in s["rows"]]
        self.assertEqual(len(all_rows), 10)

        # Verify multi-step category fallback also works
        r_cats = bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="m-cats-1", text="kategori")
        self.assertEqual(r_cats["state"], "CATEGORY_MENU")
        r_harian = bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="m-cat-harian",
            selected_id="cat_harian",
        )
        harian_ids = [r["id"] for r in r_harian["provider_payloads"]["meta_cloud"]["interactive"]["action"]["sections"][0]["rows"]]
        self.assertIn("sku:BOT_8JAM_2GB", harian_ids)
        self.assertIn("sku:BOT_1HARI_5GB", harian_ids)

        # Every single one of the 10 packages must be selectable with exact backend price & device count & image
        for idx, pkg in enumerate(BOT_PACKAGES, start=1):
            r_det = bot.handle_inbound(
                sender_phone=APPROVED_TEST_CUSTOMER_E164,
                message_id=f"m-det-{idx}",
                selected_id=f"sku:{pkg.code}",
            )
            meta_det = r_det["normalized"]["metadata"]
            self.assertEqual(meta_det["sku"], pkg.code)
            self.assertEqual(meta_det["price_idr"], CANONICAL_CATALOG_REGISTRY[pkg.code].package.price_idr)
            self.assertEqual(meta_det["max_devices"], pkg.max_devices)
            self.assertFalse(meta_det["native_commerce_product_card_used"])
            self.assertTrue(r_det["normalized"]["local_image_path"].endswith(f"{pkg.code}.png"))
            self.assertTrue(bool(r_det["normalized"]["image_sha256"]))
            # Never leak internal auth_profile_id or real voucher codes before purchase
            raw_json = json.dumps(r_det)
            self.assertNotIn("auth_profile_id", raw_json)
            self.assertNotIn("VC-", raw_json)

        # Explicit check on BOT_30HARI_150GB_1HP = Rp35000
        self.assertEqual(BOT_PACKAGE_BY_CODE["BOT_30HARI_150GB_1HP"].price_idr, 35000)

    def test_02_complete_synthetic_e2e_flow_with_mock_delivery_and_persistence(self):
        bot = WhatsAppInteractiveCatalogBot(
            settings=self._make_settings(stop_sale_enabled=True),
            store=self.store,
            repo_root=_ROOT_DIR,
            sandbox_auth=self._sandbox_auth(True),
        )

        # 1. Halo -> Main Menu
        bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="e2e-1", text="Halo")
        # 2. View 10 packages
        bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="e2e-2", selected_id="menu_view_packages")
        # 3. Select BOT_1HARI_5GB -> View details
        det = bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="e2e-3", selected_id="sku:BOT_1HARI_5GB")
        self.assertEqual(det["state"], "DETAIL")
        self.assertEqual(det["normalized"]["metadata"]["price_idr"], 10000)
        self.assertEqual(det["provider_payloads"]["meta_cloud"]["interactive"]["type"], "button")

        # 4. Create synthetic order
        checkout = bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="e2e-4", selected_id="buy:BOT_1HARI_5GB")
        order_id = checkout["normalized"]["metadata"]["order_id"]
        self.assertTrue(order_id.startswith("ORD-SBX-"))
        self.assertEqual(checkout["normalized"]["metadata"]["price_idr"], 10000)

        # Unpaid order: voucher lookup must stay empty & unpaid signature rejected
        unpaid_res = bot.process_verified_sandbox_payment(
            order_id=order_id,
            payment_reference="DOKU-SBX-BAD",
            verified_signature=False,
        )
        self.assertFalse(unpaid_res["ok"])
        v_before = bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="e2e-v-before", text="4")
        self.assertEqual(v_before["normalized"]["metadata"]["voucher_count"], 0)

        # Duplicate buy click reuses existing unpaid order instead of creating duplicate
        checkout_dup_btn = bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="e2e-4b", selected_id="buy:BOT_1HARI_5GB")
        self.assertEqual(checkout_dup_btn["normalized"]["metadata"]["order_id"], order_id)
        self.assertTrue(checkout_dup_btn["normalized"]["metadata"]["reused_existing_order"])

        # 5. Authenticate sandbox payment -> Mock voucher -> Queue notification
        paid_res = bot.process_verified_sandbox_payment(
            order_id=order_id,
            payment_reference="DOKU-SBX-001",
            verified_signature=True,
            paid_amount_idr=10000,
        )
        self.assertTrue(paid_res["ok"])
        self.assertEqual(paid_res["payment_status"], "PAID")
        self.assertTrue(paid_res["voucher_code"].startswith("VC-"))
        self.assertTrue(paid_res["notification_queued"])

        # Replay payment event -> NO duplicate voucher and NO duplicate notification
        paid_replay = bot.process_verified_sandbox_payment(
            order_id=order_id,
            payment_reference="DOKU-SBX-001",
            verified_signature=True,
            paid_amount_idr=10000,
        )
        self.assertTrue(paid_replay["ok"])
        self.assertEqual(paid_replay["voucher_code"], paid_res["voucher_code"])
        self.assertFalse(paid_replay["notification_queued"])
        self.assertEqual(len(bot.list_notifications_for_order(order_id)), 1)

        # 6. Simulate mock Meta Cloud WhatsApp dispatch via httpx.MockTransport
        dispatched_bodies: list[dict] = []

        def mock_meta_transport(request: httpx.Request) -> httpx.Response:
            dispatched_bodies.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"messages": [{"id": "wamid.mock.m33_1.001"}]})

        adapter = MetaCloudAdapter(
            phone_number_id="632034683334775",
            access_token=SecretStr("mock-only-token"),
            graph_version="v18.0",
            transport=httpx.MockTransport(mock_meta_transport),
            enforce_lease=False,
        )
        wamid = adapter.send_text(
            APPROVED_TEST_CUSTOMER_E164,
            paid_res["provider_payloads"]["meta_cloud"]["text"]["body"],
        )
        self.assertEqual(wamid, "wamid.mock.m33_1.001")
        self.assertEqual(dispatched_bodies[0]["to"], APPROVED_TEST_CUSTOMER_E164)

        # 7. Session persistence across fresh bot instance & Checks (Order + Voucher)
        reloaded_bot = WhatsAppInteractiveCatalogBot(
            settings=self._make_settings(stop_sale_enabled=True),
            store=CustomerDataStore(db_path=self.vault_path),
            repo_root=_ROOT_DIR,
            sandbox_auth=self._sandbox_auth(True),
        )
        r_order_chk = reloaded_bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="e2e-chk-order",
            selected_id="menu_check_order",
        )
        self.assertIn(order_id, r_order_chk["normalized"]["body_text"])

        r_voucher_chk = reloaded_bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="e2e-chk-voucher",
            selected_id="menu_check_voucher",
        )
        self.assertIn(paid_res["voucher_code"], r_voucher_chk["normalized"]["body_text"])

        # Event deduplication on exact same inbound message_id
        r_dedup = reloaded_bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="e2e-chk-voucher",
            selected_id="menu_check_voucher",
        )
        self.assertTrue(r_dedup["duplicate"])

    def test_03_stop_sale_recipient_restrictions_customer_isolation_and_invalid_payloads(self):
        # 1. Production STOP_SALE cannot be bypassed even if SandboxCheckoutAuthorization(authorized=True) is supplied
        prod_bot = WhatsAppInteractiveCatalogBot(
            settings=self._make_settings(environment="production", stop_sale_enabled=True),
            store=self.store,
            repo_root=_ROOT_DIR,
            sandbox_auth=self._sandbox_auth(True),
        )
        prod_buy = prod_bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="stop-prod-1",
            selected_id="buy:BOT_1HARI_5GB",
        )
        self.assertEqual(prod_buy["normalized"]["metadata"]["phase"], "CHECKOUT_BLOCKED")
        self.assertEqual(prod_buy["normalized"]["metadata"]["reason"], "STOP_SALE_BYPASS_FORBIDDEN_IN_PRODUCTION")
        self.assertEqual(len(self.store.get_orders_for_customer(APPROVED_TEST_CUSTOMER_E164)), 0)

        # 2. Default STOP_SALE=True without sandbox test authorization blocks order creation
        locked_bot = WhatsAppInteractiveCatalogBot(
            settings=self._make_settings(environment="test", stop_sale_enabled=True),
            store=self.store,
            repo_root=_ROOT_DIR,
            sandbox_auth=self._sandbox_auth(False),
        )
        locked_buy = locked_bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="stop-lock-1",
            selected_id="buy:BOT_1HARI_5GB",
        )
        self.assertEqual(locked_buy["normalized"]["metadata"]["phase"], "CHECKOUT_BLOCKED")
        self.assertEqual(locked_buy["normalized"]["metadata"]["reason"], "STOP_SALE_ACTIVE")

        # 3. Role integrity & allowlist enforcement (BOT number denied as customer; unknown phone denied)
        bot_as_cust = locked_bot.handle_inbound(sender_phone=BOT_NUMBER_E164, message_id="bad-bot-1", text="Halo")
        self.assertFalse(bot_as_cust["accepted"])
        self.assertEqual(bot_as_cust["reason"], "BOT_NUMBER_CANNOT_BE_CUSTOMER")

        stranger_attempt = locked_bot.handle_inbound(sender_phone="6281111222233", message_id="bad-stranger-1", text="Halo")
        self.assertFalse(stranger_attempt["accepted"])
        self.assertEqual(stranger_attempt["reason"], "RECIPIENT_NOT_ALLOWLISTED")

        # 4. Cross-customer voucher/order isolation when allowlist disabled for local lookup check
        multi_bot = WhatsAppInteractiveCatalogBot(
            settings=self._make_settings(stop_sale_enabled=True),
            store=self.store,
            repo_root=_ROOT_DIR,
            sandbox_auth=self._sandbox_auth(True),
            enforce_recipient_allowlist=False,
        )
        # Seed order for approved customer
        c1 = multi_bot.handle_inbound(sender_phone=APPROVED_TEST_CUSTOMER_E164, message_id="iso-1", selected_id="buy:BOT_1HARI_5GB")
        order_id = c1["normalized"]["metadata"]["order_id"]
        multi_bot.process_verified_sandbox_payment(order_id=order_id, payment_reference="ISO-PAY-1", verified_signature=True)
        # Other phone checks orders/vouchers -> must see ZERO of approved customer's records
        other_orders = multi_bot.handle_inbound(sender_phone="6289998887776", message_id="iso-2", selected_id="menu_check_order")
        other_vouchers = multi_bot.handle_inbound(sender_phone="6289998887776", message_id="iso-3", selected_id="menu_check_voucher")
        self.assertEqual(other_orders["normalized"]["metadata"]["order_count"], 0)
        self.assertEqual(other_vouchers["normalized"]["metadata"]["voucher_count"], 0)
        self.assertNotIn(order_id, other_orders["normalized"]["body_text"])

        # 5. Invalid/forged interactive payload safely rejected without corrupting session state
        bad_sel = multi_bot.handle_inbound(
            sender_phone=APPROVED_TEST_CUSTOMER_E164,
            message_id="bad-sel-1",
            selected_id="forged_commerce_product:123",
        )
        self.assertEqual(bad_sel["normalized"]["metadata"]["phase"], "INVALID_INTERACTIVE_PAYLOAD")

    def test_04_provider_adapters_limits_api_co_id_fallback_and_readiness_gates(self):
        # 1. API.CO.ID unverified interactive must fall back to structured TEXT (never claim interactive live support unverified)
        msg = NormalizedWhatsAppMessage(
            recipient=APPROVED_TEST_CUSTOMER_E164,
            message_type=NormalizedMessageType.INTERACTIVE_LIST,
            header_text="Katalog WiFi",
            body_text="Pilih paket:",
            list_button_text="Pilih",
            sections=[NormalizedListSection(title="Harian", rows=[NormalizedListRow(id="sku:BOT_1HARI_5GB", title="5 GB / 1 Hari")])],
            fallback_text="1. 5 GB / 1 Hari - Rp10.000",
        )
        api_fallback = render_provider_payload(
            "API_CO_ID",
            msg,
            phone_number_id="cmvua5domzxbljk9gl7u598tx",
            interactive_capability_verified=False,
        )
        self.assertEqual(api_fallback["message_type"], "text")
        self.assertEqual(api_fallback["fallback_applied"], "API_CO_ID_INTERACTIVE_UNVERIFIED")
        self.assertIn("Rp10.000", api_fallback["content"])

        # 2. Baileys prohibited
        with self.assertRaises(ProviderContractError):
            render_provider_payload("BAILEYS", msg)

        # 3. Unhosted remote IMAGE degrades cleanly to TEXT when verified_remote_image_urls=False
        img_msg = NormalizedWhatsAppMessage(
            recipient=APPROVED_TEST_CUSTOMER_E164,
            message_type=NormalizedMessageType.IMAGE,
            body_text="BiConnect 5 GB — Rp10.000",
            image_https_url="https://biconnect.click/catalog-assets/images/BOT_1HARI_5GB.png",
            fallback_text="BiConnect WiFi 5 GB (1 Hari) — Rp10.000 | https://biconnect.click/paket",
        )
        meta_img_fallback = render_provider_payload("META_CLOUD", img_msg, verified_remote_image_urls=False)
        self.assertEqual(meta_img_fallback["type"], "text")
        meta_img_live = render_provider_payload("META_CLOUD", img_msg, verified_remote_image_urls=True)
        self.assertEqual(meta_img_live["type"], "image")

        # 4. Meta interactive limit enforcement (>10 rows fails validation; >3 buttons fails validation; >20 button title fails)
        with self.assertRaises((ProviderContractError, ValueError)):
            NormalizedWhatsAppMessage(
                recipient=APPROVED_TEST_CUSTOMER_E164,
                message_type=NormalizedMessageType.INTERACTIVE_LIST,
                body_text="Too many rows",
                sections=[
                    NormalizedListSection(
                        title="Test",
                        rows=[NormalizedListRow(id=f"r{i}", title=f"Row {i}") for i in range(1, 11)],
                    ),
                    NormalizedListSection(
                        title="Overflow",
                        rows=[NormalizedListRow(id="r11", title="Row 11")],
                    ),
                ],
                fallback_text="fallback",
            )
        with self.assertRaises((ProviderContractError, ValueError)):
            NormalizedWhatsAppMessage(
                recipient=APPROVED_TEST_CUSTOMER_E164,
                message_type=NormalizedMessageType.REPLY_BUTTON,
                body_text="Too many buttons",
                reply_buttons=[NormalizedReplyButton(id=f"b{i}", title=f"Btn {i}") for i in range(1, 5)],
                fallback_text="fallback",
            )

        # 5. Hosting plan verifies all 10 existing M33 PNGs without regenerating
        hosting = build_whatsapp_image_hosting_plan(_ROOT_DIR)
        self.assertTrue(hosting["all_local_pngs_verified"])
        self.assertEqual(hosting["sku_count"], 10)
        self.assertFalse(hosting["currently_deployed"])

        # 6. M33 native commerce policy gate stays intact and M33.1 readiness blocks live send under test/expired posture
        self.assertEqual(evaluate_meta_commerce_policy().classification, "COMMERCE_NOT_ELIGIBLE")
        readiness = evaluate_m33_1_provider_readiness(self._make_settings(), repo_root=_ROOT_DIR, probe_external=False)
        self.assertFalse(readiness["live_messaging_ready"])
        self.assertEqual(readiness["live_messaging_status"], "BLOCKED")
        self.assertTrue(readiness["ordinary_service_messaging_policy"]["permitted_in_24h_customer_care_window"])
        self.assertEqual(readiness["native_commerce_catalog_policy"]["classification"], "COMMERCE_NOT_ELIGIBLE")


if __name__ == "__main__":
    unittest.main()
