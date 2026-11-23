"""WhatsApp Local & Developer Simulator Service.

Provides an isolated developer & operator simulation environment that directly
invokes the real CustomerSessionRouter and commerce domain logic without sending
external network requests to WhatsApp or Ruijie Cloud.
"""
from dataclasses import asdict
from datetime import datetime, timezone
import logging
import os
import re
import time
from typing import Any
import uuid

from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import CustomerDataStore, get_customer_store
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus, VoucherSnapshot
from app.domain.packages import BOT_PACKAGES, InternetPackage, get_package_by_code
from app.domain.whatsapp_contract import CustomerInboundMessage, CustomerMessageType, CustomerOutboundMessage, normalize_phone
from app.services.customer_router import CustomerSessionRouter, mask_phone

logger = logging.getLogger("biconnect.whatsapp_simulator")

STANDARD_SIMULATOR_CUSTOMERS = [
    {
        "phone": "62895618314660",
        "name": "Operator / QA Lead",
        "description": "Akun pengujian utama nomor admin / QA",
        "role": "operator",
    },
    {
        "phone": "6281234567890",
        "name": "Pelanggan Hotspot A",
        "description": "Pengguna reguler paket 1 HP (5 GB s/d 150 GB)",
        "role": "single_device",
    },
    {
        "phone": "6285123456789",
        "name": "Pelanggan Hotspot B",
        "description": "Pengguna multi-perangkat (BOT_2AKUN_150GB)",
        "role": "multi_device",
    },
    {
        "phone": "6289999999999",
        "name": "Pelanggan Hotspot C",
        "description": "Skenario perpanjangan voucher / renewal queue",
        "role": "renewal",
    },
]


class WhatsAppSimulatorService:
    """Singleton-style service managing WhatsApp commerce simulation sessions."""

    _instance = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, store: CustomerDataStore | None = None):
        if self._initialized:
            return
        self.store = store or get_customer_store()
        self._routers: dict[str, CustomerSessionRouter] = {}
        self._threads: dict[str, list[dict[str, Any]]] = {}
        self._initialized = True

    def get_router(self, phone: str) -> CustomerSessionRouter:
        clean = normalize_phone(phone)
        if clean not in self._routers:
            router = CustomerSessionRouter(
                recipient=clean,
                store=self.store,
                allow_simulated_payment=True,
                packages=BOT_PACKAGES,
            )
            self._routers[clean] = router
            # Seed initial greeting if thread is empty
            if clean not in self._threads:
                self._threads[clean] = []
        return self._routers[clean]

    def get_thread(self, phone: str) -> list[dict[str, Any]]:
        clean = normalize_phone(phone)
        return self._threads.get(clean, [])

    def reset_session(self, phone: str) -> dict[str, Any]:
        """Resets the customer conversation session to initial MENU state."""
        clean = normalize_phone(phone)
        router = self.get_router(clean)
        router.state = "MENU"
        router.current_order = None
        router.last_selected_pkg = None
        router.active_demo_voucher = None
        router.last_interactive = router.get_menu_interactive()
        router.action_token = None
        router.pending_unbind_voucher = None
        router.pending_unbind_mac = None

        # Reset thread with initial welcome message
        welcome_outbound = router.process_inbound(
            CustomerInboundMessage.from_simulator(clean, text="menu")
        )
        self._threads[clean] = [
            {
                "id": f"msg-{uuid.uuid4().hex[:8]}",
                "direction": "outbound",
                "sender": "BiConnect Hotspot Bot",
                "body": welcome_outbound.body_text,
                "phase": welcome_outbound.phase,
                "state": welcome_outbound.state,
                "interactive": welcome_outbound.to_simulator_wire(),
                "timestamp": time.time(),
            }
        ]
        return self.get_simulator_state(clean)

    def get_simulator_state(self, phone: str) -> dict[str, Any]:
        """Retrieves comprehensive simulator state for the given customer phone."""
        clean = normalize_phone(phone)
        router = self.get_router(clean)
        thread = self.get_thread(clean)

        # If thread empty, initialize with menu
        if not thread:
            outbound = router.process_inbound(
                CustomerInboundMessage.from_simulator(clean, text="menu")
            )
            thread = [
                {
                    "id": f"msg-{uuid.uuid4().hex[:8]}",
                    "direction": "outbound",
                    "sender": "BiConnect Hotspot Bot",
                    "body": outbound.body_text,
                    "phase": outbound.phase,
                    "state": outbound.state,
                    "interactive": outbound.to_simulator_wire(),
                    "timestamp": time.time(),
                }
            ]
            self._threads[clean] = thread

        # Active order details
        order_info = None
        if router.current_order:
            o = router.current_order
            order_info = {
                "order_id": o.order_id,
                "package_code": o.package_code,
                "package_name": o.package_name,
                "price_idr": o.price_idr,
                "quota_mb": o.quota_mb,
                "duration_minutes": o.duration_minutes,
                "max_devices": o.max_devices,
                "order_status": o.order_status.value if hasattr(o.order_status, "value") else str(o.order_status),
                "payment_status": o.payment_status.value if hasattr(o.payment_status, "value") else str(o.payment_status),
                "payment_method": getattr(o, "payment_method", None) or "MOCK_QRIS",
                "payment_url": getattr(o, "payment_url", None),
                "created_at": o.created_at,
            }

        # Active voucher details
        voucher_info = None
        if router.active_demo_voucher:
            v = router.active_demo_voucher
            voucher_info = {
                "voucher_code_raw": v.code,
                "voucher_code_masked": mask_voucher_code(v.code),
                "hotspot_password": v.hotspot_password,
                "package_code": v.package_code,
                "quota_mb": v.quota_mb,
                "duration_minutes": v.duration_minutes,
                "max_devices": v.max_devices,
                "status": v.status,
            }

        # Official BOT packages list
        packages_list = []
        for p in BOT_PACKAGES:
            dur_label = f"{p.duration_minutes // 1440} Hari" if p.duration_minutes >= 1440 else f"{p.duration_minutes // 60} Jam"
            packages_list.append({
                "code": p.code,
                "display_name": p.display_name or p.code,
                "price_idr": p.price_idr,
                "quota_gb": p.quota_mb // 1024,
                "quota_mb": p.quota_mb,
                "duration_label": dur_label,
                "duration_minutes": p.duration_minutes,
                "speed_mbps": p.speed_mbps,
                "max_devices": p.max_devices,
                "user_group_id": p.user_group_id,
                "auth_profile_id": p.auth_profile_id,
            })

        return {
            "customer": {
                "phone": clean,
                "phone_masked": mask_phone(clean),
            },
            "router_state": router.state,
            "last_selected_package": router.last_selected_pkg.code if router.last_selected_pkg else None,
            "current_order": order_info,
            "active_voucher": voucher_info,
            "thread": thread,
            "packages": packages_list,
            "standard_customers": STANDARD_SIMULATOR_CUSTOMERS,
            "timestamp": time.time(),
        }

    def send_message(
        self,
        phone: str,
        text: str = "",
        selected_id: str | None = None,
    ) -> dict[str, Any]:
        """Sends a customer message (text or interactive button/row click) into the router."""
        clean = normalize_phone(phone)
        router = self.get_router(clean)

        # 1. Record Inbound Message
        inbound_msg = CustomerInboundMessage.from_simulator(
            phone=clean,
            text=text,
            selected_id=selected_id,
        )
        display_text = text or (f"Pilihan: {selected_id}" if selected_id else "")
        if clean not in self._threads:
            self._threads[clean] = []

        self._threads[clean].append({
            "id": inbound_msg.message_id,
            "direction": "inbound",
            "sender": f"Customer ({mask_phone(clean)})",
            "body": display_text,
            "selected_id": selected_id,
            "timestamp": inbound_msg.timestamp,
        })

        # 2. Process via Router
        outbound_msg = router.process_inbound(inbound_msg)

        # 3. Record Outbound Message
        self._threads[clean].append({
            "id": f"msg-{uuid.uuid4().hex[:8]}",
            "direction": "outbound",
            "sender": "BiConnect Hotspot Bot",
            "body": outbound_msg.body_text,
            "phase": outbound_msg.phase,
            "state": outbound_msg.state,
            "interactive": outbound_msg.to_simulator_wire(),
            "order_id": outbound_msg.order_id,
            "timestamp": outbound_msg.timestamp,
        })

        return self.get_simulator_state(clean)

    def simulate_payment(
        self,
        phone: str,
        order_id: str | None = None,
        payment_method: str = "QRIS",
    ) -> dict[str, Any]:
        """Simulates successful payment completion for the customer's staged order."""
        clean = normalize_phone(phone)
        router = self.get_router(clean)

        target_order = None
        if order_id:
            target_order = self.store.get_order(order_id)
        elif router.current_order:
            target_order = router.current_order
        else:
            orders = self.store.get_orders_for_customer(clean, limit=10)
            for o in orders:
                if o.order_status in (OrderStatus.WAITING_PAYMENT, OrderStatus.DRAFT, OrderStatus.CONFIRMED):
                    target_order = o
                    break

        if not target_order:
            return {
                "success": False,
                "error": "Tidak ada pesanan aktif atau menunggu pembayaran untuk disimulasikan pelunasannya.",
                "state": self.get_simulator_state(clean),
            }

        # Mark Order as PAID in Store
        paid_order = target_order.with_status(OrderStatus.PAID, PaymentStatus.PAID)
        self.store.save_order(paid_order)
        router.current_order = paid_order

        # Trigger router payment confirmation
        reply_text, reply_phase, new_state = router.process(text="cek status bayar", selected_id="btn_check_payment")
        router.state = "PAYMENT_CONFIRMED"

        # Record bot delivery in thread
        self._threads[clean].append({
            "id": f"msg-{uuid.uuid4().hex[:8]}",
            "direction": "outbound",
            "sender": "BiConnect Hotspot Bot",
            "body": reply_text,
            "phase": reply_phase,
            "state": router.state,
            "interactive": router.get_payment_confirmed_interactive() if hasattr(router, "get_payment_confirmed_interactive") else None,
            "order_id": target_order.order_id,
            "timestamp": time.time(),
        })

        return {
            "success": True,
            "order_id": target_order.order_id,
            "package_code": target_order.package_code,
            "amount_idr": target_order.price_idr,
            "payment_status": "PAID",
            "voucher": router.active_demo_voucher.code if router.active_demo_voucher else None,
            "voucher_masked": mask_voucher_code(router.active_demo_voucher.code) if router.active_demo_voucher else None,
            "state": self.get_simulator_state(clean),
        }
