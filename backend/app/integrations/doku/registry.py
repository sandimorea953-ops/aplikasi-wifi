"""DOKU Payment Adapter Registry and Dynamic Eligibility Engine.

Dynamically selects payment methods based on:
1. Feature flags in settings
2. Minimum channel transaction amounts (e.g. VA requires >= Rp10.000)
3. Zero price alteration policy (2GB stays Rp6.000, 190GB stays Rp200.000)
"""
from app.domain.order_snapshot import OrderSnapshot
from app.integrations.doku.base import BasePaymentAdapter, PaymentMethod
from app.integrations.doku.bjb_va_adapter import BjbVirtualAccountAdapter
from app.integrations.doku.bri_va_adapter import BriVirtualAccountAdapter
from app.integrations.doku.checkout_adapter import CheckoutPaymentAdapter
from app.integrations.doku.paychat_adapter import PayChatPaymentAdapter


def get_all_adapters(settings) -> list[BasePaymentAdapter]:
    """Returns all instantiated adapters."""
    return [
        CheckoutPaymentAdapter(settings),
        BriVirtualAccountAdapter(settings),
        BjbVirtualAccountAdapter(settings),
        PayChatPaymentAdapter(settings),
    ]


def get_adapter_by_method(method: PaymentMethod | str, settings) -> BasePaymentAdapter:
    """Finds adapter by method enum or name."""
    m_str = method.value if isinstance(method, PaymentMethod) else str(method).upper()
    for adapter in get_all_adapters(settings):
        if adapter.method.value == m_str:
            return adapter
    # Default fallback to QRIS Checkout
    return CheckoutPaymentAdapter(settings)


def get_eligible_payment_adapters(order: OrderSnapshot, settings) -> list[BasePaymentAdapter]:
    """Filters adapters strictly by minimum amount and enabled state.
    
    Guarantees:
    - Order price is NEVER modified to meet a channel's threshold.
    - For Rp6.000 (2GB): returns [QRIS] only (VA min is Rp10.000).
    - For >= Rp10.000: returns [QRIS, BRI_VA, BJB_VA].
    """
    eligible = []
    for adapter in get_all_adapters(settings):
        if adapter.is_eligible(order):
            eligible.append(adapter)
    return eligible
