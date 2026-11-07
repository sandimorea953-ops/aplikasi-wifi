"""Comprehensive Unit Tests for DOKU SNAP Cryptographic Signatures and Token Management."""
from datetime import datetime, timezone
import json
import secrets
import time
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr

from app.core.config import Settings
from app.integrations.doku.snap_auth import (
    SnapB2BTokenClient,
    snap_asymmetric_signature,
    snap_symmetric_signature,
    verify_snap_asymmetric_signature,
    verify_snap_symmetric_signature,
)


class DokuSnapAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Generate real RSA 2048-bit keypair for test verification
        cls.rsa_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )
        cls.priv_pem = cls.rsa_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        cls.pub_pem = cls.rsa_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")

        # Alternate key for negative verification
        cls.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.other_pub_pem = cls.other_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")

    def setUp(self):
        self.client_id = "BICONNECT-SNAP-TEST-CLIENT"
        self.secret = SecretStr(secrets.token_urlsafe(32))
        self.timestamp = "2026-11-07T16:30:00+07:00"

    def test_asymmetric_signature_generation_and_verification(self):
        sig = snap_asymmetric_signature(self.client_id, self.timestamp, self.priv_pem)
        self.assertTrue(len(sig) > 64)

        # Verification passes with correct public key
        self.assertTrue(
            verify_snap_asymmetric_signature(self.client_id, self.timestamp, sig, self.pub_pem)
        )

        # Negative checks: tampered client_id
        self.assertFalse(
            verify_snap_asymmetric_signature("WRONG-CLIENT", self.timestamp, sig, self.pub_pem)
        )
        # Negative checks: tampered timestamp
        self.assertFalse(
            verify_snap_asymmetric_signature(self.client_id, "2026-11-07T16:30:01+07:00", sig, self.pub_pem)
        )
        # Negative checks: wrong public key
        self.assertFalse(
            verify_snap_asymmetric_signature(self.client_id, self.timestamp, sig, self.other_pub_pem)
        )
        # Negative checks: corrupted signature
        self.assertFalse(
            verify_snap_asymmetric_signature(self.client_id, self.timestamp, sig[:-4] + "AAAA", self.pub_pem)
        )

    def test_symmetric_signature_generation_and_verification(self):
        body = {"partnerServiceId": "999", "amount": {"value": "22000.00", "currency": "IDR"}}
        method = "POST"
        path = "/virtual-accounts/bi-snap-va/v1.1/transfer-va/create-va"
        token = "test-bearer-token-12345"

        sig = snap_symmetric_signature(method, path, token, body, self.timestamp, self.secret)
        self.assertTrue(len(sig) > 32)

        # Timing-safe verification passes
        self.assertTrue(
            verify_snap_symmetric_signature(sig, method, path, body, self.timestamp, self.secret, token)
        )

        # Tampered body fails
        tampered_body = {"partnerServiceId": "999", "amount": {"value": "20000.00", "currency": "IDR"}}
        self.assertFalse(
            verify_snap_symmetric_signature(sig, method, path, tampered_body, self.timestamp, self.secret, token)
        )

        # Tampered path fails
        self.assertFalse(
            verify_snap_symmetric_signature(sig, method, "/other/path", body, self.timestamp, self.secret, token)
        )

        # Tampered secret fails
        self.assertFalse(
            verify_snap_symmetric_signature(sig, method, path, body, self.timestamp, SecretStr("wrong-secret"), token)
        )

    def test_snap_b2b_token_client_caching_and_refresh(self):
        settings = Settings(
            doku_snap_client_id=SecretStr(self.client_id),
            doku_snap_private_key=SecretStr(self.priv_pem),
            doku_snap_client_secret=self.secret,
        )
        client = SnapB2BTokenClient(settings)
        self.assertTrue(client.is_configured())

        token1 = client.get_token()
        self.assertTrue(token1.startswith("snap_b2b_"))

        # Second call returns cached token without recomputation
        token2 = client.get_token()
        self.assertEqual(token1, token2)

        # Invalidate cache forces new token
        client.invalidate()
        token3 = client.get_token()
        self.assertTrue(token3.startswith("snap_b2b_"))


if __name__ == "__main__":
    unittest.main()
