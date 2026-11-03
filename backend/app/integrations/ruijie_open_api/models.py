from datetime import datetime
"""Models for manual V2.0.3 sections 2.2.1, 2.3.1/3, 2.7.1 and 3.0."""
from app.domain.data_contracts import Provenance,DataSource,VerificationStatus,Pagination
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, SecretStr, IPvAnyAddress, field_validator, computed_field

class SafeModel(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)

class NetworkGroup(SafeModel):
    groupId: int
    name: str
    timezone: str | None = None
    type: str | None = None
    subGroups: list['NetworkGroup'] = Field(default_factory=list)

class UserGroup(SafeModel):
    id: int
    userGroupName: str
    # Table says Int; example is an opaque UUID string. Never replace with group ID.
    authProfileId: str | int | None = None
    quota: Decimal | None = None
    timePeriod: Decimal | None = None
    downloadRateLimit: Decimal | None = None
    uploadRateLimit: Decimal | None = None
    noOfDevice: int | None = None
    bindMac: int | None = None

class RemoteVoucher(SafeModel):
    uuid: str = Field(min_length=1,max_length=128)
    # Code formats are NOT restricted to the legacy six-character account password.
    voucherCode: SecretStr | None = Field(default=None,exclude=True,repr=False)
    codeNo: SecretStr | None = Field(default=None,exclude=True,repr=False)
    status: str
    profileId: str | None = None
    userGroupId: int | None = None
    tenantId: str | None = Field(default=None,exclude=True,repr=False)
    expiryTime: str | int | None = None
    limitClients: int | None = None
    maxClients: int | None = None
    currentClients: int | None = None
    quota: Decimal | None = None
    usedQuota: Decimal | None = None
    timePeriod: Decimal | None = None
    usedTime: Decimal | None = None
    bindMac: int | None = None
    packageName: str | None = None
    @property
    def normalized_status(self):return {'1':'UNUSED','2':'IN_USE','3':'EXPIRED'}.get(self.status,'UNKNOWN')

class GenerateVoucherRequest(SafeModel):
    model_config=ConfigDict(extra='forbid',hide_input_in_errors=True)
    quantity: int = Field(default=1,ge=1,le=500,strict=True)
    profile: str = Field(min_length=1,max_length=128)
    userGroupId: int = Field(gt=0,strict=True)

class VoucherPage(Provenance):
    source: Literal[DataSource.MOCK]=DataSource.MOCK
    count: int = Field(ge=0)
    items: list[RemoteVoucher]
    pagination: 'Pagination | None' = None

class ClientPresence(SafeModel):
    ip: IPvAnyAddress | None = None
    userName: str | None = None
    deviceName: str | None = None
    updateTime: int | None = None
    @computed_field
    @property
    def observed_at(self) -> datetime | None:
        from datetime import datetime,timezone
        if self.updateTime is None:return None
        try:return datetime.fromtimestamp(self.updateTime/1000,timezone.utc)
        except (ValueError,OverflowError,OSError):return None

    # Never infer voucher ownership from device hostname or sender identity.
    mac: SecretStr | None = Field(default=None,exclude=True,repr=False)
    onlineTime: int | None = None
    activeSec: int | None = None
    linkedDevice: SecretStr | None = Field(default=None,exclude=True,repr=False)


from app.domain.data_contracts import Provenance,DataSource,VerificationStatus,Pagination

class ClientPage(Provenance):
    source: Literal[DataSource.MOCK]=DataSource.MOCK
    verification_status: VerificationStatus=VerificationStatus.ASSOCIATION_UNVERIFIED
    items: list[ClientPresence]
    pagination: Pagination
    remote_voucher_uuid: str | None=None
    remote_account_uuid: str | None=None
    profile_id: str | None=None

class UserGroupPage(Provenance):
    source: Literal[DataSource.MOCK]=DataSource.MOCK
    items: list[UserGroup]
    pagination: Pagination

VoucherPage.model_rebuild()
