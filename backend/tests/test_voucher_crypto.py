"""Unit tests for NIST SP 800-38D AES-256-GCM Voucher Encryption & Keyring Management.

Validates:
1. AES-256-GCM authenticated encryption and decryption roundtrip.
2. Unique 96-bit nonce generation per encryption operation.
3. Cryptographic tamper detection (bit-flip in ciphertext or tag raises VoucherTamperError).
4. Wrong key rejection (decrypting with unauthorized key raises VoucherTamperError / VoucherDecryptionError).
5. Legacy XOR keystream transparent backward-compatibility and migration.
6. Keyring rotation with dual-key support (primary for new writes, previous for decryption).
7. Full inventory batch cipher re-encryption via rotate_all_inventory_ciphers.
8. Zero keys stored in database records.
"""
import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path

from app.core.voucher_crypto import (
    VoucherKeyring,
    derive_environment_key,
    encrypt_voucher_code,
    decrypt_voucher_code,
    rotate_voucher_ciphertext,
    VoucherCryptoError,
    VoucherTamperError,
    VoucherDecryptionError,
)
from app.domain.customer_store import CustomerDataStore
from app.domain.voucher_inventory import VoucherImportRow, InventoryStatus


class VoucherCryptoUnitTests(unittest.TestCase):
    def setUp(self):
        self.primary_key_raw = "test-primary-secret-key-32bytes!!"
        self.old_key_raw = "test-legacy-secret-key-32bytes!!"
        self.wrong_key_raw = "completely-wrong-unauthorized-key!"

        self.primary_bytes = derive_environment_key(self.primary_key_raw, environment="test")
        self.old_bytes = derive_environment_key(self.old_key_raw, environment="test")
        self.wrong_bytes = derive_environment_key(self.wrong_key_raw, environment="test")

        self.keyring = VoucherKeyring(
            primary_key_id="k-2026-v1",
            primary_key=self.primary_bytes,
        )

    def test_01_aes_gcm_encrypt_decrypt_roundtrip(self):
        plain_code = "VC-RUIJIE-998822"
        enc = encrypt_voucher_code(plain_code, keyring=self.keyring)

        self.assertTrue(enc.startswith("enc:v2:k-2026-v1:"))
        decrypted = decrypt_voucher_code(enc, keyring=self.keyring)
        self.assertEqual(decrypted, plain_code)

    def test_02_unique_nonce_per_encryption(self):
        plain_code = "SAME-VOUCHER-SECRET"
        enc1 = encrypt_voucher_code(plain_code, keyring=self.keyring)
        enc2 = encrypt_voucher_code(plain_code, keyring=self.keyring)

        # Ciphertexts must be different due to random 96-bit nonce
        self.assertNotEqual(enc1, enc2)
        # Both must decrypt to the exact same plaintext
        self.assertEqual(decrypt_voucher_code(enc1, keyring=self.keyring), plain_code)
        self.assertEqual(decrypt_voucher_code(enc2, keyring=self.keyring), plain_code)

    def test_03_tamper_detection_raises_tamper_error(self):
        plain_code = "VC-TAMPER-PROOF-TEST"
        enc = encrypt_voucher_code(plain_code, keyring=self.keyring)
        # Format: enc:v2:<key_id>:<base64(payload)>
        parts = enc.split(":")
        payload_bytes = bytearray(base64.b64decode(parts[3]))

        # Tamper 1 bit in the ciphertext / tag region
        payload_bytes[15] ^= 0x01
        tampered_enc = f"{parts[0]}:{parts[1]}:{parts[2]}:{base64.b64encode(payload_bytes).decode('ascii')}"

        with self.assertRaises(VoucherTamperError):
            decrypt_voucher_code(tampered_enc, keyring=self.keyring)

    def test_04_wrong_key_rejection(self):
        plain_code = "SECRET-TOP-CONFIDENTIAL"
        enc = encrypt_voucher_code(plain_code, keyring=self.keyring)

        wrong_keyring = VoucherKeyring(
            primary_key_id="k-2026-v1",
            primary_key=self.wrong_bytes,
        )

        with self.assertRaises((VoucherTamperError, VoucherDecryptionError)):
            decrypt_voucher_code(enc, keyring=wrong_keyring)

    def test_05_legacy_xor_backward_compatibility(self):
        # Create a legacy XOR ciphertext using the old logic: base64(xor_keystream)
        import hashlib
        plain_code = "LEGACY-XOR-VOUCHER"
        secret = "biconnect_vault_salt_2026"
        k = hashlib.sha256(secret.encode("utf-8")).digest()
        raw = plain_code.encode("utf-8")
        xor_bytes = bytes([raw[i] ^ k[i % len(k)] for i in range(len(raw))])
        legacy_cipher = base64.b64encode(xor_bytes).decode("ascii")

        # Decrypting legacy cipher works via backward-compatibility fallback
        decrypted = decrypt_voucher_code(legacy_cipher, keyring=self.keyring, legacy_secret=secret)
        self.assertEqual(decrypted, plain_code)

        # Re-encrypting via rotate_voucher_ciphertext upgrades it to AES-256-GCM v2
        upgraded = rotate_voucher_ciphertext(
            legacy_cipher,
            old_keyring=self.keyring,
            new_keyring=self.keyring,
            new_key_id="k-2026-v1",
        )
        self.assertTrue(upgraded.startswith("enc:v2:k-2026-v1:"))
        self.assertEqual(decrypt_voucher_code(upgraded, keyring=self.keyring), plain_code)

    def test_06_keyring_rotation_multi_key_decrypt(self):
        # Keyring with v1 as old, v2 as new primary
        multi_keyring = VoucherKeyring(
            primary_key_id="k-v2",
            primary_key=self.primary_bytes,
            previous_keys={"k-v1": self.old_bytes},
        )

        # Old keyring with only v1
        old_keyring = VoucherKeyring(
            primary_key_id="k-v1",
            primary_key=self.old_bytes,
        )
        ct_old = encrypt_voucher_code("VOUCHER-OLD-EPOCH", keyring=old_keyring)

        # Multi keyring must decrypt ct_old using previous key k-v1
        decrypted = decrypt_voucher_code(ct_old, keyring=multi_keyring)
        self.assertEqual(decrypted, "VOUCHER-OLD-EPOCH")

        # Multi keyring encrypts using primary key k-v2
        ct_new = encrypt_voucher_code("VOUCHER-NEW-EPOCH", keyring=multi_keyring)
        self.assertTrue(ct_new.startswith("enc:v2:k-v2:"))
        self.assertEqual(decrypt_voucher_code(ct_new, keyring=multi_keyring), "VOUCHER-NEW-EPOCH")

        # Re-encrypting old ciphertext produces v2 ciphertext
        rotated_ct = rotate_voucher_ciphertext(
            ct_old,
            old_keyring=multi_keyring,
            new_keyring=multi_keyring,
            new_key_id="k-v2",
        )
        self.assertTrue(rotated_ct.startswith("enc:v2:k-v2:"))
        self.assertEqual(decrypt_voucher_code(rotated_ct, keyring=multi_keyring), "VOUCHER-OLD-EPOCH")

    def test_07_database_inventory_cipher_rotation(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "test_crypto_vault.sqlite"
            store = CustomerDataStore(db_path=db_path)

            # Import inventory with initial key
            row = VoucherImportRow(
                package_code="8JAM_2GB",
                voucher_code="RAW-SECRET-ROT-999",
                hotspot_password="pass999secret",
                profile_id="prof-2gb",
            )
            store.import_inventory_batch([row], operator_id="TEST_SETUP")

            # Verify in DB that raw secret is NOT stored in plain text
            with store._get_connection() as conn:
                record = conn.execute(
                    "SELECT code_ciphertext FROM real_voucher_inventory WHERE package_code = '8JAM_2GB'"
                ).fetchone()
                code_enc = record[0]
                self.assertNotIn("RAW-SECRET-ROT-999", code_enc)
                self.assertTrue(code_enc.startswith("enc:v2:"))

            # Perform key rotation on inventory
            new_key_raw = "new-rotated-super-secret-key-32b!"
            new_key_bytes = derive_environment_key(new_key_raw, environment=os.getenv("ENVIRONMENT", "production").lower())

            res = store.rotate_all_inventory_ciphers(
                new_key_id="k-2026-rotated",
                new_key=new_key_bytes,
                old_keyring=None,
                operator_id="SECURITY_ADMIN",
            )
            self.assertEqual(res["rotated_count"], 1)

            # Verify new cipher contains new key id
            with store._get_connection() as conn:
                record = conn.execute(
                    "SELECT code_ciphertext FROM real_voucher_inventory WHERE package_code = '8JAM_2GB'"
                ).fetchone()
                self.assertTrue(record[0].startswith("enc:v2:k-2026-rotated:"))


if __name__ == "__main__":
    unittest.main()
