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


PACKAGES: tuple[InternetPackage, ...] = tuple(
    InternetPackage(
        code=code, price_idr=price, user_group_id=group,
        quota_mb=quota, duration_minutes=duration,
    )
    for code, price, group, quota, duration in (
        ("30HARI_80GB", 100000, 430305, 81920, 43200),
        ("14HARI_50GB", 65000, 430316, 51200, 20160),
        ("7HARI_25GB", 40000, 430317, 25600, 10080),
        ("3HARI_12GB", 22000, 484370, 12288, 4320),
        ("1HARI_5GB", 11000, 436676, 5120, 1440),
        ("8JAM_2GB", 6000, 430324, 2048, 480),
    )
)


PACKAGES += (
    InternetPackage(code='30HARI_140GB_2HP',display_name='140 GB · 2 HP · 30 Hari',price_idr=150000,
        quota_mb=143360,duration_minutes=43200,max_devices=2,shared_quota=True,mock_only=True),
    InternetPackage(code='30HARI_190GB_3HP',display_name='190 GB · 3 HP · 30 Hari',price_idr=200000,
        quota_mb=194560,duration_minutes=43200,max_devices=3,shared_quota=True,mock_only=True),
)
