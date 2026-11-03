import base64
import hashlib
import io
import logging
import unittest

import httpx
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.integrations.midtrans import (
    MidtransNotFound, MidtransUnavailable, SandboxMidtrans, rupiah, safe_qr_url, valid_signature,
)

KEY = "SB-Mid-server-unit-test-only"
MERCHANT = "bc-" + "a" * 32
TRANSACTION_ID = "b" * 32


def provider_body(status="pending", **changes):
    data = {"order_id": MERCHANT, "transaction_id": TRANSACTION_ID,
            "gross_amount": "6000.00", "currency": "IDR", "payment_type": "qris",
            "transaction_status": status, "status_code": "200" if status == "settlement" else "201",
            "fraud_status": "accept"}
    data.update(changes)
    return data


class AdapterTests(unittest.TestCase):
    def adapter(self, handler):
        return SandboxMidtrans(SecretStr(KEY), transport=httpx.MockTransport(handler))

    def test_documented_charge_format_and_sandbox_auth(self):
        def handler(request):
            self.assertEqual(str(request.url), "https://api.sandbox.midtrans.com/v2/charge")
            self.assertEqual(request.headers["Authorization"], "Basic " + base64.b64encode((KEY + ":").encode()).decode())
            import json
            self.assertEqual(json.loads(request.content), {
                "payment_type": "qris", "transaction_details": {"order_id": MERCHANT, "gross_amount": 6000},
                "qris": {"acquirer": "gopay"}})
            return httpx.Response(201, json=provider_body())
        transaction = self.adapter(handler).charge(MERCHANT, 6000)
        self.assertEqual(transaction.amount_idr, 6000)
        self.assertEqual(transaction.qr_code_url, f"https://api.sandbox.midtrans.com/v2/qris/{TRANSACTION_ID}/qr-code")

    def test_timeout_reconciles_instead_of_retrying_charge(self):
        methods = []
        def handler(request):
            methods.append(request.method)
            if request.method == "POST":
                raise httpx.ReadTimeout("upstream secret must not escape", request=request)
            return httpx.Response(200, json=provider_body())
        self.adapter(handler).charge(MERCHANT, 6000)
        self.assertEqual(methods, ["POST", "GET"])

    def test_duplicate_charge_reconciles(self):
        methods = []
        def handler(request):
            methods.append(request.method)
            if request.method == "POST":
                return httpx.Response(406, json={"status_code": "406"})
            return httpx.Response(200, json=provider_body())
        self.assertEqual(self.adapter(handler).charge(MERCHANT, 6000).transaction_id, TRANSACTION_ID)
        self.assertEqual(methods, ["POST", "GET"])

    def test_retry_get_is_bounded(self):
        calls = []
        def handler(request):
            calls.append(request.method)
            return httpx.Response(503, json={"status_code": "503"})
        with self.assertRaises(MidtransUnavailable):
            self.adapter(handler).status(MERCHANT)
        self.assertEqual(calls, ["GET"] * 3)

    def test_not_found_does_not_retry(self):
        calls = []
        def handler(request):
            calls.append(1)
            return httpx.Response(404, json={"status_code": "404"})
        with self.assertRaises(MidtransNotFound):
            self.adapter(handler).status(MERCHANT)
        self.assertEqual(len(calls), 1)

    def test_production_configuration_rejected(self):
        with self.assertRaises(ValidationError):
            Settings(_env_file=None, midtrans_mode="production")
        with self.assertRaises(MidtransUnavailable):
            SandboxMidtrans(SecretStr("Mid-server-production-placeholder"))

    def test_bad_provider_data_rejected(self):
        for changes in ({"currency": "USD"}, {"payment_type": "credit_card"},
                        {"gross_amount": "6000.50"}, {"gross_amount": "NaN"},
                        {"transaction_status": "unknown"}, {"transaction_id": "../secret"},
                        {"actions": [{"name": "generate-qr-code", "method": "GET", "url": "https://evil.test/qr"}]}):
            with self.subTest(changes=changes), self.assertRaises(MidtransUnavailable):
                SandboxMidtrans._parse(provider_body(**changes))

    def test_signature_uses_original_amount_string(self):
        signature = hashlib.sha512((MERCHANT + "200" + "6000.00" + KEY).encode()).hexdigest()
        self.assertTrue(valid_signature(MERCHANT, "200", "6000.00", signature, SecretStr(KEY)))
        self.assertFalse(valid_signature(MERCHANT, "200", "6000", signature, SecretStr(KEY)))
        self.assertFalse(valid_signature(MERCHANT, "200", "6000.00", "0" * 128, SecretStr(KEY)))

    def test_safe_urls_and_integer_amounts(self):
        for value in ("https://user:secret@api.sandbox.midtrans.com/v2/qris/a/qr-code",
                      "http://api.sandbox.midtrans.com/v2/qris/a/qr-code",
                      "https://api.midtrans.com/v2/qris/a/qr-code",
                      "https://api.sandbox.midtrans.com/v2/qris/a/qr-code?token=secret"):
            with self.assertRaises(MidtransUnavailable):
                safe_qr_url(value)
        for value in ("0", "-1", "1e4", "6000.01", "Infinity", "6000\n"):
            with self.assertRaises(ValueError):
                rupiah(value)

    def test_no_key_or_auth_in_http_logs(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger()
        level = logger.level
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        try:
            adapter = self.adapter(lambda request: httpx.Response(201, json=provider_body()))
            adapter.charge(MERCHANT, 6000)
        finally:
            logger.removeHandler(handler)
            logger.setLevel(level)
        self.assertNotIn(KEY, stream.getvalue())
        self.assertNotIn(base64.b64encode((KEY + ":").encode()).decode(), stream.getvalue())
