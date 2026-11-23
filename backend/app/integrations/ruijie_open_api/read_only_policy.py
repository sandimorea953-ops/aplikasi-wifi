"""Public-document operation allowlist. No private or mutation operation is permitted."""
from dataclasses import dataclass,field
from datetime import datetime,timezone
from urllib.parse import urlsplit
import re
from .client import RuijieApiError, RuijieLiveDisabled, resolve_oauth_bootstrap_token

HOST='cloud-as.ruijienetworks.com'
AUTH_PATH='/service/api/oauth20/client/access_token'
CAPABILITIES=(
    ('tenant_identity','2.1.3','GET','/service/api/org/account/info','PREPARED','defaultTenant active-tenant meaning requires M3B evidence'),
    ('network_identity','2.2.1','GET','/service/api/group/single/tree','PREPARED','depth BUILDING; verify name/timezone/group scope'),
    ('network_devices','2.6.1.1','GET','/service/api/maint/devices','PREPARED','group_id, common_type, page offset, per_page; deviceList/totalCount'),
    ('network_clients','3.0','GET','/service/api/open/v1/dev/user/current-user','PREPARED','group_id array, page_index, page_size; list/totalCount'),
    ('voucher_metadata','2.3.3','GET','/service/api/open/auth/voucher/getList/{groupId}','PREPARED','start offset; pageSize1..200; voucherData.list/count; secrets discarded'),
    ('user_groups','2.7.1','GET','/service/api/intl/usergroup/list/{groupId}','PREPARED','pageIndex described as offset; no unit assumptions'),
    ('account_metadata','2.4.3','GET','/service/api/open/auth/account/getList/{groupId}','BLOCKED','pagination start described as Start page; response includes password; no dispatch'),
    ('client_history','2.5.1','POST','/logbizagent/logbiz/api/sta/sta_users','BLOCKED','POST not admitted by read-only channel'),
)

@dataclass(frozen=True,repr=False)
class LiveReadOnlyAuthorization:
    """Trusted server capability, never constructed from an HTTP request or env alone."""
    reference: str
    tenant_id: str
    network_id: int
    expires_at: datetime
    tenant_semantics_confirmed: bool=False
    allow_token_acquisition: bool=False
    operations: frozenset[str]=field(default_factory=frozenset)
    host: str=HOST


def require_authorization(config,authorization,now=None):
    if config.ruijie_open_api_transport_mode!='LIVE' or not config.ruijie_open_api_readonly_enabled:raise RuijieLiveDisabled()
    if not isinstance(authorization,LiveReadOnlyAuthorization):raise RuijieLiveDisabled()
    now=now or datetime.now(timezone.utc)
    if authorization.expires_at.tzinfo is None or authorization.expires_at<=now or (authorization.expires_at-now).total_seconds()>3600:raise RuijieLiveDisabled()
    allowed=frozenset(name for name,_,_,_,status,_ in CAPABILITIES if status=='PREPARED')
    if not isinstance(authorization.operations,frozenset) or not authorization.operations<=allowed:raise RuijieLiveDisabled()
    if not config.ruijie_open_api_approval_reference or authorization.reference!=config.ruijie_open_api_approval_reference:raise RuijieLiveDisabled()
    if not authorization.tenant_semantics_confirmed or not authorization.allow_token_acquisition:raise RuijieLiveDisabled()
    if authorization.host!=HOST or authorization.network_id!=8141116 or config.ruijie_open_api_group_id!=authorization.network_id:raise RuijieApiError('SCOPE_NOT_APPROVED')
    if authorization.tenant_id == 'DISCOVERY':
        discovery_allowed = frozenset({'tenant_identity', 'network_identity'})
        if not authorization.operations <= discovery_allowed:
            raise RuijieApiError('DISCOVERY_LIMITED_TO_IDENTITY')
    else:
        if not config.ruijie_open_api_expected_tenant_id or authorization.tenant_id!=config.ruijie_open_api_expected_tenant_id:
            raise RuijieApiError('TENANT_NOT_APPROVED')
    # Check configuration presence only after the explicit authorization gate.
    app_id_ok = bool(config.ruijie_open_api_app_id and config.ruijie_open_api_app_id.get_secret_value().strip())
    secret_ok = bool(config.ruijie_open_api_secret and config.ruijie_open_api_secret.get_secret_value().strip())
    if not (app_id_ok and secret_ok):
        raise RuijieApiError('INCOMPLETE_CONFIGURATION')


def operation_for(request,network_id=8141116,authentication=False):
    url=request.url
    if url.scheme!='https' or url.host!=HOST or url.port not in (None,443) or url.username or url.password or url.fragment:
        raise RuijieApiError('OUTBOUND_ORIGIN_DENIED')
    path=url.path
    if b'%' in url.raw_path.split(b'?')[0] or '..' in path:raise RuijieApiError('OUTBOUND_PATH_DENIED')
    if authentication:
        if request.method!='POST' or path!=AUTH_PATH:raise RuijieApiError('AUTH_OPERATION_DENIED')
        allowed={'token'};operation='token_acquisition'
    else:
        if request.method!='GET':raise RuijieApiError('READ_ONLY_METHOD_DENIED')
        rules={
            '/service/api/org/account/info':('tenant_identity',{'access_token'}),
            '/service/api/group/single/tree':('network_identity',{'access_token','depth'}),
            '/service/api/maint/devices':('network_devices',{'access_token','group_id','common_type','page','per_page'}),
            '/service/api/open/v1/dev/user/current-user':('network_clients',{'access_token','group_id','page_index','page_size'}),
            f'/service/api/open/auth/voucher/getList/{network_id}':('voucher_metadata',{'access_token','start','pageSize'}),
            f'/service/api/intl/usergroup/list/{network_id}':('user_groups',{'access_token','pageIndex','pageSize'})}
        if path not in rules:raise RuijieApiError('READ_OPERATION_BLOCKED')
        operation,allowed=rules[path]
    for key in request.url.params:
        if key not in allowed or len(request.url.params.get_list(key))!=1:raise RuijieApiError('QUERY_SCOPE_DENIED')
    if operation in ('network_clients','network_devices') and request.url.params.get_list('group_id')!=[str(network_id)]:raise RuijieApiError('NETWORK_SCOPE_MISMATCH')
    if operation=='network_devices' and request.url.params.get('common_type') not in ('AP','Switch','Gateway'):raise RuijieApiError('DEVICE_TYPE_NOT_APPROVED')
    limits={'start':(0,1000000),'page':(0,1000000),'pageIndex':(0,1000000),'page_index':(0,1000000),
        'per_page':(1,200),'page_size':(1,200),'pageSize':(1,1000 if operation=='user_groups' else 200)}
    for key,(low,high) in limits.items():
        if key in request.url.params:
            value=request.url.params[key]
            if not value.isdigit() or not low<=int(value)<=high:raise RuijieApiError('PAGINATION_DENIED')
    if operation=='network_identity' and request.url.params.get('depth')!='BUILDING':raise RuijieApiError('DEPTH_DENIED')
    return operation
