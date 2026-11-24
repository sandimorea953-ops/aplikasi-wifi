"""WhatsApp Local & Developer Simulator Service.

Provides an isolated developer & operator simulation environment that directly
invokes the real CustomerSessionRouter and commerce domain logic without sending
external network requests to WhatsApp or Ruijie Cloud.
"""
from dataclasses import asdict, replace
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import threading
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


class SecurityViolationError(RuntimeError):
    """Raised when an unauthorized or unsafe database path is attached to the simulator."""
    pass


def get_simulator_vault_path() -> Path:
    """Returns the dedicated, isolated database path for simulator commerce data."""
    env_path = os.getenv("BICONNECT_SIMULATOR_DB_PATH")
    if env_path:
        return Path(env_path)
    base_dir = Path(__file__).resolve().parents[3] / ".private"
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir / "simulator_vault.sqlite"


ALLOWED_SIMULATOR_PREFIXES = (
    "628956183",  # Admin / QA Lead range
    "628123456",  # Single device test customer
    "628512345",  # Multi-device test customer
    "628999999",  # Renewal test customer
    "628000000",  # General synthetic
    "628888888",  # Stress / concurrency test range
)


def is_synthetic_phone(phone: str) -> bool:
    """Validates whether a phone number belongs to the authorized synthetic test range."""
    clean = normalize_phone(phone)
    if not clean.isdigit() or len(clean) < 10 or len(clean) > 16:
        return False
    if not clean.startswith("628"):
        return False
    return any(clean.startswith(p) for p in ALLOWED_SIMULATOR_PREFIXES)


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

    @classmethod
    def reset_instance(cls):
        """Resets the singleton instance for isolated test execution."""
        cls._instance = None

    def __init__(self, store: CustomerDataStore | None = None):
        if getattr(self, "_initialized", False):
            return

        target_store = store
        if target_store is None:
            target_store = CustomerDataStore(get_simulator_vault_path())

        # FAIL-CLOSED AUDIT CHECK: Strictly prohibit production customer_vault.sqlite
        resolved_db = str(Path(target_store.db_path).resolve()).replace("\\", "/")
        if "customer_vault.sqlite" in resolved_db and not ("test" in resolved_db.lower() or "simulator" in resolved_db.lower()):
            raise SecurityViolationError(
                f"SECURITY VIOLATION: WhatsAppSimulatorService cannot attach to production customer vault {resolved_db}. "
                "Simulator must use dedicated simulator_vault.sqlite to guarantee zero contamination of production records."
            )

        self.store = target_store
        self._routers: dict[str, CustomerSessionRouter] = {}
        self._threads: dict[str, list[dict[str, Any]]] = {}
        self._phone_locks: dict[str, threading.Lock] = {}
        self._global_lock = threading.Lock()
        self._initialized = True

    def _get_phone_lock(self, clean_phone: str) -> threading.Lock:
        with self._global_lock:
            if clean_phone not in self._phone_locks:
                self._phone_locks[clean_phone] = threading.Lock()
            return self._phone_locks[clean_phone]

    def get_router(self, phone: str) -> CustomerSessionRouter:
        clean = normalize_phone(phone)
        if clean not in self._routers:
            router = CustomerSessionRouter(
                recipient=clean,
                store=self.store,
                allow_simulated_payment=True,
                packages=BOT_PACKAGES,
                auto_unbind_simulated=True,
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
        """Resets the customer conversation session to initial MENU state and cancels unfulfilled simulator drafts."""
        clean = normalize_phone(phone)
        phone_lock = self._get_phone_lock(clean)
        with phone_lock:
            router = self.get_router(clean)
            
            # Cancel active draft orders in simulator store
            if router.current_order:
                try:
                    cancelled = router.current_order.with_status(OrderStatus.CANCELLED, PaymentStatus.FAILED)
                    self.store.save_order(cancelled)
                except Exception:
                    pass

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

    def reset_all_simulator_state(self):
        """Wipes all simulator in-memory state and simulator-scoped database records."""
        with self._global_lock:
            self._routers.clear()
            self._threads.clear()
            try:
                with self.store._get_connection() as conn:
                    conn.execute("DELETE FROM customer_orders WHERE order_id LIKE 'ORD-SIM-%'")
                    conn.execute("DELETE FROM customer_vouchers WHERE order_id LIKE 'ORD-SIM-%'")
            except Exception as e:
                logger.warning(f"Could not purge simulator database records: {e}")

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

        # Customer vouchers list
        vouchers_list = []
        all_cust_vouchers = self.store.get_all_vouchers_for_customer(clean)
        for v in all_cust_vouchers:
            vouchers_list.append({
                "code": v.code,
                "code_masked": mask_voucher_code(v.code),
                "package_code": v.package_code,
                "quota_mb": v.quota_mb,
                "quota_remaining_mb": v.quota_remaining_mb,
                "duration_minutes": v.duration_minutes,
                "expires_at_iso": v.expires_at_iso,
                "status": v.status,
                "max_devices": v.max_devices,
                "bound_devices": [mask_mac(m) for m in v.bound_devices],
                "created_at": v.created_at.isoformat() if hasattr(v, "created_at") and v.created_at else None,
            })

        # Queued renewals
        queued_renewals = self.store.get_queued_renewals(clean)

        # Unbind tickets
        unbind_tickets = self.store.get_unbind_requests(clean)

        # Devices list for currently active/viewed voucher
        devices_list = []
        target_v = router.active_demo_voucher or (all_cust_vouchers[0] if all_cust_vouchers else None)
        if target_v and target_v.bound_devices:
            for idx, mac in enumerate(target_v.bound_devices, 1):
                devices_list.append({
                    "index": idx,
                    "mac_raw": mac,
                    "mac_masked": mask_mac(mac),
                    "status": "Online",
                    "voucher_code": target_v.code,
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
            "customer_vouchers": vouchers_list,
            "queued_renewals": queued_renewals,
            "devices": devices_list,
            "unbind_tickets": unbind_tickets,
            "thread": thread,
            "packages": packages_list,
            "standard_customers": STANDARD_SIMULATOR_CUSTOMERS,
            "timestamp": time.time(),
        }

    def simulate_reminder(self, phone: str, reminder_type: str) -> dict[str, Any]:
        """Simulates sending a lifecycle reminder (LOW_QUOTA, EXPIRING_SOON, EXPIRED, RENEWAL_ACTIVATED)."""
        clean = normalize_phone(phone)
        router = self.get_router(clean)
        all_vouchers = self.store.get_all_vouchers_for_customer(clean)
        v = router.active_demo_voucher or (all_vouchers[0] if all_vouchers else None)

        if not v and reminder_type.upper() != "RENEWAL_ACTIVATED":
            v = VoucherSnapshot(
                code="VC-DEMO-REMINDER",
                package_code="1HARI_5GB",
                quota_mb=5120,
                quota_bytes=5368709120,
                duration_minutes=1440,
                duration_seconds=86400,
                max_devices=1,
                expires_at_iso="25-11-2026 10:00 WIB",
                quota_remaining_mb=800,
                bound_devices=["00:1A:2B:3C:D4:E5"],
                status="ACTIVE",
            )

        if reminder_type.upper() == "LOW_QUOTA":
            v_low = replace(v, quota_remaining_mb=int(v.quota_mb * 0.15))
            reminder_text = router.get_low_quota_reminder_text(v_low)
        elif reminder_type.upper() in ("EXPIRING_SOON", "EXPIRY"):
            reminder_text = router.get_expiring_soon_reminder_text(v)
        elif reminder_type.upper() == "EXPIRED":
            v_exp = replace(v, status="EXPIRED")
            reminder_text = router.get_expired_reminder_text(v_exp)
        elif reminder_type.upper() == "RENEWAL_ACTIVATED":
            rec = {
                "queue_id": f"RNW-{uuid.uuid4().hex[:8].upper()}",
                "voucher_code": getattr(v, "code", "VC-RNW-10GB"),
                "package_code": getattr(v, "package_code", "7HARI_10GB"),
                "expires_at_iso": "01-12-2026 12:00 WIB",
            }
            reminder_text = router.get_renewal_activated_text(rec)
        else:
            raise ValueError(f"Unknown reminder type: {reminder_type}. Supported: LOW_QUOTA, EXPIRING_SOON, EXPIRED, RENEWAL_ACTIVATED")

        outbound_entry = {
            "id": f"msg-{uuid.uuid4().hex[:8]}",
            "direction": "outbound",
            "sender": "BiConnect Hotspot Bot (Reminder)",
            "body": reminder_text,
            "phase": f"REMINDER_{reminder_type.upper()}",
            "state": router.state,
            "interactive": {
                "type": "button",
                "body": {"text": reminder_text},
                "action": {
                    "buttons": [
                        {"type": "reply", "reply": {"id": "btn_buy_more", "title": "Beli Lagi"}},
                        {"type": "reply", "reply": {"id": "btn_quota", "title": "Cek Kuota"}},
                        {"type": "reply", "reply": {"id": "btn_main_menu", "title": "Menu Utama"}},
                    ]
                },
            },
            "timestamp": time.time(),
        }
        if clean not in self._threads:
            self._threads[clean] = []
        self._threads[clean].append(outbound_entry)

        return {
            "status": "REMINDER_SENT",
            "phone": clean,
            "reminder_type": reminder_type.upper(),
            "body": reminder_text,
            "state": self.get_simulator_state(clean),
        }

    def bind_synthetic_device(
        self, phone: str, voucher_code: str, mac_address: str, device_name: str = "Device"
    ) -> dict[str, Any]:
        """Binds a synthetic device MAC address to a customer's voucher for testing unbind."""
        clean = normalize_phone(phone)
        clean_code = voucher_code.strip().upper()
        clean_mac = mac_address.strip().upper()

        v = self.store.get_voucher(clean_code)
        if not v:
            router = self.get_router(clean)
            if router.active_demo_voucher and router.active_demo_voucher.code == clean_code:
                v = router.active_demo_voucher

        if not v:
            raise ValueError(f"Voucher {clean_code} tidak ditemukan.")

        bound = list(v.bound_devices)
        if clean_mac not in bound:
            bound.append(clean_mac)

        v_updated = replace(v, bound_devices=bound)
        self.store.save_voucher(v_updated, clean, getattr(v, "order_id", f"ORD-SYN-{clean_code}"))

        router = self.get_router(clean)
        if router.active_demo_voucher and router.active_demo_voucher.code == clean_code:
            router.active_demo_voucher = v_updated

        return {
            "status": "DEVICE_BOUND",
            "voucher_code": clean_code,
            "mac_address": clean_mac,
            "bound_devices": bound,
            "count": len(bound),
        }

    def send_message(
        self,
        phone: str,
        text: str = "",
        selected_id: str | None = None,
    ) -> dict[str, Any]:
        """Sends a customer message (text or interactive button/row click) into the router under session lock."""
        clean = normalize_phone(phone)
        phone_lock = self._get_phone_lock(clean)
        with phone_lock:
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

            # 2. Process via Router with graceful failure recovery
            try:
                outbound_msg = router.process_inbound(inbound_msg)
            except Exception as e:
                logger.error(f"Router exception on phone {mask_phone(clean)}: {e}", exc_info=True)
                outbound_msg = CustomerOutboundMessage(
                    recipient_phone=clean,
                    body_text=(
                        "⚠️ *PESAN TIDAK DAPAT DIPROSES*\n\n"
                        "Terjadi kesalahan teknis saat memproses pilihan Anda. "
                        "Silakan pilih menu utama di bawah untuk melanjutkan."
                    ),
                    phase="ERROR_RECOVERY",
                    state="MENU",
                    interactive=router.get_menu_interactive(),
                )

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
        """Simulates successful payment completion for the customer's staged order under session lock."""
        clean = normalize_phone(phone)
        phone_lock = self._get_phone_lock(clean)
        with phone_lock:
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
                    elif o.order_status in (OrderStatus.PAID, OrderStatus.FULFILLED):
                        target_order = o
                        break

            if not target_order:
                return {
                    "success": False,
                    "error": "Tidak ada pesanan aktif atau menunggu pembayaran untuk disimulasikan pelunasannya.",
                    "state": self.get_simulator_state(clean),
                }

            # Check if order is already paid/fulfilled (Idempotent duplicate callback support)
            if target_order.payment_status == PaymentStatus.PAID or target_order.order_status in (OrderStatus.PAID, OrderStatus.FULFILLED):
                existing_v = self.store.get_voucher_by_order_id(target_order.order_id) or router.active_demo_voucher
                v_code = existing_v.code if existing_v else None
                return {
                    "success": True,
                    "order_id": target_order.order_id,
                    "package_code": target_order.package_code,
                    "amount_idr": target_order.price_idr,
                    "payment_status": "PAID",
                    "voucher": v_code,
                    "voucher_masked": mask_voucher_code(v_code) if v_code else None,
                    "state": self.get_simulator_state(clean),
                }

            # Mark Order as PAID in Store
            paid_order = target_order.with_status(OrderStatus.PAID, PaymentStatus.PAID)
            self.store.save_order(paid_order)
            router.current_order = paid_order

            # Advance router to WAITING_PAYMENT if not already there so payment check triggers fulfillment
            if router.state not in ("WAITING_PAYMENT", "PAYMENT_CONFIRMED"):
                router.state = "WAITING_PAYMENT"

            # Trigger router payment confirmation via simulated payment action
            reply_text, reply_phase, new_state = router.process(text="simulasi", selected_id="btn_simulate_pay")
            router.state = "PAYMENT_CONFIRMED"

            # Reload updated order and voucher from store/router
            reloaded_order = self.store.get_order(target_order.order_id)
            if reloaded_order:
                router.current_order = reloaded_order

            voucher_obj = self.store.get_voucher_by_order_id(target_order.order_id) or router.active_demo_voucher
            voucher_code = voucher_obj.code if voucher_obj else None
            voucher_masked = mask_voucher_code(voucher_code) if voucher_code else None
            if voucher_obj and not router.active_demo_voucher:
                router.active_demo_voucher = voucher_obj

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
                "voucher": voucher_code,
                "voucher_masked": voucher_masked,
                "state": self.get_simulator_state(clean),
            }
