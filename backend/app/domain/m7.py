"""Typed offline evidence; not a claim of LIVE entitlement or vendor units."""
from datetime import datetime,timezone
from typing import Literal
import uuid
from pydantic import BaseModel,ConfigDict,Field,field_validator
from app.domain.data_contracts import Provenance


class Usage(Provenance):
    model_config=ConfigDict(extra='forbid',hide_input_in_errors=True)
    source:Literal['MOCK']='MOCK'
    voucher_id:uuid.UUID
    status:Literal['UNUSED','IN_USE','EXPIRED','UNKNOWN']='UNKNOWN'
    total_mb:int|None=Field(default=None,ge=0,strict=True)
    used_mb:int|None=Field(default=None,ge=0,strict=True)
    units_verified:bool=False
    unlimited_verified:bool=False
    activated_at:datetime|None=None
    expires_at:datetime|None=None
    lifecycle_verified:bool=False
    current_clients:int|None=Field(default=None,ge=0,strict=True)
    max_clients:int|None=Field(default=None,ge=1,strict=True)
    collection_status:Literal['COMPLETE','PARTIAL','UNKNOWN']='COMPLETE'
    activation_event_id:str|None=Field(default=None,max_length=64)
    @field_validator('activated_at','expires_at')
    @classmethod
    def aware(cls,value):
        if value is not None and value.tzinfo is None:raise ValueError('UTC/offset required')
        return value.astimezone(timezone.utc) if value else None


class MockPort(BaseModel):
    model_config=ConfigDict(extra='forbid',hide_input_in_errors=True)
    port:int=Field(ge=1,le=128,strict=True)
    status:Literal['UP','DOWN','UNKNOWN']='UNKNOWN'
    poe_enabled:bool|None=None
    power_watts:float|None=Field(default=None,ge=0)
    units_verified:bool=False


class NetworkDevice(Provenance):
    source:Literal['MOCK']='MOCK'
    device_id:str=Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')
    kind:Literal['Gateway','AP','Switch']
    alias:str=Field(max_length=80)
    model:str|None=Field(default=None,max_length=64)
    status:Literal['ONLINE','OFFLINE','UNKNOWN']='UNKNOWN'
    last_online:datetime|None=None
    cpu_percent:float|None=Field(default=None,ge=0,le=100)
    memory_percent:float|None=Field(default=None,ge=0,le=100)
    wan:Literal['UP','DOWN','UNKNOWN']='UNKNOWN'
    lan:Literal['UP','DOWN','UNKNOWN']='UNKNOWN'
    poe_available:bool|None=None
    restart_count:int|None=Field(default=None,ge=0,strict=True)
    ports:list[MockPort]=Field(default_factory=list,max_length=128)
    @field_validator('last_online')
    @classmethod
    def aware(cls,value):
        if value is not None and value.tzinfo is None:raise ValueError('Offset required')
        return value


class NetworkSnapshot(Provenance):
    model_config=ConfigDict(extra='forbid',hide_input_in_errors=True)
    source:Literal['MOCK']='MOCK'
    snapshot_key:str=Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')
    devices:list[NetworkDevice]=Field(max_length=100)
    online_clients:int|None=Field(default=None,ge=0,strict=True)
    ssids:list[str]=Field(default_factory=list,max_length=20)
    upload_mb:int|None=Field(default=None,ge=0,strict=True)
    download_mb:int|None=Field(default=None,ge=0,strict=True)
    flow_unit_verified:bool=False
    traffic_period:Literal['SNAPSHOT_CUMULATIVE','LAST_24_HOURS','UNKNOWN']='UNKNOWN'
    # Anonymous ranked counters only. No IP/MAC/customer/voucher association.
    top_traffic_mb:list[int]=Field(default_factory=list,max_length=10)
    events:list[Literal['RESTART','PORT_DOWN','DEVICE_PROBLEM']]=Field(default_factory=list,max_length=50)
    collection_status:Literal['COMPLETE','PARTIAL','UNKNOWN']='COMPLETE'


def vendor_usage_page(payload,*,voucher_uuid,local_id,observed_at=None,units_verified=False,timestamps_verified=False):
    """Safe adapter for saved manual's voucherData.list, never returns codes.

    Numeric status enum is existing RemoteVoucher contract. Timestamp units must
    be explicitly verified by the fixture/operator; ambiguity stays null.
    """
    from app.integrations.ruijie_open_api.models import RemoteVoucher
    container=payload.get('voucherData') if isinstance(payload,dict) else None
    if not isinstance(container,dict) or container.get('code')!=0 or not isinstance(container.get('list'),list) or type(container.get('count')) is not int or container['count']<len(container['list']):
        raise ValueError('INVALID_VOUCHER_PAGE')
    rows=[RemoteVoucher.model_validate(v) for v in container['list']]
    if len({r.uuid for r in rows})!=len(rows):raise ValueError('DUPLICATE_VOUCHER')
    match=[r for r in rows if r.uuid==voucher_uuid]
    if len(match)!=1:raise ValueError('VOUCHER_NOT_FOUND')
    row=match[0]
    def mb(value):return int(value) if value is not None and value>=0 and value==int(value) else None
    expiry=None
    if timestamps_verified and row.expiryTime is not None:
        try:expiry=datetime.fromtimestamp(int(row.expiryTime)/1000,timezone.utc)
        except (TypeError,ValueError,OverflowError,OSError):pass
    return Usage(voucher_id=local_id,status=row.normalized_status,total_mb=mb(row.quota),used_mb=mb(row.usedQuota),
        units_verified=units_verified,expires_at=expiry,current_clients=row.currentClients,max_clients=row.maxClients,
        observed_at=observed_at,collection_status='COMPLETE' if container['count']==len(rows) else 'PARTIAL',
        evidence='OFFLINE_VENDOR_SHAPE_FIXTURE',lifecycle_verified=False)
