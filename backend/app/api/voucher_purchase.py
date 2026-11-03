"""Voucher-first entry point; legacy sessions kept only for compatibility."""
import hashlib
import secrets
import uuid
from fastapi import APIRouter,Depends,Header,HTTPException
from pydantic import Field
from app.api.bot import operator,conversation,Strict,Start
from app.api.ruijie_mock import get_voucher_adapter
from app.db.models import BotConversation
from app.db.session import get_session
from app.services import bot
from app.services import voucher_purchase as service

router=APIRouter()

class StockRequest(Strict):
    package_code:str=Field(min_length=1,max_length=32)
    quantity:int=Field(ge=1,le=10)
    request_key:str=Field(min_length=1,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
class VoucherProof(Strict):
    voucher_id:uuid.UUID=Field(strict=False)
    key:str=Field(min_length=1,max_length=128,pattern=r'^[A-Za-z0-9_-]+$')

@router.post('/voucher-sessions')
def start(payload:Start,config=Depends(operator),session=Depends(get_session)):
    service.ensure_mock(config)
    token=secrets.token_urlsafe(32)
    row=BotConversation(purchase_flow='VOUCHER',token_hash=hashlib.sha256(token.encode()).hexdigest(),label=payload.label)
    session.add(row);session.commit()
    return {'id':row.id,'token':token,'simulation':True,'flow':'VOUCHER'}

@router.get('/inventory')
def inventory(config=Depends(operator),session=Depends(get_session)):
    service.ensure_mock(config)
    return service.inventory_summary(session)

@router.post('/inventory/mock-stock')
def stock(payload:StockRequest,config=Depends(operator),session=Depends(get_session),adapter=Depends(get_voucher_adapter)):
    with bot.serialize(session):
        return service.seed_stock(session,config,payload.package_code,payload.quantity,payload.request_key,adapter)

@router.post('/sessions/{session_id}/claim-voucher')
def claim(session_id:uuid.UUID,payload:VoucherProof,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    service.ensure_mock(config)
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        return service.claim(session,config,actor,payload.voucher_id,payload.key)

@router.get('/sessions/{session_id}/vouchers/{voucher_id}/ownership-key')
def proof(session_id:uuid.UUID,voucher_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    service.ensure_mock(config)
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        voucher,bridge=service.owned_target(session,actor,voucher_id,creator_only=True)
        return {'mode':'MOCK','voucher_id':voucher.id,'ownership_key':service.proof_key(session,config,voucher,bridge),
            'warning':'Kunci kepemilikan voucher privat, bukan kode hotspot. Jangan kirim ke chat.'}

@router.get('/sessions/{session_id}/vouchers/{voucher_id}/mock-code')
def code(session_id:uuid.UUID,voucher_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    service.ensure_mock(config)
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        return service.reveal_code(session,config,actor,voucher_id)
