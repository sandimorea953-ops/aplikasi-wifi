"""Bounded durable MOCK fulfillment worker, reusing the voucher-only service.

The cutoff belongs to the local launcher's persistent scope. Historical orders
outside that scope are never swept implicitly. No external adapter is accepted.
"""
import json
from datetime import datetime, timezone
from sqlalchemy import select
from app.db.models import BotConversation, BotOutbox, Order, OrderStatus, VoucherPurchase, now
from app.services import bot, voucher_purchase
from app.integrations.ruijie_mock import MockVoucherProvisioner, MockCredentialRecipient
from app.integrations.whatsapp import MockTransport


def tick(session, config, since: datetime):
    voucher_purchase.ensure_mock(config)
    if since.tzinfo is None: raise ValueError('Aware scope required')
    at = now(); completed = 0
    with bot.serialize(session):
        rows = session.scalars(select(VoucherPurchase).join(Order, Order.id == VoucherPurchase.order_id).where(
            Order.status == OrderStatus.PAID, Order.created_at >= since,
            VoucherPurchase.stage != 'MOCK_DELIVERED').order_by(VoucherPurchase.created_at).limit(20)).all()
        for purchase in rows:
            event = session.scalar(select(BotOutbox).where(BotOutbox.kind == 'FULFILL_WORK', BotOutbox.reference == str(purchase.order_id)))
            actor = session.get(BotConversation, purchase.conversation_id)
            if not event:
                event = bot.add_outbox(session, config, actor, 'FULFILL_WORK', str(purchase.order_id), json.dumps({'retry_at': 0}))
                event.status = 'QUEUED'; session.commit()
            data = json.loads(bot.decrypt(config, event.body_ciphertext))
            if event.attempts >= 3 or data['retry_at'] > at.timestamp(): continue
            # Durable attempt before action; service's stable order ID owns allocation/delivery.
            event.attempts += 1; event.status = 'PROCESSING'; session.commit()
            try:
                voucher_purchase.process(session, config, actor, MockVoucherProvisioner(), MockCredentialRecipient(), MockTransport(), selected=purchase)
                event.status = 'MOCK_COMPLETED'; completed += 1
            except Exception:
                session.rollback(); event = session.get(BotOutbox, event.id)
                event.status = 'FAILED' if event.attempts >= 3 else 'RETRY_PENDING'
                data['retry_at'] = at.timestamp() + 2 ** event.attempts
                event.body_ciphertext = bot.encrypt(config, json.dumps(data))
            session.commit()
    return completed
