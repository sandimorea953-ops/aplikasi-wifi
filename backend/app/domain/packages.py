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
        price_idr=135000,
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


def get_package_by_code(code: str | None) -> InternetPackage | None:
    if not code:
        return None
    clean = code.strip().upper()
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
