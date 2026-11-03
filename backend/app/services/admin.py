"""Read-only projections. Explicit allowlists prevent credential disclosure."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import String, cast, exists, func, or_, select

from app.db.models import (DokuMockEvent, HotspotCredential, MockCredentialDelivery,
    MockHotspotVoucher, MockProvisioningRequest, Order, OrderStatus, Payment, PaymentEvent)

WIB = ZoneInfo("Asia/Jakarta")
KNOWN_PROVIDERS = ("doku_mock", "midtrans_sandbox")


def mode(provider):
    return "MOCK" if provider == "doku_mock" else "SANDBOX" if provider == "midtrans_sandbox" else "UNKNOWN"


def verified_condition():
    return (Payment.paid_at.is_not(None)) & or_(
        (Payment.provider == "doku_mock") & (Payment.status == "SUCCESS") & exists(select(DokuMockEvent.id).where(DokuMockEvent.payment_id == Payment.id, DokuMockEvent.status == "SUCCESS")),
        (Payment.provider == "midtrans_sandbox") & (Payment.status == "SETTLEMENT") & exists(select(PaymentEvent.id).where(PaymentEvent.payment_id == Payment.id, PaymentEvent.verified_status == "settlement")))


def is_verified(session, payment):
    return session.scalar(select(Payment.id).where(Payment.id == payment.id, verified_condition())) is not None


def normalized_status(payment, verified):
    if payment.status in ("SUCCESS", "SETTLEMENT"):
        return "PAID" if verified else "UNVERIFIED"
    return {"CREATED": "PENDING", "PENDING": "PENDING", "DENIED": "FAILED", "FAILED": "FAILED",
            "EXPIRED": "EXPIRED", "CANCELLED": "CANCELLED"}.get(payment.status, "UNKNOWN")


def payment_projection(session, payment):
    verified = is_verified(session, payment)
    count_model = DokuMockEvent if payment.provider == "doku_mock" else PaymentEvent
    event_count = session.scalar(select(func.count()).select_from(count_model).where(count_model.payment_id == payment.id))
    return {"id": payment.id, "order_id": payment.order_id, "provider": payment.provider if payment.provider in KNOWN_PROVIDERS else "unknown",
            "mode": mode(payment.provider), "status": normalized_status(payment, verified), "raw_status": payment.status,
            "amount_idr": payment.amount_idr, "paid_at": payment.paid_at, "verified": verified,
            "verified_event_count": event_count, "reference": payment.merchant_order_id,
            "external_transaction_id": payment.external_transaction_id}


def order_projection(session, order):
    payments = session.scalars(select(Payment).where(Payment.order_id == order.id)).all()
    return {"id": order.id, "created_at": order.created_at, "package_code": order.package_code,
            "amount_idr": order.price_idr, "status": order.status.value,
            "providers": [p.provider if p.provider in KNOWN_PROVIDERS else "unknown" for p in payments]}


def paginate(session, statement, model, page, page_size):
    total = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = session.scalars(statement.order_by(model.created_at.desc(), model.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return rows, total


def literal_search(value):
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def orders(session, page, page_size, q, status, package, provider):
    query = select(Order)
    if q:
        pattern = literal_search(q)
        query = query.where(or_(cast(Order.id, String).ilike(pattern, escape="\\"), Order.package_code.ilike(pattern, escape="\\")))
    if status:
        query = query.where(Order.status == status)
    if package:
        query = query.where(Order.package_code == package)
    if provider:
        query = query.where(exists(select(Payment.id).where(Payment.order_id == Order.id, Payment.provider == provider)))
    rows, total = paginate(session, query, Order, page, page_size)
    return {"items": [order_projection(session, row) for row in rows], "total": total, "page": page, "page_size": page_size}


def overview(session):
    count = lambda model: session.scalar(select(func.count()).select_from(model))
    verified = session.scalar(select(func.count()).select_from(Payment).where(verified_condition()))
    simulated = session.scalar(select(func.coalesce(func.sum(Payment.amount_idr), 0)).where(verified_condition()))
    start = datetime.now(WIB).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=13)
    dialect = session.bind.dialect.name
    def day(column):
        return func.date(func.timezone("Asia/Jakarta", column)) if dialect == "postgresql" else func.date(column, "+7 hours")
    order_day, payment_day = day(Order.created_at), day(Payment.paid_at)
    order_chart = dict(session.execute(select(order_day, func.count()).where(Order.created_at >= start).group_by(order_day)).all())
    paid_chart = dict(session.execute(select(payment_day, func.count()).where(Payment.paid_at >= start, verified_condition()).group_by(payment_day)).all())
    chart = []
    for index in range(14):
        key = (start + timedelta(days=index)).date()
        chart.append({"date": key.isoformat(), "orders": order_chart.get(key, order_chart.get(key.isoformat(), 0)),
                      "verified_payments": paid_chart.get(key, paid_chart.get(key.isoformat(), 0))})
    return {"total_orders": count(Order),
        "pending_orders": session.scalar(select(func.count()).select_from(Order).where(Order.status == OrderStatus.PENDING_PAYMENT)),
        "verified_payments": verified, "real_revenue_idr": 0, "simulation_revenue_idr": simulated,
        "revenue_note": "Belum ada provider production terverifikasi yang diaktifkan. Simulasi tidak dihitung sebagai pendapatan nyata.",
        "mock_vouchers": count(MockHotspotVoucher), "production_credential_records": count(HotspotCredential),
        "pending_deliveries": session.scalar(select(func.count()).select_from(MockCredentialDelivery).where(MockCredentialDelivery.status != "MOCK_DELIVERED")),
        "chart": chart, "timezone": "Asia/Jakarta", "generated_at": datetime.now(timezone.utc)}


def detail(session, order):
    result = order_projection(session, order)
    payments = session.scalars(select(Payment).where(Payment.order_id == order.id)).all()
    result["payments"] = [payment_projection(session, p) for p in payments]
    history = [{"time": order.created_at, "label": "Order dibuat", "source": "orders"}]
    for payment in payments:
        model = DokuMockEvent if payment.provider == "doku_mock" else PaymentEvent
        events = session.scalars(select(model).where(model.payment_id == payment.id).order_by(model.created_at).limit(100)).all()
        for event in events:
            status = event.status if isinstance(event, DokuMockEvent) else event.verified_status
            history.append({"time": event.created_at, "label": f"Event pembayaran terverifikasi: {status}", "source": model.__tablename__})
    result["history"] = sorted(history, key=lambda item: item["time"].replace(tzinfo=timezone.utc) if item["time"].tzinfo is None else item["time"])
    result["history_note"] = "Riwayat berdasarkan event tersimpan (maksimum 100 per pembayaran), bukan ledger lengkap semua perubahan status."
    from app.db.models import BotOrder, BotOutbox, BotRenewal, VoucherPurchase
    purchase = session.scalar(select(VoucherPurchase).where(VoucherPurchase.order_id == order.id))
    account_order = session.scalar(select(BotOrder).where(BotOrder.order_id == order.id))
    binding = purchase or account_order
    result['fulfillment'] = None
    if binding:
        job = session.scalar(select(MockProvisioningRequest).where(MockProvisioningRequest.order_id == order.id))
        notice = session.scalar(select(BotOutbox).where(BotOutbox.kind == 'VOUCHER', BotOutbox.reference == str(order.id)))
        credential = session.scalar(select(MockCredentialDelivery).join(MockHotspotVoucher,
            MockHotspotVoucher.id == MockCredentialDelivery.voucher_id).where(MockHotspotVoucher.order_id == order.id))
        renewal = session.scalar(select(BotRenewal).where(BotRenewal.order_id == order.id))
        result['fulfillment'] = {'mode': 'MOCK', 'flow': 'VOUCHER' if purchase else 'ACCOUNT',
            'stage': binding.stage, 'requires_attention': binding.stage in ('PROVISIONING_FAILED', 'DELIVERY_FAILED', 'RENEWAL_FAILED', 'ALLOCATION_FAILED'),
            'provisioning_status': job.status if job else 'NOT_CREATED',
            'delivery_status': notice.status if notice else credential.status if credential else 'NOT_SCHEDULED',
            'renewal_status': renewal.status if renewal else None}
    return result


def vouchers(session, page, page_size, mode_filter="MOCK"):
    if mode_filter == "PRODUCTION":
        rows, total = paginate(session, select(HotspotCredential), HotspotCredential, page, page_size)
        items = []
        for row in rows:
            order = session.get(Order, row.order_id)
            items.append({"id":row.id,"order_id":row.order_id,"username":row.username,
                "package_code":order.package_code,"user_group_id":order.user_group_id,"quota_mb":order.quota_mb,
                "duration_minutes":order.duration_minutes,"speed_mbps":order.speed_mbps,"max_devices":order.max_devices,
                "mode":"PRODUCTION_RECORD","created_at":row.created_at,"provisioning_status":row.provisioning_status,
                "delivery_status":"UNKNOWN"})
        return {"items":items,"total":total,"page":page,"page_size":page_size,
                "note":"Metadata namespace production; bukan bukti voucher aktif. Tidak menghubungi gateway."}
    rows, total = paginate(session, select(MockHotspotVoucher), MockHotspotVoucher, page, page_size)
    items = []
    for row in rows:
        job = session.get(MockProvisioningRequest, row.job_id)
        delivery = session.scalar(select(MockCredentialDelivery).where(MockCredentialDelivery.voucher_id == row.id))
        items.append({"id": row.id, "order_id": row.order_id, "username": row.username, "package_code": row.package_code,
            "user_group_id": row.user_group_id, "quota_mb": row.quota_mb, "duration_minutes": row.duration_minutes,
            "speed_mbps": row.speed_mbps, "max_devices": row.max_devices, "mode": "MOCK", "created_at": row.created_at,
            "provisioning_status": job.status if job else "UNKNOWN", "delivery_status": delivery.status if delivery else "UNKNOWN"})
    return {"items": items, "total": total, "page": page, "page_size": page_size,
            "note": "Daftar voucher mock. Record kredensial production tidak ditampilkan sebagai voucher aktif."}


def payments(session, page, page_size, status, provider, q):
    query = select(Payment).join(Order, Order.id == Payment.order_id)
    if provider:
        query = query.where(Payment.provider == provider)
    if q:
        pattern = literal_search(q)
        query = query.where(or_(cast(Payment.order_id, String).ilike(pattern, escape="\\"),
                               Payment.merchant_order_id.ilike(pattern, escape="\\")))
    if status == "PAID":
        query = query.where(verified_condition())
    elif status:
        raw = {"PENDING": ("PENDING", "CREATED"), "FAILED": ("FAILED", "DENIED"),
               "EXPIRED": ("EXPIRED",), "CANCELLED": ("CANCELLED",)}[status]
        query = query.where(Payment.status.in_(raw))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.scalars(query.order_by(Order.created_at.desc(), Payment.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [payment_projection(session, row) for row in rows], "total": total, "page": page, "page_size": page_size}

def provisioning_jobs(session, page, page_size):
    rows, total = paginate(session, select(MockProvisioningRequest), MockProvisioningRequest, page, page_size)
    return {'items': [{'id': row.id, 'order_id': row.order_id, 'status': row.status, 'attempts': row.attempts,
        'mode': 'MOCK', 'created_at': row.created_at} for row in rows], 'total':total,'page':page,'page_size':page_size}


def deliveries(session, page, page_size):
    rows,total = paginate(session, select(MockCredentialDelivery), MockCredentialDelivery, page, page_size)
    return {'items': [{'id':row.id,'voucher_id':row.voucher_id,'status':row.status,'mode':'MOCK','created_at':row.created_at}
        for row in rows], 'total':total,'page':page,'page_size':page_size}
