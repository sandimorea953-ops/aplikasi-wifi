"""Secure Voucher Staging & Encrypted Durability Service.

Provides isolated, crash-resilient holding area for newly generated Ruijie vouchers:
- Authenticated AES-256-GCM encryption with NIST SP 800-38D compliance.
- Atomic file replacement and automated timestamped backup rotation.
- Crash recovery: automatic restoration from latest backup on truncation or corruption.
- Strict duplicate prevention: rejects staging if provider UUID or code hash exists.
- In-flight verification: confirms AES-256-GCM integrity without plaintext leakage.
- Operator approval gate: supports transition to IMPORT_APPROVED while remaining non-sellable.
- Commercial airgap: is_sellable=False, customer_id=None, zero exposure to retail orders.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any
import uuid

from app.core.voucher_crypto import (
    encrypt_voucher_code,
    decrypt_voucher_code,
    mask_voucher_code,
)

logger = logging.getLogger("biconnect.voucher_staging")

_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_STAGING_FILE = _ROOT / ".private" / "staged_vouchers.json"
_DEFAULT_BACKUP_DIR = _ROOT / ".private" / "backups"


class StagingDuplicateError(Exception):
    """Raised when attempting to stage a voucher with an existing provider UUID or code hash."""
    pass


class StagingIntegrityError(Exception):
    """Raised when staged voucher data fails cryptographic verification or schema integrity."""
    pass


class StagingNotFoundError(Exception):
    """Raised when a referenced staging_id is not found."""
    pass


class SecureVoucherStaging:
    """Manages isolated, encrypted holding area for newly generated vouchers."""

    def __init__(
        self,
        staging_file: Path | None = None,
        backup_dir: Path | None = None,
        max_backups: int = 10,
    ):
        self.staging_file = staging_file or _DEFAULT_STAGING_FILE
        self.backup_dir = backup_dir or _DEFAULT_BACKUP_DIR
        self.max_backups = max_backups
        self._lock = threading.RLock()

        # Ensure parent directories exist
        self.staging_file.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def _atomic_write(self, records: list[dict[str, Any]]) -> None:
        """Writes records atomically with prior backup rotation and permission hardening."""
        with self._lock:
            # 1. Create timestamped backup of current file if it exists and has content
            if self.staging_file.exists() and self.staging_file.stat().st_size > 0:
                ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
                backup_path = self.backup_dir / f"staged_vouchers_{ts}.json.bak"
                try:
                    current_content = self.staging_file.read_text(encoding="utf-8")
                    backup_path.write_text(current_content, encoding="utf-8")
                    self._rotate_backups()
                except Exception as e:
                    logger.warning("Failed to create staging backup: %s", e)

            # 2. Write new content to temporary file in same directory
            temp_fd, temp_path_str = tempfile.mkstemp(
                dir=str(self.staging_file.parent),
                prefix="staged_",
                suffix=".tmp",
            )
            temp_path = Path(temp_path_str)
            try:
                serialized = json.dumps(records, indent=2)
                with os.fdopen(temp_fd, "w", encoding="utf-8") as f:
                    f.write(serialized)
                    f.flush()
                    os.fsync(f.fileno())

                # Set POSIX permissions 0600 where supported
                try:
                    os.chmod(temp_path, 0o600)
                except Exception:
                    pass

                # 3. Atomic replacement
                temp_path.replace(self.staging_file)

                # Set permissions on final file
                try:
                    os.chmod(self.staging_file, 0o600)
                except Exception:
                    pass
            except Exception as e:
                if temp_path.exists():
                    try:
                        temp_path.unlink()
                    except Exception:
                        pass
                logger.error("Atomic write failed for %s: %s", self.staging_file, e)
                raise

    def _rotate_backups(self) -> None:
        """Keeps only the most recent max_backups files in backup_dir."""
        try:
            backups = sorted(
                self.backup_dir.glob("staged_vouchers_*.json.bak"),
                key=lambda p: p.stat().st_mtime,
            )
            while len(backups) > self.max_backups:
                oldest = backups.pop(0)
                try:
                    oldest.unlink()
                except Exception:
                    pass
        except Exception as e:
            logger.warning("Backup rotation encountered error: %s", e)

    def load_records(self) -> list[dict[str, Any]]:
        """Loads staged records with automatic corruption recovery from latest backup."""
        with self._lock:
            if not self.staging_file.exists():
                return []

            content = ""
            try:
                content = self.staging_file.read_text(encoding="utf-8").strip()
                if not content:
                    return self._recover_from_backup("Staging file is empty.")
                return json.loads(content)
            except Exception as err:
                logger.error("Corrupted staging file %s: %s", self.staging_file, err)
                return self._recover_from_backup(f"Corruption: {err}")

    def _recover_from_backup(self, reason: str) -> list[dict[str, Any]]:
        """Attempts recovery from the most recent valid backup file."""
        logger.warning("Initiating crash recovery for %s. Reason: %s", self.staging_file, reason)
        backups = sorted(
            self.backup_dir.glob("staged_vouchers_*.json.bak"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for b in backups:
            try:
                txt = b.read_text(encoding="utf-8").strip()
                if txt:
                    data = json.loads(txt)
                    if isinstance(data, list):
                        logger.info("Successfully recovered %d staged records from backup %s", len(data), b.name)
                        # Restore staging file
                        self._atomic_write(data)
                        return data
            except Exception as e:
                logger.warning("Backup %s is invalid: %s", b.name, e)

        logger.error("No valid backup found to recover staged vouchers!")
        return []

    def stage_voucher(
        self,
        operation_id: str,
        package_code: str,
        user_group_id: int,
        profile_id: str,
        provider_uuid: str,
        plain_code: str,
        remark: str = "BICONNECT_STAGED_VOUCHER",
    ) -> dict[str, Any]:
        """Encrypts voucher code with AES-256-GCM and records it in isolated holding area."""
        clean_code = str(plain_code).strip()
        masked = mask_voucher_code(clean_code)
        code_hash = hashlib.sha256(clean_code.encode("utf-8")).hexdigest()

        records = self.load_records()

        # Check for duplicates by provider_uuid and code_hash
        for existing in records:
            if existing.get("provider_uuid") == provider_uuid:
                raise StagingDuplicateError(
                    f"Provider UUID {provider_uuid} is already staged in {existing.get('staging_id')}"
                )
            if existing.get("code_hash") == code_hash:
                raise StagingDuplicateError(
                    f"Voucher code hash {code_hash[:16]}... is already staged in {existing.get('staging_id')}"
                )

        enc_ciphertext = encrypt_voucher_code(clean_code)
        hmac_fp = hmac.new(
            b"biconnect-pilot-staging-fingerprint",
            clean_code.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        staged_record = {
            "staging_id": f"STG-{uuid.uuid4().hex[:12].upper()}",
            "operation_id": operation_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "package_code": package_code,
            "user_group_id": user_group_id,
            "profile_id": profile_id,
            "provider_uuid": provider_uuid,
            "masked_code": masked,
            "code_hash": code_hash,
            "hmac_fingerprint": hmac_fp,
            "encrypted_code": enc_ciphertext,
            "remark": remark,
            "is_sellable": False,
            "is_production_ready": False,
            "customer_id": None,
            "audit_status": "M20_PILOT_STAGED_ISOLATED",
            "status": "STAGED_NOT_SELLABLE",
            "lifecycle_state": "ENCRYPTED_STAGED",
        }

        records.append(staged_record)
        self._atomic_write(records)
        logger.info(
            "Voucher staged successfully: %s (UUID: %s, Package: %s)",
            staged_record["staging_id"],
            provider_uuid,
            package_code,
        )
        return staged_record

    def stage_pilot_voucher(
        self,
        operation_id: str,
        package_code: str,
        user_group_id: int,
        profile_id: str,
        provider_uuid: str,
        plain_code: str,
        remark: str = "M20_SINGLE_VOUCHER_PILOT",
    ) -> dict[str, Any]:
        """Backward-compatible alias for stage_voucher."""
        return self.stage_voucher(
            operation_id=operation_id,
            package_code=package_code,
            user_group_id=user_group_id,
            profile_id=profile_id,
            provider_uuid=provider_uuid,
            plain_code=plain_code,
            remark=remark,
        )

    def verify_staged_voucher(self, staging_id: str) -> dict[str, Any]:
        """Verifies cryptographic decryptability and integrity without exposing plaintext."""
        records = self.load_records()
        target = next((r for r in records if r.get("staging_id") == staging_id), None)
        if not target:
            raise StagingNotFoundError(f"Staged voucher {staging_id} not found.")

        encrypted_code = target.get("encrypted_code", "")
        code_hash = target.get("code_hash", "")
        masked_code = target.get("masked_code", "")

        try:
            decrypted = decrypt_voucher_code(encrypted_code)
            actual_hash = hashlib.sha256(decrypted.encode("utf-8")).hexdigest()
            actual_masked = mask_voucher_code(decrypted)

            if actual_hash != code_hash:
                raise StagingIntegrityError("SHA-256 hash mismatch between decrypted ciphertext and record.")

            return {
                "staging_id": staging_id,
                "verified": True,
                "provider_uuid": target.get("provider_uuid"),
                "package_code": target.get("package_code"),
                "masked_code": masked_code,
                "code_hash_match": True,
                "status": target.get("status"),
                "lifecycle_state": target.get("lifecycle_state", "ENCRYPTED_STAGED"),
                "is_sellable": target.get("is_sellable", False),
                "customer_id": target.get("customer_id"),
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as e:
            logger.error("Verification failed for %s: %s", staging_id, e)
            return {
                "staging_id": staging_id,
                "verified": False,
                "error": str(e),
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }

    def approve_for_import(self, staging_id: str, operator_id: str) -> dict[str, Any]:
        """Approves a staged voucher for import into inventory (remains non-sellable until imported)."""
        records = self.load_records()
        target = next((r for r in records if r.get("staging_id") == staging_id), None)
        if not target:
            raise StagingNotFoundError(f"Staged voucher {staging_id} not found.")

        if target.get("status") != "STAGED_NOT_SELLABLE":
            raise ValueError(f"Cannot approve voucher in status {target.get('status')}")

        target["status"] = "IMPORT_APPROVED"
        target["lifecycle_state"] = "IMPORT_APPROVED"
        target["approved_by"] = operator_id
        target["approved_at"] = datetime.now(timezone.utc).isoformat()

        self._atomic_write(records)
        logger.info("Voucher %s approved for import by %s", staging_id, operator_id)
        return target

    def exclude_voucher(self, staging_id: str, operator_id: str, reason: str) -> dict[str, Any]:
        """Excludes a staged voucher from potential import."""
        records = self.load_records()
        target = next((r for r in records if r.get("staging_id") == staging_id), None)
        if not target:
            raise StagingNotFoundError(f"Staged voucher {staging_id} not found.")

        target["status"] = "EXCLUDED"
        target["lifecycle_state"] = "EXCLUDED"
        target["excluded_by"] = operator_id
        target["excluded_at"] = datetime.now(timezone.utc).isoformat()
        target["exclusion_reason"] = reason

        self._atomic_write(records)
        logger.info("Voucher %s excluded by %s: %s", staging_id, operator_id, reason)
        return target

    def list_staged_vouchers(
        self,
        status: str | None = None,
        package_code: str | None = None,
    ) -> list[dict[str, Any]]:
        """Lists staged vouchers, optionally filtered by status or package."""
        records = self.load_records()
        filtered = records
        if status:
            filtered = [r for r in filtered if r.get("status") == status]
        if package_code:
            filtered = [r for r in filtered if r.get("package_code") == package_code]
        return filtered
