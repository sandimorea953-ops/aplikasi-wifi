"""Read-only inventory comparison. This module has no INSERT/UPDATE capability."""
from dataclasses import dataclass
from app.integrations.ruijie_open_api.client import RuijieApiError

@dataclass(frozen=True)
class LocalVoucherReference:
    inventory_id: str
    package_code: str
    remote_uuid: str | None = None
    sold: bool = False
    ownership_verified: bool = False
    local_status: str = "AVAILABLE"


def reviewable(voucher,profile):
    from datetime import datetime,timezone
    try:
        expiry=datetime.fromtimestamp(int(voucher.expiryTime)/1000,timezone.utc)
        return all((expiry>datetime.now(timezone.utc),voucher.usedQuota==0,voucher.usedTime==0,
            voucher.currentClients==0,voucher.bindMac==0,profile.get('auth_profile_id')==voucher.profileId,
            profile.get('quota_mb')==voucher.quota,profile.get('duration_minutes')==voucher.timePeriod,
            profile.get('device_limit_semantics_verified') is True,
            profile.get('device_limit_field') in ('limitClients','maxClients'),
            getattr(voucher,profile.get('device_limit_field',''),None)==profile.get('max_devices')))
    except (TypeError,ValueError,OverflowError,OSError):return False


def reconcile(local,remote,profiles,*,scope_verified=False,pages_complete=False,units_verified=False):
    identifiers=[v.uuid for v in remote]
    if len(set(identifiers))!=len(identifiers):raise RuijieApiError('DUPLICATE_VOUCHER_UUID')
    index={v.uuid:v for v in remote};findings=[];matched=set()
    for stock in local:
        voucher=index.get(stock.remote_uuid);matched.add(stock.remote_uuid)
        if stock.sold:state='ALREADY_SOLD_NEVER_RESTOCK'
        elif stock.local_status!='AVAILABLE':state='LOCAL_NOT_AVAILABLE_DO_NOT_IMPORT'
        elif not stock.remote_uuid:state='UNVERIFIED_REMOTE_IDENTITY'
        elif voucher is None:state='NOT_FOUND' if pages_complete else 'UNVERIFIED_INCOMPLETE_SCAN'
        elif voucher.normalized_status=='IN_USE':state='IN_USE'
        elif voucher.normalized_status=='EXPIRED':state='EXPIRED'
        elif voucher.normalized_status!='UNUSED':state='UNVERIFIED_STATUS'
        elif voucher.userGroupId is not None and profiles.get(stock.package_code,{}).get('user_group_id') and voucher.userGroupId!=profiles[stock.package_code]['user_group_id']:state='WRONG_USER_GROUP'
        elif voucher.profileId is not None and profiles.get(stock.package_code,{}).get('auth_profile_id') and voucher.profileId!=profiles[stock.package_code]['auth_profile_id']:state='WRONG_PROFILE'
        elif not all((scope_verified,pages_complete,units_verified,stock.ownership_verified,voucher.profileId,voucher.userGroupId,voucher.expiryTime)):state='UNVERIFIED_DO_NOT_IMPORT'
        elif not reviewable(voucher,profiles.get(stock.package_code,{})):state='UNVERIFIED_DO_NOT_IMPORT'
        else:state='REVIEW_CANDIDATE_ONLY'
        findings.append({'inventory_id':stock.inventory_id,'remote_uuid':stock.remote_uuid,'result':state,'action':'NONE'})
    for identifier in index.keys()-matched:
        findings.append({'inventory_id':None,'remote_uuid':identifier,'result':'NEW_UNVERIFIED_DO_NOT_IMPORT','action':'NONE'})
    return {'mode':'DRY_RUN','writes':0,'automatic_import':False,'items':findings}


def local_references(session):
    from sqlalchemy import select
    from app.db.models import VoucherInventory
    # MOCK inventory IDs are not remote voucher UUIDs. No ciphertext/code selected.
    rows=session.execute(select(VoucherInventory.id,VoucherInventory.package_code,VoucherInventory.allocated_order_id,VoucherInventory.status).order_by(VoucherInventory.id).limit(500)).all()
    return [LocalVoucherReference(str(r.id),r.package_code,sold=r.allocated_order_id is not None,local_status=r.status) for r in rows]


def fulfillment_plan(*,available,locked=False,check_failed=False):
    if locked or check_failed:return 'DEFERRED_NO_CREATE'
    if available>0:return 'USE_LOCAL_STOCK_NO_CREATE'
    return 'DEFERRED_PRODUCTION_CREATE_DISABLED'
