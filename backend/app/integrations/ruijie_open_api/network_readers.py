"""Documented read-only projections; no voucher-client association or secret output."""
import re
from typing import Literal
from pydantic import BaseModel,ConfigDict,IPvAnyAddress,Field,model_validator
from app.domain.data_contracts import Provenance,DataSource,VerificationStatus,Pagination
from .client import RuijieApiError
from .readers import parse
from .models import ClientPresence,RemoteVoucher


def masked_mac(value):
    if not isinstance(value,str):return None
    raw=re.sub(r'[:.\-]','',value).upper()
    if not re.fullmatch('[0-9A-F]{12}',raw):return None
    return raw[:2]+':**:**:**:'+raw[-4:-2]+':'+raw[-2:]

class NetworkDevice(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    device_id: str | None=None
    name: str | None=None
    product_model: str | None=None
    product_class: str | None=None
    common_type: str | None=None
    group_id: int | None=None
    local_ip: IPvAnyAddress | None=None
    mac: str | None=Field(default=None,pattern=r'^[0-9A-F]{2}:\*\*:\*\*:\*\*:[0-9A-F]{2}:[0-9A-F]{2}$')
    online_status: Literal['ONLINE','OFFLINE','UNKNOWN']='UNKNOWN'
    vendor_online_status: str | None=None
    firmware: str | None=None
    observed_at: None=None
class NetworkClient(BaseModel):
    model_config=ConfigDict(extra='ignore',hide_input_in_errors=True)
    mac: str | None=Field(default=None,pattern=r'^[0-9A-F]{2}:\*\*:\*\*:\*\*:[0-9A-F]{2}:[0-9A-F]{2}$')
    ip: IPvAnyAddress | None=None
    hostname: str | None=None
    gateway_ap_id: str | None=None
    gateway_ap_name: str | None=None
    online_status: Literal['ONLINE']='ONLINE' # Only records returned by current-online endpoint.
    observed_at: None=None
    remote_voucher_uuid: None=None
    remote_account_uuid: None=None
    profile_id: None=None
    association_status: Literal['ASSOCIATION_UNVERIFIED']='ASSOCIATION_UNVERIFIED'
class NetworkCollection(Provenance):
    verification_status: VerificationStatus=VerificationStatus.UNVERIFIED
    live_transport_active: bool=False
    pagination: Pagination
    requested_network_id: int
    @model_validator(mode='after')
    def origin_evidence(self):
        if (self.source==DataSource.RUIJIE_READ_ONLY)!=self.live_transport_active:raise ValueError('Transport/source mismatch')
        return self
class NetworkDevicesResponse(NetworkCollection):
    collection_kind: Literal['NETWORK_DEVICES']='NETWORK_DEVICES'
    requested_device_type: Literal['AP','Switch','Gateway']
    items: list[NetworkDevice]
class NetworkClientsResponse(NetworkCollection):
    collection_kind: Literal['NETWORK_CLIENTS']='NETWORK_CLIENTS'
    verification_status: Literal[VerificationStatus.ASSOCIATION_UNVERIFIED]=VerificationStatus.ASSOCIATION_UNVERIFIED
    items: list[NetworkClient]
class VoucherMetadataResponse(NetworkCollection):
    collection_kind: Literal['VOUCHER_METADATA']='VOUCHER_METADATA'
    items: list[RemoteVoucher]
    association_status: Literal['ASSOCIATION_UNVERIFIED']='ASSOCIATION_UNVERIFIED'

class RuijieNetworkInventoryReader:
    def __init__(self,client):self.client=client
    def _metadata(self,pagination):
        if not self.client._last_success:raise RuijieApiError('NO_TRANSPORT_EVIDENCE')
        return dict(source=self.client.source,live_transport_active=self.client.source==DataSource.RUIJIE_READ_ONLY,
            tenant_id=self.client.tenant_id,network_id=self.client.network_id,requested_network_id=8141116,pagination=pagination)
    def devices(self,common_type='Gateway',start=0,page_size=20):
        data=self.client.get('/service/api/maint/devices',{'group_id':8141116,'common_type':common_type,'page':start,'per_page':page_size})
        if not isinstance(data.get('deviceList'),list):raise RuijieApiError('INCOMPLETE_DEVICE_LIST')
        items=[];seen=set()
        for row in data['deviceList']:
            if not isinstance(row,dict):raise RuijieApiError('INCOMPLETE_DEVICE_RECORD')
            identity=row.get('serialNumber')
            if identity is not None:
                if not isinstance(identity,str):raise RuijieApiError('INCOMPLETE_DEVICE_IDENTITY')
                if identity in seen:raise RuijieApiError('DUPLICATE_DEVICE_IDENTITY')
                seen.add(identity)
            items.append(parse(NetworkDevice,dict(device_id=identity,name=row.get('name'),product_class=row.get('productClass'),
                common_type=row.get('commonType'),group_id=row.get('groupId'),local_ip=row.get('localIp'),mac=masked_mac(row.get('mac')),
                vendor_online_status=row.get('onlineStatus'),firmware=row.get('softwareVersion'))))
        page=parse(Pagination,{'start':start,'page_size':page_size,'returned_count':len(items),'total_count':data.get('totalCount')})
        return NetworkDevicesResponse(**self._metadata(page),requested_device_type=common_type,items=items)
    def clients(self,page_index=0,page_size=20):
        data=self.client.get('/service/api/open/v1/dev/user/current-user',{'group_id':['8141116'],'page_index':[str(page_index)],'page_size':page_size})
        if not isinstance(data.get('list'),list):raise RuijieApiError('INCOMPLETE_CLIENT_LIST')
        items=[];seen=set()
        for row in data['list']:
            item=parse(ClientPresence,row)
            raw=item.mac.get_secret_value() if item.mac else None
            if raw:
                normalized=re.sub(r'[:.\-]','',raw).upper()
                if normalized in seen:raise RuijieApiError('DUPLICATE_CLIENT_IDENTITY')
                seen.add(normalized)
            items.append(NetworkClient(mac=masked_mac(raw),ip=item.ip,hostname=item.userName,
                gateway_ap_id=item.linkedDevice.get_secret_value() if item.linkedDevice else None,gateway_ap_name=item.deviceName))
        page=parse(Pagination,{'start':page_index*page_size,'page_size':page_size,'returned_count':len(items),'total_count':data.get('totalCount')})
        return NetworkClientsResponse(**self._metadata(page),items=items)
    def vouchers(self,start=0,page_size=20):
        data=self.client.get('/service/api/open/auth/voucher/getList/8141116',{'start':start,'pageSize':page_size})
        block=data.get('voucherData')
        if not isinstance(block,dict) or type(block.get('code')) is not int or block['code']!=0 or not isinstance(block.get('list'),list):raise RuijieApiError('INCOMPLETE_VOUCHER_METADATA')
        items=[parse(RemoteVoucher,row) for row in block['list']]
        if len({v.uuid for v in items})!=len(items):raise RuijieApiError('DUPLICATE_VOUCHER_UUID')
        page=parse(Pagination,{'start':start,'page_size':page_size,'returned_count':len(items),'total_count':block.get('count')})
        return VoucherMetadataResponse(**self._metadata(page),items=items)
