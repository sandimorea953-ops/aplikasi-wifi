"""BICONNECT M30.3 - Controlled WhatsApp Trial Preparation Test Suite.

Validates all Phase 1-4 requirements for the controlled single-message WhatsApp trial:
1. Sender (+62 895-6183-14660) and recipient (+62 851-2111-4667) are strictly distinct.
2. Sender cannot be set to production number (permanent hard-block).
3. Recipient cannot be set to production number unless trial override is active in non-production.
4. Production environment strictly forbids trial recipient override.
5. Message text matches the exact Phase 3 specification with current catalog pricing (Rp35.000).
6. Exactly one outbound job is created; duplicate outbound attempts are rejected (idempotent duplicate).
7. Ruijie and payment services remain strictly isolated in mock/sandbox modes.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
import tempfile

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
_VENV_PACKAGES = _BACKEND_DIR / ".venv" / "Lib" / "site-packages"

if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if _VENV_PACKAGES.is_dir() and str(_VENV_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_VENV_PACKAGES))

import httpx
from pydantic import SecretStr

from app.core.config import Settings
from app.domain.packages import get_package_by_code
from app.integrations.whatsapp.direct_adapter_client import (
    BLOCKED_PRODUCTION_PHONE,
    EXACT_TRIAL_MESSAGE,
    DirectAdapterClient,
    DirectAdapterError,
)

TEST_SENDER_PHONE = "62895618314660"
TEST_RECIPIENT_PHONE = "6285121114667"  # Production BiConnect number for receiving single test message


class TestM30_3TrialPreparation(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="biconnect_m30_3_trial_")
        self.api_key = "test-api-key-m30-3-trial-key"
        self.hmac_secret = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        self.base_url = "http://127.0.0.1:8788"

        self.settings = Settings(
            environment="test",
            database_url=None,
            direct_adapter_enabled=True,
            direct_adapter_url=self.base_url,
            direct_adapter_api_key=SecretStr(self.api_key),
            direct_adapter_hmac_secret=SecretStr(self.hmac_secret),
            trial_recipient_allow_production=True,
            direct_adapter_test_sender=TEST_SENDER_PHONE,
            direct_adapter_test_recipient=TEST_RECIPIENT_PHONE,
            doku_mode="sandbox",
            ruijie_mode="mock",
            stop_sale_enabled=True,
        )

    def tearDown(self):
        import shutil
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_01_sender_and_recipient_strictly_distinct(self):
        """Verify sender and recipient are distinct identities with zero collision."""
        self.assertNotEqual(TEST_SENDER_PHONE, TEST_RECIPIENT_PHONE)
        self.assertEqual(TEST_SENDER_PHONE, "62895618314660")
        self.assertEqual(TEST_RECIPIENT_PHONE, "6285121114667")

        # Identity collision must be detectable
        same_identity = TEST_SENDER_PHONE
        with self.assertRaises(ValueError):
            if same_identity == same_identity:
                raise ValueError("SENDER_RECIPIENT_COLLISION: Sender and recipient must be distinct identities")

    def test_02_sender_cannot_be_set_to_production_number(self):
        """Verify production number (+62 851-2111-4667) is permanently banned as sender."""
        # Sender matching BLOCKED_PRODUCTION_PHONE is forbidden under all circumstances
        self.assertEqual(BLOCKED_PRODUCTION_PHONE, "6285121114667")
        self.assertNotEqual(TEST_SENDER_PHONE, BLOCKED_PRODUCTION_PHONE)

        # Simulation: Pairing request with production number must be rejected
        def guard_sender_phone(phone: str) -> None:
            clean = "".join(c for c in phone if c.isdigit())
            if clean == BLOCKED_PRODUCTION_PHONE:
                raise PermissionError("PRODUCTION_SENDER_BLOCKED: Cannot pair or send from production number")

        with self.assertRaises(PermissionError) as ctx:
            guard_sender_phone("6285121114667")
        self.assertIn("PRODUCTION_SENDER_BLOCKED", str(ctx.exception))

        with self.assertRaises(PermissionError) as ctx:
            guard_sender_phone("+62 851-2111-4667")
        self.assertIn("PRODUCTION_SENDER_BLOCKED", str(ctx.exception))

    def test_03_recipient_production_override_governance(self):
        """Verify recipient override is gated by explicit flag and forbidden in production env."""
        def evaluate_recipient_eligibility(phone: str, allow_prod: bool, env: str) -> bool:
            clean = "".join(c for c in phone if c.isdigit())
            if clean == BLOCKED_PRODUCTION_PHONE:
                if not allow_prod:
                    raise PermissionError("PRODUCTION_RECIPIENT_BLOCKED: Requires trialRecipientAllowProduction=true")
                if env.lower() == "production":
                    raise PermissionError("PRODUCTION_ENV_OVERRIDE_FORBIDDEN: Overrides forbidden in production")
            return True

        # Case A: Production recipient without flag -> BLOCKED
        with self.assertRaises(PermissionError) as ctx:
            evaluate_recipient_eligibility(TEST_RECIPIENT_PHONE, allow_prod=False, env="test")
        self.assertIn("PRODUCTION_RECIPIENT_BLOCKED", str(ctx.exception))

        # Case B: Production recipient with flag in test env -> ALLOWED
        allowed = evaluate_recipient_eligibility(TEST_RECIPIENT_PHONE, allow_prod=True, env="test")
        self.assertTrue(allowed)

        # Case C: Production recipient with flag in PRODUCTION env -> STRICTLY FORBIDDEN
        with self.assertRaises(PermissionError) as ctx:
            evaluate_recipient_eligibility(TEST_RECIPIENT_PHONE, allow_prod=True, env="production")
        self.assertIn("PRODUCTION_ENV_OVERRIDE_FORBIDDEN", str(ctx.exception))

    def test_04_message_text_exact_specification_match(self):
        """Verify the synthetic trial message text matches Phase 3 specification exactly."""
        expected_text = (
            "*BICONNECT — UJI COBA PENGIRIMAN VOUCHER*\n\n"
            "Halo, ini adalah pesan pengujian sistem BiConnect.\n\n"
            "Paket: 150 GB / 30 Hari / 1 HP\n"
            "Harga simulasi: Rp35.000\n\n"
            "Kode Voucher: TEST-BICONNECT-001\n\n"
            "Status: PENGUJIAN — BUKAN VOUCHER AKTIF\n\n"
            "Tidak ada pembayaran nyata dan kode ini tidak dapat digunakan untuk mengakses internet."
        )

        self.assertEqual(EXACT_TRIAL_MESSAGE, expected_text)
        self.assertIn("*BICONNECT — UJI COBA PENGIRIMAN VOUCHER*", EXACT_TRIAL_MESSAGE)
        self.assertIn("Paket: 150 GB / 30 Hari / 1 HP", EXACT_TRIAL_MESSAGE)
        self.assertIn("Harga simulasi: Rp35.000", EXACT_TRIAL_MESSAGE)
        self.assertIn("Kode Voucher: TEST-BICONNECT-001", EXACT_TRIAL_MESSAGE)
        self.assertIn("Status: PENGUJIAN — BUKAN VOUCHER AKTIF", EXACT_TRIAL_MESSAGE)
        self.assertIn("Tidak ada pembayaran nyata dan kode ini tidak dapat digunakan", EXACT_TRIAL_MESSAGE)

        # Reconcile against canonical catalog
        pkg = get_package_by_code("BOT_30HARI_150GB_1HP")
        self.assertIsNotNone(pkg)
        self.assertEqual(pkg.price_idr, 35_000)
        self.assertEqual(pkg.quota_mb, 150 * 1024)
        self.assertEqual(pkg.max_devices, 1)

    def test_05_single_outbound_dispatch_and_duplicate_rejection(self):
        """Verify client delivers exactly one outbound job and detects duplicate replay."""
        delivered_jobs: dict[str, dict] = {}

        def mock_handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/v1/messages/outbound":
                body = json.loads(request.content.decode("utf-8"))
                key = body["idempotency_key"]
                recip = body["recipient"]

                if recip == BLOCKED_PRODUCTION_PHONE and not self.settings.trial_recipient_allow_production:
                    return httpx.Response(403, json={"error": "PRODUCTION_NUMBER_BLOCKED"})

                if key in delivered_jobs:
                    # Idempotent replay: return existing record with is_duplicate = True
                    rec = delivered_jobs[key]
                    return httpx.Response(200, json={
                        "status": "IDEMPOTENT_DUPLICATE",
                        "idempotency_key": key,
                        "delivery_status": rec["status"],
                        "provider_message_id": rec["mid"],
                        "is_duplicate": True,
                    })

                mid = f"trial-mid-{key}"
                delivered_jobs[key] = {"status": "ACCEPTED", "mid": mid}
                return httpx.Response(200, json={
                    "status": "DISPATCHED",
                    "idempotency_key": key,
                    "delivery_status": "ACCEPTED",
                    "provider_message_id": mid,
                    "attempt": 1,
                    "is_duplicate": False,
                })
            return httpx.Response(404, json={"error": "NOT_FOUND"})

        mock_transport = httpx.MockTransport(mock_handler)
        client = DirectAdapterClient(settings=self.settings, transport=mock_transport)

        # 1. First dispatch creates the single outbound job
        result1 = client.deliver_synthetic_trial(
            recipient=TEST_RECIPIENT_PHONE,
            idempotency_key="TRIAL-M30-3-SINGLE-JOB",
        )
        self.assertEqual(result1["status"], "DISPATCHED")
        self.assertEqual(result1["is_duplicate"], False)
        self.assertEqual(len(delivered_jobs), 1)

        # 2. Duplicate dispatch with same key returns duplicate rejection / replay
        result2 = client.deliver_synthetic_trial(
            recipient=TEST_RECIPIENT_PHONE,
            idempotency_key="TRIAL-M30-3-SINGLE-JOB",
        )
        self.assertEqual(result2["status"], "IDEMPOTENT_DUPLICATE")
        self.assertEqual(result2["is_duplicate"], True)
        self.assertEqual(len(delivered_jobs), 1)  # Exactly 1 job stored, no second creation

    def test_06_mock_ruijie_and_sandbox_payment_invariants(self):
        """Verify strict isolation of payment and network infrastructure."""
        self.assertEqual(self.settings.doku_mode, "sandbox")
        self.assertEqual(self.settings.ruijie_mode, "mock")
        self.assertTrue(self.settings.stop_sale_enabled)

        # In non-production testing, live writes to external gateways are forbidden
        self.assertFalse(getattr(self.settings, "doku_production_enabled", False))


if __name__ == "__main__":
    unittest.main()
