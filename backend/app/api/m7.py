"""M7 authenticated local fixtures, self-service and fake scheduler controls."""
from datetime import datetime
from typing import Literal
import uuid
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Request
from pydantic import Field,field_validator
from sqlalchemy import select
from app.api.bot import operator,conversation,Strict
from app.api.meta_fake import get_cloud_adapter
from app.core.admin_auth import require_admin
from app.db.session import get_session
from app.db.models import NotificationJob,BotOutbox
from app.domain.m7 import Usage,NetworkSnapshot
from app.services import bot,self_service as service,notifications,network_intelligence as network,voucher_purchase

router=APIRouter()
admin_router=APIRouter(dependencies=[Depends(require_admin)])
class Consent(Strict):operational:bool;marketing:bool
class Activation(Strict):
    activated_at:datetime=Field(strict=False)
    event_id:str=Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')
    @field_validator('activated_at')
    @classmethod
    def aware(cls,value):
        if value.tzinfo is None:raise ValueError('Offset required')
        return value
class Tick(Strict):template_available:bool=True
class Action(Strict):action_id:str=Field(min_length=1,max_length=80)
class Receipt(Strict):status:Literal['delivered','failed','sent','read']
class AdminCommand(Strict):command:str=Field(min_length=1,max_length=40);confirmed:Literal[True]

@router.get('/sessions/{session_id}/vouchers')
def owned(session_id:uuid.UUID,page:int=Query(1,ge=1),x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    actor=conversation(session,session_id,x_bot_session)
    return service.owned_vouchers(session,config,actor,page)

@router.get('/sessions/{session_id}/vouchers/{voucher_id}/usage')
def usage(session_id:uuid.UUID,voucher_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    return service.usage(session,config,conversation(session,session_id,x_bot_session),voucher_id)

@router.post('/sessions/{session_id}/vouchers/{voucher_id}/mock-activation')
def activate(session_id:uuid.UUID,voucher_id:uuid.UUID,payload:Activation,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):return service.activate(session,config,conversation(session,session_id,x_bot_session),voucher_id,payload.activated_at,payload.event_id)

@router.post('/sessions/{session_id}/mock-usage')
def inject(session_id:uuid.UUID,payload:Usage,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):return service.save_usage(session,config,conversation(session,session_id,x_bot_session),payload)

@router.get('/sessions/{session_id}/notification-preferences')
def preference(session_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    return service.preferences(session,config,conversation(session,session_id,x_bot_session))

@router.post('/sessions/{session_id}/notification-preferences')
def consent(session_id:uuid.UUID,payload:Consent,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):return service.preferences(session,config,conversation(session,session_id,x_bot_session),payload.operational,payload.marketing)

@router.get('/sessions/{session_id}/notifications')
def jobs(session_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    actor=conversation(session,session_id,x_bot_session)
    rows=session.scalars(select(NotificationJob).where(NotificationJob.conversation_id==actor.id).order_by(NotificationJob.created_at.desc()).limit(50)).all()
    return {'mode':'MOCK','items':[notifications.projection(session,config,j,True) for j in rows]}

@router.post('/sessions/{session_id}/notifications/action')
def choose(session_id:uuid.UUID,payload:Action,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):return {'mode':'MOCK','reply':notifications.choose(session,config,conversation(session,session_id,x_bot_session),payload.action_id)}

@router.post('/sessions/{session_id}/notifications/{job_id}/mock-status')
def status(session_id:uuid.UUID,job_id:uuid.UUID,payload:Receipt,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session);job=session.get(NotificationJob,job_id)
        if not job or job.conversation_id!=actor.id:raise HTTPException(404,'Notifikasi tidak ditemukan')
        if payload.status in ('read','delivered') and job.status in ('SENT','DELIVERED'):
            from app.db.models import now
            job.status='DELIVERED';job.delivered_at=now()
        elif payload.status=='failed' and job.status=='SENT':job.status='FAILED';job.failure='MOCK_DELIVERY_FAILED'
        session.commit();return notifications.projection(session,config,job,True)

@router.post('/mock-scheduler/tick')
def tick(payload:Tick,config=Depends(operator),session=Depends(get_session),adapter=Depends(get_cloud_adapter)):
    with bot.serialize(session):return notifications.tick(session,config,adapter,template_available=payload.template_available)

@admin_router.get('/m7/overview')
def overview(request:Request,page:int=Query(1,ge=1),session=Depends(get_session)):
    config=request.app.state.settings;voucher_purchase.ensure_mock(config)
    rows=session.scalars(select(NotificationJob).order_by(NotificationJob.created_at.desc()).offset((page-1)*20).limit(20)).all()
    audits=session.scalars(select(BotOutbox).where(BotOutbox.kind=='M7_AUDIT').order_by(BotOutbox.created_at.desc()).limit(20)).all()
    import json
    return {'mode':'MOCK','network':network.overview(session,config),'page':page,
        'notifications':[notifications.projection(session,config,j) for j in rows],
        'audit':[dict(created_at=r.created_at,**json.loads(bot.decrypt(config,r.body_ciphertext))) for r in audits]}

@admin_router.post('/m7/network/mock-snapshot')
def save(payload:NetworkSnapshot,request:Request,session=Depends(get_session)):
    with bot.serialize(session):return network.save(session,request.app.state.settings,payload)

@admin_router.post('/m7/commands')
def command(payload:AdminCommand,request:Request,session=Depends(get_session)):
    with bot.serialize(session):
        config=request.app.state.settings;voucher_purchase.ensure_mock(config)
        return network.command(session,config,payload.command)

@admin_router.post('/m7/mock-scheduler/tick')
def admin_tick(payload:Tick,request:Request,session=Depends(get_session),adapter=Depends(get_cloud_adapter)):
    config=request.app.state.settings;voucher_purchase.ensure_mock(config)
    with bot.serialize(session):
        from app.db.models import now
        network.operational_alerts(session,config,now())
        return notifications.tick(session,config,adapter,template_available=payload.template_available)

@admin_router.post('/m7/meta/fake-webhook')
async def admin_webhook(request:Request,session=Depends(get_session),adapter=Depends(get_cloud_adapter)):
    import hashlib,hmac,json
    from app.api.doku import bounded_body
    from app.db.models import MetaInbox
    from app.integrations.whatsapp import valid_meta_signature
    config=request.app.state.settings;voucher_purchase.ensure_mock(config)
    if not config.meta_webhook_test_enabled or not config.meta_app_secret:raise HTTPException(503,'Meta admin test nonaktif')
    body=await bounded_body(request)
    if not valid_meta_signature(body,request.headers.get('X-Hub-Signature-256',''),config.meta_app_secret.get_secret_value()):raise HTTPException(403,'Signature tidak valid')
    try:
        payload=__import__('json').loads(body)
        if payload['object']!='whatsapp_business_account' or len(payload['entry'])!=1:raise ValueError()
        change=payload['entry'][0]['changes']
        if len(change)!=1 or change[0]['field']!='messages':raise ValueError()
        value=change[0]['value']
        if value['metadata']['phone_number_id']!='offline-phone' or len(value['messages'])!=1:raise ValueError()
        msg=value['messages'][0]
        if msg['from']!='test-admin' or not isinstance(msg['id'],str) or not 1<=len(msg['id'])<=100:raise ValueError()
        name=msg['text']['body'] if msg['type']=='text' else msg['interactive']['button_reply']['id']
        if name not in network.COMMANDS:raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError):raise HTTPException(400,'Payload admin fake tidak valid atau mutasi diblokir') from None
    with bot.serialize(session):
        key='m7admin:'+hashlib.sha256(msg['id'].encode()).hexdigest()
        fingerprint=hmac.new(config.meta_app_secret.get_secret_value().encode(),body,hashlib.sha256).hexdigest()
        row=session.scalar(select(MetaInbox).where(MetaInbox.message_id==key))
        if row:
            if row.fingerprint!=fingerprint:raise HTTPException(409,'Message ID berkonflik')
            if row.status=='MOCK_PROCESSED':return {'mode':'MOCK','duplicate':True,'real_outbound_enabled':False}
            raise HTTPException(409,'Eksekusi sebelumnya ambigu; perlu pemeriksaan, tidak resend otomatis')
        row=MetaInbox(message_id=key,fingerprint=fingerprint,status='MOCK_SENDING');session.add(row);session.commit()
        result=network.command(session,config,name)
        try:adapter.send('test-admin',result['message'])
        except Exception:raise HTTPException(503,'Pengiriman admin MOCK gagal; tidak ada resend otomatis') from None
        row.status='MOCK_PROCESSED';session.commit()
        return {'mode':'MOCK','duplicate':False,'real_outbound_enabled':False,'message':result['message']}
