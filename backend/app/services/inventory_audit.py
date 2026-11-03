"""Coordinated MOCK inventory decisions. No external transport is permitted here."""
from sqlalchemy import select, func, text
from app.db.models import InventoryLedger, VoucherInventory, now


def record(session, package, action, reason, stock=None, order=None, job=None, before=None, after=None, count=None, at=None):
    session.add(InventoryLedger(package_code=package,action=action,reason=reason,created_at=at or now(),
        inventory_id=stock.id if stock else None,order_id=order.id if order else None,
        job_id=job.id if job else None,before_status=before,after_status=after,available_count=count,source='MOCK'))


class InventoryBusy(Exception):
    pass


def coordinate(session, package):
    if session.bind.dialect.name == 'postgresql':
        # Transaction-scoped, nonblocking: never wait while holding another lock.
        if not session.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext(current_schema()), hashtext(:package))"),{'package':package}):
            raise InventoryBusy()


def candidate(session, package):
    coordinate(session,package)
    # NOWAIT distinguishes a visible AVAILABLE row locked by an uncoordinated writer
    # from an empty result. In particular, NEVER use SKIP LOCKED to prove emptiness.
    return session.scalar(select(VoucherInventory).where(VoucherInventory.package_code==package,
        VoucherInventory.status=='AVAILABLE').order_by(VoucherInventory.created_at,VoucherInventory.id)
        .with_for_update(nowait=True).limit(1))


def count_available(session,package):
    return session.scalar(select(func.count()).select_from(VoucherInventory).where(
        VoucherInventory.package_code==package,VoucherInventory.status=='AVAILABLE'))
