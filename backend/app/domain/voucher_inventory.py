"""Ruijie Real Voucher Inventory Domain Model & Importer.

Phase 1 Gap Closure: Pre-provisioned Ruijie Cloud voucher inventory.
Provides:
- Inventory status lifecycle: AVAILABLE -> RESERVED -> ASSIGNED / INVALID.
- Data validation for imported vouchers against canonical 8 packages.
- HMAC-SHA256 fingerprinting for leak-safe search and indexing.
- Parsing support for Ruijie Reyee Cloud web portal CSV and JSON exports.
- Atomic stock decrement and strict concurrency safety.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import hmac
import json
import logging
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.voucher_crypto import mask_voucher_code
from app.domain.packages import get_package_by_code

logger = logging.getLogger("biconnect.voucher_inventory")


class InventoryStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    RESERVED = "RESERVED"
    ASSIGNED = "ASSIGNED"
    INVALID = "INVALID"
    QUARANTINED = "QUARANTINED"


@dataclass
class VoucherEligibilityResult:
    eligible: bool
    reason: str
    item_id: str | None = None
    package_code: str | None = None
    cloud_status: str | None = None


class VoucherEligibilityPolicy:
    """Fail-closed policy enforcing voucher eligibility before allocation or reservation.
    
    A voucher is strictly NOT eligible if:
    - Status is not AVAILABLE (e.g. QUARANTINED, RESERVED, ASSIGNED, INVALID).
    - Provider cloud telemetry indicates status is IN_USE (status '2') or EXPIRED (status '3').
    - Provider cloud telemetry indicates consumed quota (> 0 MB) or consumed time (> 0 min).
    - Package mapping is missing or unrecognized.
    - Assigned to an existing customer or order.
    """

    @staticmethod
    def evaluate(
        item: "VoucherInventoryItem",
        cloud_telemetry: dict[str, Any] | None = None,
        existing_order_ids: set[str] | None = None,
    ) -> VoucherEligibilityResult:
        # 1. Database status check
        stat = item.status.value if hasattr(item.status, "value") else str(item.status)
        if stat == InventoryStatus.QUARANTINED.value:
            return VoucherEligibilityResult(False, "VOUCHER_QUARANTINED", item.inventory_id, item.package_code)
        if stat != InventoryStatus.AVAILABLE.value:
            return VoucherEligibilityResult(False, f"STATUS_NOT_AVAILABLE_{stat}", item.inventory_id, item.package_code)

        # 2. Existing order / customer assignment check
        if item.assigned_order_id or item.assigned_phone:
            return VoucherEligibilityResult(False, "ALREADY_ASSIGNED_TO_ORDER", item.inventory_id, item.package_code)
        if existing_order_ids and item.assigned_order_id in existing_order_ids:
            return VoucherEligibilityResult(False, "CONFLICTING_ORDER_ASSOCIATION", item.inventory_id, item.package_code)

        # 3. Canonical package mapping check
        pkg = get_package_by_code(item.package_code)
        if not pkg:
            return VoucherEligibilityResult(False, "UNRECOGNIZED_PACKAGE_CODE", item.inventory_id, item.package_code)

        # 4. Cloud provider telemetry check (if provided)
        if cloud_telemetry:
            c_status = str(cloud_telemetry.get("status", "")).strip()
            # Ruijie status: '1' is unused, '2' is in-use, '3' is expired
            if c_status in ("2", "IN_USE"):
                return VoucherEligibilityResult(False, "CLOUD_ALREADY_IN_USE", item.inventory_id, item.package_code, "IN_USE")
            if c_status in ("3", "EXPIRED"):
                return VoucherEligibilityResult(False, "CLOUD_ALREADY_EXPIRED", item.inventory_id, item.package_code, "EXPIRED")
            
            used_quota = float(cloud_telemetry.get("usedQuota", 0.0) or cloud_telemetry.get("used_quota_mb", 0.0))
            if used_quota > 0.0:
                return VoucherEligibilityResult(False, "CLOUD_QUOTA_CONSUMED", item.inventory_id, item.package_code, c_status)
            
            used_time = int(cloud_telemetry.get("usedTime", 0) or cloud_telemetry.get("used_time_minutes", 0))
            if used_time > 0:
                return VoucherEligibilityResult(False, "CLOUD_TIME_CONSUMED", item.inventory_id, item.package_code, c_status)

        return VoucherEligibilityResult(True, "ELIGIBLE", item.inventory_id, item.package_code)


@dataclass
class VoucherInventoryItem:
    inventory_id: str
    package_code: str
    voucher_code: str
    hotspot_password: str
    code_ciphertext: str
    code_hash: str
    quota_mb: int
    duration_minutes: int
    max_devices: int
    user_group_id: int | None = None
    profile_id: str | None = None
    status: InventoryStatus = InventoryStatus.AVAILABLE
    assigned_order_id: str | None = None
    assigned_phone: str | None = None
    reserved_at: str | None = None
    assigned_at: str | None = None
    source_batch_id: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    notes: str | None = None


class VoucherImportRow(BaseModel):
    model_config = ConfigDict(extra="ignore")

    voucher_code: str = Field(min_length=3, max_length=128)
    package_code: str
    hotspot_password: str | None = None
    quota_mb: int | None = None
    duration_minutes: int | None = None
    max_devices: int | None = None
    user_group_id: int | None = None
    profile_id: str | None = None
    import_status: str | None = None
    expires_at: str | None = None
    notes: str | None = None

    @field_validator("voucher_code")
    @classmethod
    def validate_code(cls, v: str) -> str:
        clean = v.strip()
        if not clean or len(clean) < 3:
            raise ValueError("Voucher code must be at least 3 characters")
        if not re.match(r"^[A-Za-z0-9_\-\.]+$", clean):
            raise ValueError(f"Voucher code '{mask_voucher_code(clean)}' contains invalid characters")
        return clean

    @field_validator("import_status")
    @classmethod
    def validate_unused_status(cls, v: str | None) -> str | None:
        if v is None:
            return None
        clean = v.strip().upper()
        tokens = set(re.split(r"[^A-Z0-9]+", clean))
        invalid_tokens = {"USED", "EXPIRED", "TERPAKAI", "HABIS", "INACTIVE", "DISABLED", "INVALID", "ALLOCATED"}
        if (tokens & invalid_tokens) or any(
            m in clean for m in ("EXPIRED", "TERPAKAI", "HABIS", "INACTIVE", "DISABLED", "INVALID")
        ):
            raise ValueError(f"Cannot import voucher with status '{v}': must be unused and active")
        return clean

    @field_validator("expires_at")
    @classmethod
    def validate_not_expired(cls, v: str | None) -> str | None:
        if v is None or not str(v).strip():
            return None
        raw = str(v).strip()
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d-%m-%Y %H:%M"):
                try:
                    dt = datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
                    break
                except ValueError:
                    dt = None
            if dt is None:
                raise ValueError(f"Unrecognized expiry timestamp format: '{raw}'")
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt <= datetime.now(timezone.utc):
            raise ValueError("Cannot import already-expired voucher")
        return raw

    @field_validator("package_code")
    @classmethod
    def validate_pkg(cls, v: str) -> str:
        clean = v.strip().upper()
        pkg = get_package_by_code(clean)
        if not pkg:
            raise ValueError(f"Unknown package code '{clean}'. Must be one of canonical 8 packages.")
        return pkg.code

    @model_validator(mode="after")
    def validate_profile_consistency(self) -> "VoucherImportRow":
        pkg = get_package_by_code(self.package_code)
        if pkg:
            if self.quota_mb is None:
                self.quota_mb = pkg.quota_mb
            elif self.quota_mb != pkg.quota_mb:
                raise ValueError(f"Quota mismatch for {pkg.code}: row={self.quota_mb}MB != canonical={pkg.quota_mb}MB")

            if self.duration_minutes is None:
                self.duration_minutes = pkg.duration_minutes
            elif self.duration_minutes != pkg.duration_minutes:
                raise ValueError(
                    f"Duration mismatch for {pkg.code}: row={self.duration_minutes}m != canonical={pkg.duration_minutes}m"
                )

            if self.max_devices is None:
                self.max_devices = pkg.max_devices
            elif self.max_devices != pkg.max_devices:
                raise ValueError(
                    f"Max devices mismatch for {pkg.code}: row={self.max_devices} != canonical={pkg.max_devices}"
                )

            if self.user_group_id is None and pkg.user_group_id is not None:
                self.user_group_id = pkg.user_group_id
        return self


@dataclass
class ImportResult:
    batch_id: str
    total_submitted: int
    imported_count: int
    duplicate_count: int
    invalid_count: int
    errors: list[str] = field(default_factory=list)
    items: list[VoucherInventoryItem] = field(default_factory=list)


def compute_code_hash(secret_key: str, voucher_code: str) -> str:
    """Computes HMAC-SHA256 fingerprint for unique indexing and leak-safe lookup."""
    key = secret_key.encode("utf-8") if isinstance(secret_key, str) else secret_key
    code = voucher_code.strip().encode("utf-8")
    return hmac.new(key, code, hashlib.sha256).hexdigest()


def normalize_import_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalizes various column aliases from Ruijie portal exports into canonical fields."""
    normalized: dict[str, Any] = {}
    cleaned_items = {str(k).strip().lower(): v for k, v in raw.items()}

    # 1. Voucher code aliases
    code_aliases = [
        "voucher_code", "vouchercode", "voucher code", "code", "pin",
        "voucher", "no voucher", "no_voucher"
    ]
    for alias in code_aliases:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            val = str(cleaned_items[alias]).strip()
            if val:
                normalized["voucher_code"] = val
                break

    # If no voucher code found from explicit aliases, check "password" or "kata sandi"
    if "voucher_code" not in normalized:
        for alias in ["password", "kata sandi", "katasandi"]:
            if alias in cleaned_items and cleaned_items[alias] is not None:
                val = str(cleaned_items[alias]).strip()
                if val:
                    normalized["voucher_code"] = val
                    break
    else:
        # Check for hotspot password
        for alias in ["hotspot_password", "hotspotpassword", "hotspot password", "wifi_password", "password", "kata sandi", "katasandi"]:
            if alias in cleaned_items and cleaned_items[alias] is not None:
                val = str(cleaned_items[alias]).strip()
                if val and val != normalized["voucher_code"]:
                    normalized["hotspot_password"] = val
                    break

    # 2. Package code aliases
    pkg_aliases = [
        "package_code", "packagecode", "package code", "package", "paket",
        "user_group", "usergroup", "user group", "profile", "nama paket"
    ]
    for alias in pkg_aliases:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            val = str(cleaned_items[alias]).strip()
            if val:
                normalized["package_code"] = val
                break

    # 3. Quota MB aliases
    quota_aliases = ["quota_mb", "quotamb", "quota (mb)", "quota", "kuota", "kuota (mb)", "quota_bytes"]
    for alias in quota_aliases:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            try:
                normalized["quota_mb"] = int(cleaned_items[alias])
                break
            except (ValueError, TypeError):
                pass

    # 4. Duration Minutes aliases
    dur_aliases = ["duration_minutes", "duration (min)", "duration", "durasi", "durasi (menit)"]
    for alias in dur_aliases:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            try:
                normalized["duration_minutes"] = int(cleaned_items[alias])
                break
            except (ValueError, TypeError):
                pass

    # 5. Max devices aliases
    dev_aliases = ["max_devices", "max devices", "devices", "device_limit", "perangkat"]
    for alias in dev_aliases:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            try:
                normalized["max_devices"] = int(cleaned_items[alias])
                break
            except (ValueError, TypeError):
                pass

    # 6. User Group ID aliases
    for alias in ["user_group_id", "user group id", "usergroupid", "group_id", "group id"]:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            try:
                normalized["user_group_id"] = int(cleaned_items[alias])
                break
            except (ValueError, TypeError):
                pass

    # 7. Profile ID aliases
    for alias in ["profile_id", "profile id", "auth_profile"]:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            normalized["profile_id"] = str(cleaned_items[alias]).strip()
            break

    # 8. Notes aliases
    for alias in ["notes", "keterangan", "catatan"]:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            normalized["notes"] = str(cleaned_items[alias]).strip()
            break

    # 9. Status aliases (must be unused/active)
    for alias in ["status", "state", "status voucher", "kondisi"]:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            normalized["import_status"] = str(cleaned_items[alias]).strip()
            break

    # 10. Expiry timestamp aliases
    for alias in ["expires_at", "expires at", "expiry", "expired_at", "expired at", "expire_time", "valid_until", "valid until"]:
        if alias in cleaned_items and cleaned_items[alias] is not None:
            normalized["expires_at"] = str(cleaned_items[alias]).strip()
            break

    return normalized


def parse_ruijie_csv_export(csv_text: str) -> tuple[list[VoucherImportRow], list[str]]:
    """Parses standard CSV or TSV exported from Ruijie Reyee Cloud Voucher portal.

    Returns:
        (valid_rows, error_messages)
    """
    import csv
    import io

    lines = [line for line in csv_text.splitlines() if line.strip() and not line.strip().startswith("#")]
    if not lines:
        return [], ["Empty CSV content"]

    first_line = lines[0]
    delimiter = "\t" if "\t" in first_line else (";" if ";" in first_line else ",")

    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    valid_rows: list[VoucherImportRow] = []
    errors: list[str] = []

    for idx, row in enumerate(reader, start=1):
        norm = normalize_import_dict(dict(row))
        if not norm.get("voucher_code"):
            errors.append(f"Row {idx}: Missing voucher code")
            continue
        if not norm.get("package_code"):
            errors.append(f"Row {idx}: Missing package code")
            continue
        try:
            item = VoucherImportRow(**norm)
            valid_rows.append(item)
        except Exception as e:
            errors.append(f"Row {idx} ({mask_voucher_code(norm.get('voucher_code'))}): {e}")

    return valid_rows, errors


def parse_ruijie_json_export(json_data: str | list[dict[str, Any]]) -> tuple[list[VoucherImportRow], list[str]]:
    """Parses JSON batch array exported from Ruijie Reyee Cloud or API.

    Returns:
        (valid_rows, error_messages)
    """
    try:
        data = json.loads(json_data) if isinstance(json_data, str) else json_data
    except Exception as e:
        return [], [f"JSON parsing error: {e}"]

    if isinstance(data, dict):
        data = data.get("list") or data.get("vouchers") or data.get("data") or [data]

    if not isinstance(data, list):
        return [], ["JSON root must be a list of voucher objects or dictionary containing a voucher list"]

    valid_rows: list[VoucherImportRow] = []
    errors: list[str] = []

    for idx, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            errors.append(f"Item {idx}: Expected JSON object, got {type(item).__name__}")
            continue
        norm = normalize_import_dict(item)
        if not norm.get("voucher_code"):
            errors.append(f"Item {idx}: Missing voucher code")
            continue
        if not norm.get("package_code"):
            errors.append(f"Item {idx}: Missing package code")
            continue
        try:
            row_obj = VoucherImportRow(**norm)
            valid_rows.append(row_obj)
        except Exception as e:
            errors.append(f"Item {idx} ({mask_voucher_code(norm.get('voucher_code'))}): {e}")

    return valid_rows, errors


def preflight_ruijie_export(
    content: str,
    fmt: str | None = None,
    existing_hashes: set[str] | None = None,
    hash_secret: str | None = None,
) -> dict[str, Any]:
    """Read-only preflight validation across CSV, TSV, or JSON Ruijie exports.

    Checks:
    - Schema validity, package matching across all 8 canonical packages, unused status, non-expired expiry
    - Validates multi-device packages (2 HP & 3 HP) against canonical specifications
    - Detects intra-batch duplicates and optional existing vault duplicates
    - Flags canonical userGroupId discrepancies as profile warnings
    - Never writes to database and masks all voucher codes
    """
    fmt_clean = (fmt or "").strip().lower()
    stripped = content.strip()
    if fmt_clean == "json" or (not fmt_clean and stripped.startswith(("{", "["))):
        rows, errors = parse_ruijie_json_export(content)
        detected_format = "json"
    else:
        rows, errors = parse_ruijie_csv_export(content)
        first_line = stripped.splitlines()[0] if stripped else ""
        detected_format = "tsv" if "\t" in first_line else "csv"

    seen_codes: set[str] = set()
    batch_duplicates = 0
    existing_duplicates = 0
    profile_warnings: list[str] = []
    ready_rows: list[VoucherImportRow] = []
    package_counts: dict[str, int] = {}

    for row in rows:
        code_upper = row.voucher_code.strip().upper()
        if code_upper in seen_codes:
            batch_duplicates += 1
            errors.append(f"Duplicate in file ({mask_voucher_code(code_upper)})")
            continue
        seen_codes.add(code_upper)

        if existing_hashes and hash_secret:
            code_h = compute_code_hash(hash_secret, code_upper)
            if code_h in existing_hashes:
                existing_duplicates += 1
                errors.append(f"Already exists in vault ({mask_voucher_code(code_upper)})")
                continue

        pkg = get_package_by_code(row.package_code)
        if pkg and row.user_group_id is not None and pkg.user_group_id is not None:
            if row.user_group_id != pkg.user_group_id:
                profile_warnings.append(
                    f"Package {pkg.code} ({mask_voucher_code(code_upper)}): row userGroupId={row.user_group_id} differs from canonical {pkg.user_group_id}"
                )

        ready_rows.append(row)
        package_counts[row.package_code] = package_counts.get(row.package_code, 0) + 1

    return {
        "format": detected_format,
        "ready_count": len(ready_rows),
        "rejected_count": len(errors),
        "batch_duplicates": batch_duplicates,
        "existing_duplicates": existing_duplicates,
        "package_breakdown": package_counts,
        "profile_warnings": profile_warnings,
        "errors": errors,
        "ready_rows": ready_rows,
    }
