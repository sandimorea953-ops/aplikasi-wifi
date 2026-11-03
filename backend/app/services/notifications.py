"""Durable local scheduler. All callers hold existing PostgreSQL bot serialization.

No threads/network scheduling magic: tick is deterministic and fake-only. SENDING
after a crash is ambiguous and is never automatically resent.
"""
from datetime import timedelta
import hashlib
import hmac
import json
import uuid
from fastapi import HTTPException
from sqlalchemy import select
from app.db.models import (NotificationJob,NotificationPreference,VoucherTelemetryMock,
    VoucherPurchase,MockHotspotVoucher,BotConversation,BotOutbox,now)
from app.services import bot,voucher_purchase,self_service as selfcare
from app.integrations.whatsapp.cloud import CloudProblem


def buttons(config,job):
    def key(prefix):
        content=prefix+job.id.hex+':'+str(job.conversation_id)+':'+selfcare.stamp(job.verified_expiry).isoformat()
        return prefix+job.id.hex+'_'+bot.digest(config,'reminder-action:'+content)[:24]
    return [(key('B_'),'Beli Voucher Baru'),(key('N_'),'Tidak Sekarang')]


def enqueue(session,config,key,kind,message,at,conversation_id=None,voucher_id=None,expiry=None):
    digest=hashlib.sha256(key.encode()).hexdigest()
    existing=session.scalar(select(NotificationJob).where(NotificationJob.dedup_key==digest))
    if existing:return existing
    job=NotificationJob(dedup_key=digest,kind=kind,scheduled_at=at,conversation_id=conversation_id,
        voucher_id=voucher_id,verified_expiry=expiry,status='SCHEDULED',body_ciphertext=bot.encrypt(config,message))
    session.add(job);session.flush();return job


def allowed(session,config,job,at):
    if job.kind!='EXPIRY_H24':return True,None
    actor=session.get(BotConversation,job.conversation_id)
    try:info=selfcare.usage(session,config,actor,job.voucher_id,at)
    except HTTPException:return False,'OWNERSHIP_OR_PROVIDER_UNAVAILABLE'
    pref=session.get(NotificationPreference,actor.id)
    if not pref or not pref.operational:return False,'OPT_OUT'
    if not info['lifecycle_verified'] or info['freshness_status']!='FRESH' or info['collection_status']!='COMPLETE':return False,'UNVERIFIED_OR_STALE'
    if info['expires_at']!=selfcare.stamp(job.verified_expiry):return False,'EXPIRY_CHANGED'
    if info['expires_at']<=at:return False,'ALREADY_EXPIRED'
    if info['status']!='IN_USE' or info['remaining_mb']==0 or info['anomalies']:return False,'NOT_ACTIVE_OR_DEPLETED'
    return True,None


def plan(session,config,at):
    for telemetry in session.scalars(select(VoucherTelemetryMock).limit(500)):
        voucher=session.get(MockHotspotVoucher,telemetry.voucher_id)
        purchase=session.scalar(select(VoucherPurchase).where(VoucherPurchase.order_id==voucher.order_id))
        if not purchase or voucher.duration_minutes<=1440:continue # Explicit short/24h exclusion, no immediate H-1.
        actor=session.get(BotConversation,purchase.conversation_id)
        try:info=selfcare.usage(session,config,actor,voucher.id,at)
        except HTTPException:
            # One malformed/unavailable snapshot must not starve healthy jobs.
            job=enqueue(session,config,'INVALID_TELEMETRY:'+voucher.id.hex+':'+str(telemetry.revision),
                'DATA_QUALITY','SIMULASI: telemetry voucher tidak valid/tersedia; perlu pemeriksaan, tidak mengarang expiry.',at,actor.id,voucher.id)
            job.status='FAILED';job.failure='TELEMETRY_UNAVAILABLE'
            continue
        pref=session.get(NotificationPreference,actor.id)
        if not pref or not pref.operational or not info['lifecycle_verified'] or info['status']!='IN_USE' or info['remaining_mb']==0 or info['anomalies']:continue
        due=info['expires_at']-timedelta(hours=24)
        if at>due+timedelta(minutes=15):continue # bounded H-1 tolerance, never late offer
        key='H24:'+voucher.id.hex+':'+info['expires_at'].isoformat()
        message=render(voucher.package_code,info['expires_at'],pref.marketing)
        job=enqueue(session,config,key,'EXPIRY_H24',message,due,actor.id,voucher.id,info['expires_at'])
        if job.status=='CANCELLED' and job.failure=='UNVERIFIED_OR_STALE':job.status='SCHEDULED';job.failure=None
    session.commit()


def tick(session,config,adapter,at=None,template_available=True):
    voucher_purchase.ensure_mock(config);at=at or now();plan(session,config,at)
    rows=session.scalars(select(NotificationJob).where(NotificationJob.status.in_(['SCHEDULED','READY','RETRY_PENDING','SENDING'])).order_by(NotificationJob.scheduled_at).limit(500)).all()
    results=[]
    for job in rows:
        if job.status=='SENDING':job.status='FAILED';job.failure='AMBIGUOUS_AFTER_RESTART';continue
        okay,reason=allowed(session,config,job,at)
        if not okay:
            job.status='EXPIRED' if reason=='ALREADY_EXPIRED' else 'CANCELLED';job.failure=reason;continue
        if job.kind=='EXPIRY_H24' and at>selfcare.stamp(job.verified_expiry)-timedelta(hours=24)+timedelta(minutes=15):
            job.status='EXPIRED';job.failure='H24_WINDOW_MISSED';continue
        if selfcare.stamp(job.scheduled_at)>at:continue
        if job.kind=='EXPIRY_H24' and not template_available:job.status='RETRY_PENDING';job.failure='TEMPLATE_UNAVAILABLE';job.scheduled_at=at+timedelta(minutes=15);continue
        if job.attempts>=3:job.status='FAILED';job.failure='RETRY_EXHAUSTED';continue
        # Real templates and customer-window entitlement are NOT enabled by this fake runner.
        pref=session.get(NotificationPreference,job.conversation_id) if job.conversation_id else None
        if job.kind=='EXPIRY_H24':
            voucher=session.get(MockHotspotVoucher,job.voucher_id)
            job.body_ciphertext=bot.encrypt(config,render(voucher.package_code,selfcare.stamp(job.verified_expiry),pref.marketing))
        interactive=buttons(config,job) if job.kind=='EXPIRY_H24' and pref and pref.marketing else None
        job.status='SENDING';job.attempts+=1;session.commit()
        try:
            sender=adapter.send_template if job.kind=='EXPIRY_H24' else adapter.send
            recipient='test-'+('customer-'+job.conversation_id.hex if job.conversation_id else 'admin')
            binding=session.scalar(select(BotOutbox).where(BotOutbox.kind=='META_BIND',BotOutbox.conversation_id==job.conversation_id)) if job.conversation_id else None
            if binding:
                import re
                try:
                    channel=json.loads(bot.decrypt(config,binding.body_ciphertext))
                    if channel['mode']!='MOCK' or not re.fullmatch(r'test-[A-Za-z0-9_-]{1,50}',channel['recipient']):raise ValueError()
                    recipient=channel['recipient']
                except (ValueError,TypeError,KeyError):raise CloudProblem('UNVERIFIED_CUSTOMER_CHANNEL') from None
            provider_id=sender(recipient,
                bot.decrypt(config,job.body_ciphertext)+'\nRef MOCK '+job.id.hex,interactive)
        except CloudProblem as error:
            job.failure=error.code
            if error.code=='RATE_LIMITED' and job.attempts<3:
                job.status='RETRY_PENDING';job.scheduled_at=at+timedelta(seconds=error.retry_after or 60)
            else:job.status='FAILED'
            session.commit();continue
        except Exception:
            job.status='FAILED';job.failure='AMBIGUOUS_PROVIDER_OUTCOME';session.commit();continue
        job.provider_reference=bot.digest(config,provider_id);job.status='SENT';job.sent_at=at;job.failure=None
        session.commit();results.append(str(job.id))
    session.commit()
    return {'mode':'MOCK','sent':results,'real_outbound_enabled':False}


def delivery_status(session,config,reference,status,at=None):
    job=session.scalar(select(NotificationJob).where(NotificationJob.provider_reference==bot.digest(config,reference)))
    if not job:return False
    if status in ('delivered','read') and job.status in ('SENT','DELIVERED'):
        job.status='DELIVERED';job.delivered_at=at or now()
    elif status=='failed' and job.status=='SENT':job.status='FAILED';job.failure='PROVIDER_DELIVERY_FAILED'
    session.commit();return True


def choose(session,config,actor,payload,at=None):
    at=at or now()
    try:identifier=uuid.UUID(hex=payload[2:34])
    except ValueError:raise HTTPException(403,'Konteks reminder tidak valid') from None
    job=session.get(NotificationJob,identifier)
    if not job or job.conversation_id!=actor.id or job.kind!='EXPIRY_H24' or job.status not in ('SENT','DELIVERED'):
        raise HTTPException(403,'Reminder tidak dimiliki sesi ini atau belum terkirim')
    pref=session.get(NotificationPreference,actor.id)
    if not pref or not pref.operational or not pref.marketing:raise HTTPException(403,'Persetujuan interaksi promosi diperlukan')
    allowed_ids=[item[0] for item in buttons(config,job)]
    if not any(hmac.compare_digest(payload,x) for x in allowed_ids):raise HTTPException(403,'Action reminder dipalsukan')
    okay,reason=allowed(session,config,job,at)
    if not okay or at>=selfcare.stamp(job.verified_expiry):raise HTTPException(409,'Konteks reminder kedaluwarsa atau berubah')
    choice='BUY' if payload.startswith('B_') else 'NOT_NOW'
    if job.choice and job.choice!=choice:raise HTTPException(409,'Reminder sudah ditanggapi')
    duplicate=job.choice==choice
    job.choice=choice
    selfcare.audit(session,config,actor,'REMINDER_'+choice,job.id,'REPLAY' if duplicate else 'ACCEPTED')
    if duplicate:
        session.commit()
        return 'Pilihan '+choice+' sudah dicatat; belum membuat order melalui tombol. State pembelian tidak diubah.'
    if choice=='NOT_NOW':actor.state='MENU';session.commit();return 'Tidak Sekarang dicatat. Tidak ada order baru; preferensi notifikasi tidak diubah.'
    actor.state='PACKAGE';session.commit()
    return 'Beli voucher BARU (bukan renewal). Pilih paket dan konfirmasi; tombol ini belum membuat order.\n'+bot.catalog()


def projection(session,config,job,customer=False):
    result=dict(id=str(job.id),kind=job.kind,status=job.status,scheduled_at=selfcare.stamp(job.scheduled_at),
        voucher_id=str(job.voucher_id) if job.voucher_id else None,verified_expiry=job.verified_expiry,
        attempts=job.attempts,sent_at=job.sent_at,delivered_at=job.delivered_at,failure=job.failure,choice=job.choice,
        mode='MOCK',message=bot.decrypt(config,job.body_ciphertext))
    pref=session.get(NotificationPreference,job.conversation_id) if job.conversation_id else None
    result['actions']=[{'id':identifier,'label':label} for identifier,label in buttons(config,job)] if customer and job.kind=='EXPIRY_H24' and pref and pref.operational and pref.marketing and job.status in ('SENT','DELIVERED') and job.choice is None else []
    return result


def render(package,expiry,marketing):
    message=f'SIMULASI BiConnect: voucher {package} akan kedaluwarsa pada {selfcare.wib(expiry)}. '
    if marketing:
        return message+'Beli voucher baru sebagai kode cadangan atau pilih Tidak Sekarang. Voucher baru terpisah dan tidak langsung aktif setelah pembayaran; aktivasi mengikuti bukti penggunaan.'
    return message+'Pengingat operasional tanpa promosi.'
