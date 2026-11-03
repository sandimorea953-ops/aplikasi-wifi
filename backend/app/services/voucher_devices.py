"""Admin-only snapshot projection. No network, mutations or IP/MAC persistence."""
import hashlib
import uuid
from datetime import datetime,timezone
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,IPvAnyAddress,field_validator,model_validator
from app.db.models import MockHotspotVoucher
from app.domain.packages import PACKAGES
from app.domain.data_contracts import Provenance,DataSource,VerificationStatus,Completeness,Freshness,freshness

class RawDevice(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    ip: IPvAnyAddress | None = None
    mac: str
    status: Literal['ONLINE','OFFLINE','UNKNOWN']
    last_seen: datetime | None = None
    hostname: str | None = Field(default=None,max_length=128)
    gateway: str | None = Field(default=None,max_length=128)
    @field_validator('mac')
    @classmethod
    def mac_format(cls,value):
        import re
        value=value.replace('-',':').upper()
        if not re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}',value):raise ValueError('Invalid MAC format')
        return value
    @field_validator('last_seen')
    @classmethod
    def aware_time(cls,value):
        if value is not None:
            if value.tzinfo is None:raise ValueError('Timezone required')
            return value.astimezone(timezone.utc)
        return value

class ClientFixture(RawDevice):
    voucher_id: uuid.UUID | None = None
    bound_voucher_id: uuid.UUID | None = None
    association_evidence: Literal['MOCK_EXPLICIT_VOUCHER_LINK'] | None = None

class AccountingFixture(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    quota_used_mb: int = Field(ge=0,strict=True)
    unit_verified: bool = False
    activated_at: datetime | None = None
    expires_at: datetime | None = None
    @field_validator('activated_at','expires_at')
    @classmethod
    def timezone_required(cls,value):
        if value is not None and value.tzinfo is None:raise ValueError('Timezone required')
        return value.astimezone(timezone.utc) if value else value

class Device(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    client_id: uuid.UUID | None = None
    ip: IPvAnyAddress | None = None
    mac: str | None = Field(default=None,pattern=r'^[0-9A-F]{2}:\*\*:\*\*:\*\*:[0-9A-F]{2}:[0-9A-F]{2}$')
    status: Literal['ONLINE','OFFLINE','UNKNOWN']
    last_seen: datetime | None = None
    hostname: str | None = None
    gateway: str | None = None

class DeviceSnapshot(Provenance):
    contract_version: Literal['2']='2'
    source: Literal[DataSource.MOCK]=DataSource.MOCK
    mode: Literal['MOCK']='MOCK'
    legacy_source: str='MOCK_FIXTURE_NOT_LIVE_TELEMETRY'
    identity_source: Literal[DataSource.DATABASE]=DataSource.DATABASE
    entitlement_source: Literal[DataSource.DATABASE]=DataSource.DATABASE
    voucher_id: uuid.UUID
    account_id: str | None=None
    remote_voucher_uuid: str | None=None
    remote_account_uuid: str | None=None
    profile_id: str | None=None
    package_code: str
    package_name: str
    quota_total_mb: int | None=Field(default=None,ge=0,strict=True)
    quota_used_mb: int | None=Field(default=None,ge=0,strict=True)
    quota_remaining_mb: int | None=Field(default=None,ge=0,strict=True)
    quota_unit: Literal['MB','UNKNOWN']='MB'
    accounting_unit: Literal['MB','UNKNOWN']='UNKNOWN'
    duration_minutes: int | None=Field(default=None,ge=0,strict=True)
    duration_unit: Literal['MINUTES','UNKNOWN']='MINUTES'
    activated_at: datetime | None=None
    expires_at: datetime | None=None
    max_devices: int | None=Field(default=None,ge=1,strict=True)
    max_device_count: int | None=Field(default=None,ge=1,strict=True)
    online_count: int | None=Field(default=None,ge=0,strict=True)
    network_client_count: int | None=Field(default=None,ge=0,strict=True)
    bound_client_count: int | None=Field(default=None,ge=0,strict=True)
    bound_device_count: int | None=Field(default=None,ge=0,strict=True)
    association_status: str='ASSOCIATION_UNVERIFIED'
    unverified_client_count: int | None=Field(default=None,ge=0,strict=True)
    collection_status: Completeness=Completeness.UNKNOWN
    returned_count: int | None=None
    total_count: int | None=None
    availability: Literal['AVAILABLE','UNAVAILABLE']='AVAILABLE'
    devices: list[Device]=Field(default_factory=list)
    updated_at: datetime
    live_verified: Literal[False]=False
    @model_validator(mode='after')
    def invariants(self):
        if self.quota_unit=='UNKNOWN' and self.quota_total_mb is not None:raise ValueError('Unknown total quota unit')
        if self.duration_unit=='UNKNOWN' and self.duration_minutes is not None:raise ValueError('Unknown duration unit')
        if self.quota_total_mb is not None:
            if self.quota_used_mb is not None and self.quota_used_mb>self.quota_total_mb:raise ValueError('Invalid used quota')
            if self.quota_remaining_mb is not None and self.quota_remaining_mb>self.quota_total_mb:raise ValueError('Invalid remaining quota')
            if self.quota_used_mb is not None and self.quota_remaining_mb is not None and self.quota_used_mb+self.quota_remaining_mb!=self.quota_total_mb:raise ValueError('Inconsistent accounting')
        self.max_device_count=self.max_devices
        self.bound_device_count=self.bound_client_count
        if self.accounting_unit=='UNKNOWN' and (self.quota_used_mb is not None or self.quota_remaining_mb is not None):raise ValueError('Unknown accounting unit')
        if self.collection_status!=Completeness.COMPLETE and any(v is not None for v in [self.online_count,self.network_client_count,self.bound_client_count,self.total_count]):raise ValueError('Partial snapshot cannot claim overall totals')
        if self.devices and (self.verification_status!=VerificationStatus.VERIFIED or self.association_status!='ASSOCIATION_VERIFIED_MOCK' or self.evidence!='MOCK_EXPLICIT_VOUCHER_LINK'):raise ValueError('Device association unverified')
        return self

class MockVoucherDeviceReader:
    def __init__(self,fixtures=None,accounting=None,observed_at=None,completeness=Completeness.COMPLETE):
        self.fixtures=fixtures;self.accounting=accounting or {};self.observed_at=observed_at;self.completeness=completeness
    def read(self,voucher_id,max_devices):
        if self.fixtures is not None:
            if voucher_id not in self.fixtures:raise RuntimeError('Snapshot unavailable')
            return self.fixtures[voucher_id]
        clients=[]
        for i in range(max_devices):
            raw=hashlib.sha256((str(voucher_id)+':'+str(i)).encode()).hexdigest()[:10]
            mac='02:'+':'.join(raw[n:n+2] for n in range(0,10,2))
            clients.append(ClientFixture(ip=f'192.168.110.{101+i}',mac=mac,status='ONLINE',last_seen=None,
                gateway='MOCK-EG310GH-P-E',voucher_id=voucher_id,association_evidence='MOCK_EXPLICIT_VOUCHER_LINK'))
        return clients


def read_devices(session,voucher_id,reader,mode='MOCK'):
    if mode!='MOCK':raise HTTPException(503,'Production monitoring unavailable; association unverified')
    # Explicit metadata columns only. Never load username/code/password/ciphertext.
    from sqlalchemy import select
    row=session.execute(select(MockHotspotVoucher.id,MockHotspotVoucher.package_code,MockHotspotVoucher.quota_mb,
        MockHotspotVoucher.duration_minutes,MockHotspotVoucher.max_devices).where(MockHotspotVoucher.id==voucher_id)).one_or_none()
    if row is None:raise HTTPException(404,'Voucher not found')
    package=next((p for p in PACKAGES if p.code==row.package_code),None)
    snapshot=DeviceSnapshot(voucher_id=row.id,package_code=row.package_code,package_name=package.display_name if package and package.display_name else row.package_code,
        quota_total_mb=row.quota_mb,duration_minutes=row.duration_minutes,max_devices=row.max_devices,updated_at=datetime.now(timezone.utc))
    try:
        if not isinstance(reader,MockVoucherDeviceReader):raise ValueError('Reader source not approved')
        clients=[ClientFixture.model_validate(c) for c in reader.read(row.id,row.max_devices)]
        if len(clients)>100:raise ValueError('Snapshot limit exceeded')
        selected=[c for c in clients if c.voucher_id==row.id and c.association_evidence=='MOCK_EXPLICIT_VOUCHER_LINK']
        # Reject ambiguous MAC ownership and duplicate records rather than inflating online count.
        if len({c.mac for c in clients})!=len(clients):raise ValueError('Duplicate or ambiguous client')
        snapshot.observed_at=reader.observed_at
        if snapshot.observed_at is not None and snapshot.observed_at.tzinfo is None:raise ValueError('Timezone required')
        snapshot.freshness_status=freshness(snapshot.observed_at,snapshot.fetched_at)
        snapshot.collection_status=reader.completeness
        snapshot.returned_count=len(clients)
        complete=reader.completeness==Completeness.COMPLETE
        snapshot.total_count=len(clients) if complete else None
        snapshot.network_client_count=len(clients) if complete else None
        snapshot.bound_client_count=sum(c.bound_voucher_id==row.id for c in clients) if complete else None
        snapshot.unverified_client_count=sum(c.voucher_id is None or c.association_evidence is None for c in clients) if complete else None
        snapshot.verification_status=VerificationStatus.VERIFIED if selected else VerificationStatus.ASSOCIATION_UNVERIFIED
        snapshot.evidence='MOCK_EXPLICIT_VOUCHER_LINK' if selected else None
        def projection(c):
            values=c.model_dump();values['client_id']=uuid.uuid5(row.id,c.mac);b=c.mac.split(':');values['mac']=b[0]+':**:**:**:'+b[4]+':'+b[5]
            return Device.model_validate(values)
        snapshot.devices=[projection(c) for c in selected]
        snapshot.online_count=sum(c.status=='ONLINE' for c in selected) if complete and (selected or not clients) else None
        snapshot.association_status='ASSOCIATION_VERIFIED_MOCK' if selected else 'ASSOCIATION_UNVERIFIED'
        accounting=reader.accounting.get(row.id)
        if accounting is not None:
            accounting=AccountingFixture.model_validate(accounting)
            if accounting.quota_used_mb>row.quota_mb:raise ValueError('Accounting limit exceeded')
            if accounting.unit_verified:
                snapshot.accounting_unit='MB'
                snapshot.quota_used_mb=accounting.quota_used_mb
                snapshot.quota_remaining_mb=row.quota_mb-accounting.quota_used_mb
            snapshot.activated_at=accounting.activated_at;snapshot.expires_at=accounting.expires_at
        # Usage/activation/expiry are unavailable without accounting evidence; never infer remaining quota from IP traffic.
        snapshot.bound_device_count=snapshot.bound_client_count
        return DeviceSnapshot.model_validate(snapshot.model_dump())
    except Exception:
        # Discard the whole telemetry attempt, including partial counters and accounting.
        return DeviceSnapshot(voucher_id=row.id,package_code=row.package_code,package_name=snapshot.package_name,
            quota_total_mb=row.quota_mb,duration_minutes=row.duration_minutes,max_devices=row.max_devices,
            availability='UNAVAILABLE',updated_at=snapshot.updated_at,verification_status=VerificationStatus.UNKNOWN)
