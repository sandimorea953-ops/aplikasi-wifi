"""M5 owned customer operations; administrator recovery is explicit and MOCK-only."""
import hmac
import uuid
from datetime import datetime
from typing import Literal
from fastapi import APIRouter,Depends,Header,HTTPException,Query,Request
from pydantic import Field
from sqlalchemy import select
from app.api.bot import operator,conversation,Strict,get_transport
from app.api.ruijie_mock import get_voucher_adapter,get_mock_recipient
from app.core.admin_auth import require_admin
from app.db.session import get_session
from app.db.models import VoucherPurchase,BotConversation,BotOutbox
from app.services import bot,voucher_purchase
from app.services import voucher_operations as service

router=APIRouter()
admin_router=APIRouter(dependencies=[Depends(require_admin)])
class Action(Strict):
    request_key:str=Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')
class AdminAction(Action):
    action:Literal['RETRY_MOCK','REDELIVER','MANUAL_ATTENTION']
    confirmed:Literal[True]
class ReadIntent(Strict):
    order_id:uuid.UUID=Field(strict=False)
    command:Literal['STATUS','INVENTORY','NETWORK_DEVICES','NETWORK_CLIENTS']
    confirmed:Literal[True]
class PurchaseView(Strict):
    mode:Literal['MOCK']
    order_id:uuid.UUID=Field(strict=False)
    created_at:datetime
    package_code:str
    amount_idr:int=Field(gt=0)
    order_status:str
    payment_status:str
    allocation_status:str
    delivery_status:Literal['DELIVERED','DELIVERY_FAILED','DELIVERY_PENDING']
    fulfillment_stage:str
    inventory_id:uuid.UUID|None=Field(strict=False)
    voucher_id:uuid.UUID|None=Field(strict=False)
    redeemed_at:None=None
    remaining_quota_mb:None=None
    expires_at:None=None
    usage_status:Literal['UNKNOWN']
class History(Strict):
    mode:Literal['MOCK']
    items:list[PurchaseView]
    total:int
    page:int
    page_size:int
class ReconciledPurchase(PurchaseView):
    issues:list[str]
    duplicate_callback_observed:Literal[True]|None
class Reconciliation(History):
    items:list[ReconciledPurchase]
    dry_run:Literal[True]

@router.get('/sessions/{session_id}/orders',response_model=History)
def history(session_id:uuid.UUID,page:int=Query(1,ge=1),page_size:int=Query(10,ge=1,le=50),
        x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    actor=conversation(session,session_id,x_bot_session)
    return service.history(session,actor,page,page_size)

@router.get('/sessions/{session_id}/orders/{order_id}',response_model=PurchaseView)
def detail(session_id:uuid.UUID,order_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    actor=conversation(session,session_id,x_bot_session)
    return service.projection(session,service.owned(session,actor,order_id))

@router.post('/sessions/{session_id}/orders/{order_id}/cancel',response_model=PurchaseView)
def cancel(session_id:uuid.UUID,order_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        return service.cancel(session,config,actor,order_id)

@router.post('/sessions/{session_id}/orders/{order_id}/redeliver')
def redeliver(session_id:uuid.UUID,order_id:uuid.UUID,payload:Action,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session),recipient=Depends(get_mock_recipient)):
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        return service.redeliver(session,config,actor,order_id,payload.request_key,recipient)

@admin_router.get('/operations',response_model=Reconciliation)
def operations(request:Request,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=50),
        stage:Literal['PENDING_PAYMENT','PAYMENT_VERIFIED','ALLOCATION_PENDING','INVENTORY_DEFERRED','ALLOCATION_FAILED','VOUCHER_ALLOCATED','DELIVERY_PENDING','DELIVERY_FAILED','MOCK_DELIVERED','PAYMENT_CANCELLED','PAYMENT_EXPIRED','PAYMENT_FAILED']|None=None,session=Depends(get_session)):
    return service.reconciliation(session,page,page_size,stage,request.app.state.settings)

@admin_router.get('/operations/events')
def events(request:Request,page:int=Query(1,ge=1),session=Depends(get_session)):
    import json
    rows=session.scalars(select(BotOutbox).where(BotOutbox.kind=='OPS_AUDIT').order_by(BotOutbox.created_at.desc()).offset((page-1)*20).limit(20)).all()
    return {'mode':'MOCK','items':[dict(id=r.id,created_at=r.created_at,**json.loads(bot.decrypt(request.app.state.settings,r.body_ciphertext))) for r in rows]}

@admin_router.post('/operations/intents')
def read_intent(payload:ReadIntent,request:Request,session=Depends(get_session)):
    # Administrator identity is server-validated by require_admin; never accepted
    # from a customer sender, phone number, payload role or account name.
    config=request.app.state.settings;voucher_purchase.ensure_mock(config)
    with bot.serialize(session):
        row=session.scalar(select(VoucherPurchase).where(VoucherPurchase.order_id==payload.order_id))
        if not row:raise HTTPException(404,'Pesanan voucher tidak ditemukan')
        actor=session.get(BotConversation,row.conversation_id)
        if payload.command=='STATUS':result=service.projection(session,row)
        elif payload.command=='INVENTORY':result=voucher_purchase.inventory_summary(session)
        else:
            from app.services.network_inventory import read_network
            result=read_network(config,'devices' if payload.command=='NETWORK_DEVICES' else 'clients')
        service.record(session,config,actor,'READ_'+payload.command,row.order_id,'AUTHENTICATED_ADMIN','READ_ONLY');session.commit()
        return {'mode':'MOCK','read_only':True,'result':result}

@admin_router.post('/operations/orders/{order_id}/actions')
def action(order_id:uuid.UUID,payload:AdminAction,request:Request,x_simulator_key:str=Header(default=''),session=Depends(get_session),adapter=Depends(get_voucher_adapter),recipient=Depends(get_mock_recipient),transport=Depends(get_transport)):
    config=request.app.state.settings
    voucher_purchase.ensure_mock(config)
    # Shared read-only Basic login alone is insufficient for operational writes.
    if not config.bot_simulator_enabled or not config.bot_simulator_key or not hmac.compare_digest(x_simulator_key.encode(),config.bot_simulator_key.get_secret_value().encode()):
        raise HTTPException(403,'Kapabilitas operator MOCK lokal diperlukan')
    with bot.serialize(session):
        row=session.scalar(select(VoucherPurchase).where(VoucherPurchase.order_id==order_id))
        if not row:raise HTTPException(404,'Pesanan voucher tidak ditemukan')
        actor=session.get(BotConversation,row.conversation_id)
        existing=session.scalar(select(BotOutbox).where(BotOutbox.kind=='ADMIN_ACTION',BotOutbox.reference==payload.request_key))
        fingerprint=str(order_id)+':'+payload.action
        if existing:
            if bot.decrypt(config,existing.body_ciphertext)!=fingerprint:raise HTTPException(409,'Request key berkonflik')
            if existing.status=='MOCK_DELIVERED':return {'mode':'MOCK','duplicate':True}
        else:
            existing=bot.add_outbox(session,config,actor,'ADMIN_ACTION',payload.request_key,fingerprint)
            service.record(session,config,actor,payload.action,order_id,'ADMIN_LOCAL_CAPABILITY','REQUESTED');session.commit()
        try:
            if payload.action=='RETRY_MOCK':
                voucher_purchase.process(session,config,actor,adapter,recipient,transport,selected=row)
            elif payload.action=='REDELIVER':service.redeliver(session,config,actor,order_id,payload.request_key,recipient,'ADMIN_LOCAL_CAPABILITY')
        except HTTPException:
            service.record(session,config,actor,payload.action,order_id,'ADMIN_LOCAL_CAPABILITY','FAILED');session.commit();raise
        existing.status='MOCK_DELIVERED'
        service.record(session,config,actor,payload.action,order_id,'ADMIN_LOCAL_CAPABILITY','COMPLETED');session.commit()
        return {'mode':'MOCK','status':'MANUAL_ATTENTION' if payload.action=='MANUAL_ATTENTION' else row.stage}
