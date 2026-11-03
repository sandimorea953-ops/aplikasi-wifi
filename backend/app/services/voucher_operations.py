"""Owned MOCK operations using existing purchases and encrypted durable outbox.

Callers must hold bot.serialize across commits. Never accepts a delivery destination.
"""
from datetime import timedelta, timezone
import json
import uuid

from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy import select, func
from app.db.models import (VoucherPurchase, Order, OrderStatus, BotOutbox,
    MockHotspotVoucher, VoucherInventory, BotConversation, now)
from app.services import bot, voucher_purchase as purchase
from app.services.doku import mock_payment, process_mock_notification
from app.api.doku import MockNotification


def stamp(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def owned(session, conversation, order_id):
    row=session.scalar(select(VoucherPurchase).where(VoucherPurchase.order_id==order_id,
        VoucherPurchase.conversation_id==conversation.id))
    if row is None:raise HTTPException(404,'Pesanan tidak ditemukan')
    return row


def projection(session, row):
    order=session.get(Order,row.order_id);payment=mock_payment(session,order.id)
    stock=session.get(VoucherInventory,row.inventory_id) if row.inventory_id else None
    voucher=session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==order.id))
    return dict(order_id=str(order.id),created_at=stamp(order.created_at),package_code=order.package_code,
        amount_idr=order.price_idr,order_status=order.status.value,
        payment_status=payment.status if payment else 'UNKNOWN',allocation_status='VOUCHER_ALLOCATED' if stock else (row.stage if row.stage in ('ALLOCATION_FAILED','INVENTORY_DEFERRED') else 'ALLOCATION_PENDING'),
        delivery_status='DELIVERED' if row.stage=='MOCK_DELIVERED' else ('DELIVERY_FAILED' if row.stage=='DELIVERY_FAILED' else 'DELIVERY_PENDING'),
        fulfillment_stage=row.stage,inventory_id=str(stock.id) if stock else None,
        voucher_id=str(voucher.id) if voucher else None,mode='MOCK',
        redeemed_at=None,remaining_quota_mb=None,expires_at=None,usage_status='UNKNOWN')


def history(session, conversation, page=1, page_size=10):
    query=select(VoucherPurchase).where(VoucherPurchase.conversation_id==conversation.id)
    total=session.scalar(select(func.count()).select_from(query.subquery()))
    rows=session.scalars(query.order_by(VoucherPurchase.sequence.desc()).offset((page-1)*page_size).limit(page_size)).all()
    return dict(mode='MOCK',items=[projection(session,r) for r in rows],total=total,page=page,page_size=page_size)


def record(session, config, conversation, action, order_id, actor, outcome):
    # Immutable application event: distinct UUID, safe allowlisted metadata only.
    row=bot.add_outbox(session,config,conversation,'OPS_AUDIT',uuid.uuid4().hex,
        json.dumps(dict(action=action,order_id=str(order_id),actor=actor,outcome=outcome)))
    row.status='RECORDED'
    return row


def cancel(session,config,conversation,order_id):
    purchase.ensure_mock(config);row=owned(session,conversation,order_id)
    order=session.get(Order,row.order_id);payment=mock_payment(session,order.id)
    if order.status==OrderStatus.CANCELLED:return projection(session,row)
    if order.status!=OrderStatus.PENDING_PAYMENT or not payment or payment.status!='PENDING' or row.inventory_id:
        raise HTTPException(409,'Hanya pesanan belum dibayar yang dapat dibatalkan')
    # Reuse verified simulator event processor; never manual PAID or real cancellation.
    from app.services.payments import PaymentProblem
    try:
        process_mock_notification(session,MockNotification(simulation=True,event_id='cancel-'+order.id.hex,
            order_id=order.id,reference=payment.merchant_order_id,amount_idr=order.price_idr,currency='IDR',status='CANCELLED'))
    except PaymentProblem as error:raise HTTPException(error.status_code,error.detail) from None
    row.stage='PAYMENT_CANCELLED'
    record(session,config,conversation,'CANCEL',order.id,'CUSTOMER_CAPABILITY','CANCELLED');session.commit()
    return projection(session,row)


def redeliver(session,config,conversation,order_id,key,recipient,actor='CUSTOMER_CAPABILITY'):
    purchase.ensure_mock(config);row=owned(session,conversation,order_id)
    order=session.get(Order,order_id);payment=mock_payment(session,order_id)
    if order.status!=OrderStatus.PAID or not payment or payment.status!='SUCCESS' or not row.inventory_id:
        raise HTTPException(409,'Pembayaran terverifikasi dan alokasi voucher diperlukan')
    voucher=session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==order.id))
    if not voucher:raise HTTPException(409,'Referensi voucher belum lengkap')
    reference=bot.digest(config,'redelivery:'+str(order_id)+':'+key)
    event=session.scalar(select(BotOutbox).where(BotOutbox.kind=='REDELIVERY',BotOutbox.reference==reference))
    if event and event.status=='MOCK_DELIVERED':return dict(mode='MOCK',status=event.status,attempts=event.attempts,duplicate=True)
    recent=session.scalar(select(BotOutbox).where(BotOutbox.kind=='REDELIVERY',BotOutbox.conversation_id==conversation.id)
        .order_by(BotOutbox.created_at.desc()).limit(1))
    if event is None:
        prior=session.scalars(select(BotOutbox).where(BotOutbox.kind=='REDELIVERY',BotOutbox.conversation_id==conversation.id)).all()
        attempts=sum(e.attempts for e in prior if json.loads(bot.decrypt(config,e.body_ciphertext)).get('order_id')==str(order_id))
        if attempts>=3:raise HTTPException(409,'Batas pengiriman ulang pesanan tercapai; perlu pemeriksaan admin')
        if recent and (now()-stamp(recent.created_at)).total_seconds()<60:
            raise HTTPException(429,'Cooldown pengiriman ulang 60 detik',headers={'Retry-After':'60'})
        event=bot.add_outbox(session,config,conversation,'REDELIVERY',reference,json.dumps({'order_id':str(order_id),'retry_at':None}))
    data=json.loads(bot.decrypt(config,event.body_ciphertext))
    if event.attempts>=3:raise HTTPException(409,'Batas retry tercapai; perlu pemeriksaan admin')
    if data['retry_at'] and now().timestamp()<data['retry_at']:
        raise HTTPException(429,'Retry belum tersedia',headers={'Retry-After':'60'})
    # Persist intent before calling fake recipient; stable event ID is the dedup key.
    event.attempts+=1;event.status='MOCK_QUEUED'
    record(session,config,conversation,'REDELIVER',order_id,actor,'REQUESTED');session.commit()
    try:
        from cryptography.fernet import Fernet
        code=SecretStr(Fernet(config.ruijie_mock_encryption_key.get_secret_value().encode()).decrypt(voucher.password_ciphertext.encode()).decode())
        from app.core.security import is_valid_hotspot_password
        if not is_valid_hotspot_password(code.get_secret_value()):raise ValueError()
        recipient.deliver(event.id,voucher.username,code)
    except Exception:
        event.status='MOCK_FAILED';data['retry_at']=(now()+timedelta(seconds=2**event.attempts)).timestamp()
        event.body_ciphertext=bot.encrypt(config,json.dumps(data))
        record(session,config,conversation,'REDELIVER',order_id,actor,'FAILED');session.commit()
        raise HTTPException(503,'Pengiriman ulang MOCK gagal; gunakan request key yang sama') from None
    event.status='MOCK_DELIVERED'
    record(session,config,conversation,'REDELIVER',order_id,actor,'MOCK_DELIVERED');session.commit()
    return dict(mode='MOCK',status=event.status,attempts=event.attempts,duplicate=False)


def reconciliation(session,page=1,page_size=20,stage=None,config=None):
    query=select(VoucherPurchase)
    if stage:query=query.where(VoucherPurchase.stage==stage)
    total=session.scalar(select(func.count()).select_from(query.subquery()))
    rows=session.scalars(query.order_by(VoucherPurchase.created_at.desc()).offset((page-1)*page_size).limit(page_size)).all()
    items=[];replays=set()
    if config and config.bot_encryption_key:
        # Bounded recent audit scan; absence remains UNKNOWN, never historical 0.
        events=session.scalars(select(BotOutbox).where(BotOutbox.kind=='OPS_AUDIT').order_by(BotOutbox.created_at.desc()).limit(1000)).all()
        for event in events:
            data=json.loads(bot.decrypt(config,event.body_ciphertext))
            if data['action']=='PAYMENT_REPLAY':replays.add(data['order_id'])
    for row in rows:
        item=projection(session,row);issues=[]
        if item['order_status']=='PAID' and not row.inventory_id:issues.append('PAID_NOT_ALLOCATED')
        if row.inventory_id and row.stage!='MOCK_DELIVERED':issues.append('ALLOCATED_NOT_DELIVERED')
        if row.stage in ('DELIVERY_FAILED','ALLOCATION_FAILED','ALLOCATION_PENDING'):issues.append(row.stage)
        if str(row.order_id) in replays:issues.append('DUPLICATE_CALLBACK_OBSERVED')
        if item['payment_status']=='UNKNOWN':issues.append('PROVIDER_STATUS_UNKNOWN')
        if item['order_status']=='PENDING_PAYMENT' and now()-stamp(row.created_at)>timedelta(hours=24):issues.append('STALE_PENDING')
        if row.inventory_id:
            stock=session.get(VoucherInventory,row.inventory_id)
            if not stock or stock.allocated_order_id!=row.order_id or stock.status!='ALLOCATED':issues.append('INVENTORY_MISMATCH')
        item['issues']=issues;item['duplicate_callback_observed']=True if str(row.order_id) in replays else None;items.append(item)
    return dict(mode='MOCK',dry_run=True,items=items,total=total,page=page,page_size=page_size)
