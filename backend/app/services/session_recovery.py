"""Voucher recovery domain: preserves accounting, expiry, credential and package data."""
from dataclasses import asdict
from datetime import timedelta,timezone
import hashlib
import json
import uuid
from fastapi import HTTPException
from sqlalchemy import select,func
from app.db.models import (BotOwnership,BotAccount,BotOrder,BotRenewal,Order,Payment,DokuMockEvent,
    MockHotspotVoucher,VoucherSessionMock,SessionRecoveryRequest,SessionRecoveryAudit,now)

COOLDOWN=60
MAX_ATTEMPTS=3
INSPECT_PER_MINUTE=30
IDLE_SECONDS=900
MIB=1024**2

def clock():return now()
def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)

def checklist():
    return {'mode':'MOCK','production_enabled':False,'model':'EG310GH-P-E','gateway_read_performed':False,
        'capabilities':{name:'UNVERIFIED' for name in ['read_session_open_api','kick_offline_open_api','unbind_mac_open_api','accounting_preservation']},
        'items':[{'name':name,'status':'BELUM_DIVERIFIKASI','value':None} for name in ['Idle Client Timeout','User Offline Detection','MAC binding','Seamless authentication','Firmware version']],
        'policy':{'cooldown_seconds':COOLDOWN,'maximum_attempts_per_24h':MAX_ATTEMPTS,'inspect_limit_per_minute':INSPECT_PER_MINUTE,'idle_threshold_seconds_mock':IDLE_SECONDS},
        'note':'Checklist read-only. Tidak membaca atau mengubah konfigurasi gateway. Reset Voucher dan hapus autentikasi lokal tidak tersedia.'}

def audit(session,actor,action,result,account=None,voucher=None,request=None,before=None,after=None):
    session.add(SessionRecoveryAudit(actor_id=actor.id,action=action,result=result,
        account_id=account.id if account else None,voucher_id=voucher.id if voucher else None,
        request_id=request.id if request else None,protected_before=before,protected_after=after,created_at=clock()))

def authorized(session,actor,voucher_id,action):
    voucher=session.get(MockHotspotVoucher,voucher_id)
    binding=session.scalar(select(BotOrder).where(BotOrder.order_id==voucher.order_id,BotOrder.kind=='NEW')) if voucher else None
    account=session.get(BotAccount,binding.account_id) if binding else None
    owned=account and session.scalar(select(BotOwnership.id).where(BotOwnership.conversation_id==actor.id,BotOwnership.account_id==account.id))
    verified=session.scalar(select(Payment.id).where(Payment.order_id==voucher.order_id,Payment.provider=='doku_mock',Payment.status=='SUCCESS',Payment.paid_at.is_not(None),
        select(DokuMockEvent.id).where(DokuMockEvent.payment_id==Payment.id,DokuMockEvent.status=='SUCCESS').exists())) if owned else None
    if not owned or not verified:
        # Same external response for missing target and unauthorized account.
        audit(session,actor,action,'OWNERSHIP_DENIED',account,voucher);session.commit()
        raise HTTPException(404,'Voucher tidak ditemukan atau kepemilikan belum terverifikasi; hubungi admin')
    return account,voucher

def entitlement(session,account,voucher):
    renewal=session.scalar(select(BotRenewal).where(BotRenewal.account_id==account.id,BotRenewal.status=='ACTIVATED_MOCK').order_by(BotRenewal.created_at.desc(),BotRenewal.id.desc()).limit(1))
    return session.get(Order,renewal.order_id if renewal else voucher.order_id)

def owned_vouchers(session,actor):
    rows=session.execute(select(MockHotspotVoucher,BotAccount).join(BotOrder,BotOrder.order_id==MockHotspotVoucher.order_id)
        .join(BotAccount,BotAccount.id==BotOrder.account_id).join(BotOwnership,BotOwnership.account_id==BotAccount.id)
        .where(BotOwnership.conversation_id==actor.id,BotOrder.kind=='NEW').order_by(MockHotspotVoucher.created_at.desc()).limit(50)).all()
    return [{'voucher_id':v.id,'username':a.username,'order_id':v.order_id,'mode':'MOCK'} for v,a in rows]

def seed(session,actor,voucher_id,scenario):
    account,voucher=authorized(session,actor,voucher_id,'SCENARIO')
    existing=session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.account_id==account.id))
    if existing:
        audit(session,actor,'SCENARIO','FIXTURE_ALREADY_EXISTS',account,voucher);session.commit()
        raise HTTPException(409,'Skenario hanya dapat dibuat sekali; data kuota/waktu yang sudah ada tidak direset')
    order=entitlement(session,account,voucher);at=clock()
    activation=at-timedelta(minutes=45)
    expiry=activation+timedelta(minutes=order.duration_minutes)
    if scenario=='EXPIRED':
        expiry=at-timedelta(minutes=1);activation=expiry-timedelta(minutes=order.duration_minutes)
    total=order.quota_mb*MIB
    mac='02:'+':'.join(account.id.hex[i:i+2] for i in range(0,10,2))
    state=VoucherSessionMock(account_id=account.id,voucher_id=voucher.id,entitlement_order_id=order.id,
        package_code=order.package_code,quota_total_bytes=total,quota_used_bytes=total if scenario=='DEPLETED' else total//4,
        activated_at=activation,expires_at=expiry,voucher_status=scenario if scenario in ('EXPIRED','DEPLETED','DISABLED') else 'ACTIVE',
        session_id='sim-'+uuid.uuid4().hex,device_mac=mac,bound_mac=mac,online=scenario!='BOUND_OFFLINE',
        traffic_state='ACTIVE' if scenario=='ACTIVE_TRAFFIC' else 'UNKNOWN' if scenario=='UNKNOWN_TRAFFIC' else 'IDLE',
        last_traffic_at=at if scenario=='ACTIVE_TRAFFIC' else None if scenario=='UNKNOWN_TRAFFIC' else at-timedelta(minutes=30),
        identity_confirmed=scenario!='IDENTITY_UNCERTAIN',revision=1)
    session.add(state);audit(session,actor,'SCENARIO','MOCK_FIXTURE_CREATED',account,voucher);session.commit()
    return state

def projection(snapshot):
    result=asdict(snapshot)
    result['quota_remaining_bytes']=snapshot.quota_total_bytes-snapshot.quota_used_bytes
    result['devices']=[{'mac':snapshot.device_mac,'online':snapshot.online,'session_id':snapshot.session_id}]
    result['mode']='MOCK';result['real_gateway_verified']=False
    result['warning']='Telemetri SIMULASI, bukan status/kuota/masa aktif Ruijie nyata.'
    return result

def inspect_session(session,actor,voucher_id,adapter):
    account,voucher=authorized(session,actor,voucher_id,'INSPECT')
    inspected=session.scalar(select(func.count()).select_from(SessionRecoveryAudit).where(SessionRecoveryAudit.account_id==account.id,
        SessionRecoveryAudit.action=='INSPECT',SessionRecoveryAudit.result=='INSPECTED',SessionRecoveryAudit.created_at>=clock()-timedelta(minutes=1)))
    if inspected>=INSPECT_PER_MINUTE:
        audit(session,actor,'INSPECT','INSPECT_RATE_LIMIT',account,voucher);session.commit()
        raise HTTPException(429,'Batas pemeriksaan tercapai',headers={'Retry-After':'60'})
    state=session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id==voucher.id))
    audit(session,actor,'INSPECT','INSPECTED',account,voucher);session.commit()
    attempts=session.scalars(select(SessionRecoveryRequest).where(SessionRecoveryRequest.account_id==account.id,
        SessionRecoveryRequest.created_at>=clock()-timedelta(hours=24)).order_by(SessionRecoveryRequest.created_at.desc())).all()
    retry=max(0,COOLDOWN-int((clock()-utc(attempts[0].created_at)).total_seconds())) if attempts else 0
    view=projection(adapter.read_session(state)) if state else None
    if view is not None:view['allocation_current']=state.entitlement_order_id==entitlement(session,account,voucher).id
    return {'snapshot':view,'checklist':checklist(),
        'limits':{'remaining_attempts':max(0,MAX_ATTEMPTS-len(attempts)),'retry_after_seconds':retry}}


def protected_digest(snapshot):
    return hashlib.sha256(json.dumps(snapshot.protected,default=lambda value:utc(value).isoformat(),separators=(',',':')).encode()).hexdigest()

def receipt(row,duplicate=False):
    return {'mode':'MOCK','request_id':row.id,'result':row.result,'action':row.action,'duplicate':duplicate,
        'revision':row.revision,'executed_at':row.created_at,'retry_after_seconds':row.retry_after,
        'handoff_required':row.http_status not in (200,429),'accounting_preserved':True,
        'warning':'Tidak ada reset voucher, pembuatan voucher, atau operasi gateway nyata.'}

def recover(session,actor,voucher_id,action,payload,adapter):
    account,voucher=authorized(session,actor,voucher_id,action)
    fingerprint=hashlib.sha256(json.dumps({'actor':str(actor.id),'action':action,**payload},sort_keys=True).encode()).hexdigest()
    previous=session.scalar(select(SessionRecoveryRequest).where(SessionRecoveryRequest.account_id==account.id,SessionRecoveryRequest.request_key==payload['request_key']))
    if previous:
        if previous.fingerprint!=fingerprint:
            audit(session,actor,action,'IDEMPOTENCY_CONFLICT',account,voucher);session.commit()
            raise HTTPException(409,'Idempotency key berkonflik')
        audit(session,actor,action,'REPLAY',account,voucher,previous);session.commit()
        return receipt(previous,True),previous.http_status
    at=clock()
    state=session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id==voucher.id).with_for_update())
    attempts=session.scalars(select(SessionRecoveryRequest).where(SessionRecoveryRequest.account_id==account.id,SessionRecoveryRequest.created_at>=at-timedelta(hours=24)).order_by(SessionRecoveryRequest.created_at.desc())).all()
    row=SessionRecoveryRequest(account_id=account.id,voucher_id=voucher.id,actor_id=actor.id,
        request_key=payload['request_key'],fingerprint=fingerprint,action=action,result='PENDING',http_status=409,
        revision=state.revision if state else 0,created_at=at)
    session.add(row);session.flush()
    before=adapter.read_session(state) if state else None
    digest_before=protected_digest(before) if before else None
    def finish(result,status,retry=0,after=None):
        row.result=result;row.http_status=status;row.retry_after=retry;row.revision=state.revision if state else 0
        audit(session,actor,action,result,account,voucher,row,digest_before,protected_digest(after or before) if before else None)
        session.commit()
        return receipt(row),status
    if len(attempts)>=MAX_ATTEMPTS:return finish('ATTEMPT_LIMIT',429,86400)
    if attempts and (at-utc(attempts[0].created_at)).total_seconds()<COOLDOWN:
        return finish('COOLDOWN',429,max(1,COOLDOWN-int((at-utc(attempts[0].created_at)).total_seconds())))
    if not state:return finish('SESSION_UNAVAILABLE_ADMIN',409)
    if state.entitlement_order_id!=entitlement(session,account,voucher).id:return finish('ALLOCATION_CHANGED_ADMIN',409)
    if payload['expected_revision']!=state.revision or payload['expected_session_id']!=state.session_id:return finish('STALE_SESSION_ADMIN',409)
    if not before.identity_confirmed:return finish('IDENTITY_UNCERTAIN_ADMIN',409)
    if not account.active or before.voucher_status!='ACTIVE' or utc(before.expires_at)<=at or before.quota_used_bytes>=before.quota_total_bytes:
        return finish('VOUCHER_INELIGIBLE_ADMIN',409)
    if before.traffic_state=='ACTIVE':return finish('ACTIVE_TRAFFIC_ADMIN',409)
    if before.traffic_state!='IDLE' or before.last_traffic_at is None:return finish('TRAFFIC_UNKNOWN_ADMIN',409)
    if (at-utc(before.last_traffic_at)).total_seconds()<IDLE_SECONDS:return finish('RECENT_TRAFFIC_ADMIN',409)
    if action=='UNBIND' and before.online:return finish('KICK_REQUIRED_SEPARATELY',409)
    if action=='KICK' and not before.online:return finish('ALREADY_OFFLINE',200)
    if action=='UNBIND' and not before.bound_mac:return finish('ALREADY_UNBOUND',200)
    try:
        after=adapter.kick_offline(before) if action=='KICK' else adapter.unbind_mac(before)
        if after.protected!=before.protected or after.revision!=before.revision+1:
            raise ValueError('Accounting/session invariant violation')
        if action=='KICK' and (after.online is not False or after.bound_mac!=before.bound_mac):raise ValueError()
        if action=='UNBIND' and (after.bound_mac is not None or after.online!=before.online):raise ValueError()
    except Exception:
        return finish('ADAPTER_FAILURE_ADMIN',503)
    # Only these three fields may change. No quota, time, credential or order writes.
    state.online=after.online;state.bound_mac=after.bound_mac;state.revision=after.revision
    return finish('KICKED_OFFLINE' if action=='KICK' else 'MAC_UNBOUND',200,after=after)
