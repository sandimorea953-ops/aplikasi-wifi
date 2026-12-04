"""Milestone M33 — Official Meta Commerce Catalog Generation, Policy Gate & Sync Tests."""
from __future__ import annotations

import csv
import json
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

from app.core.config import Settings  # noqa: E402
from app.domain.packages import BOT_PACKAGE_BY_CODE, BOT_PACKAGES  # noqa: E402
from app.integrations.meta_catalog import (  # noqa: E402
    APPROVED_M33_CATALOG_TABLE,
    CANONICAL_BOT_NUMBER,
    CatalogLifecycleStage,
    MetaCatalogSyncClient,
    build_catalog_products,
    build_compliant_whatsapp_web_catalog_message,
    build_product_card_svg,
    discover_meta_commerce_assets,
    evaluate_meta_commerce_policy,
    plan_catalog_sync,
    validate_catalog_records,
    write_catalog_feed_artifacts,
)
from app.integrations.meta_catalog.specs import format_idr, validate_description_safety  # noqa: E402


class TestM33MetaCatalog(unittest.TestCase):
    def setUp(self):
        self.catalog_dir = _ROOT_DIR / "integrations" / "meta_catalog"
        self.images_dir = self.catalog_dir / "images"

    def test_01_ten_package_catalog_consistency_and_sku_uniqueness(self):
        products = build_catalog_products()
        self.assertEqual(len(products), 10)
        self.assertEqual(len({p.id for p in products}), 10)
        self.assertEqual(
            {p.id: p.price_idr for p in products},
            {
                "BOT_8JAM_2GB": 5000,
                "BOT_1HARI_5GB": 10000,
                "BOT_3HARI_15GB": 20000,
                "BOT_7HARI_30GB": 30000,
                "BOT_14HARI_50GB": 50000,
                "BOT_30HARI_80GB": 80000,
                "BOT_30HARI_100GB": 100000,
                "BOT_30HARI_150GB_1HP": 35000,
                "BOT_2AKUN_150GB": 150000,
                "BOT_3AKUN_200GB": 200000,
            },
        )
        public_catalog = json.loads(
            (_ROOT_DIR / "public-web" / "src" / "features" / "packages" / "catalog.json").read_text(encoding="utf-8")
        )
        public_prices = {entry["code"]: entry["price_idr"] for entry in public_catalog}
        for p in products:
            domain_pkg = BOT_PACKAGE_BY_CODE[p.id]
            self.assertEqual(p.price_idr, domain_pkg.price_idr)
            self.assertEqual(p.price_idr, public_prices[p.id])
            self.assertEqual(p.quota_mb, domain_pkg.quota_mb)
            self.assertEqual(p.duration_minutes, domain_pkg.duration_minutes)
            self.assertEqual(p.max_devices, domain_pkg.max_devices)
            self.assertEqual(p.title, APPROVED_M33_CATALOG_TABLE[p.id][0])

    def test_02_image_generation_assets_and_visual_qa_sheet(self):
        products = build_catalog_products()
        for p in products:
            svg_text = build_product_card_svg(p)
            self.assertIn(p.id, svg_text)
            self.assertIn(p.quota_label, svg_text)
            self.assertIn(p.duration_label, svg_text)
            self.assertIn(format_idr(p.price_idr), svg_text)
            self.assertIn(f"{p.max_devices} Perangkat", svg_text)

            svg_file = self.images_dir / f"{p.id}.svg"
            png_file = self.images_dir / f"{p.id}.png"
            self.assertTrue(svg_file.is_file(), f"Missing {svg_file}")
            self.assertTrue(png_file.is_file(), f"Missing {png_file}")
            raw_png = png_file.read_bytes()
            self.assertTrue(raw_png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(raw_png), 10000)

        self.assertTrue((self.images_dir / "visual_qa_sheet.html").is_file())
        qa_png = self.images_dir / "visual_qa_sheet.png"
        self.assertTrue(qa_png.is_file())
        self.assertTrue(qa_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_03_descriptions_and_forbidden_claims_guard(self):
        products = build_catalog_products()
        for p in products:
            self.assertIn(p.title, p.description)
            self.assertIn(p.quota_label, p.description)
            self.assertIn(p.duration_label, p.description)
            self.assertIn(format_idr(p.price_idr), p.description)
            self.assertIn(CANONICAL_BOT_NUMBER, p.description)
            self.assertEqual(validate_description_safety(p.description), [])

        self.assertIn("unlimited", validate_description_safety("Paket internet unlimited super cepat"))
        self.assertIn("kecepatan dijamin", validate_description_safety("Kecepatan dijamin stabil 100%"))

    def test_04_csv_json_manifest_validation_and_url_checks(self):
        products = build_catalog_products()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            rep_404 = validate_catalog_records(
                products,
                repo_root=_ROOT_DIR,
                probe_remote_images=True,
                http_transport=httpx.MockTransport(lambda _req: httpx.Response(404)),
            )
            self.assertTrue(rep_404["valid_local_catalog"])
            self.assertFalse(rep_404["hosted_image_urls_verified"])

            paths = write_catalog_feed_artifacts(
                out_dir,
                products,
                validation_report=rep_404,
                policy_assessment=evaluate_meta_commerce_policy().to_dict(),
            )
            with paths["csv"].open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 10)
            self.assertEqual([r["id"] for r in rows], [p.code for p in BOT_PACKAGES])
            for row in rows:
                self.assertTrue(row["price"].endswith(" IDR"))
                self.assertTrue(row["link"].startswith("https://biconnect.click/paket?sku="))
                self.assertTrue(row["image_link"].startswith("https://"))
                self.assertEqual(row["availability"], "in stock")

            json_data = json.loads(paths["json"].read_text(encoding="utf-8"))
            self.assertEqual(json_data["item_count"], 10)
            self.assertEqual(json_data["whatsapp_bot"], CANONICAL_BOT_NUMBER)
            # Zero Ruijie internal profile IDs leaked in public JSON
            self.assertNotIn("32950535561131570729195171460393", paths["json"].read_text(encoding="utf-8"))

    def test_05_policy_gate_blocks_unauthorized_digital_voucher_publish(self):
        products = build_catalog_products()
        policy = evaluate_meta_commerce_policy()
        self.assertEqual(policy.classification, "COMMERCE_NOT_ELIGIBLE")
        self.assertFalse(policy.remote_publish_permitted)

        alt_msg = build_compliant_whatsapp_web_catalog_message(products)
        self.assertIn("https://biconnect.click/paket", alt_msg)
        self.assertIn("BiConnect WiFi 150 GB — 30 Hari (1 HP)", alt_msg)
        self.assertIn("Rp35.000", alt_msg)

        # Even if HTTP mock returns 200 for everything, remote POST must NEVER execute under COMMERCE_NOT_ELIGIBLE
        post_calls: list[str] = []

        def mock_graph(req: httpx.Request) -> httpx.Response:
            if req.method == "POST":
                post_calls.append(str(req.url))
            return httpx.Response(200, json={"id": "ok", "data": []})

        settings = Settings(
            _env_file=None,
            environment="test",
            meta_access_token=SecretStr("mock-token-value"),
            meta_phone_number_id="632034683334775",
            meta_waba_id="938285798175147",
            meta_graph_api_version="v18.0",
        )
        client = MetaCatalogSyncClient(settings, repo_root=_ROOT_DIR, transport=httpx.MockTransport(mock_graph))
        res = client.sync_catalog(publish=True, probe_remote_images=True)
        self.assertEqual(res["mode"], "PUBLISH_BLOCKED")
        self.assertEqual(res["stage"], CatalogLifecycleStage.BLOCKED.value)
        self.assertIn("POLICY_BLOCKED:COMMERCE_NOT_ELIGIBLE", res["blockers"])
        self.assertEqual(post_calls, [])

    def test_06_meta_asset_discovery_permissions_and_expired_token_handling(self):
        settings = Settings(
            _env_file=None,
            environment="test",
            meta_access_token=SecretStr("expired-secret-token-never-print"),
            meta_phone_number_id="632034683334775",
            meta_waba_id="938285798175147",
            meta_graph_api_version="v18.0",
        )
        disc_401 = discover_meta_commerce_assets(
            settings,
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(401, json={"error": {"code": 190, "type": "OAuthException"}})
            ),
        )
        self.assertTrue(disc_401["checked"])
        self.assertFalse(disc_401["token_valid"])
        self.assertEqual(disc_401["error_code"], 190)
        self.assertNotIn("expired-secret-token-never-print", json.dumps(disc_401))

    def test_07_mock_catalog_upsert_idempotency_rate_limit_and_waba_association(self):
        remote_products: dict[str, dict] = {
            "EXT_ROUTER_HARDWARE_1": {
                "id": "prod_ext_1",
                "retailer_id": "EXT_ROUTER_HARDWARE_1",
                "name": "Existing Unrelated Hardware",
                "price": "500000 IDR",
                "description": "Unrelated external catalog entry",
                "review_status": "approved",
            }
        }
        linked_catalogs: list[dict] = []
        calls: list[tuple[str, str]] = []
        rate_limit_once = {"triggered": False}

        def graph_handler(req: httpx.Request) -> httpx.Response:
            url = str(req.url)
            calls.append((req.method, url))
            if req.method == "HEAD":
                return httpx.Response(200)
            if req.method == "GET":
                if url.endswith("/632034683334775"):
                    return httpx.Response(200, json={"id": "632034683334775", "display_phone_number": "+62 851-2111-4667"})
                if "/me/businesses" in url:
                    return httpx.Response(200, json={"data": [{"id": "biz_biconnect_01", "name": "BiConnect"}]})
                if "/owned_product_catalogs" in url:
                    return httpx.Response(200, json={"data": [{"id": "cat_biconnect_01", "name": "BiConnect Catalog"}]})
                if "/owned_whatsapp_business_accounts" in url:
                    return httpx.Response(200, json={"data": [{"id": "938285798175147", "name": "BiConnect WABA"}]})
                if "/938285798175147/product_catalogs" in url:
                    return httpx.Response(200, json={"data": linked_catalogs})
                if "/938285798175147/phone_numbers" in url:
                    return httpx.Response(200, json={"data": [{"id": "632034683334775", "display_phone_number": "+62 851-2111-4667"}]})
                if "/cat_biconnect_01/products" in url:
                    return httpx.Response(200, json={"data": list(remote_products.values())})
            if req.method == "POST":
                if "/cat_biconnect_01/products" in url:
                    if not rate_limit_once["triggered"]:
                        rate_limit_once["triggered"] = True
                        return httpx.Response(429, headers={"Retry-After": "0"})
                    body = json.loads(req.content.decode("utf-8"))
                    rid = body["retailer_id"]
                    pid = f"prod_{rid}"
                    remote_products[rid] = {
                        "id": pid,
                        "retailer_id": rid,
                        "name": body["name"],
                        "price": f"{body['price']} {body['currency']}",
                        "description": body["description"],
                        "review_status": "pending",
                    }
                    return httpx.Response(201, json={"id": pid})
                if "/938285798175147/product_catalogs" in url:
                    linked_catalogs.append({"id": "cat_biconnect_01", "name": "BiConnect Catalog"})
                    return httpx.Response(200, json={"success": True})
            return httpx.Response(404)

        settings = Settings(
            _env_file=None,
            environment="test",
            meta_access_token=SecretStr("mock-authorized-token"),
            meta_phone_number_id="632034683334775",
            meta_waba_id="938285798175147",
            meta_graph_api_version="v18.0",
        )
        client = MetaCatalogSyncClient(settings, repo_root=_ROOT_DIR, transport=httpx.MockTransport(graph_handler))

        # Run 1: Creates 10 items (handling 429 retry), preserves unrelated item, connects WABA, reports PENDING_REVIEW
        res1 = client.sync_catalog(
            publish=True,
            probe_remote_images=True,
            meta_commerce_exemption_verified=True,
            exemption_reference="MOCK-EXEMPT-001",
        )
        self.assertEqual(res1["mode"], "PUBLISHED")
        self.assertEqual(res1["stage"], CatalogLifecycleStage.PENDING_REVIEW.value)
        self.assertEqual(res1["uploaded_count"], 10)
        self.assertTrue(res1["waba_connected"])
        self.assertEqual(res1["unrelated_preserved_count"], 1)
        self.assertIn("EXT_ROUTER_HARDWARE_1", remote_products)

        # Note: descriptions in CSV/remote are single-line normalized, check idempotent unchanged diff
        products = build_catalog_products()
        # Simulate single-line normalized remote description equality as returned by Meta Graph
        for item in products:
            remote_products[item.id]["description"] = item.description
        post_before = len([c for c in calls if c[0] == "POST"])
        res2 = client.sync_catalog(
            publish=True,
            probe_remote_images=True,
            meta_commerce_exemption_verified=True,
            exemption_reference="MOCK-EXEMPT-001",
        )
        post_after = len([c for c in calls if c[0] == "POST"])
        self.assertEqual(res2["mode"], "PUBLISHED")
        self.assertEqual(post_after, post_before)  # Zero redundant creates/associates!

        # Pre-existing conflicting catalog must NOT be destructively replaced
        linked_catalogs.clear()
        linked_catalogs.append({"id": "OTHER_CATALOG_999", "name": "Other Catalog"})
        res_conflict = client.sync_catalog(
            publish=True,
            probe_remote_images=True,
            meta_commerce_exemption_verified=True,
            exemption_reference="MOCK-EXEMPT-001",
        )
        self.assertEqual(res_conflict["mode"], "PUBLISH_BLOCKED")
        self.assertIn("WABA_CATALOG_CONFLICT:OTHER_CATALOG_999", res_conflict["blockers"])

    def test_08_generated_artifacts_and_safety_invariants(self):
        manifest_path = _ROOT_DIR / "integrations" / "meta_catalog" / "catalog_manifest.json"
        validation_path = _ROOT_DIR / "integrations" / "meta_catalog" / "validation_report.json"
        qa_sheet_path = _ROOT_DIR / "integrations" / "meta_catalog" / "images" / "visual_qa_sheet.png"
        self.assertTrue(manifest_path.exists())
        self.assertTrue(validation_path.exists())
        self.assertTrue(qa_sheet_path.exists())

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        validation = json.loads(validation_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["sku_count"], 10)
        self.assertEqual(manifest["whatsapp_bot"], "6285121114667")
        self.assertEqual(manifest["policy_classification"], "COMMERCE_NOT_ELIGIBLE")
        self.assertEqual(validation["item_count"], 10)
        self.assertTrue(validation["valid_local_catalog"])
        self.assertFalse(validation["hosted_image_urls_verified"])

        # Ensure generated files never contain Ruijie internal credentials or Meta tokens
        for p in (
            manifest_path,
            validation_path,
            _ROOT_DIR / "integrations" / "meta_catalog" / "catalog.csv",
            _ROOT_DIR / "integrations" / "meta_catalog" / "catalog.json",
        ):
            raw = p.read_text(encoding="utf-8")
            self.assertNotIn("auth_profile_id", raw)
            self.assertNotIn("EAAR", raw)
            self.assertNotIn("cmvua5", raw)

        # Ensure safety flags remain fail-closed in Settings defaults
        s = Settings(_env_file=None)
        self.assertTrue(s.stop_sale_enabled)
        self.assertTrue(s.live_writes_disabled)
        self.assertEqual(s.doku_mode, "sandbox")
        self.assertFalse(s.doku_production_enabled)
        self.assertEqual(s.ruijie_mode, "mock")
        self.assertFalse(s.experimental_baileys_enabled)


if __name__ == "__main__":
    unittest.main()
