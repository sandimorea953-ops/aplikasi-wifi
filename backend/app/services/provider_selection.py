from sqlalchemy import select

from app.db.models import Payment


def has_other_provider(session, order_id, provider: str) -> bool:
    """Call only while holding the order row lock; no provider auto-switch."""
    return session.scalar(select(Payment.id).where(
        Payment.order_id == order_id, Payment.provider != provider).limit(1)) is not None
