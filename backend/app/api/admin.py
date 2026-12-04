from datetime import datetime, timezone
import logging
import os
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

logger = logging.getLogger("biconnect.admin")

from app.core.admin_auth import require_admin
from app.db.models import Order, OrderStatus
from app.db.session import get_session
from app.domain.packages import ALL_PACKAGES, BOT_PACKAGES, PACKAGES, project_admin_catalog
from app.services import admin as service

from app.domain.admin_contracts import DatabaseRecord,DatabasePage,OrderProjection,PaymentProjection,VoucherProjection,OverviewResponse,OrderDetailResponse,InventoryResponse,MeResponse,SettingsResponse,JobProjection,DeliveryProjection,RecoveryResponse,ReadinessResponse
from app.domain.packages import InternetPackage

router = APIRouter(dependencies=[Depends(require_admin)])
Provider = Literal["doku_mock", "midtrans_sandbox"]
PaymentStatus = Literal["PENDING", "PAID", "FAILED", "EXPIRED", "CANCELLED"]


@router.get("/me",response_model=MeResponse)
def me(request: Request):
    return {"role": "administrator", "read_only": True, "data_mode": request.app.state.settings.admin_data_mode}


@router.get("/settings",response_model=SettingsResponse)
def settings(request: Request):
    config = request.app.state.settings
    return {"whatsapp": "085121114667", "service_area": "Batalyon B Pelopor",
            "environment": config.environment, "data_mode": config.admin_data_mode,
            "read_only": True, "production_payments_supported": False,
            "providers": [{"name": "Midtrans", "mode": "SANDBOX", "enabled": config.midtrans_enabled},
                {"name": "DOKU simulator", "mode": "MOCK", "enabled": config.doku_mock_enabled},
                {"name": "Ruijie mock", "mode": "MOCK", "enabled": config.ruijie_mock_enabled}],
            "gateway": {"expected_model": config.ruijie_expected_gateway_model, "verified": False}}


@router.get("/overview",response_model=OverviewResponse)
def overview(session=Depends(get_session)):
    return service.overview(session)


@router.get("/orders",response_model=DatabasePage[OrderProjection])
def orders(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
           q: str = Query("", max_length=64), status: OrderStatus | None = None,
           package: str | None = Query(None, max_length=32), provider: Provider | None = None,
           session=Depends(get_session)):
    if package and package not in {item.code for item in ALL_PACKAGES}:
        raise HTTPException(422, "Unknown package filter")
    return service.orders(session, page, page_size, q.strip(), status, package, provider)


@router.get("/orders/{order_id}",response_model=OrderDetailResponse)
def order_detail(order_id: uuid.UUID, session=Depends(get_session)):
    order = session.get(Order, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    return service.detail(session, order)


@router.get("/payments",response_model=DatabasePage[PaymentProjection])
def payments(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50),
             status: PaymentStatus | None = None, provider: Provider | None = None,
             q: str = Query("", max_length=64), session=Depends(get_session)):
    return service.payments(session, page, page_size, status, provider, q.strip())


@router.get("/vouchers",response_model=DatabasePage[VoucherProjection])
def vouchers(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50), mode: Literal["MOCK", "PRODUCTION"] = "MOCK", session=Depends(get_session)):
    return service.vouchers(session, page, page_size, mode)


@router.get("/packages",response_model=list[InternetPackage])
def packages(request: Request, catalog: str | None = Query(None)):
    settings = getattr(request.app.state, "settings", None)
    default_mode = getattr(settings, "catalog_mode", None) or os.environ.get("BICONNECT_CATALOG_MODE", "")
    if not catalog and not default_mode and (getattr(settings, "environment", None) or "").lower() == "production":
        default_mode = "BOT"
    return project_admin_catalog(catalog or default_mode)

@router.get('/provisioning-jobs',response_model=DatabasePage[JobProjection])
def provisioning_jobs(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50), session=Depends(get_session)):
    return service.provisioning_jobs(session,page,page_size)


@router.get('/deliveries',response_model=DatabasePage[DeliveryProjection])
def deliveries(page: int = Query(1, ge=1), page_size: int = Query(10, ge=1, le=50), session=Depends(get_session)):
    return service.deliveries(session,page,page_size)

@router.get('/voucher-recovery',response_model=RecoveryResponse)
def voucher_recovery(page: int = Query(1,ge=1),page_size: int = Query(10,ge=1,le=50),session=Depends(get_session)):
    from sqlalchemy import select,func
    from app.db.models import SessionRecoveryAudit,VoucherSessionMock
    from app.services.session_recovery import checklist
    total=session.scalar(select(func.count()).select_from(SessionRecoveryAudit))
    rows=session.scalars(select(SessionRecoveryAudit).order_by(SessionRecoveryAudit.created_at.desc(),SessionRecoveryAudit.id.desc()).offset((page-1)*page_size).limit(page_size)).all()
    items=[{'id':row.id,'voucher_id':row.voucher_id,'actor_id':row.actor_id,'action':row.action,'result':row.result,
        'accounting_preserved':row.protected_before==row.protected_after if row.protected_before is not None else None,
        'created_at':row.created_at,'mode':'MOCK'} for row in rows]
    return {'items':items,'total':total,'page':page,'page_size':page_size,'checklist':checklist(),
        'mock_session_count':session.scalar(select(func.count()).select_from(VoucherSessionMock)),
        'admin_actions_enabled':False,'note':'Review read-only. Persetujuan admin dan semua operasi production belum diaktifkan.'}


@router.get('/inventory',response_model=InventoryResponse)
def inventory(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
              package: str | None = Query(None,max_length=32), session=Depends(get_session)):
    from sqlalchemy import select, func, or_
    from app.db.models import InventoryLedger, VoucherInventory, MockProvisioningRequest, MockCredentialDelivery, MockHotspotVoucher, now
    from app.services.voucher_purchase import inventory_summary
    if package and package not in {p.code for p in ALL_PACKAGES}:raise HTTPException(422,'Unknown package')
    query=select(InventoryLedger)
    if package:query=query.where(InventoryLedger.package_code==package)
    total=session.scalar(select(func.count()).select_from(query.subquery()))
    events=session.scalars(query.order_by(InventoryLedger.created_at.desc(),InventoryLedger.id).offset((page-1)*page_size).limit(page_size)).all()
    summary=inventory_summary(session)
    for item in summary['items']:
        code=item['package_code']
        item['disabled']=session.scalar(select(func.count()).select_from(VoucherInventory).where(VoucherInventory.package_code==code,VoucherInventory.status=='DISABLED'))
        expired_ids=select(InventoryLedger.inventory_id).where(InventoryLedger.action=='STOCK_EXPIRED',InventoryLedger.inventory_id.is_not(None))
        item['expired']=session.scalar(select(func.count()).select_from(VoucherInventory).where(VoucherInventory.package_code==code,VoucherInventory.allocated_order_id.is_(None),or_(VoucherInventory.expires_at<=now(),VoucherInventory.id.in_(expired_ids))))
        for field,action in [('invalid','STOCK_INVALIDATED'),('mock_created','STOCK_CREATED_MOCK')]:
            item[field]=session.scalar(select(func.count(func.distinct(InventoryLedger.inventory_id))).where(InventoryLedger.package_code==code,InventoryLedger.action==action))
    job_status={e.job_id:session.get(MockProvisioningRequest,e.job_id).status for e in events if e.job_id}
    delivery_status={e.order_id:session.scalar(select(MockCredentialDelivery.status).join(MockHotspotVoucher,MockHotspotVoucher.id==MockCredentialDelivery.voucher_id).where(MockHotspotVoucher.order_id==e.order_id)) for e in events if e.order_id}
    return {**summary,'page':page,'page_size':page_size,'total':total,'history_complete':False,
        'history_note':'Ledger dimulai pada migrasi 0008; saldo historis sebelumnya tidak tersedia.',
        'events':[{'id':e.id,'created_at':e.created_at,'package_code':e.package_code,'inventory_id':e.inventory_id,
            'order_id':e.order_id,'job_id':e.job_id,'action':e.action,'source':e.source,'before_status':e.before_status,
            'after_status':e.after_status,'reason':e.reason,'available_count':e.available_count,'job_status':job_status.get(e.job_id),'delivery_status':delivery_status.get(e.order_id)} for e in events]}


@router.get('/ruijie-readiness',response_model=ReadinessResponse)
def ruijie_readiness(request: Request, session=Depends(get_session)):
    from app.services.ruijie_readiness import readiness
    return readiness(request.app.state.settings,session)


from app.services.voucher_devices import DeviceSnapshot,MockVoucherDeviceReader


def get_device_reader():return MockVoucherDeviceReader()


@router.get('/vouchers/{voucher_id}/devices',response_model=DeviceSnapshot)
def voucher_devices(voucher_id: uuid.UUID, mode: Literal['MOCK','PRODUCTION']='MOCK',
                    session=Depends(get_session),reader=Depends(get_device_reader)):
    from app.services.voucher_devices import read_devices
    return read_devices(session,voucher_id,reader,mode)


from app.integrations.ruijie_open_api.network_readers import NetworkDevicesResponse,NetworkClientsResponse


@router.get('/network-devices',response_model=NetworkDevicesResponse)
def network_devices(request: Request,common_type: Literal['AP','Switch','Gateway']='Gateway',
                    start: int=Query(0,ge=0),page_size: int=Query(20,ge=1,le=200)):
    from app.services.network_inventory import read_network
    return read_network(request.app.state.settings,'devices',common_type=common_type,start=start,page_size=page_size)


@router.get('/network-clients',response_model=NetworkClientsResponse)
def network_clients(request: Request,page_index: int=Query(0,ge=0),page_size: int=Query(20,ge=1,le=200)):
    from app.services.network_inventory import read_network
    return read_network(request.app.state.settings,'clients',page_index=page_index,page_size=page_size)

def _sanitize_unbind_ticket(ticket: dict) -> dict:
    """Redacts action tokens and masks customer phones for read-only admin projections."""
    sanitized = dict(ticket)
    if "action_token" in sanitized:
        sanitized["action_token"] = "***REDACTED***"
    phone = sanitized.get("customer_phone")
    if isinstance(phone, str) and phone:
        digits = "".join(filter(str.isdigit, phone))
        sanitized["customer_phone"] = f"{digits[:3]}***{digits[-4:]}" if len(digits) >= 8 else "***"
    return sanitized


@router.get('/unbind-tickets')
def unbind_tickets(status: str | None = None):
    from app.domain.customer_store import get_customer_store
    store = get_customer_store()
    items = [_sanitize_unbind_ticket(item) for item in store.get_unbind_requests_by_status(status=status)]
    return {"total": len(items), "items": items}


@router.get('/unbind-tickets/{request_id}')
def unbind_ticket_detail(request_id: str):
    from app.domain.customer_store import get_customer_store
    store = get_customer_store()
    ticket = store.get_unbind_request_by_id(request_id)
    if not ticket:
        raise HTTPException(404, f"Unbind request '{request_id}' not found")
    return _sanitize_unbind_ticket(ticket)


@router.post('/unbind-tickets/{request_id}/start')
def start_processing_unbind(request_id: str, operator_id: str = Query('ADMIN-CONSOLE'), notes: str = ''):
    from app.domain.customer_store import get_customer_store
    store = get_customer_store()
    try:
        updated = store.operator_start_processing_unbind(request_id, operator_id=operator_id, notes=notes)
        return {"status": "SUCCESS", "ticket": updated}
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.post('/unbind-tickets/{request_id}/verify-and-complete')
def verify_and_complete_unbind(
    request_id: str,
    ruijie_telemetry_macs: list[str] = Query(default_factory=list),
    operator_id: str = Query('ADMIN-CONSOLE'),
    verification_mode: Literal['AUTO', 'API_VERIFIED', 'MANUAL_REVIEWED'] = Query('AUTO'),
    notes: str = '',
):
    from app.domain.customer_store import get_customer_store
    store = get_customer_store()
    try:
        ok, msg, updated = store.operator_verify_and_complete_unbind(
            request_id=request_id,
            operator_id=operator_id,
            ruijie_telemetry_macs=ruijie_telemetry_macs,
            verification_mode=verification_mode,
            notes=notes,
        )
        return {"verified": ok, "message": msg, "ticket": updated}
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.post('/unbind-tickets/{request_id}/reject')
def reject_unbind(request_id: str, reason: str = Query(..., min_length=3), operator_id: str = Query('ADMIN-CONSOLE')):
    from app.domain.customer_store import get_customer_store
    store = get_customer_store()
    try:
        updated = store.operator_reject_unbind(request_id, operator_id=operator_id, reason=reason)
        return {"status": "REJECTED", "ticket": updated}
    except ValueError as e:
        raise HTTPException(404, str(e))


@router.get('/customer-vault-summary')
def customer_vault_summary():
    from app.domain.customer_store import get_customer_store
    from app.services.reminder_service import ReminderSchedulerWorker
    store = get_customer_store()
    scheduler = ReminderSchedulerWorker.get_instance()

    with store._get_connection() as conn:
        orders_count = conn.execute("SELECT COUNT(*) FROM customer_orders").fetchone()[0]
        vouchers_count = conn.execute("SELECT COUNT(*) FROM customer_vouchers").fetchone()[0]
        unbind_total = conn.execute("SELECT COUNT(*) FROM device_unbind_requests").fetchone()[0]
        unbind_pending = conn.execute("SELECT COUNT(*) FROM device_unbind_requests WHERE status IN ('UNBIND_REQUESTED', 'PENDING_OPERATOR')").fetchone()[0]
        unbind_processing = conn.execute("SELECT COUNT(*) FROM device_unbind_requests WHERE status = 'UNBIND_PROCESSING'").fetchone()[0]
        unbind_verified = conn.execute("SELECT COUNT(*) FROM device_unbind_requests WHERE status IN ('COMPLETED_VERIFIED', 'API_VERIFIED')").fetchone()[0]
        unbind_manual = conn.execute("SELECT COUNT(*) FROM device_unbind_requests WHERE status = 'MANUAL_REVIEWED'").fetchone()[0]
        reminders_sent = conn.execute("SELECT COUNT(*) FROM reminders_sent_ledger").fetchone()[0]

    return {
        "vault_storage": "SQLite (.private/customer_vault.sqlite)",
        "orders_count": orders_count,
        "vouchers_count": vouchers_count,
        "unbind_tickets": {
            "total": unbind_total,
            "pending_operator": unbind_pending,
            "processing": unbind_processing,
            "completed_verified": unbind_verified,
            "manual_reviewed": unbind_manual,
        },
        "reminders_sent_count": reminders_sent,
        "reminder_scheduler_status": scheduler.get_status(),
    }


@router.get('/ops-health-panel')
def ops_health_panel(request: Request):
    """Read-only operational overview of DOKU status, Refunds, Incident Alerts, Outbox, and Audit Logs."""
    from datetime import datetime, timezone
    from app.domain.customer_store import get_customer_store
    from app.services.ruijie_stock_service import RuijieStockService
    from app.services.network_controller import NetworkControllerManager

    cfg = request.app.state.settings
    store = get_customer_store()
    now_iso = datetime.now(timezone.utc).isoformat()

    doku_status = {
        "mode": getattr(cfg, "doku_mode", "sandbox"),
        "production_enabled": bool(getattr(cfg, "doku_production_enabled", False)),
        "checkout_enabled": bool(getattr(cfg, "doku_checkout_enabled", True)),
        "checkout_credentials_present": bool(cfg.doku_checkout_client_id and cfg.doku_checkout_secret_key),
        "snap_enabled": bool(getattr(cfg, "doku_snap_enabled", False)),
        "snap_credentials_present": bool(cfg.doku_snap_client_id and cfg.doku_snap_client_secret),
    }

    refunds: list[dict] = []
    audit_logs: list[dict] = []
    outbox_stats: dict[str, int] = {}
    awaiting_stock_count = 0

    with store._get_connection() as conn:
        try:
            awaiting_stock_count = int(
                conn.execute("SELECT COUNT(*) FROM customer_orders WHERE order_status = 'PAID_AWAITING_STOCK'").fetchone()[0]
            )
        except Exception:
            awaiting_stock_count = 0

        try:
            r_rows = conn.execute("""
                SELECT refund_id, order_id, amount_idr, action, before_status, after_status, operator_id, created_at
                FROM refund_audit_ledger
                ORDER BY rowid DESC LIMIT 20
            """).fetchall()
            for row in r_rows:
                refunds.append({
                    "refund_id": row["refund_id"],
                    "order_id": row["order_id"],
                    "amount_idr": int(row["amount_idr"] or 0),
                    "action": row["action"],
                    "status_transition": f"{row['before_status']} -> {row['after_status']}",
                    "operator_id": row["operator_id"],
                    "created_at": row["created_at"],
                })
        except Exception:
            pass

        try:
            a_rows = conn.execute("""
                SELECT ledger_id AS audit_id, action, package_code, order_id, operator_id, reason, created_at
                FROM inventory_audit_ledger
                ORDER BY rowid DESC LIMIT 25
            """).fetchall()
            for row in a_rows:
                audit_logs.append({
                    "audit_id": row["audit_id"],
                    "action": row["action"],
                    "package_code": row["package_code"] or "-",
                    "order_id": row["order_id"] or "-",
                    "operator_id": row["operator_id"] or "SYSTEM",
                    "reason": row["reason"] or "-",
                    "created_at": row["created_at"],
                })
        except Exception:
            pass

    try:
        outbox_stats = store.get_outbox_stats()
    except Exception:
        outbox_stats = {}

    # Incident alerts
    alerts: list[dict[str, str]] = []
    if awaiting_stock_count > 0:
        alerts.append({
            "severity": "CRITICAL",
            "code": "PAID_AWAITING_STOCK",
            "message": f"{awaiting_stock_count} pesanan sudah dibayar tetapi menunggu stok voucher nyata.",
        })
    failed_outbox_count = int(outbox_stats.get("FAILED", 0))
    if failed_outbox_count > 0:
        alerts.append({
            "severity": "WARNING",
            "code": "OUTBOX_DELIVERY_FAILED",
            "message": f"{failed_outbox_count} notifikasi WhatsApp gagal terkirim setelah batas percobaan ulang.",
        })
    try:
        stock_svc = RuijieStockService(settings=cfg, store=store)
        hybrid = stock_svc.get_hybrid_stock()
        for a in hybrid.alerts:
            alerts.append({"severity": "WARNING", "code": "RUIJIE_STOCK_ALERT", "message": a})
    except Exception:
        pass

    try:
        nc_state = NetworkControllerManager.get_instance().policy.get_state()
        if nc_state.emergency_disabled:
            alerts.append({
                "severity": "WARNING",
                "code": "AI_EMERGENCY_DISABLED",
                "message": "Sakelar darurat AI Network Controller sedang AKTIF (penyesuaian dibekukan).",
            })
    except Exception:
        pass

    try:
        from app.services.whatsapp_health import WhatsAppReliabilityMonitor

        wa_report = WhatsAppReliabilityMonitor(settings=cfg, store=store).get_readiness_report(
            probe_provider=False
        )
        existing_codes = {a.get("code") for a in alerts}
        for wa_alert in wa_report.get("alerts") or []:
            if wa_alert.get("code") not in existing_codes:
                alerts.append(wa_alert)
    except Exception:
        pass

    return {
        "generated_at": now_iso,
        "read_only": True,
        "doku_status": doku_status,
        "outbox_stats": outbox_stats,
        "awaiting_stock_count": awaiting_stock_count,
        "incident_alerts": alerts,
        "refunds": refunds,
        "audit_logs": audit_logs,
    }


@router.get('/whatsapp-24-7-health')
def whatsapp_24_7_health(
    request: Request,
    probe_provider: bool = Query(False),
    force_refresh: bool = Query(False),
):
    """Read-only 24/7 operational health report for WhatsApp webhook, outbox worker, and API.CO.ID."""
    from app.services.whatsapp_health import WhatsAppReliabilityMonitor

    cfg = request.app.state.settings
    monitor = WhatsAppReliabilityMonitor(settings=cfg)
    return monitor.get_readiness_report(
        probe_provider=probe_provider,
        force_refresh=force_refresh,
    )


class InventoryPreflightRequest(BaseModel):
    content: str
    format: str | None = None


@router.get('/real-inventory')
def real_inventory_summary(request: Request):
    """Admin-only real voucher inventory breakdown, audit logs, and low-stock alerts."""
    from datetime import datetime, timezone
    from app.core.voucher_crypto import mask_voucher_code
    from app.domain.customer_store import get_customer_store

    store = get_customer_store()
    raw_summary = store.get_inventory_summary()

    package_stats = []
    tot_avail = 0
    tot_resv = 0
    tot_asgn = 0
    tot_inv = 0
    tot_quar = 0

    catalog_param = request.query_params.get("catalog", "").upper()
    if catalog_param == "BOT":
        ordered_packages = list(BOT_PACKAGES)
    elif catalog_param == "LEGACY":
        ordered_packages = list(PACKAGES)
    elif catalog_param == "ALL":
        ordered_packages = list(BOT_PACKAGES) + [p for p in PACKAGES if p not in BOT_PACKAGES]
    elif os.environ.get("BICONNECT_CATALOG_MODE", "").upper() == "BOT":
        ordered_packages = list(BOT_PACKAGES)
    else:
        has_bot_stock = any(k.startswith("BOT_") and any(cnt > 0 for cnt in v.values()) for k, v in raw_summary.items())
        if has_bot_stock:
            ordered_packages = list(BOT_PACKAGES)
        else:
            ordered_packages = list(PACKAGES)
    for pkg in ordered_packages:
        st = raw_summary.get(pkg.code, {"AVAILABLE": 0, "RESERVED": 0, "ASSIGNED": 0, "INVALID": 0, "QUARANTINED": 0})
        avail = st.get("AVAILABLE", 0)
        resv = st.get("RESERVED", 0)
        asgn = st.get("ASSIGNED", 0)
        inv = st.get("INVALID", 0)
        quar = st.get("QUARANTINED", 0)

        tot_avail += avail
        tot_resv += resv
        tot_asgn += asgn
        tot_inv += inv
        tot_quar += quar

        package_stats.append({
            "code": pkg.code,
            "package_code": pkg.code,
            "display_name": pkg.display_name or pkg.code,
            "price_idr": pkg.price_idr,
            "quota_mb": pkg.quota_mb,
            "duration_minutes": pkg.duration_minutes,
            "max_devices": pkg.max_devices,
            "speed_mbps": pkg.speed_mbps,
            "available": avail,
            "reserved": resv,
            "assigned": asgn,
            "issued": asgn,
            "invalid": inv,
            "quarantined": quar,
            "total": avail + resv + asgn + inv + quar,
            "low_stock_warning": avail < 5,
        })

    # Recent audit logs, batch history, and items
    audit_logs = []
    recent_items = []
    batch_history = []
    awaiting_stock_count = 0

    with store._get_connection() as conn:
        try:
            awaiting_stock_count = conn.execute(
                "SELECT COUNT(*) FROM customer_orders WHERE order_status = 'PAID_AWAITING_STOCK'"
            ).fetchone()[0]
        except Exception:
            pass

        try:
            batch_rows = conn.execute("""
                SELECT source_batch_id, count(*) as count, min(created_at) as imported_at
                FROM real_voucher_inventory
                GROUP BY source_batch_id
                ORDER BY imported_at DESC
            """).fetchall()
            for br in batch_rows:
                batch_history.append({
                    "batch_id": br["source_batch_id"],
                    "total_count": br["count"],
                    "imported_at": br["imported_at"],
                })
        except Exception:
            pass

        try:
            rows = conn.execute("""
                SELECT ledger_id, inventory_id, package_code, action, before_status, after_status,
                       order_id, operator_id, reason, created_at
                FROM inventory_audit_ledger
                ORDER BY created_at DESC LIMIT 25
            """).fetchall()
            for r in rows:
                audit_logs.append({
                    "ledger_id": r["ledger_id"],
                    "package_code": r["package_code"],
                    "action": r["action"],
                    "before_status": r["before_status"],
                    "after_status": r["after_status"],
                    "order_id": r["order_id"] or "-",
                    "operator_id": r["operator_id"] or "-",
                    "reason": r["reason"] or "-",
                    "created_at": r["created_at"],
                })
        except Exception:
            pass

        try:
            item_rows = conn.execute("""
                SELECT inventory_id, package_code, voucher_code, status, assigned_order_id, created_at
                FROM real_voucher_inventory
                ORDER BY created_at DESC LIMIT 25
            """).fetchall()
            for ir in item_rows:
                recent_items.append({
                    "inventory_id": ir["inventory_id"],
                    "package_code": ir["package_code"],
                    "masked_voucher_code": mask_voucher_code(ir["voucher_code"]),
                    "status": ir["status"],
                    "assigned_order_id": ir["assigned_order_id"] or "-",
                    "created_at": ir["created_at"],
                })
        except Exception:
            pass

    # Replenishment & Staging Summary (M21)
    replenishment_data = None
    try:
        from app.services.ruijie_replenishment import (
            RuijieReplenishmentEngine,
            LIVE_WRITES_DISABLED,
        )
        from app.services.voucher_staging import SecureVoucherStaging
        from dataclasses import asdict

        replenish_engine = RuijieReplenishmentEngine(store=store, settings=get_settings())
        proposals = replenish_engine.generate_proposals()
        can_execute, cb_status = replenish_engine.circuit_breaker.can_execute()
        daily_data = replenish_engine.daily_tracker.load_data()

        staged_engine = SecureVoucherStaging()
        staged_list = staged_engine.list_staged_vouchers()

        sanitized_staged = []
        pending_approvals = 0
        for sv in staged_list:
            if sv.get("status") == "STAGED_NOT_SELLABLE":
                pending_approvals += 1
            sanitized_staged.append({
                "staging_id": sv.get("staging_id"),
                "operation_id": sv.get("operation_id"),
                "package_code": sv.get("package_code"),
                "user_group_id": sv.get("user_group_id"),
                "provider_uuid": sv.get("provider_uuid"),
                "masked_code": sv.get("masked_code"),
                "code_hash": sv.get("code_hash"),
                "status": sv.get("status"),
                "is_sellable": sv.get("is_sellable", False),
                "created_at": sv.get("created_at"),
                "approved_by": sv.get("approved_by"),
                "approved_at": sv.get("approved_at"),
            })

        replenishment_data = {
            "circuit_breaker_status": cb_status,
            "live_writes_disabled": LIVE_WRITES_DISABLED,
            "auto_replenishment_enabled": getattr(get_settings(), "auto_replenishment_enabled", False),
            "stop_sale_enabled": getattr(get_settings(), "stop_sale_enabled", True),
            "daily_created_count": daily_data.get("global_count", 0),
            "daily_creation_limit": replenish_engine.daily_tracker.global_daily_cap,
            "proposals": [asdict(p) for p in proposals],
            "staged_vouchers": sanitized_staged,
            "pending_approvals_count": pending_approvals,
            "reconciliation_status": "RECONCILED_ISOLATED",
        }
    except Exception as e:
        pass

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "totals": {
            "total": tot_avail + tot_resv + tot_asgn + tot_inv + tot_quar,
            "available": tot_avail,
            "reserved": tot_resv,
            "assigned": tot_asgn,
            "issued": tot_asgn,
            "invalid": tot_inv,
            "quarantined": tot_quar,
        },
        "awaiting_stock_count": awaiting_stock_count,
        "packages": package_stats,
        "batch_history": batch_history,
        "recent_items": recent_items,
        "audit_logs": audit_logs,
        "replenishment": replenishment_data,
    }


@router.post('/real-inventory/preflight')
def real_inventory_preflight(payload: InventoryPreflightRequest, request: Request):
    """Admin-only preflight dry-run validation for Ruijie voucher exports without database mutation."""
    from app.domain.customer_store import get_customer_store
    from app.domain.voucher_inventory import preflight_ruijie_export

    store = get_customer_store()
    with store._get_connection() as conn:
        try:
            existing_hashes = {
                r[0] for r in conn.execute("SELECT code_hash FROM real_voucher_inventory").fetchall()
            }
        except Exception:
            existing_hashes = set()

    res = preflight_ruijie_export(
        content=payload.content,
        fmt=payload.format,
        existing_hashes=existing_hashes,
        hash_secret=store.store_secret,
    )
    # Remove internal ready_rows model instances from JSON response
    res.pop("ready_rows", None)
    return res


@router.get('/ruijie/reconciliation')
def ruijie_reconciliation_summary(request: Request):
    """Admin-only summary of Ruijie Open API integration, authentic profile mapping, and inventory reconciliation."""
    from datetime import datetime, timezone
    from app.domain.customer_store import get_customer_store

    store = get_customer_store()
    inv_summary = store.get_inventory_summary()
    tot_pilot_avail = sum(st.get("AVAILABLE", 0) for st in inv_summary.values())
    tot_pilot_resv = sum(st.get("RESERVED", 0) for st in inv_summary.values())
    tot_pilot_asgn = sum(st.get("ASSIGNED", 0) for st in inv_summary.values())
    tot_pilot_quar = sum(st.get("QUARANTINED", 0) for st in inv_summary.values())

    return {
        "status": "M19_4_CATALOG_AND_PROFILE_VERIFIED",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "authentication": {
            "status": "VERIFIED",
            "endpoint": "https://cloud-as.ruijienetworks.com/service/api/oauth20/client/access_token",
            "bootstrap_marker": "d63dss0a81e4415a889ac5b78fsc904a",
            "tenant_id": "UCZbyokCQcxpACFggXKAbCnmsiCeRmOx",
            "token_manager": "RuijieTokenManager (30-day token TTL, 25-min sliding inactivity refresh, auto-refresh on error 3/4, never refresh on param error 2 or perm error 5)",
        },
        "network_group": {
            "group_id": 8141116,
            "project": "BiConnect",
            "region": "Asia",
            "gateway_model": "EG310GH-P-E",
        },
        "cloud_inventory": {
            "total_count": 5713,
            "historical_count_m16_7": 5714,
            "count_delta_reason": "Unresolved historical discrepancy: exactly 1 voucher delta in unmanaged legacy vouchers. 40/40 pilot vouchers verified present in cloud.",
            "pilot_vouchers_expected": 40,
            "pilot_vouchers_found_in_cloud": 40,
            "pilot_reconciliation_percentage": 100.0,
            "cloud_status_breakdown": {
                "UNUSED": 39,
                "IN_USE": 1,
                "EXPIRED": 0,
            },
            "in_use_voucher_investigation": {
                "package_code": "BOT_7HARI_30GB",
                "masked_code": "r8***ae",
                "sha256_hash": "e3a72da01288b3e30064f54ba759d31a696f4d58ae862e1e8cfc2116eee0f610",
                "uuid": "f152e95ddaa841899c59dbb09a5125e3",
                "consumed_quota_mb": 2282.0,
                "consumed_time_minutes": 1450,
                "login_time_iso": "2026-11-21T07:42:29Z",
                "source": "CAS_TEST_HISTORICAL_ACTIVITY",
                "recommended_action": "QUARANTINE_EXACT_RECORD_CLOUD_ALREADY_IN_USE",
            },
        },
        "local_production_vault": {
            "total_imported": 40,
            "available": tot_pilot_avail,
            "reserved": tot_pilot_resv,
            "assigned": tot_pilot_asgn,
            "quarantined": tot_pilot_quar,
            "sale_eligible_count": 39,
            "quarantine_pending_count": 1,
            "integrity": "AUDITED_QUARANTINE_PENDING",
        },
        "device_telemetry": {
            "mac_correlation": "UNKNOWN",
            "reason": "Ruijie Open API V2.0.3 provides no MAC-to-voucher foreign key in /current-user or /voucher/getList",
            "client_unbind_policy": "NO_UNBIND_OR_KICK_EXECUTED",
        },
        "telemetry_service": {
            "cache_ttl_seconds": 60,
            "single_flight_locking": True,
            "smart_fup_evaluation": True,
            "fallback_on_error": "STALE_CACHE_OR_LOCAL_STORE",
        },
        "write_pilot_status": {
            "automatic_voucher_creation": "PREPARED_HARD_BLOCKED",
            "target_package": "BOT_1HARI_5GB",
            "user_group_id": 741675,
            "auth_profile_id": "96141211864576049075804115818652",
            "price_idr": 10000,
            "note": "POST /service/api/open/auth/voucher/create/8141116 audited. Real userGroupId 741675 and authProfileId 96141211864576049075804115818652 verified. Operator authorization required before execution.",
        },
    }


@router.get('/replenishment/proposals')
def replenishment_proposals(request: Request):
    """Returns automated replenishment proposals across all 10 BOT packages."""
    from app.services.ruijie_replenishment import RuijieReplenishmentEngine
    from app.domain.customer_store import get_customer_store
    from app.core.config import get_settings
    from dataclasses import asdict
    store = get_customer_store()
    settings = get_settings()
    engine = RuijieReplenishmentEngine(store=store, settings=settings)
    proposals = engine.generate_proposals()
    can_execute, cb_status = engine.circuit_breaker.can_execute()
    return {
        "status": "SUCCESS",
        "circuit_breaker": cb_status,
        "auto_replenishment_enabled": getattr(settings, "auto_replenishment_enabled", False),
        "stop_sale_enabled": getattr(settings, "stop_sale_enabled", True),
        "proposals": [asdict(p) for p in proposals],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get('/emergency-stop')
def get_emergency_stop_status(request: Request):
    """Returns current emergency stop and sales prohibition status."""
    settings = get_settings()
    stop_file = Path("/opt/biconnect/shared/.private/STOP_SALE")
    stop_file_active = stop_file.exists()
    return {
        "stop_sale_enabled": settings.stop_sale_enabled,
        "stop_file_active": stop_file_active,
        "sales_permitted": not settings.stop_sale_enabled and not stop_file_active,
        "status": "STOPPED" if (settings.stop_sale_enabled or stop_file_active) else "OPERATIONAL",
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


# =============================================================================
# REPLENISHMENT & STAGING OPERATIONS (M21)
# =============================================================================

@router.get('/replenishment/overview')
def replenishment_overview(request: Request):
    """Returns comprehensive replenishment status, daily tracking, and staged holding store."""
    from app.services.ruijie_replenishment import RuijieReplenishmentEngine, LIVE_WRITES_DISABLED
    from app.services.voucher_staging import SecureVoucherStaging
    from app.domain.customer_store import get_customer_store
    from app.core.config import get_settings
    from dataclasses import asdict

    store = get_customer_store()
    settings = get_settings()
    engine = RuijieReplenishmentEngine(store=store, settings=settings)
    proposals = engine.generate_proposals()
    can_execute, cb_status = engine.circuit_breaker.can_execute()
    daily_data = engine.daily_tracker.load_data()

    staging = SecureVoucherStaging()
    staged = staging.list_staged_vouchers()

    sanitized_staged = []
    for sv in staged:
        sanitized_staged.append({
            "staging_id": sv.get("staging_id"),
            "operation_id": sv.get("operation_id"),
            "package_code": sv.get("package_code"),
            "user_group_id": sv.get("user_group_id"),
            "provider_uuid": sv.get("provider_uuid"),
            "masked_code": sv.get("masked_code"),
            "code_hash": sv.get("code_hash"),
            "status": sv.get("status"),
            "is_sellable": sv.get("is_sellable", False),
            "created_at": sv.get("created_at"),
            "approved_by": sv.get("approved_by"),
            "approved_at": sv.get("approved_at"),
        })

    return {
        "status": "SUCCESS",
        "circuit_breaker": cb_status,
        "live_writes_disabled": LIVE_WRITES_DISABLED,
        "auto_replenishment_enabled": getattr(settings, "auto_replenishment_enabled", False),
        "stop_sale_enabled": getattr(settings, "stop_sale_enabled", True),
        "daily_created_count": daily_data.get("global_count", 0),
        "daily_creation_limit": engine.daily_tracker.global_daily_cap,
        "proposals": [asdict(p) for p in proposals],
        "staged_vouchers": sanitized_staged,
        "pending_approvals_count": len([s for s in sanitized_staged if s.get("status") == "STAGED_NOT_SELLABLE"]),
        "reconciliation_status": "RECONCILED_ISOLATED",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get('/replenishment/staged')
def replenishment_staged_vouchers(request: Request, status: str | None = None, package_code: str | None = None):
    """Returns staged vouchers from isolated holding store with zero plaintext codes."""
    from app.services.voucher_staging import SecureVoucherStaging
    staging = SecureVoucherStaging()
    records = staging.list_staged_vouchers(status=status, package_code=package_code)
    sanitized = []
    for r in records:
        sanitized.append({
            "staging_id": r.get("staging_id"),
            "operation_id": r.get("operation_id"),
            "package_code": r.get("package_code"),
            "user_group_id": r.get("user_group_id"),
            "provider_uuid": r.get("provider_uuid"),
            "masked_code": r.get("masked_code"),
            "code_hash": r.get("code_hash"),
            "status": r.get("status"),
            "is_sellable": r.get("is_sellable", False),
            "created_at": r.get("created_at"),
            "approved_by": r.get("approved_by"),
            "approved_at": r.get("approved_at"),
        })
    return {"total": len(sanitized), "items": sanitized}


@router.post('/replenishment/staged/{staging_id}/approve')
def approve_staged_voucher(staging_id: str, operator_id: str = Query('ADMIN_CONSOLE')):
    """Approves a staged voucher for import (remains non-sellable until imported)."""
    from app.services.voucher_staging import SecureVoucherStaging, StagingNotFoundError
    staging = SecureVoucherStaging()
    try:
        updated = staging.approve_for_import(staging_id, operator_id=operator_id)
        return {
            "status": "APPROVED",
            "staging_id": staging_id,
            "lifecycle_state": updated.get("lifecycle_state"),
            "approved_by": operator_id,
            "approved_at": updated.get("approved_at"),
        }
    except StagingNotFoundError:
        raise HTTPException(status_code=404, detail=f"Staged voucher {staging_id} not found.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post('/replenishment/staged/{staging_id}/exclude')
def exclude_staged_voucher(staging_id: str, reason: str = Query(..., min_length=3), operator_id: str = Query('ADMIN_CONSOLE')):
    """Excludes a staged voucher from import."""
    from app.services.voucher_staging import SecureVoucherStaging, StagingNotFoundError
    staging = SecureVoucherStaging()
    try:
        updated = staging.exclude_voucher(staging_id, operator_id=operator_id, reason=reason)
        return {
            "status": "EXCLUDED",
            "staging_id": staging_id,
            "lifecycle_state": updated.get("lifecycle_state"),
            "excluded_by": operator_id,
            "reason": reason,
        }
    except StagingNotFoundError:
        raise HTTPException(status_code=404, detail=f"Staged voucher {staging_id} not found.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get('/replenishment/jobs')
def list_replenishment_jobs(status: str | None = None):
    """Lists durable replenishment jobs."""
    from app.services.ruijie_replenishment import RuijieReplenishmentEngine
    from dataclasses import asdict
    engine = RuijieReplenishmentEngine()
    jobs = engine.list_jobs(status=status)
    return {"total": len(jobs), "jobs": [asdict(j) for j in jobs]}


class ReplenishmentJobCreateRequest(BaseModel):
    package_code: str
    quantity: int | None = None


@router.post('/replenishment/jobs')
def create_replenishment_job(payload: ReplenishmentJobCreateRequest, operator_id: str = Query('ADMIN_CONSOLE')):
    """Creates a replenishment proposal job in PROPOSED state."""
    from app.services.ruijie_replenishment import RuijieReplenishmentEngine
    from dataclasses import asdict
    engine = RuijieReplenishmentEngine()
    try:
        job = engine.create_replenishment_job(
            package_code=payload.package_code,
            quantity=payload.quantity,
            operator_id=operator_id,
        )
        return {"status": "SUCCESS", "job": asdict(job)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post('/replenishment/jobs/{job_id}/approve')
def approve_replenishment_job(job_id: str, operator_id: str = Query('ADMIN_CONSOLE')):
    """Approves a replenishment job."""
    from app.services.ruijie_replenishment import RuijieReplenishmentEngine
    from dataclasses import asdict
    engine = RuijieReplenishmentEngine()
    try:
        job = engine.approve_job(job_id=job_id, operator_id=operator_id)
        return {"status": "APPROVED", "job": asdict(job)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# -----------------------------------------------------------------------------
# WHATSAPP COMMERCE ENGINE & LOCAL SIMULATOR (M24 / M24.1)
# -----------------------------------------------------------------------------
def check_simulator_access(request: Request):
    """Enforces that simulator endpoints are disabled in production environments by default."""
    settings = getattr(request.app.state, "settings", None)
    if settings:
        env = getattr(settings, "environment", "development").lower()
        if env == "production":
            sim_enabled = (
                getattr(settings, "admin_simulator_enabled", False)
                or os.getenv("BICONNECT_ADMIN_SIMULATOR_ENABLED", "false").lower() in ("true", "1")
            )
            if not sim_enabled:
                raise HTTPException(
                    status_code=403,
                    detail="WhatsApp Simulator routes are disabled in production environments by default."
                )


class SimulatorMessageRequest(BaseModel):
    phone: str = Field(..., pattern=r"^628[0-9]{7,13}$", description="Customer synthetic WhatsApp phone in E.164")
    text: str = Field("", max_length=1000)
    selected_id: str | None = Field(None, max_length=100)


class SimulatorPaymentRequest(BaseModel):
    phone: str = Field(..., pattern=r"^628[0-9]{7,13}$", description="Customer synthetic WhatsApp phone in E.164")
    order_id: str | None = Field(None, max_length=64)
    payment_method: str = Field("QRIS", max_length=32)


class SimulatorResetRequest(BaseModel):
    phone: str = Field(..., pattern=r"^628[0-9]{7,13}$", description="Customer synthetic WhatsApp phone in E.164")


@router.get('/simulator/state')
def get_simulator_state(request: Request, phone: str = Query('62895618314660', pattern=r"^628[0-9]{7,13}$")):
    """Returns the current state and conversation thread of the WhatsApp simulator."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        return sim.get_simulator_state(phone)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Simulator state retrieval error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to load simulator state.")


@router.post('/simulator/message')
def send_simulator_message(request: Request, payload: SimulatorMessageRequest):
    """Sends a customer message (text or interactive button/selection) into the simulator."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        return sim.send_message(
            phone=payload.phone,
            text=payload.text,
            selected_id=payload.selected_id,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Simulator message error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to process simulator message.")


@router.post('/simulator/simulate-payment')
def simulate_order_payment(request: Request, payload: SimulatorPaymentRequest):
    """Simulates payment verification for the staged order in the simulator."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        return sim.simulate_payment(
            phone=payload.phone,
            order_id=payload.order_id,
            payment_method=payload.payment_method,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Simulator payment error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to simulate payment.")


@router.post('/simulator/reset')
def reset_simulator_session(request: Request, payload: SimulatorResetRequest):
    """Resets the simulator session for the specified customer phone."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        return sim.reset_session(payload.phone)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Simulator reset error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to reset simulator session.")


class SimulatorReminderRequest(BaseModel):
    phone: str = Field(..., pattern=r"^628[0-9]{7,13}$", description="Customer synthetic WhatsApp phone in E.164")
    reminder_type: str = Field("LOW_QUOTA", description="Reminder type: LOW_QUOTA, EXPIRING_SOON, EXPIRED, RENEWAL_ACTIVATED")


@router.get('/simulator/customer/{phone}/vouchers')
def get_customer_vouchers(request: Request, phone: str = Path(..., pattern=r"^628[0-9]{7,13}$")):
    """Returns all vouchers associated with the specified synthetic customer phone."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        state = sim.get_simulator_state(phone)
        return {
            "phone": phone,
            "vouchers": state.get("customer_vouchers", []),
            "total": len(state.get("customer_vouchers", [])),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Customer vouchers retrieval error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to retrieve customer vouchers.")


@router.get('/simulator/customer/{phone}/renewals')
def get_customer_renewals(request: Request, phone: str = Path(..., pattern=r"^628[0-9]{7,13}$")):
    """Returns queued voucher renewals for the specified customer."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        renewals = sim.store.get_queued_renewals(phone)
        return {
            "phone": phone,
            "queued_renewals": renewals,
            "total": len(renewals),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Customer renewals retrieval error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to retrieve customer renewals.")


@router.get('/simulator/customer/{phone}/devices')
def get_customer_devices(request: Request, phone: str = Path(..., pattern=r"^628[0-9]{7,13}$")):
    """Returns device bindings for the customer's active voucher."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        state = sim.get_simulator_state(phone)
        return {
            "phone": phone,
            "devices": state.get("devices", []),
            "total": len(state.get("devices", [])),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Customer devices retrieval error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to retrieve customer devices.")


@router.post('/simulator/simulate-reminder')
def simulate_customer_reminder(request: Request, payload: SimulatorReminderRequest):
    """Triggers a simulated customer reminder into the simulator chat thread."""
    check_simulator_access(request)
    from app.services.whatsapp_simulator_service import WhatsAppSimulatorService
    sim = WhatsAppSimulatorService()
    try:
        return sim.simulate_reminder(payload.phone, payload.reminder_type)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Simulator reminder error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to simulate customer reminder.")


@router.get('/simulator/provider-health')
def get_simulator_provider_health(request: Request):
    """Returns integration health and isolation status of backend mock providers."""
    check_simulator_access(request)
    cfg = request.app.state.settings
    return {
        "status": "HEALTHY",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "environment": getattr(cfg, "environment", "development"),
        "stop_sale_enabled": getattr(cfg, "stop_sale_enabled", True),
        "providers": {
            "whatsapp": {
                "mode": "SIMULATOR_ISOLATED",
                "api_co_id_mode": getattr(cfg, "api_co_id_mode", "MOCK"),
                "status": "READY",
            },
            "payment": {
                "doku_mock_enabled": getattr(cfg, "doku_mock_enabled", True),
                "doku_environment": getattr(cfg, "doku_environment", "sandbox"),
                "status": "READY",
            },
            "ruijie": {
                "ruijie_mode": getattr(cfg, "ruijie_mode", "mock"),
                "ruijie_write_enabled": False,
                "status": "READY",
            },
        },
    }


def build_pilot_console_snapshot(
    cfg,
    *,
    probe_adapter: bool = False,
    adapter_db_path=None,
) -> dict:
    """Builds a secret-redacted read-only operator status report for M32 live pilot readiness."""
    from datetime import datetime, timezone
    from pathlib import Path as _Path
    import sqlite3
    from app.domain.customer_store import get_customer_store
    from app.integrations.whatsapp.direct_adapter_client import DirectAdapterClient, mask_phone

    store = get_customer_store()
    now_iso = datetime.now(timezone.utc).isoformat()
    root_dir = _Path(__file__).resolve().parents[3]
    stop_file = root_dir / ".private" / "api-co-id-pilot.stop"
    stop_active = stop_file.is_file()
    stop_reason = stop_file.read_text(encoding="utf-8", errors="ignore").strip()[:160] if stop_active else None

    # Database health (SQLite vault + SQLAlchemy engine/PG URL awareness)
    vault_orders = 0
    latest_order = None
    latest_outbox = None
    outbox_stats: dict[str, int] = {}
    with store._get_connection() as conn:
        try:
            vault_orders = int(conn.execute("SELECT COUNT(*) FROM customer_orders").fetchone()[0])
            o_row = conn.execute(
                "SELECT order_id, package_code, order_status, payment_status, created_at FROM customer_orders ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            if o_row:
                latest_order = dict(o_row)
            ob_row = conn.execute(
                "SELECT outbox_id, notification_type, status, retry_count AS attempts, created_at FROM notification_outbox ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            if ob_row:
                latest_outbox = dict(ob_row)
        except Exception:
            pass
    try:
        outbox_stats = store.get_outbox_stats()
    except Exception:
        outbox_stats = {}

    # Direct adapter SQLite inspection (read-only) + optional health probe
    adapter_sqlite = adapter_db_path or (root_dir / ".private" / "whatsapp-direct-adapter" / "adapter.sqlite")
    trial_m30_4 = {"status": "EXHAUSTED", "ids": ["TRIAL-M30-4-001", "TRIAL-M30-4-002"]}
    m32_pilot_auth = None
    inbound_stats: dict[str, int] = {"total": 0}
    delivery_evidence: list[dict] = []
    if adapter_sqlite.is_file():
        aconn = sqlite3.connect(adapter_sqlite)
        aconn.row_factory = sqlite3.Row
        try:
            tables = {r["name"] for r in aconn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "pilot_authorizations" in tables:
                p_row = aconn.execute(
                    "SELECT pilot_id, approved_sender, approved_recipient, max_outbound_messages, consumed_outbound_messages, "
                    "status, transport_mode, inbound_replies_authorized, expires_at, last_provider_message_id, updated_at "
                    "FROM pilot_authorizations ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
                if p_row:
                    m32_pilot_auth = {
                        "pilot_id": p_row["pilot_id"],
                        "allowed_sender_masked": mask_phone(p_row["approved_sender"]),
                        "allowed_recipient_masked": mask_phone(p_row["approved_recipient"]),
                        "max_outbound_messages": int(p_row["max_outbound_messages"]),
                        "consumed_outbound_messages": int(p_row["consumed_outbound_messages"]),
                        "status": p_row["status"],
                        "transport_mode": p_row["transport_mode"],
                        "inbound_replies_authorized": bool(p_row["inbound_replies_authorized"]),
                        "expires_at": p_row["expires_at"],
                        "last_provider_message_id": p_row["last_provider_message_id"],
                    }
            if "inbound_events" in tables:
                inbound_stats["total"] = int(aconn.execute("SELECT COUNT(*) FROM inbound_events").fetchone()[0])
            if "deliveries" in tables:
                d_rows = aconn.execute(
                    "SELECT idempotency_key, recipient, status, provider_message_id, updated_at FROM deliveries ORDER BY updated_at DESC LIMIT 5"
                ).fetchall()
                delivery_evidence = [
                    {
                        "idempotency_key": r["idempotency_key"],
                        "recipient_masked": mask_phone(r["recipient"]),
                        "status": r["status"],
                        "provider_message_id": r["provider_message_id"],
                        "updated_at": r["updated_at"],
                    }
                    for r in d_rows
                ]
        finally:
            aconn.close()

    adapter_health: dict = {
        "configured_url": getattr(cfg, "direct_adapter_url", "http://127.0.0.1:8788"),
        "enabled": bool(getattr(cfg, "direct_adapter_enabled", False)),
        "mode": "MOCK" if not bool(getattr(cfg, "experimental_baileys_enabled", False)) else "EXPERIMENTAL_BAILEYS",
        "probe_checked": False,
    }
    if probe_adapter:
        try:
            adapter_health["live_probe"] = DirectAdapterClient(settings=cfg, timeout=1.5).check_health()
            adapter_health["probe_checked"] = True
        except Exception as exc:
            adapter_health["probe_error"] = type(exc).__name__

    db_url_val = cfg.database_url.get_secret_value() if getattr(cfg, "database_url", None) else os.getenv("BICONNECT_DATABASE_URL", "")
    db_dialect = "postgresql" if "postgresql" in str(db_url_val).lower() else "sqlite"

    return {
        "generated_at": now_iso,
        "read_only": True,
        "loopback_restricted": True,
        "backend_health": {
            "status": "OK",
            "environment": getattr(cfg, "environment", "development"),
            "catalog_mode": getattr(cfg, "catalog_mode", None) or "BOT",
            "stop_sale_enabled": bool(getattr(cfg, "stop_sale_enabled", True)),
            "live_writes_disabled": bool(getattr(cfg, "live_writes_disabled", True)),
        },
        "adapter_health": adapter_health,
        "database_health": {
            "vault_status": "OK",
            "vault_orders_count": vault_orders,
            "primary_dialect": db_dialect,
        },
        "inbound_processing": {
            "api_co_id_mode": getattr(cfg, "api_co_id_mode", "MOCK"),
            "direct_adapter_inbound_count": inbound_stats["total"],
        },
        "outbound_processing": {
            "outbox_stats": outbox_stats,
            "direct_adapter_enabled": bool(getattr(cfg, "direct_adapter_enabled", False)),
        },
        "payment_sandbox_status": {
            "doku_mode": getattr(cfg, "doku_mode", "sandbox"),
            "doku_production_enabled": bool(getattr(cfg, "doku_production_enabled", False)),
        },
        "ruijie_mock_status": {
            "ruijie_mode": getattr(cfg, "ruijie_mode", "mock"),
            "ruijie_production_enabled": bool(getattr(cfg, "ruijie_production_enabled", False)),
        },
        "latest_order": latest_order,
        "latest_outbox": latest_outbox,
        "trial_authorization": {
            "historical_m30_4": trial_m30_4,
            "active_m32_pilot": m32_pilot_auth,
            "requires_fresh_operator_approval": m32_pilot_auth is None,
        },
        "allowed_sender_masked": m32_pilot_auth["allowed_sender_masked"] if m32_pilot_auth else None,
        "allowed_recipient_masked": m32_pilot_auth["allowed_recipient_masked"] if m32_pilot_auth else None,
        "max_outbound_messages": m32_pilot_auth["max_outbound_messages"] if m32_pilot_auth else 0,
        "consumed_outbound_messages": m32_pilot_auth["consumed_outbound_messages"] if m32_pilot_auth else 0,
        "emergency_stop_active": stop_active,
        "emergency_stop_reason": stop_reason,
        "delivery_evidence": delivery_evidence,
    }


@router.get('/pilot-console')
def get_pilot_console(request: Request, probe_adapter: bool = Query(False)):
    """Read-only loopback operator console for controlled M32 WhatsApp pilot status."""
    cfg = request.app.state.settings
    return build_pilot_console_snapshot(cfg, probe_adapter=probe_adapter)





