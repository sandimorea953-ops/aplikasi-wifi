"""MOCK approval workflow using the existing encrypted, durable bot outbox.

MAC_REQUEST and MAC_DECISION records are append-only at this service boundary.
The existing schema-wide bot lock also spans recovery's intermediate commits.
No new schema or account mutation is required.
"""
import hashlib
import json
import uuid
from fastapi import HTTPException
from sqlalchemy import select, func
from app.db.models import BotConversation, BotOutbox, VoucherSessionMock
from app.services import bot, session_recovery as recovery


def document(config, row):
    return json.loads(bot.decrypt(config, row.body_ciphertext))


def decision(session, request_id):
    return session.scalar(select(BotOutbox).where(BotOutbox.kind == 'MAC_DECISION', BotOutbox.reference == str(request_id)))


def execution_key(config, row):
    # Never let a customer pre-populate the admin receipt namespace using a
    # predictable request ID through the existing self-service recovery API.
    return 'admin-mac-' + bot.digest(config, 'admin-mac-review:' + str(row.id))


def view(session, config, row):
    data = document(config, row)
    result = decision(session, row.id)
    reviewed = document(config, result) if result else None
    current = session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id == uuid.UUID(data['voucher_id'])))
    receipt = session.scalar(select(recovery.SessionRecoveryRequest).where(
        recovery.SessionRecoveryRequest.request_key == execution_key(config, row))) if result else None
    status = ('MOCK_COMPLETED' if receipt and receipt.http_status == 200 else
              'MANUAL_ACTION_REQUIRED' if receipt else reviewed['decision'] if reviewed else 'REQUESTED')
    if status == 'APPROVED':
        if not current or not data['snapshot'] or current.revision != data['snapshot']['revision']:
            status = 'MANUAL_ACTION_REQUIRED'
    return {'id': row.id, 'voucher_id': data['voucher_id'], 'customer_id': row.conversation_id,
            'created_at': row.created_at, 'mode': 'MOCK', 'source': 'DATABASE', 'status': status,
            'reason': data['reason'], 'snapshot': data['snapshot'], 'current_snapshot': snapshot(current),
            'decision': reviewed, 'result': receipt.result if receipt else None,
            'accounting_preserved': True if receipt and receipt.http_status == 200 else None}


def snapshot(state):
    # Deliberately no raw MAC, session token, voucher code or customer identity.
    return None if not state else {'online': state.online, 'mac_bound': state.bound_mac is not None,
        'traffic_state': state.traffic_state, 'revision': state.revision,
        'quota_total_bytes': state.quota_total_bytes, 'quota_used_bytes': state.quota_used_bytes,
        'activated_at': recovery.utc(state.activated_at).isoformat(), 'expires_at': recovery.utc(state.expires_at).isoformat()}


def submit(session, config, actor, voucher_id, request_key, reason):
    recovery.authorized(session, actor, voucher_id, 'MAC_REQUEST')
    reference = hashlib.sha256((str(actor.id) + ':' + request_key).encode()).hexdigest()
    previous = session.scalar(select(BotOutbox).where(BotOutbox.kind == 'MAC_REQUEST', BotOutbox.reference == reference))
    if previous:
        data = document(config, previous)
        if data['voucher_id'] != str(voucher_id) or data['reason'] != reason:
            raise HTTPException(409, 'Idempotency key berkonflik')
        return view(session, config, previous)
    recent = session.scalar(select(func.count()).select_from(BotOutbox).where(
        BotOutbox.kind == 'MAC_REQUEST', BotOutbox.conversation_id == actor.id,
        BotOutbox.created_at >= recovery.clock() - recovery.timedelta(hours=24)))
    if recent >= 3:
        raise HTTPException(429, 'Maksimum tiga permohonan per 24 jam')
    state = session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id == voucher_id))
    data = {'voucher_id': str(voucher_id), 'reason': reason, 'snapshot': snapshot(state)}
    row = BotOutbox(conversation_id=actor.id, kind='MAC_REQUEST', reference=reference,
        body_ciphertext=bot.encrypt(config, json.dumps(data)), status='REQUESTED')
    session.add(row); session.commit()
    return view(session, config, row)


def review(session, config, row, action, note, adapter):
    previous = decision(session, row.id)
    if previous:
        data = document(config, previous)
        if data['decision'] != action or data['note'] != note:
            raise HTTPException(409, 'Keputusan sudah tercatat; tidak dapat ditimpa')
    else:
        data = {'decision': action, 'note': note, 'actor': config.admin_username,
                'at': recovery.clock().isoformat()}
        session.add(BotOutbox(conversation_id=row.conversation_id, kind='MAC_DECISION',
            reference=str(row.id), body_ciphertext=bot.encrypt(config, json.dumps(data)), status=action))
        # Persist intent BEFORE executing. Crash retries reuse recovery's stable key.
        session.commit()
    if action == 'APPROVED':
        payload = document(config, row)
        actor = session.get(BotConversation, row.conversation_id)
        voucher_id = uuid.UUID(payload['voucher_id'])
        recovery.authorized(session, actor, voucher_id, 'MAC_REVIEW')
        state = session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id == voucher_id))
        original = payload['snapshot']
        receipt = session.scalar(select(recovery.SessionRecoveryRequest).where(
            recovery.SessionRecoveryRequest.request_key == execution_key(config, row)))
        if receipt is None and (not state or not original or state.revision != original['revision']):
            # Unknown/stale telemetry needs new customer request, never an automatic kick.
            return {**view(session, config, row), 'status': 'MANUAL_ACTION_REQUIRED'}
        if not receipt:
            recovery.recover(session, actor, voucher_id, 'UNBIND', {
                'request_key': execution_key(config, row), 'expected_revision': original['revision'],
                'expected_session_id': state.session_id, 'confirm': True}, adapter)
    return view(session, config, row)
