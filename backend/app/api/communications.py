"""Authenticated read-only local communications visibility; no secret projections."""
from datetime import datetime, timezone
import uuid
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import select, func
from app.core.admin_auth import require_admin
from app.db.models import BotConversation, BotOwnership
from app.db.session import get_session
from app.domain.admin_contracts import DatabaseRecord

router = APIRouter(dependencies=[Depends(require_admin)])


class Connection(BaseModel):
    source: Literal['DATABASE', 'MOCK', 'BAILEYS']
    mode: Literal['DISABLED', 'MOCK', 'TEST']
    state: str
    checked_at: datetime
    real_whatsapp_verified: Literal[False] = False
    live_commerce: Literal[False] = False
    queue: list[dict[str, str | int]]


@router.get('/whatsapp-status', response_model=Connection)
def connection(request: Request):
    config = request.app.state.settings
    result = {'source': 'DATABASE', 'mode': 'DISABLED', 'state': 'DISABLED', 'checked_at': datetime.now(timezone.utc), 'queue': []}
    key = getattr(request.app.state, 'bridge_ui_key', None)
    if not config.bridge_enabled or not key: return result
    try:
        port = getattr(request.app.state, 'bridge_port', 8787)
        if type(port) is not int or not 1024 <= port <= 65535: raise ValueError()
        with httpx.Client(timeout=1, trust_env=False, follow_redirects=False) as client:
            response = client.get(f'http://127.0.0.1:{port}/status', headers={'Authorization': 'Bearer ' + key})
        response.raise_for_status(); data = response.json()
        if data['mode'] not in ('MOCK', 'TEST') or data['state'] not in ('MOCK_READY', 'DISCONNECTED', 'CONNECTING', 'PAIRING_REQUIRED', 'PAIRING_CODE_UNAVAILABLE', 'CONNECTED', 'LOGGED_OUT', 'BUDGET_EXHAUSTED', 'STOPPED'): raise ValueError()
        queue = []
        for item in data['outbox']:
            if item['status'] not in ('QUEUED', 'SENDING', 'UNKNOWN', 'FAILED', 'SENT', 'DELIVERED', 'READ', 'MOCK_DELIVERED') or type(item['count']) is not int or item['count'] < 0: raise ValueError()
            queue.append({'status': item['status'], 'count': item['count']})
        return {**result, 'source': 'MOCK' if data['mode'] == 'MOCK' else 'BAILEYS', 'mode': data['mode'], 'state': data['state'], 'queue': queue}
    except Exception:
        return {**result, 'state': 'UNAVAILABLE'}


class Customer(BaseModel):
    id: uuid.UUID
    created_at: datetime
    owned_vouchers: int
    mode: Literal['MOCK'] = 'MOCK'


class Customers(DatabaseRecord):
    source: Literal['DATABASE'] = 'DATABASE'
    mode: Literal['MOCK'] = 'MOCK'
    total: int
    page: int
    items: list[Customer]


@router.get('/customers', response_model=Customers)
def customers(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50), session=Depends(get_session)):
    query = select(BotConversation).where(BotConversation.purchase_flow == 'VOUCHER')
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.scalars(query.order_by(BotConversation.created_at.desc(), BotConversation.id).offset((page-1)*page_size).limit(page_size)).all()
    return {'total': total, 'page': page, 'items': [{'id': row.id, 'created_at': row.created_at,
        'owned_vouchers': session.scalar(select(func.count()).select_from(BotOwnership).where(BotOwnership.conversation_id == row.id))} for row in rows]}
