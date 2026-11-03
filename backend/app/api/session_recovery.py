"""Recovery endpoints within existing bot/voucher ownership boundary."""
from typing import Literal
import uuid
from fastapi import APIRouter,Depends,Header,HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import Field
from app.api.bot import operator,conversation,Strict
from app.db.session import get_session
from app.services import bot
from app.services import session_recovery as service
from app.integrations.session_recovery import SessionRecoveryMock

router=APIRouter()

def require_recovery(config=Depends(operator)):
    if not config.session_recovery_mock_enabled or config.ruijie_mode!='mock' or config.ruijie_production_enabled:
        raise HTTPException(503,'Session recovery mock belum diaktifkan; production tetap diblokir')
    return config

def get_recovery_adapter():return SessionRecoveryMock()

class MockScenario(Strict):
    scenario:Literal['STUCK','ACTIVE_TRAFFIC','BOUND_OFFLINE','UNKNOWN_TRAFFIC','IDENTITY_UNCERTAIN','EXPIRED','DEPLETED','DISABLED']

class RecoveryAction(Strict):
    request_key:str=Field(min_length=1,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')
    expected_revision:int=Field(ge=1)
    expected_session_id:str=Field(min_length=1,max_length=64,pattern=r'^sim-[a-f0-9]{32}$')
    confirm:Literal[True]

@router.get('/sessions/{session_id}/recovery/vouchers')
def owned(session_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(require_recovery),session=Depends(get_session)):
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        return {'mode':'MOCK','items':service.owned_vouchers(session,actor),'checklist':service.checklist()}

@router.get('/sessions/{session_id}/vouchers/{voucher_id}/recovery')
def inspect_session(session_id:uuid.UUID,voucher_id:uuid.UUID,x_bot_session:str=Header(default=''),config=Depends(require_recovery),session=Depends(get_session),adapter=Depends(get_recovery_adapter)):
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        return service.inspect_session(session,actor,voucher_id,adapter)

@router.post('/sessions/{session_id}/vouchers/{voucher_id}/recovery/mock-scenario')
def scenario(session_id:uuid.UUID,voucher_id:uuid.UUID,payload:MockScenario,x_bot_session:str=Header(default=''),config=Depends(require_recovery),session=Depends(get_session)):
    with bot.serialize(session):
        actor=conversation(session,session_id,x_bot_session)
        state=service.seed(session,actor,voucher_id,payload.scenario)
        return {'mode':'MOCK','revision':state.revision,'warning':'Fixture sekali saja. Bukan pembacaan perangkat Ruijie.'}

def action_request(action,session_id,voucher_id,payload,token,session,adapter):
    with bot.serialize(session):
        actor=conversation(session,session_id,token)
        receipt,status=service.recover(session,actor,voucher_id,action,payload.model_dump(),adapter)
        headers={'Retry-After':str(receipt['retry_after_seconds'])} if status==429 else {}
        return JSONResponse(status_code=status,content=jsonable_encoder(receipt),headers=headers)

@router.post('/sessions/{session_id}/vouchers/{voucher_id}/recovery/kick-offline')
def kick(session_id:uuid.UUID,voucher_id:uuid.UUID,payload:RecoveryAction,x_bot_session:str=Header(default=''),config=Depends(require_recovery),session=Depends(get_session),adapter=Depends(get_recovery_adapter)):
    return action_request('KICK',session_id,voucher_id,payload,x_bot_session,session,adapter)

@router.post('/sessions/{session_id}/vouchers/{voucher_id}/recovery/unbind-mac')
def unbind(session_id:uuid.UUID,voucher_id:uuid.UUID,payload:RecoveryAction,x_bot_session:str=Header(default=''),config=Depends(require_recovery),session=Depends(get_session),adapter=Depends(get_recovery_adapter)):
    return action_request('UNBIND',session_id,voucher_id,payload,x_bot_session,session,adapter)
