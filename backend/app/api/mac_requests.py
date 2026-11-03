"""Local-only human review, isolated from production Ruijie capabilities."""
import hmac
import uuid
from typing import Literal
from datetime import datetime
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, func
from app.api.bot import Strict, conversation
from app.api.session_recovery import require_recovery, get_recovery_adapter
from app.core.admin_auth import require_admin
from app.db.session import get_session
from app.db.models import BotOutbox
from app.services import bot, mac_requests as service
from app.domain.admin_contracts import DatabaseRecord, DatabasePage


class MacRequest(DatabaseRecord):
    id: uuid.UUID
    voucher_id: uuid.UUID
    customer_id: uuid.UUID
    created_at: datetime
    mode: Literal['MOCK'] = 'MOCK'
    status: Literal['REQUESTED', 'APPROVED', 'REJECTED', 'MOCK_COMPLETED', 'MANUAL_ACTION_REQUIRED']
    reason: Literal['MAC_STILL_BOUND', 'CHANGE_DEVICE', 'DEVICE_HELP']
    snapshot: dict | None
    current_snapshot: dict | None
    decision: dict | None
    result: str | None
    accounting_preserved: bool | None


class MacPage(DatabasePage[MacRequest]):
    mode: Literal['MOCK'] = 'MOCK'


class MacMine(DatabaseRecord):
    mode: Literal['MOCK'] = 'MOCK'
    items: list[MacRequest]

router = APIRouter()
admin_router = APIRouter(dependencies=[Depends(require_admin)])


class Submission(Strict):
    request_key: str = Field(min_length=1, max_length=80, pattern=r'^[a-zA-Z0-9_-]+$')
    reason: Literal['MAC_STILL_BOUND', 'CHANGE_DEVICE', 'DEVICE_HELP']


class Decision(Strict):
    decision: Literal['APPROVED', 'REJECTED']
    note: str = Field(min_length=5, max_length=200, pattern=r'^[a-zA-Z0-9 .,()_-]+$')
    confirmed: Literal[True]


def mock_admin(request: Request):
    config = request.app.state.settings
    if (config.environment not in ('test', 'development') or not config.session_recovery_mock_enabled
            or config.ruijie_mode != 'mock' or config.ruijie_production_enabled):
        raise HTTPException(503, 'MOCK saja; tindakan Ruijie nyata MANUAL_ACTION_REQUIRED')
    return config


@router.post('/sessions/{session_id}/vouchers/{voucher_id}/mac-requests', response_model=MacRequest)
def submit(session_id: uuid.UUID, voucher_id: uuid.UUID, payload: Submission,
           x_bot_session: str = Header(default=''), config=Depends(require_recovery), session=Depends(get_session)):
    with bot.serialize(session):
        actor = conversation(session, session_id, x_bot_session)
        return service.submit(session, config, actor, voucher_id, payload.request_key, payload.reason)


@router.get('/sessions/{session_id}/mac-requests', response_model=MacMine)
def mine(session_id: uuid.UUID, x_bot_session: str = Header(default=''),
         config=Depends(require_recovery), session=Depends(get_session)):
    with bot.serialize(session):
        actor = conversation(session, session_id, x_bot_session)
        rows = session.scalars(select(BotOutbox).where(BotOutbox.kind == 'MAC_REQUEST',
            BotOutbox.conversation_id == actor.id).order_by(BotOutbox.created_at.desc()).limit(30)).all()
        return {'mode': 'MOCK', 'source': 'DATABASE', 'items': [service.view(session, config, row) for row in rows]}


@admin_router.get('/mac-requests', response_model=MacPage)
def listing(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
            config=Depends(mock_admin), session=Depends(get_session)):
    with bot.serialize(session):
        query = select(BotOutbox).where(BotOutbox.kind == 'MAC_REQUEST')
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.scalars(query.order_by(BotOutbox.created_at.desc(), BotOutbox.id)
            .offset((page - 1) * page_size).limit(page_size)).all()
        return {'mode': 'MOCK', 'source': 'DATABASE', 'items': [service.view(session, config, row) for row in rows],
                'total': total, 'page': page, 'page_size': page_size}


@admin_router.post('/mac-requests/{request_id}/decision', response_model=MacRequest)
def review(request_id: uuid.UUID, payload: Decision, x_simulator_key: str = Header(default=''),
           config=Depends(mock_admin), session=Depends(get_session), adapter=Depends(get_recovery_adapter)):
    if (not config.bot_simulator_key or not hmac.compare_digest(x_simulator_key.encode(),
            config.bot_simulator_key.get_secret_value().encode())):
        raise HTTPException(403, 'Konfirmasi operator MOCK diperlukan')
    with bot.serialize(session):
        row = session.get(BotOutbox, request_id)
        if not row or row.kind != 'MAC_REQUEST': raise HTTPException(404, 'Permohonan tidak ditemukan')
        return service.review(session, config, row, payload.decision, payload.note, adapter)
