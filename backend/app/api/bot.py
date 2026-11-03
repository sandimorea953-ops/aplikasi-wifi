"""Local simulator API: separate operator and conversation capabilities."""
import hashlib
import hmac
import json
import secrets
import time
from typing import Literal
import uuid
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from app.db.session import get_session
from app.db.models import BotConversation, BotAccount, BotOwnership, BotOrder, BotRenewal, MetaInbox, BotOutbox, MockHotspotVoucher, MockProvisioningRequest
from app.domain.packages import PACKAGES
from app.services import bot
from app.services.doku import mock_payment, process_mock_notification
from app.api.doku import MockNotification, bounded_body
from app.integrations.doku.mock import mock_signature, verify_mock
from app.api.ruijie_mock import get_voucher_adapter, get_mock_recipient
from app.integrations.whatsapp import MockTransport, valid_meta_signature
from app.services.payments import PaymentProblem

router=APIRouter()

def require_local(request: Request):
    config=request.app.state.settings
    if config.environment not in ('development','test') or (config.environment=='development' and request.client and request.client.host not in ('127.0.0.1','::1')):
        raise HTTPException(403,'Simulator hanya lokal')
    return config

def operator(request: Request, authorization: str=Header(default=''),config=Depends(require_local)):
    if not config.bot_simulator_enabled or not config.bot_simulator_key or len(config.bot_simulator_key.get_secret_value())<32:
        raise HTTPException(503,'Simulator belum dikonfigurasi')
    address=request.client.host if request.client else 'unknown'
    limiter=request.app.state.bot_auth_limiter
    if limiter.blocked(address):raise HTTPException(429,'Terlalu banyak percobaan autentikasi',headers={'Retry-After':'60'})
    valid=hmac.compare_digest(authorization.encode(),('Bearer '+config.bot_simulator_key.get_secret_value()).encode())
    limiter.record(address,valid)
    if not valid:raise HTTPException(401,'Autentikasi simulator diperlukan')
    if not config.bot_encryption_key or not config.bot_ownership_secret or len(config.bot_ownership_secret.get_secret_value())<32:
        raise HTTPException(503,'Konfigurasi keamanan simulator belum lengkap')
    try:Fernet(config.bot_encryption_key.get_secret_value().encode())
    except ValueError:raise HTTPException(503,'Konfigurasi enkripsi belum valid') from None
    if (not config.doku_mock_enabled or not config.ruijie_mock_enabled or not config.ruijie_mock_encryption_key
        or not config.doku_mock_webhook_secret or len(config.doku_mock_webhook_secret.get_secret_value())<32):
        raise HTTPException(503,'DOKU/Ruijie mock belum dikonfigurasi')
    keys=[config.bot_simulator_key,config.bot_encryption_key,config.bot_ownership_secret,config.doku_mock_webhook_secret,config.ruijie_mock_encryption_key]
    if len({key.get_secret_value() for key in keys})!=len(keys):raise HTTPException(503,'Kunci simulator harus terpisah')
    return config

def conversation(session, session_id, token):
    row=session.get(BotConversation,session_id,populate_existing=True)
    if row is None or not hmac.compare_digest(row.token_hash,hashlib.sha256(token.encode()).hexdigest()):
        raise HTTPException(404,'Percakapan tidak ditemukan')
    from datetime import datetime,timezone,timedelta
    created=row.created_at.replace(tzinfo=timezone.utc) if row.created_at.tzinfo is None else row.created_at
    if datetime.now(timezone.utc)-created>timedelta(hours=24):
        raise HTTPException(401,'Sesi simulator kedaluwarsa. Mulai sesi baru dan gunakan verifikasi kepemilikan voucher untuk bantuan.')
    return row

class Strict(BaseModel):model_config=ConfigDict(extra='forbid',strict=True)
class Start(Strict):label:str=Field(min_length=1,max_length=40,pattern=r'^[a-zA-Z0-9 _-]+$')
class Message(Strict):
    message_id:str=Field(min_length=1,max_length=80,pattern=r'^[a-zA-Z0-9_-]+$')
    text:str=Field(min_length=1,max_length=512)
    @field_validator('text')
    @classmethod
    def valid_unicode(cls,value):
        try:value.encode('utf-8')
        except UnicodeError:raise ValueError('Invalid Unicode text') from None
        return value
class Verify(Strict):key:str=Field(min_length=1,max_length=128,pattern=r"^[A-Za-z0-9_-]+$")
class PaymentSimulation(Strict):
    status:Literal['SUCCESS','FAILED','EXPIRED','PENDING','CANCELLED']
    event_id:str=Field(min_length=1,max_length=128,pattern=r'^[a-zA-Z0-9_-]+$')
class Exhaustion(Strict):
    simulation_exhausted:Literal[True]
    event_id:str=Field(min_length=1,max_length=80,pattern=r'^[a-zA-Z0-9_-]+$')

def get_transport():return MockTransport()

@router.get('/packages',dependencies=[Depends(operator)])
def packages():return [p.model_dump() for p in PACKAGES]

@router.post('/sessions')
def start(payload:Start,config=Depends(operator),session=Depends(get_session)):
    bot.ensure_legacy_fixture(config)
    token=secrets.token_urlsafe(32)
    row=BotConversation(token_hash=hashlib.sha256(token.encode()).hexdigest(),label=payload.label)
    session.add(row);session.commit()
    return {'id':row.id,'token':token,'simulation':True,'greeting':bot.menu(),'flow':'LEGACY','deprecated':True}

@router.get('/sessions/{session_id}')
def read(session_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):
        row=conversation(session,session_id,x_bot_session)
        return bot.snapshot(session,config,row)

@router.post('/sessions/{session_id}/messages')
def message(session_id:uuid.UUID,payload:Message,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session),transport=Depends(get_transport)):
    with bot.serialize(session):
        row=conversation(session,session_id,x_bot_session)
        return bot.message(session,config,row,payload.message_id,payload.text,transport)

@router.post('/sessions/{session_id}/verify-ownership')
def verify_ownership(session_id:uuid.UUID,payload:Verify,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):
        row=conversation(session,session_id,x_bot_session)
        if row.purchase_flow=='VOUCHER':raise HTTPException(409,'Gunakan verifikasi berdasarkan ID voucher, bukan username')
        bot.ensure_legacy_fixture(config)
        if row.verify_failures>=5:raise HTTPException(429,'Batas verifikasi tercapai; gunakan handoff admin')
        account=bot.account_for(session,row.username)
        if row.state!='VERIFY' or not account:raise HTTPException(409,'Tidak ada akun yang menunggu verifikasi')
        if not hmac.compare_digest(payload.key.encode(),bot.ownership_key(config,account).encode()):
            row.verify_failures+=1;session.commit();raise HTTPException(403,'Bukti kepemilikan tidak valid')
        if not bot.owns(session,row,account):session.add(BotOwnership(conversation_id=row.id,account_id=account.id))
        row.state='CONFIRM';row.verify_failures=0;session.commit()
        return {'simulation':True,'reply':'Kepemilikan MOCK terverifikasi. Ketik konfirmasi untuk perpanjangan paket pilihan; paket baru akan diantrikan tanpa menimpa paket lama.'}

@router.get('/sessions/{session_id}/ownership-key')
def read_ownership_key(session_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):
        row=conversation(session,session_id,x_bot_session);binding=bot.latest(session,row)
        if not binding:raise HTTPException(404,'Akun belum tersedia')
        if row.purchase_flow=='VOUCHER':raise HTTPException(409,'Gunakan kunci kepemilikan voucher')
        bot.ensure_legacy_fixture(config)
        account=session.get(BotAccount,binding.account_id)
        if account.creator_id!=row.id or not account.active or not bot.owns(session,row,account):raise HTTPException(403,'Pengungkapan hanya untuk percakapan pembuat akun yang terverifikasi')
        return {'simulation':True,'username':account.username,'ownership_key':bot.ownership_key(config,account),
            'warning':'Kunci kepemilikan MOCK sensitif. Simpan pribadi, jangan kirim melalui chat. Bukan password hotspot.'}

@router.post('/sessions/{session_id}/simulate-payment')
def simulate_payment(session_id:uuid.UUID,payload:PaymentSimulation,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):
        row=conversation(session,session_id,x_bot_session)
        if row.purchase_flow!='VOUCHER':bot.ensure_legacy_fixture(config)
        from app.services.voucher_purchase import latest as latest_purchase
        binding=latest_purchase(session,row) if row.purchase_flow=='VOUCHER' else bot.latest(session,row)
        if not binding:raise HTTPException(404,'Order belum ada')
        payment=mock_payment(session,binding.order_id)
        if not payment:raise HTTPException(409,'Intent belum tersedia')
        body=json.dumps({'simulation':True,'event_id':payload.event_id,'order_id':str(binding.order_id),
            'reference':payment.merchant_order_id,'amount_idr':payment.amount_idr,'currency':'IDR','status':payload.status},separators=(',',':')).encode()
        stamp=str(int(time.time()));signature=mock_signature(body,stamp,config.doku_mock_webhook_secret)
        if not verify_mock(body,stamp,signature,config.doku_mock_webhook_secret):raise HTTPException(403,'Autentikasi notifikasi gagal')
        try:duplicate=process_mock_notification(session,MockNotification.model_validate_json(body))
        except PaymentProblem as error:raise HTTPException(error.status_code,error.detail) from None
        new_stage={'SUCCESS':'PAYMENT_VERIFIED','FAILED':'PAYMENT_FAILED','EXPIRED':'PAYMENT_EXPIRED','PENDING':'PENDING_PAYMENT','CANCELLED':'PAYMENT_CANCELLED'}[payload.status]
        if payload.status!='SUCCESS' or binding.stage in ('ORDER_CREATED','PENDING_PAYMENT','PAYMENT_VERIFIED'):
            binding.stage=new_stage
        # Duplicate SUCCESS must not regress provisioning/delivery stage.
        if duplicate:session.rollback()
        else:session.commit()
        return {'simulation':True,'duplicate':duplicate,'status':payload.status}

@router.post('/sessions/{session_id}/process')
def process(session_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session),adapter=Depends(get_voucher_adapter),recipient=Depends(get_mock_recipient),transport=Depends(get_transport)):
    with bot.serialize(session):
        row=conversation(session,session_id,x_bot_session)
        return {'simulation':True,'reply':bot.process_voucher(session,config,row,adapter,recipient,transport)}

@router.post('/sessions/{session_id}/mock-exhaustion')
def mock_exhaustion(session_id:uuid.UUID,payload:Exhaustion,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session),adapter=Depends(get_voucher_adapter),recipient=Depends(get_mock_recipient),transport=Depends(get_transport)):
    with bot.serialize(session):
        row=conversation(session,session_id,x_bot_session);binding=bot.latest(session,row)
        if row.purchase_flow=='VOUCHER':raise HTTPException(409,'Pembelian voucher tidak menggunakan perpanjangan akun')
        bot.ensure_legacy_fixture(config)
        if not binding:raise HTTPException(404,'Akun belum ada')
        account=session.get(BotAccount,binding.account_id)
        if not bot.owns(session,row,account):raise HTTPException(403,'Kepemilikan diperlukan')
        evidence=session.scalar(select(BotOutbox).where(BotOutbox.kind=='EXHAUSTION',BotOutbox.reference==payload.event_id))
        if evidence:
            if evidence.conversation_id!=row.id:raise HTTPException(409,'Event ID berkonflik')
            data=json.loads(bot.decrypt(config,evidence.body_ciphertext))
            if data['account_id']!=str(account.id):raise HTTPException(409,'Event ID berkonflik')
            renewal=session.get(BotRenewal,uuid.UUID(data['renewal_id'])) if data['renewal_id'] else None
            if evidence.status=='MOCK_DELIVERED':return {'simulation':True,'status':'ACTIVATED_MOCK' if renewal else 'NO_QUEUED_RENEWAL','duplicate':True}
        else:
            renewal=session.scalar(select(BotRenewal).where(BotRenewal.account_id==account.id,BotRenewal.status=='WAITING_MOCK').order_by(BotRenewal.created_at,BotRenewal.id).limit(1))
            evidence=bot.add_outbox(session,config,row,'EXHAUSTION',payload.event_id,json.dumps({'account_id':str(account.id),'renewal_id':str(renewal.id) if renewal else None}))
            if not renewal:evidence.status='MOCK_DELIVERED'
            session.commit()
        if not renewal:return {'simulation':True,'status':'NO_QUEUED_RENEWAL'}
        # Explicit mock evidence only. No old voucher, quota, or duration is overwritten.
        # Mark logical mock exhaustion only after references have been validated below.
        queued=session.scalar(select(BotOrder).where(BotOrder.order_id==renewal.order_id))
        original=session.get(BotConversation,queued.conversation_id)
        initial=session.scalar(select(BotOrder).where(BotOrder.account_id==account.id,BotOrder.kind=='NEW'))
        voucher=session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==initial.order_id)) if initial else None
        job=session.scalar(select(MockProvisioningRequest).where(MockProvisioningRequest.order_id==queued.order_id))
        payment=mock_payment(session,queued.order_id)
        if not voucher or not job or not payment or payment.status!='SUCCESS':
            queued.stage='RENEWAL_FAILED';session.commit()
            raise HTTPException(409,'Referensi voucher/perpanjangan mock belum lengkap')
        # Renew the logical account; never create another username/password or overwrite the old voucher snapshot.
        renewal.voucher_id=voucher.id
        if job.status!='MOCK_COMPLETED':
            job.status='MOCK_COMPLETED';job.result_reference='MOCK-RENEWAL-'+queued.order_id.hex;job.attempts+=1
        renewal.status='ACTIVATED_MOCK';account.active=True;queued.stage='DELIVERY_PENDING'
        notice=bot.add_outbox(session,config,original,'VOUCHER',str(queued.order_id),'Perpanjangan MOCK diproses setelah bukti habis simulasi. Tidak mengubah akun atau paket Ruijie nyata.')
        session.commit()
        try:bot.run_outbox(session,notice,transport)
        except Exception:
            queued.stage='DELIVERY_FAILED';session.commit()
            raise
        queued.stage='MOCK_DELIVERED'
        evidence.status='MOCK_DELIVERED';evidence.attempts+=1;session.commit()
        return {'simulation':True,'status':renewal.status,'order_id':str(queued.order_id)}

def meta_config(config=Depends(require_local)):
    if config.meta_provider_mode != 'MOCK':
        raise HTTPException(503,'Gunakan ingress pilot terisolasi; receiver fixture tidak menerima LIVE')
    if not config.meta_webhook_test_enabled or not config.meta_verify_token:
        raise HTTPException(503,'Meta webhook nonaktif')
    if len(config.meta_verify_token.get_secret_value())<32:
        raise HTTPException(503,'Konfigurasi Meta test belum lengkap')
    return config

@router.get('/meta/webhook')
def meta_challenge(request:Request,config=Depends(meta_config)):
    query=request.query_params
    if query.get('hub.mode')!='subscribe' or not hmac.compare_digest(query.get('hub.verify_token','').encode(),config.meta_verify_token.get_secret_value().encode()):
        raise HTTPException(403,'Verifikasi webhook gagal')
    challenge=query.get('hub.challenge','')
    if not challenge or len(challenge)>256:raise HTTPException(400,'Challenge tidak valid')
    return PlainTextResponse(challenge)

@router.post('/meta/webhook')
async def meta_notification(request:Request,config=Depends(meta_config),session=Depends(get_session)):
    if not config.meta_app_secret or len(config.meta_app_secret.get_secret_value())<32:
        raise HTTPException(503,'Meta App Secret belum dikonfigurasi')
    body=await bounded_body(request)
    if not valid_meta_signature(body,request.headers.get('X-Hub-Signature-256',''),config.meta_app_secret.get_secret_value()):
        raise HTTPException(403,'Signature Meta tidak valid')
    try:
        payload=json.loads(body)
        if payload.get('object')!='whatsapp_business_account':raise ValueError()
        entries=[]
        for entry in payload.get('entry',[]):
            for change in entry.get('changes',[]):
                value=change.get('value',{})
                for msg in value.get('messages',[]):entries.append(('message:'+msg['id'],msg))
                for status in value.get('statuses',[]):entries.append(('status:'+status['id']+':'+status['status'],status))
        if len(entries)>50 or any(len(key)>200 for key,_ in entries):raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError):raise HTTPException(400,'Payload Meta tidak valid') from None
    with bot.serialize(session):
        for identifier,event in entries:
            fingerprint=hmac.new(config.meta_app_secret.get_secret_value().encode(),json.dumps(event,sort_keys=True).encode(),hashlib.sha256).hexdigest()
            existing=session.scalar(select(MetaInbox).where(MetaInbox.message_id==identifier))
            if existing and existing.fingerprint!=fingerprint:raise HTTPException(409,'Message ID berkonflik')
            if not existing:session.add(MetaInbox(message_id=identifier,fingerprint=fingerprint))
        session.commit()
    return {'accepted':True,'outbound_enabled':False,'status':'RECEIVED_DISABLED'}
