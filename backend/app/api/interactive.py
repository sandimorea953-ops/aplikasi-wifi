import uuid
from fastapi import APIRouter,Depends,Header
from pydantic import Field
from app.api.bot import operator,conversation,Strict,get_transport
from app.db.session import get_session
from app.services import bot,interactive_conversation as service
from app.domain.interactive_messages import ViewResponse

router=APIRouter()
class Open(Strict):pass
class Select(Strict):
    context_id:str=Field(min_length=32,max_length=32,pattern=r'^[a-f0-9]{32}$')
    selection_id:str=Field(min_length=1,max_length=200)
    message_id:str=Field(min_length=1,max_length=80,pattern=r'^[A-Za-z0-9_-]+$')

@router.post('/sessions/{session_id}/interactive/open',response_model=ViewResponse)
def open_menu(session_id:uuid.UUID,payload:Open,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session)):
    with bot.serialize(session):return service.open_view(session,config,conversation(session,session_id,x_bot_session))

@router.post('/sessions/{session_id}/interactive/select',response_model=ViewResponse)
def choose(session_id:uuid.UUID,payload:Select,x_bot_session:str=Header(default=''),config=Depends(operator),session=Depends(get_session),transport=Depends(get_transport)):
    with bot.serialize(session):return service.click(session,config,conversation(session,session_id,x_bot_session),payload.context_id,payload.selection_id,payload.message_id,transport)
