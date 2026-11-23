import asyncio
import concurrent.futures
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import generate_hotspot_password, is_valid_hotspot_password
from app.integrations.ruijie import RuijieClient
from app.main import create_app


def _run_coro(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, coro).result()


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app(Settings(_env_file=None)))

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_docs_and_openapi(self):
        self.assertEqual(self.client.get("/docs").status_code, 200)
        schema = self.client.get("/openapi.json").json()
        self.assertEqual(set(schema["paths"]), {"/health", "/packages", "/orders", "/orders/{order_id}"})
        self.assertEqual(set(schema["paths"]["/orders/{order_id}"]), {"get"})

    def test_catalog_exact_values(self):
        response = self.client.get("/packages")
        self.assertEqual(response.status_code, 200)
        packages = response.json()
        expected = [
            ("30HARI_80GB", 100000, 430305, 81920, 43200),
            ("14HARI_50GB", 65000, 430316, 51200, 20160),
            ("7HARI_25GB", 40000, 430317, 25600, 10080),
            ("3HARI_12GB", 22000, 484370, 12288, 4320),
            ("1HARI_5GB", 11000, 436676, 5120, 1440),
            ("8JAM_2GB", 6000, 430324, 2048, 480),
            ("30HARI_140GB_2HP",150000,None,143360,43200),
            ("30HARI_190GB_3HP",200000,None,194560,43200),
        ]
        self.assertEqual([
            (p["code"], p["price_idr"], p["user_group_id"], p["quota_mb"], p["duration_minutes"])
            for p in packages
        ], expected)
        self.assertTrue(all(p["max_devices"] == 1 and p["speed_mbps"] == 5 for p in packages[:6]))

        self.assertEqual([p["max_devices"] for p in packages],[1,1,1,1,1,1,2,3])

    def test_password_format_and_secure_rng(self):
        for _ in range(100):
            self.assertTrue(is_valid_hotspot_password(generate_hotspot_password()))
        with patch("app.core.security.secrets.choice", return_value="a") as choice:
            self.assertEqual(generate_hotspot_password(), "aaaaaa")
            self.assertEqual(choice.call_count, 6)
        for value in ("ABC123", "abc12", "abc1234", "abc12!", "abc12\n", "１２３４５６"):
            self.assertFalse(is_valid_hotspot_password(value))

    def test_environment_and_secret_masking(self):
        with patch.dict("os.environ", {
            "BICONNECT_APP_NAME": "Test API",
            "BICONNECT_RUIJIE_API_KEY": "dummy-test-secret",
        }):
            settings = Settings(_env_file=None)
        self.assertEqual(settings.app_name, "Test API")
        self.assertNotIn("dummy-test-secret", repr(settings))
        self.assertNotIn("dummy-test-secret", settings.model_dump_json())

    def test_ruijie_disabled(self):
        client = RuijieClient()
        with self.assertRaises(NotImplementedError):
            _run_coro(client.list_user_groups())
        for method in ("create_account", "update_account", "delete_account"):
            self.assertFalse(hasattr(client, method))


if __name__ == "__main__":
    unittest.main()
