from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.admin_auth import require_admin
from app.db.models import Order, OrderStatus
from app.db.session import get_session
from app.domain.packages import PACKAGES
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
    if package and package not in {item.code for item in PACKAGES}:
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
def packages():
    return [item.model_dump() for item in PACKAGES]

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
    if package and package not in {p.code for p in PACKAGES}:raise HTTPException(422,'Unknown package')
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

@router.get('/unbind-tickets')
def unbind_tickets(status: str | None = None):
    from app.domain.customer_store import get_customer_store
    store = get_customer_store()
    items = store.get_unbind_requests_by_status(status=status)
    return {"total": len(items), "items": items}


@router.get('/unbind-tickets/{request_id}')
def unbind_ticket_detail(request_id: str):
    from app.domain.customer_store import get_customer_store
    store = get_customer_store()
    ticket = store.get_unbind_request_by_id(request_id)
    if not ticket:
        raise HTTPException(404, f"Unbind request '{request_id}' not found")
    return ticket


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

