from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class InternetPackage(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    price_idr: int = Field(gt=0)
    user_group_id: int | None = Field(default=None, gt=0)
    auth_profile_id: str | None = None
    display_name: str = ""
    shared_quota: bool = False
    mock_only: bool = False
    quota_mb: int = Field(gt=0)
    duration_minutes: int = Field(gt=0)
    max_devices: int = Field(default=1, ge=1, le=3)
    speed_mbps: int = Field(default=5, ge=5, le=5)

    @property
    def quota_bytes(self) -> int:
        return self.quota_mb * 1024 * 1024

    @property
    def duration_seconds(self) -> int:
        return self.duration_minutes * 60


PACKAGES: tuple[InternetPackage, ...] = (
    InternetPackage(
        code="30HARI_80GB",
        price_idr=100000,
        user_group_id=430305,
        quota_mb=81920,
        duration_minutes=43200,
        max_devices=1,
    ),
    InternetPackage(
        code="14HARI_50GB",
        price_idr=65000,
        user_group_id=430316,
        quota_mb=51200,
        duration_minutes=20160,
        max_devices=1,
    ),
    InternetPackage(
        code="7HARI_25GB",
        price_idr=40000,
        user_group_id=430317,
        quota_mb=25600,
        duration_minutes=10080,
        max_devices=1,
    ),
    InternetPackage(
        code="3HARI_12GB",
        price_idr=22000,
        user_group_id=484370,
        quota_mb=12288,
        duration_minutes=4320,
        max_devices=1,
    ),
    InternetPackage(
        code="1HARI_5GB",
        price_idr=11000,
        user_group_id=436676,
        quota_mb=5120,
        duration_minutes=1440,
        max_devices=1,
    ),
    InternetPackage(
        code="8JAM_2GB",
        price_idr=6000,
        user_group_id=430324,
        quota_mb=2048,
        duration_minutes=480,
        max_devices=1,
    ),
    InternetPackage(
        code="30HARI_140GB_2HP",
        display_name="140 GB · 2 HP · 30 Hari",
        price_idr=150000,
        quota_mb=143360,
        duration_minutes=43200,
        max_devices=2,
        shared_quota=True,
        mock_only=True,
    ),
    InternetPackage(
        code="30HARI_190GB_3HP",
        display_name="190 GB · 3 HP · 30 Hari",
        price_idr=200000,
        quota_mb=194560,
        duration_minutes=43200,
        max_devices=3,
        shared_quota=True,
        mock_only=True,
    ),
)

BOT_PACKAGES: tuple[InternetPackage, ...] = (
    InternetPackage(
        code="BOT_8JAM_2GB",
        display_name="2 GB · 8 Jam",
        price_idr=5000,
        user_group_id=741674,
        auth_profile_id="32950535561131570729195171460393",
        quota_mb=2048,
        duration_minutes=480,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_1HARI_5GB",
        display_name="5 GB · 24 Jam",
        price_idr=10000,
        user_group_id=741675,
        auth_profile_id="96141211864576049075804115818652",
        quota_mb=5120,
        duration_minutes=1440,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_3HARI_15GB",
        display_name="15 GB · 3 Hari",
        price_idr=20000,
        user_group_id=741676,
        auth_profile_id="08192626599380983348880610812841",
        quota_mb=15360,
        duration_minutes=4320,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_7HARI_30GB",
        display_name="30 GB · 7 Hari",
        price_idr=30000,
        user_group_id=741679,
        auth_profile_id="45472609227312587331892947510437",
        quota_mb=30720,
        duration_minutes=10080,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_14HARI_50GB",
        display_name="50 GB · 14 Hari",
        price_idr=50000,
        user_group_id=430316,
        auth_profile_id="07247026058832460718608003352989",
        quota_mb=51200,
        duration_minutes=20160,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_30HARI_80GB",
        display_name="80 GB · 30 Hari",
        price_idr=80000,
        user_group_id=430305,
        auth_profile_id="40303967522470421851970081290112",
        quota_mb=81920,
        duration_minutes=43200,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_30HARI_100GB",
        display_name="100 GB · 30 Hari",
        price_idr=100000,
        user_group_id=430317,
        auth_profile_id="35474051005060156522593662159232",
        quota_mb=102400,
        duration_minutes=43200,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_30HARI_150GB_1HP",
        display_name="150 GB · 1 HP · 30 Hari",
        price_idr=35000,
        user_group_id=613337,
        auth_profile_id="60513786496415563070459272184092",
        quota_mb=153600,
        duration_minutes=43200,
        max_devices=1,
        speed_mbps=5,
    ),
    InternetPackage(
        code="BOT_2AKUN_150GB",
        display_name="150 GB · 2 HP · 30 Hari",
        price_idr=150000,
        user_group_id=656991,
        auth_profile_id="99959192905946466810623180274796",
        quota_mb=153600,
        duration_minutes=43200,
        max_devices=2,
        speed_mbps=5,
        shared_quota=True,
    ),
    InternetPackage(
        code="BOT_3AKUN_200GB",
        display_name="200 GB · 3 HP · 30 Hari",
        price_idr=200000,
        user_group_id=430320,
        auth_profile_id="93226783096281228828121093287546",
        quota_mb=204800,
        duration_minutes=43200,
        max_devices=3,
        speed_mbps=5,
        shared_quota=True,
    ),
)

ALL_PACKAGES: tuple[InternetPackage, ...] = PACKAGES + BOT_PACKAGES

PACKAGE_BY_CODE: dict[str, InternetPackage] = {p.code: p for p in ALL_PACKAGES}

PACKAGE_ALIASES: dict[str, str] = {
    "30HARI_140GB": "30HARI_140GB_2HP",
    "30HARI_190GB": "30HARI_190GB_3HP",
    "PKG_30HARI_140GB": "30HARI_140GB_2HP",
    "PKG_30HARI_190GB": "30HARI_190GB_3HP",
    "PKG_30HARI_140GB_2HP": "30HARI_140GB_2HP",
    "PKG_30HARI_190GB_3HP": "30HARI_190GB_3HP",
    "PKG_30HARI_80GB": "30HARI_80GB",
    "PKG_14HARI_50GB": "14HARI_50GB",
    "PKG_7HARI_25GB": "7HARI_25GB",
    "PKG_3HARI_12GB": "3HARI_12GB",
    "PKG_1HARI_5GB": "1HARI_5GB",
    "PKG_8JAM_2GB": "8JAM_2GB",
    "TWOACCOUNT": "30HARI_140GB_2HP",
    "THREEACCOUNT": "30HARI_190GB_3HP",
    "TWO_ACCOUNT": "30HARI_140GB_2HP",
    "THREE_ACCOUNT": "30HARI_190GB_3HP",
    "140GB_2HP": "30HARI_140GB_2HP",
    "190GB_3HP": "30HARI_190GB_3HP",
    # BOT Package Aliases
    "BOT_24JAM": "BOT_1HARI_5GB",
    "24JAM": "BOT_1HARI_5GB",
    "BOT_30HARI_150GB_2HP": "BOT_2AKUN_150GB",
    "BOT_30HARI_200GB_3HP": "BOT_3AKUN_200GB",
    "BOT_150GB_2HP": "BOT_2AKUN_150GB",
    "BOT_200GB_3HP": "BOT_3AKUN_200GB",
    "2AKUN_150GB": "BOT_2AKUN_150GB",
    "3AKUN_200GB": "BOT_3AKUN_200GB",
    "BOT_2AKUN": "BOT_2AKUN_150GB",
    "BOT_3AKUN": "BOT_3AKUN_200GB",
    "BOT_150GB": "BOT_30HARI_150GB_1HP",
    "BOT_200GB": "BOT_3AKUN_200GB",
}

BLOCKED_PACKAGES: dict[str, str] = {
    "BOT_24JAM_6GB": "Package BOT_24JAM_6GB is BLOCKED due to an entitlement conflict (6 GB requested vs 5 GB canonical profile). Please select BOT_1HARI_5GB (5 GB, Rp10.000).",
    "24JAM_6GB": "Package 24JAM_6GB is BLOCKED due to an entitlement conflict (6 GB requested vs 5 GB canonical profile). Please select BOT_1HARI_5GB (5 GB, Rp10.000).",
    "PKG_BOT_24JAM_6GB": "Package PKG_BOT_24JAM_6GB is BLOCKED due to an entitlement conflict (6 GB requested vs 5 GB canonical profile).",
    "PKG_24JAM_6GB": "Package PKG_24JAM_6GB is BLOCKED due to an entitlement conflict (6 GB requested vs 5 GB canonical profile).",
}


def is_package_blocked(code: str | None) -> tuple[bool, str]:
    """Checks whether a package code is blocked due to entitlement or catalog conflicts."""
    if not code:
        return False, ""
    clean = code.strip().upper()
    if clean in BLOCKED_PACKAGES:
        return True, BLOCKED_PACKAGES[clean]
    return False, ""


LEGACY_PACKAGE_CODES: frozenset[str] = frozenset(p.code for p in PACKAGES)
BOT_PACKAGE_CODES: frozenset[str] = frozenset(p.code for p in BOT_PACKAGES)

CONFLICTED_RUIJIE_PACKAGE_REASONS: dict[str, str] = {
    "7HARI_25GB": (
        "Package 7HARI_25GB is BLOCKED in production checkout due to Ruijie user_group_id=430317 "
        "collision with BOT_30HARI_100GB (25 GB/7d Rp40.000 vs verified 100 GB/30d Rp100.000) and missing auth_profile_id; requires business approval."
    ),
    "14HARI_50GB": (
        "Package 14HARI_50GB is BLOCKED in production checkout due to retail price conflict on user_group_id=430316 "
        "vs BOT_14HARI_50GB (Rp65.000 vs Rp50.000) and missing auth_profile_id; requires business approval."
    ),
    "30HARI_80GB": (
        "Package 30HARI_80GB is BLOCKED in production checkout due to retail price conflict on user_group_id=430305 "
        "vs BOT_30HARI_80GB (Rp100.000 vs Rp80.000) and missing auth_profile_id; requires business approval."
    ),
    "8JAM_2GB": (
        "Package 8JAM_2GB is BLOCKED in production checkout due to unverified legacy user_group_id=430324, "
        "missing auth_profile_id, and price divergence vs BOT_8JAM_2GB (Rp6.000 vs Rp5.000); requires business approval."
    ),
    "1HARI_5GB": (
        "Package 1HARI_5GB is BLOCKED in production checkout due to unverified legacy user_group_id=436676, "
        "missing auth_profile_id, and price divergence vs BOT_1HARI_5GB (Rp11.000 vs Rp10.000); requires business approval."
    ),
    "3HARI_12GB": (
        "Package 3HARI_12GB is BLOCKED in production checkout due to unverified legacy user_group_id=484370, "
        "missing auth_profile_id, and quota/price divergence vs BOT_3HARI_15GB (12 GB/Rp22.000 vs 15 GB/Rp20.000); requires business approval."
    ),
}


def find_user_group_conflicts() -> dict[int, tuple[InternetPackage, ...]]:
    """Returns all Ruijie user_group_id values referenced by multiple distinct packages across ALL_PACKAGES."""
    grouped: dict[int, list[InternetPackage]] = {}
    for pkg in ALL_PACKAGES:
        if pkg.user_group_id is not None:
            grouped.setdefault(pkg.user_group_id, []).append(pkg)
    return {ugid: tuple(items) for ugid, items in grouped.items() if len(items) > 1}


def validate_package_for_production_checkout(pkg: InternetPackage) -> tuple[bool, str | None]:
    """Fail-closed validation ensuring only unambiguous, M19.4-verified packages can enter commercial checkout."""
    if pkg.mock_only:
        return False, f"Paket '{pkg.code}' hanya untuk simulasi/MOCK dan tidak tersedia untuk pembelian."
    if pkg.user_group_id is None or pkg.user_group_id <= 0:
        return False, f"Paket '{pkg.code}' belum memiliki mapping user_group_id Ruijie yang valid."
    if pkg.code in CONFLICTED_RUIJIE_PACKAGE_REASONS:
        return False, CONFLICTED_RUIJIE_PACKAGE_REASONS[pkg.code]
    if not pkg.auth_profile_id or len(pkg.auth_profile_id.strip()) != 32:
        return False, f"Paket '{pkg.code}' belum memiliki Ruijie auth_profile_id terverifikasi (32 karakter)."
    bot_matches = [b for b in BOT_PACKAGES if b.user_group_id == pkg.user_group_id]
    if len(bot_matches) != 1 or bot_matches[0].code != pkg.code:
        return False, f"Paket '{pkg.code}' memiliki konflik mapping Ruijie user_group_id={pkg.user_group_id}."
    return True, None


CatalogSkuClassification = Literal[
    "APPROVED_AND_MAPPED",
    "APPROVED_BUT_UNMAPPED",
    "CONFLICTED",
    "MOCK_ONLY",
    "DEPRECATED",
    "REQUIRES_BUSINESS_APPROVAL",
]

PackageLifecycleStatus = Literal[
    "ACTIVE",
    "PENDING_VERIFICATION",
    "BLOCKED",
    "DEPRECATED",
    "MOCK_ONLY",
]

RuijieVerificationStatus = Literal[
    "VERIFIED",
    "RUIJIE_PROFILE_VERIFICATION_PENDING",
    "CONFLICTED",
    "UNMAPPED",
]

CATALOG_APPROVAL_VERSION = "M31.6-OPERATIONAL-APPROVED-2026-12-02"


class CanonicalCatalogRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    package: InternetPackage
    channel: Literal["LEGACY_WEB", "BOT_PRIMARY"]
    classification: CatalogSkuClassification
    lifecycle_status: PackageLifecycleStatus
    ruijie_verification_status: RuijieVerificationStatus
    approval_version: str = CATALOG_APPROVAL_VERSION
    approval_source: str
    purchasable_in_production: bool
    purchasable_in_sandbox: bool
    conflict_reason: str | None = None
    replaced_by_code: str | None = None
    replacement_note: str | None = None
    legacy_group_preserved: int | None = None


BOT_PACKAGE_BY_CODE: dict[str, InternetPackage] = {p.code: p for p in BOT_PACKAGES}
LEGACY_PACKAGE_BY_CODE: dict[str, InternetPackage] = {p.code: p for p in PACKAGES}

SKU_CLASSIFICATIONS: dict[str, CatalogSkuClassification] = {
    "30HARI_80GB": "DEPRECATED",
    "14HARI_50GB": "DEPRECATED",
    "7HARI_25GB": "DEPRECATED",
    "8JAM_2GB": "DEPRECATED",
    "1HARI_5GB": "DEPRECATED",
    "3HARI_12GB": "DEPRECATED",
    "30HARI_140GB_2HP": "MOCK_ONLY",
    "30HARI_190GB_3HP": "MOCK_ONLY",
    "BOT_8JAM_2GB": "APPROVED_AND_MAPPED",
    "BOT_1HARI_5GB": "APPROVED_AND_MAPPED",
    "BOT_3HARI_15GB": "APPROVED_AND_MAPPED",
    "BOT_7HARI_30GB": "APPROVED_AND_MAPPED",
    "BOT_14HARI_50GB": "APPROVED_AND_MAPPED",
    "BOT_30HARI_80GB": "APPROVED_AND_MAPPED",
    "BOT_30HARI_100GB": "APPROVED_AND_MAPPED",
    "BOT_30HARI_150GB_1HP": "APPROVED_AND_MAPPED",
    "BOT_2AKUN_150GB": "APPROVED_AND_MAPPED",
    "BOT_3AKUN_200GB": "APPROVED_AND_MAPPED",
}

LEGACY_MIGRATION_MAP: dict[str, dict[str, str | int | None]] = {
    "30HARI_80GB": {
        "replaced_by_code": "BOT_30HARI_80GB",
        "legacy_group_preserved": 430305,
        "ruijie_status": "CONFLICTED",
        "note": "Decision A: Deprecated legacy tariff (Rp100,000); superseded by BOT_30HARI_80GB (Rp80,000 on preserved ug=430305).",
    },
    "14HARI_50GB": {
        "replaced_by_code": "BOT_14HARI_50GB",
        "legacy_group_preserved": 430316,
        "ruijie_status": "CONFLICTED",
        "note": "Decision A: Deprecated legacy tariff (Rp65,000); superseded by BOT_14HARI_50GB (Rp50,000 on preserved ug=430316).",
    },
    "7HARI_25GB": {
        "replaced_by_code": "BOT_7HARI_30GB",
        "legacy_group_preserved": 430317,
        "ruijie_status": "CONFLICTED",
        "note": "Decision B: Deprecated 25 GB / 7d (Rp40,000); superseded by BOT_7HARI_30GB (30 GB / 7d Rp30,000 on ug=741679). Shared ug=430317 belongs exclusively to BOT_30HARI_100GB.",
    },
    "8JAM_2GB": {
        "replaced_by_code": "BOT_8JAM_2GB",
        "legacy_group_preserved": 430324,
        "ruijie_status": "RUIJIE_PROFILE_VERIFICATION_PENDING",
        "note": "Decision C: Deprecated legacy SKU; replaced by M19.4 verified BOT_8JAM_2GB (2 GB / 8h Rp5,000 on ug=741674); legacy ug=430324 preserved read-only.",
    },
    "1HARI_5GB": {
        "replaced_by_code": "BOT_1HARI_5GB",
        "legacy_group_preserved": 436676,
        "ruijie_status": "RUIJIE_PROFILE_VERIFICATION_PENDING",
        "note": "Decision C: Deprecated legacy SKU; replaced by M19.4 verified BOT_1HARI_5GB (5 GB / 24h Rp10,000 on ug=741675); legacy ug=436676 preserved read-only.",
    },
    "3HARI_12GB": {
        "replaced_by_code": "BOT_3HARI_15GB",
        "legacy_group_preserved": 484370,
        "ruijie_status": "RUIJIE_PROFILE_VERIFICATION_PENDING",
        "note": "Decision C: Deprecated 12 GB / 3d legacy SKU (Rp22,000); replaced by distinct product BOT_3HARI_15GB (15 GB / 3d Rp20,000 on ug=741676); legacy ug=484370 preserved read-only.",
    },
    "30HARI_140GB_2HP": {
        "replaced_by_code": None,
        "legacy_group_preserved": None,
        "ruijie_status": "UNMAPPED",
        "note": "Decision D: Historical 140 GB / 2 HP MOCK_ONLY simulation card removed from storefront new-sale projection (distinct from BOT_2AKUN_150GB).",
    },
    "30HARI_190GB_3HP": {
        "replaced_by_code": None,
        "legacy_group_preserved": None,
        "ruijie_status": "UNMAPPED",
        "note": "Decision D: Historical 190 GB / 3 HP MOCK_ONLY simulation card removed from storefront new-sale projection (distinct from BOT_3AKUN_200GB).",
    },
}


def build_canonical_catalog_registry() -> dict[str, CanonicalCatalogRecord]:
    """Builds a single authoritative catalog projection across Web, BOT, Checkout, Admin, Fulfillment, and Ruijie."""
    registry: dict[str, CanonicalCatalogRecord] = {}
    conflicts = find_user_group_conflicts()
    for pkg in ALL_PACKAGES:
        channel: Literal["LEGACY_WEB", "BOT_PRIMARY"] = "BOT_PRIMARY" if pkg.code in BOT_PACKAGE_BY_CODE else "LEGACY_WEB"
        classification = SKU_CLASSIFICATIONS.get(pkg.code, "REQUIRES_BUSINESS_APPROVAL")
        prod_ok, prod_reason = validate_package_for_production_checkout(pkg)
        ug_conflict_note = None
        if pkg.user_group_id is not None and pkg.user_group_id in conflicts:
            peer_codes = [p.code for p in conflicts[pkg.user_group_id] if p.code != pkg.code]
            if peer_codes:
                ug_conflict_note = f"Shared Ruijie user_group_id={pkg.user_group_id} with deprecated legacy SKU {', '.join(peer_codes)}"

        if channel == "BOT_PRIMARY":
            lifecycle_status: PackageLifecycleStatus = "ACTIVE" if prod_ok else "PENDING_VERIFICATION"
            ruijie_status: RuijieVerificationStatus = (
                "VERIFIED" if (pkg.user_group_id and pkg.auth_profile_id and len(pkg.auth_profile_id) == 32) else "RUIJIE_PROFILE_VERIFICATION_PENDING"
            )
            approval_source = "M19.4 Live Ruijie Cloud Audit (Group 8141116), M27 Tariff & M31.6 Operator Approval (Decisions A-D)"
            replaced_by_code = None
            replacement_note = None
            legacy_group = pkg.user_group_id if pkg.user_group_id in conflicts else None
            purchasable_sandbox = prod_ok
        else:
            meta = LEGACY_MIGRATION_MAP.get(pkg.code, {})
            lifecycle_status = "MOCK_ONLY" if pkg.mock_only else "DEPRECATED"
            ruijie_status = meta.get("ruijie_status", "UNMAPPED")  # type: ignore[assignment]
            approval_source = "M31.6 Deprecated Legacy Archive (Historical Read-Only Preservation)"
            replaced_by_code = meta.get("replaced_by_code")  # type: ignore[assignment]
            replacement_note = meta.get("note")  # type: ignore[assignment]
            legacy_group = meta.get("legacy_group_preserved")  # type: ignore[assignment]
            purchasable_sandbox = False

        registry[pkg.code] = CanonicalCatalogRecord(
            package=pkg,
            channel=channel,
            classification=classification,
            lifecycle_status=lifecycle_status,
            ruijie_verification_status=ruijie_status,
            approval_version=CATALOG_APPROVAL_VERSION,
            approval_source=approval_source,
            purchasable_in_production=prod_ok and lifecycle_status == "ACTIVE",
            purchasable_in_sandbox=purchasable_sandbox,
            conflict_reason=prod_reason or ug_conflict_note,
            replaced_by_code=replaced_by_code,
            replacement_note=replacement_note,
            legacy_group_preserved=legacy_group,
        )
    return registry


CANONICAL_CATALOG_REGISTRY: dict[str, CanonicalCatalogRecord] = build_canonical_catalog_registry()


def validate_package_for_commercial_checkout(pkg: InternetPackage) -> tuple[bool, str | None]:
    """Enforces M31.6 commercial lifecycle eligibility for all new customer orders across staging and production."""
    rec = CANONICAL_CATALOG_REGISTRY.get(pkg.code)
    if rec is None:
        return False, f"Paket '{pkg.code}' tidak terdaftar pada katalog resmi."
    if rec.lifecycle_status == "DEPRECATED":
        hint = f" Silakan pilih paket pengganti '{rec.replaced_by_code}' pada katalog." if rec.replaced_by_code else ""
        return False, f"Paket legacy '{pkg.code}' sudah dihentikan untuk pembelian baru (DEPRECATED).{hint}"
    if rec.lifecycle_status == "MOCK_ONLY":
        return False, f"Paket '{pkg.code}' hanya untuk simulasi/MOCK dan tidak tersedia untuk pembelian."
    if rec.lifecycle_status != "ACTIVE":
        return False, f"Paket '{pkg.code}' berstatus '{rec.lifecycle_status}' dan belum aktif untuk pembelian."
    if rec.ruijie_verification_status != "VERIFIED":
        return False, f"Paket '{pkg.code}' berstatus Ruijie '{rec.ruijie_verification_status}' dan ditahan dari checkout."
    return validate_package_for_production_checkout(pkg)


def get_active_bot_packages() -> tuple[InternetPackage, ...]:
    """Returns only APPROVED/ACTIVE commercial BOT packages verified for storefront & bot sales."""
    return tuple(
        rec.package
        for rec in CANONICAL_CATALOG_REGISTRY.values()
        if rec.channel == "BOT_PRIMARY" and rec.lifecycle_status == "ACTIVE" and not rec.package.mock_only
    )


def project_website_catalog() -> list[dict[str, object]]:
    """Projects the 10 approved active public-web catalog records without exposing internal Ruijie profile IDs."""
    return [p.model_dump(exclude={"user_group_id", "auth_profile_id"}) for p in get_active_bot_packages()]


def project_bot_catalog(category: str | None = None) -> list[dict[str, object]]:
    """Projects the canonical 10 active BOT packages for customer checkout API and WhatsApp BOT flows."""
    results: list[dict[str, object]] = []
    for p in get_active_bot_packages():
        cat = "harian"
        if p.duration_minutes >= 43200:
            cat = "multi" if p.max_devices > 1 else "bulanan"
        elif p.duration_minutes >= 10080:
            cat = "mingguan"
        if category and category.lower() != "all" and cat != category.lower():
            continue
        results.append({
            "code": p.code,
            "display_name": p.display_name or f"{p.quota_mb // 1024} GB",
            "quota_mb": p.quota_mb,
            "quota_gb": p.quota_mb // 1024,
            "duration_minutes": p.duration_minutes,
            "duration_hours": p.duration_minutes // 60,
            "duration_days": max(1, p.duration_minutes // 1440),
            "max_devices": p.max_devices,
            "speed_mbps": p.speed_mbps,
            "price_idr": p.price_idr,
            "category": cat,
            "shared_quota": p.shared_quota,
            "lifecycle_status": "ACTIVE",
        })
    return results


def project_admin_catalog(catalog: str = "LEGACY") -> list[dict[str, object]]:
    """Projects admin catalog entries while preserving InternetPackage fields."""
    cat = (catalog or "").strip().upper()
    if cat == "BOT":
        selected = BOT_PACKAGES
    elif cat == "ALL":
        selected = ALL_PACKAGES
    else:
        selected = PACKAGES
    return [p.model_dump() for p in selected]


def project_ruijie_mappings() -> dict[str, dict[str, object]]:
    """Projects canonical Ruijie user_group_id / auth_profile_id / lifecycle / verification state per SKU."""
    return {
        code: {
            "user_group_id": rec.package.user_group_id,
            "auth_profile_id": rec.package.auth_profile_id,
            "classification": rec.classification,
            "lifecycle_status": rec.lifecycle_status,
            "ruijie_verification_status": rec.ruijie_verification_status,
            "approval_version": rec.approval_version,
            "purchasable_in_production": rec.purchasable_in_production,
            "conflict_reason": rec.conflict_reason,
            "replaced_by_code": rec.replaced_by_code,
            "legacy_group_preserved": rec.legacy_group_preserved,
        }
        for code, rec in CANONICAL_CATALOG_REGISTRY.items()
    }


def get_package_by_code(code: str | None) -> InternetPackage | None:
    if not code:
        return None
    clean = code.strip().upper()
    if clean in BLOCKED_PACKAGES:
        return None
    if clean in PACKAGE_BY_CODE:
        return PACKAGE_BY_CODE[clean]
    if clean in PACKAGE_ALIASES:
        target = PACKAGE_ALIASES[clean]
        return PACKAGE_BY_CODE.get(target)
    # Check case-insensitively
    for p in ALL_PACKAGES:
        if p.code.upper() == clean:
            return p
    return None
