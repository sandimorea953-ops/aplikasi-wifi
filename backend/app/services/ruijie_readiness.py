"""Read-only readiness evidence. DOCUMENTED is never equivalent to VERIFIED."""
from app.domain.packages import PACKAGES
from app.integrations.ruijie_open_api.client import resolve_oauth_bootstrap_token
from app.integrations.ruijie_open_api.fixtures import fixture_client
from app.integrations.ruijie_open_api.readers import RuijieNetworkGroupReader,RuijieUserGroupReader,RuijieVoucherReader,RuijieSessionReader
from app.services.ruijie_reconciliation import reconcile,local_references

ENDPOINTS=[
 ('2.1.1','POST','/service/api/oauth20/client/access_token','IMPLEMENTED_MOCK','Token acquisition; no live auth'),
 ('2.1.2','GET','/service/api/token/refresh','DOCUMENTED','Secret in query; NOT implemented; bounded token reacquisition instead'),
 ('2.1.3','GET','/service/api/org/account/info','IMPLEMENTED_MOCK','defaultTenant candidate scope; active tenant semantics require confirmation'),
 ('2.2.1','GET','/service/api/group/single/tree','IMPLEMENTED_MOCK','depth=BUILDING; recursive groups'),
 ('2.3.1','POST','/service/api/open/auth/voucher/create/{groupId}','IMPLEMENTED_MOCK','Production hard-disabled; quantity1 default, max500'),
 ('2.3.2','POST','/service/api/open/auth/voucher/customerCreate/{groupId}/{code}','DOCUMENTED','Not implemented/default; code in URL and separate formats'),
 ('2.3.3','GET','/service/api/open/auth/voucher/getList/{groupId}','IMPLEMENTED_MOCK','start offset0; pageSize1..200'),
 ('2.5.1','POST','/logbizagent/logbiz/api/sta/sta_users','DOCUMENTED','Read semantics but POST; blocked in live read-only mode'),
 ('2.7.1','GET','/service/api/intl/usergroup/list/{groupId}','IMPLEMENTED_MOCK','pageIndex described as offset; authProfileId type inconsistent'),
 ('3.0','GET','/service/api/open/v1/dev/user/current-user','IMPLEMENTED_MOCK','Device presence; no proven voucher/session ownership linkage'),
]
SUPPORT_QUESTIONS=[
 'Confirm Open API app permissions, Asia tenant, active/defaultTenant semantics and network group8141116.',
 'Confirm EG310GH-P-E firmware/model support and gateway identity using documented read APIs.',
 'Provide six real authProfileId values and confirm ownership of userGroupId mappings.',
 'Confirm timePeriod/usedTime units, bandwidth units, quota/usedQuota units and maxClients/noOfDevice semantics.',
 'Clarify codeNo vs voucherCode, profileId/userGroupId missing from list examples and token error codes.',
 'Is there a documented voucher-session UUID correlation and kick/unbind endpoint preserving quota/expiry?',
 'Confirm create outcome reconciliation/correlation, list consistency, permissions and rate limits; no idempotency guarantee documented.',
]

def readiness(config,session=None):
    client,fixture=fixture_client()
    network=RuijieNetworkGroupReader(client);network.verify();network.verify_tenant('fixture-tenant')
    groups,total=RuijieUserGroupReader(client).page();remote=RuijieVoucherReader(client).all(page_size=2)
    RuijieSessionReader(client).current()
    profiles={p.code:{'user_group_id':p.user_group_id,'auth_profile_id':None} for p in PACKAGES}
    local=local_references(session) if session is not None else []
    dry_run=reconcile(local,remote,profiles,pages_complete=True) # scope/units/ownership NOT verified
    from app.domain.data_contracts import Provenance,DataSource
    from app.integrations.ruijie_open_api.read_only_policy import CAPABILITIES,HOST
    return {**Provenance(source=DataSource.MOCK).model_dump(mode='json'),'mode':'MOCK/DRY_RUN','read_only_transport':{'requested_mode':config.ruijie_open_api_transport_mode,'live_active':False,'permit_issuer_available':False,'allowed_host':HOST,'approval_reference_present':bool(config.ruijie_open_api_approval_reference)},'read_only_capabilities':[{'capability':name,'section':section,'method':method,'path':path,'status':status,'note':note} for name,section,method,path,status,note in CAPABILITIES],'document':{'version':'V2.0.3','updated':'2026-05-27','source':'User-provided HTML; public URL requires JavaScript'},
        'configuration':{'app_id_present':bool(config.ruijie_open_api_app_id and config.ruijie_open_api_app_id.get_secret_value().strip()),'secret_present':bool(config.ruijie_open_api_secret and config.ruijie_open_api_secret.get_secret_value().strip()),
            'bootstrap_marker_present':bool(resolve_oauth_bootstrap_token(config.ruijie_open_api_bootstrap_marker, config.ruijie_open_api_approval_reference)),'tenant_id_present':bool(config.ruijie_open_api_expected_tenant_id)},
        'flags':{'readonly_requested':config.ruijie_open_api_readonly_enabled,'live_transport_enabled':False,'production_create_enabled':False,'session_recovery_enabled':False},
        'network':{'expected_group_id':config.ruijie_open_api_group_id,'expected_name':config.ruijie_open_api_group_name,
            'region':config.ruijie_open_api_region,'tenant_status':'UNKNOWN','live_status':'UNKNOWN','fixture_status':'IMPLEMENTED_MOCK'},
        'gateway':{'expected_model':config.ruijie_expected_gateway_model,'status':'UNKNOWN','firmware_verified':False},
        'profiles':[{'package_code':p.code,'user_group_id':p.user_group_id,'auth_profile_id':None,'live_status':'UNKNOWN',
            'fixture_status':'IMPLEMENTED_MOCK','fixture_mapping_match':any(p.user_group_id is not None and g.id==p.user_group_id and g.quota==p.quota_mb for g in groups),
            'quota_mb':p.quota_mb,'duration_minutes':p.duration_minutes,'speed_mbps':p.speed_mbps,'max_devices':p.max_devices,
            'rate_unit_status':'UNKNOWN','duration_unit_status':'UNKNOWN'} for p in PACKAGES],
        'endpoints':[{'section':section,'method':method,'path':path,'documentation_status':'DOCUMENTED','implementation_status':status,'note':note} for section,method,path,status,note in ENDPOINTS],
        'recovery':{'status':'UNSUPPORTED','documentation_status':'NOT_DOCUMENTED','note':'No official kick/unbind/stale-session endpoint found. Existing recovery MOCK preserved.'},
        'fixture_result':{'status':'IMPLEMENTED_MOCK','user_groups':total,'remote_vouchers':len(remote),'calls':len(fixture.calls),'live_evidence':False},
        'local_inventory_scan_limit':500,'local_inventory_scan_complete':False,'reconciliation':dry_run,'support_questions':SUPPORT_QUESTIONS,'read_only':True}
