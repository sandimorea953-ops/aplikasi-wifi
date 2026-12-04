"""BiConnect M33.1 — WhatsApp-Native Interactive Product Catalog & Safe Sandbox Checkout Bot.

Implements the conversational WhatsApp Wi-Fi catalog experience without depending on
native Meta Commerce Manager catalog approval:
- Reuses all 10 canonical M33 packages (BOT_PACKAGES / CANONICAL_CATALOG_REGISTRY)
- Reuses M33 generated product descriptions & local PNG assets (integrations/meta_catalog/images/)
- Supports Meta Cloud interactive grouped lists (4 categories, 10 rows <= 10 limit) + multi-step category view + numbered text fallback
- Integrates with CustomerDataStore + VoucherFulfillmentService (SANDBOX_MOCK)
- Enforces STOP_SALE=true by default unless an explicit scoped non-production test authorization is active
- Persists sessions, inbound message deduplication, and queued notifications in SQLite
- Emits normalized outbound contracts rendered for Meta Cloud API, API.CO.ID, or Mock transport (zero Baileys, zero live sends).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
import uuid

from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings
from app.core.voucher_crypto import mask_voucher_code
from app.domain.customer_store import CustomerDataStore
from app.domain.order_snapshot import OrderSnapshot, OrderStatus, PaymentStatus, VoucherSnapshot
from app.domain.packages import (
    BOT_PACKAGES,
    CANONICAL_CATALOG_REGISTRY,
    InternetPackage,
    validate_package_for_commercial_checkout,
)
from app.domain.whatsapp_contract import normalize_phone
from app.integrations.doku.checkout_adapter import CheckoutPaymentAdapter
from app.integrations.meta_catalog.specs import (
    MetaCatalogProductSpec,
    build_catalog_products,
    format_idr,
)
from app.integrations.whatsapp.normalized_messages import (
    NormalizedListRow,
    NormalizedListSection,
    NormalizedMessageType,
    NormalizedReplyButton,
    NormalizedWhatsAppMessage,
    render_provider_payload,
)
from app.services.voucher_fulfillment import VoucherFulfillmentService


PACKAGE_CATEGORIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("cat_harian", "Paket Harian", ("BOT_8JAM_2GB", "BOT_1HARI_5GB")),
    ("cat_mingguan", "Paket Mingguan", ("BOT_3HARI_15GB", "BOT_7HARI_30GB", "BOT_14HARI_50GB")),
    ("cat_bulanan", "Paket Bulanan", ("BOT_30HARI_80GB", "BOT_30HARI_100GB", "BOT_30HARI_150GB_1HP")),
    ("cat_multi", "Paket Multi-Perangkat", ("BOT_2AKUN_150GB", "BOT_3AKUN_200GB")),
)

MAIN_MENU_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("menu_view_packages", "Lihat Paket WiFi", "Katalog 10 paket resmi BiConnect"),
    ("menu_buy_voucher", "Beli Voucher", "Pilih & pesan voucher hotspot"),
    ("menu_check_order", "Cek Pesanan", "Lihat status pesanan Anda"),
    ("menu_check_voucher", "Cek Voucher", "Lihat voucher terverifikasi milik Anda"),
    ("menu_help", "Bantuan", "Panduan & bantuan resmi BiConnect"),
)


@dataclass(frozen=True)
class SandboxCheckoutAuthorization:
    """Explicit test/staging isolation token; cannot bypass production STOP_SALE."""

    authorized: bool = False
    authorization_ref: str = ""
    sandbox_only: bool = True
    allowlisted_phones: tuple[str, ...] = (APPROVED_TEST_CUSTOMER_E164,)

    def permits_checkout(self, settings: Settings, phone: str) -> tuple[bool, str]:
        if settings.environment == "production":
            return False, "STOP_SALE_BYPASS_FORBIDDEN_IN_PRODUCTION"
        if settings.experimental_baileys_enabled and not bool(getattr(settings, "baileys_bot_catalog_enabled", False)):
            return False, "BAILEYS_PROHIBITED"
        if settings.doku_mode != "sandbox" or settings.doku_production_enabled:
            return False, "SANDBOX_PAYMENT_REQUIRED"
        if settings.ruijie_mode != "mock" or settings.ruijie_production_enabled or not settings.live_writes_disabled:
            return False, "MOCK_RUIJIE_REQUIRED"

        # Default fail-closed STOP_SALE check unless explicit test authorization is present
        if bool(getattr(settings, "stop_sale_enabled", True)):
            if not self.authorized or not self.sandbox_only or not self.authorization_ref.strip():
                return False, "STOP_SALE_ACTIVE"
            if settings.environment not in ("test", "staging"):
                return False, "STAGING_OR_TEST_ENV_REQUIRED"
            if phone == BOT_NUMBER_E164 or phone not in set(self.allowlisted_phones):
                return False, "RECIPIENT_NOT_AUTHORIZED_FOR_SANDBOX_TEST"
        return True, "AUTHORIZED_SANDBOX_TEST"


def _row_title_for_spec(pkg: InternetPackage) -> str:
    dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
    gb = pkg.quota_mb // 1024
    suffix = f" ({pkg.max_devices} HP)" if (pkg.max_devices > 1 or pkg.code == "BOT_30HARI_150GB_1HP") else ""
    return f"{gb} GB / {dur}{suffix}"[:24]


def _row_desc_for_spec(pkg: InternetPackage) -> str:
    return f"{format_idr(pkg.price_idr)} · {pkg.max_devices} HP · s/d 5 Mbps"[:72]


def format_canonical_catalog_fallback_text(
    spec_by_code: dict[str, MetaCatalogProductSpec] | None = None,
) -> str:
    """Single source of truth for reliable numbered 10-package Baileys/text catalog formatting."""
    specs = spec_by_code if spec_by_code is not None else {s.id: s for s in build_catalog_products()}
    lines = [
        "*Katalog Resmi 10 Paket WiFi BiConnect*",
        "Pilih paket sesuai kuota, masa aktif, batas perangkat & harga resmi:",
        "",
    ]
    num = 1
    for _, cat_title, sku_codes in PACKAGE_CATEGORIES:
        lines.append(f"*{cat_title}*")
        for sku in sku_codes:
            pkg = CANONICAL_CATALOG_REGISTRY[sku].package
            spec = specs[sku]
            dur = f"{pkg.duration_minutes // 1440} Hari" if pkg.duration_minutes >= 1440 else f"{pkg.duration_minutes // 60} Jam"
            gb = pkg.quota_mb // 1024
            lines.append(
                f"{num}. {spec.title} — Kuota {gb} GB · Masa Aktif {dur} · {pkg.max_devices} HP — *{format_idr(pkg.price_idr)}* (`{sku}`)"
            )
            num += 1
        lines.append("")
    lines.append("Balas nomor 1-10 atau ketik kode SKU (contoh: BOT_1HARI_5GB) untuk lihat detail.")
    return "\n".join(lines)


def normalized_to_baileys_interactive(
    msg_dict: dict[str, Any],
    fallback_text: str | None = None,
) -> dict[str, Any] | None:
    """Maps NormalizedWhatsAppMessage dict to Baileys NativeFlow adapter contract with text fallback."""
    mtype = str(msg_dict.get("message_type") or "TEXT").upper()
    fb = str(fallback_text or msg_dict.get("fallback_text") or msg_dict.get("body_text") or "")
    if mtype == "REPLY_BUTTON":
        buttons = [
            {"id": str(b["id"]), "title": str(b["title"])}
            for b in (msg_dict.get("reply_buttons") or [])[:3]
        ]
        if buttons:
            return {
                "kind": "button",
                "header": msg_dict.get("header_text"),
                "body": str(msg_dict.get("body_text") or fb)[:1024],
                "footer": msg_dict.get("footer_text"),
                "buttons": buttons,
                "fallback_text": fb,
            }
    elif mtype == "INTERACTIVE_LIST":
        sections = [
            {
                "title": str(s["title"]),
                "rows": [
                    {
                        "id": str(r["id"]),
                        "title": str(r["title"]),
                        **({"description": str(r["description"])} if r.get("description") else {}),
                    }
                    for r in (s.get("rows") or [])
                ],
            }
            for s in (msg_dict.get("sections") or [])
            if s.get("rows")
        ]
        if sections:
            return {
                "kind": "list",
                "header": msg_dict.get("header_text"),
                "body": str(msg_dict.get("body_text") or fb)[:4096],
                "footer": msg_dict.get("footer_text"),
                "button_text": str(msg_dict.get("list_button_text") or "Lihat Menu")[:20],
                "sections": sections,
                "fallback_text": fb,
            }
    return None


class WhatsAppInteractiveCatalogBot:
    """M33.1 Conversational WhatsApp Interactive Catalog & Checkout Orchestrator."""

    def __init__(
        self,
        *,
        settings: Settings,
        store: CustomerDataStore,
        repo_root: Path,
        sandbox_auth: SandboxCheckoutAuthorization | None = None,
        allowlisted_recipients: tuple[str, ...] = (APPROVED_TEST_CUSTOMER_E164,),
        verified_remote_image_urls: bool = False,
        enforce_recipient_allowlist: bool = True,
        session_timeout_minutes: int = 30,
    ):
        self.settings = settings
        self.store = store
        self.repo_root = repo_root
        self.sandbox_auth = sandbox_auth or SandboxCheckoutAuthorization(authorized=False)
        self.allowlisted_recipients = tuple(normalize_phone(p) for p in allowlisted_recipients if normalize_phone(p))
        self.verified_remote_image_urls = bool(verified_remote_image_urls)
        self.enforce_recipient_allowlist = bool(enforce_recipient_allowlist)
        self.session_timeout_minutes = max(1, int(session_timeout_minutes))
        self.fulfillment = VoucherFulfillmentService(settings=settings, store=store)

        # Reuse canonical registry & M33 specs cleanly
        self.packages: list[InternetPackage] = [
            CANONICAL_CATALOG_REGISTRY[p.code].package for p in BOT_PACKAGES
        ]
        self.pkg_by_code: dict[str, InternetPackage] = {p.code: p for p in self.packages}
        self.spec_by_code: dict[str, MetaCatalogProductSpec] = {
            s.id: s for s in build_catalog_products()
        }
        self._init_persistence_tables()

    def _init_persistence_tables(self) -> None:
        with self.store._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m33_1_sessions (
                    phone TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    previous_state TEXT,
                    selected_sku TEXT,
                    active_category TEXT,
                    current_order_id TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            try:
                conn.execute("ALTER TABLE m33_1_sessions ADD COLUMN previous_state TEXT")
            except Exception:
                pass
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m33_1_inbound_dedup (
                    message_id TEXT PRIMARY KEY,
                    phone TEXT NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m33_1_notifications (
                    idempotency_key TEXT PRIMARY KEY,
                    order_id TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    message_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _load_session(self, phone: str) -> dict[str, Any]:
        with self.store._get_connection() as conn:
            row = conn.execute(
                "SELECT phone, state, previous_state, selected_sku, active_category, current_order_id, updated_at "
                "FROM m33_1_sessions WHERE phone = ?",
                (phone,),
            ).fetchone()
        if not row:
            return {
                "phone": phone,
                "state": "MENU",
                "previous_state": None,
                "selected_sku": None,
                "active_category": None,
                "current_order_id": None,
                "timed_out": False,
            }
        state = row[1]
        prev_state = row[2]
        sel_sku = row[3]
        active_cat = row[4]
        cur_order = row[5]
        updated_at_raw = row[6]
        timed_out = False
        if updated_at_raw and state not in ("MENU", "FULFILLED"):
            try:
                updated_dt = datetime.fromisoformat(str(updated_at_raw))
                if updated_dt.tzinfo is None:
                    updated_dt = updated_dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) - updated_dt > timedelta(minutes=self.session_timeout_minutes):
                    timed_out = True
                    prev_state = state
                    state = "MENU"
                    sel_sku = None
                    active_cat = None
            except Exception:
                pass
        return {
            "phone": row[0],
            "state": state,
            "previous_state": prev_state,
            "selected_sku": sel_sku,
            "active_category": active_cat,
            "current_order_id": cur_order,
            "updated_at": updated_at_raw,
            "timed_out": timed_out,
        }

    def _save_session(
        self,
        phone: str,
        *,
        state: str,
        previous_state: str | None = None,
        selected_sku: str | None = None,
        active_category: str | None = None,
        current_order_id: str | None = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.store._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO m33_1_sessions (phone, state, previous_state, selected_sku, active_category, current_order_id, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(phone) DO UPDATE SET
                    state = excluded.state,
                    previous_state = excluded.previous_state,
                    selected_sku = excluded.selected_sku,
                    active_category = excluded.active_category,
                    current_order_id = excluded.current_order_id,
                    updated_at = excluded.updated_at
                """,
                (phone, state, previous_state, selected_sku, active_category, current_order_id, now_iso),
            )
            conn.commit()

    def _get_dedup_response(
        self,
        message_id: str,
        phone: str,
    ) -> tuple[dict[str, Any] | None, bool]:
        with self.store._get_connection() as conn:
            row = conn.execute(
                "SELECT phone, response_json FROM m33_1_inbound_dedup WHERE message_id = ?",
                (message_id,),
            ).fetchone()
        if not row:
            return None, False
        if row[0] != phone:
            return None, True
        return json.loads(row[1]), False

    def _save_dedup_response(self, message_id: str, phone: str, response: dict[str, Any]) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.store._get_connection() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO m33_1_inbound_dedup (message_id, phone, response_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (message_id, phone, json.dumps(response, ensure_ascii=False), now_iso),
            )
            conn.commit()

    def _queue_notification(
        self,
        *,
        idempotency_key: str,
        order_id: str,
        phone: str,
        msg: NormalizedWhatsAppMessage,
    ) -> tuple[bool, dict[str, Any]]:
        now_iso = datetime.now(timezone.utc).isoformat()
        payload_dict = msg.model_dump(mode="json")
        with self.store._get_connection() as conn:
            existing = conn.execute(
                "SELECT payload_json, status FROM m33_1_notifications WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing:
                return False, {
                    "idempotency_key": idempotency_key,
                    "status": existing[1],
                    "duplicate_prevented": True,
                    "payload": json.loads(existing[0]),
                }
            conn.execute(
                """
                INSERT INTO m33_1_notifications (idempotency_key, order_id, phone, message_type, payload_json, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    idempotency_key,
                    order_id,
                    phone,
                    msg.message_type.value,
                    json.dumps(payload_dict, ensure_ascii=False),
                    "QUEUED_MOCK",
                    now_iso,
                ),
            )
            conn.commit()
        return True, {
            "idempotency_key": idempotency_key,
            "status": "QUEUED_MOCK",
            "duplicate_prevented": False,
            "payload": payload_dict,
        }

    def list_notifications_for_order(self, order_id: str) -> list[dict[str, Any]]:
        with self.store._get_connection() as conn:
            rows = conn.execute(
                "SELECT idempotency_key, order_id, phone, message_type, status, created_at "
                "FROM m33_1_notifications WHERE order_id = ? ORDER BY created_at ASC",
                (order_id,),
            ).fetchall()
        return [
            {
                "idempotency_key": r[0],
                "order_id": r[1],
                "phone": r[2],
                "message_type": r[3],
                "status": r[4],
                "created_at": r[5],
            }
            for r in rows
        ]

    # -------------------------------------------------------------------------
    # Message Builders (Menu, Grouped 10-SKU Catalog, Category Step, Detail)
    # -------------------------------------------------------------------------
    def build_main_menu_message(self, phone: str) -> NormalizedWhatsAppMessage:
        fallback_lines = ["Welcome to BiConnect.", "", "Menu:"]
        for idx, (_, title, _) in enumerate(MAIN_MENU_ITEMS, start=1):
            fallback_lines.append(f"{idx}. {title}")
        fallback_text = "\n".join(fallback_lines)
        return NormalizedWhatsAppMessage(
            recipient=phone,
            message_type=NormalizedMessageType.INTERACTIVE_LIST,
            header_text="BiConnect WiFi Resmi",
            body_text="Welcome to BiConnect.\nSilakan pilih layanan resmi BiConnect di bawah ini:",
            footer_text="Bot Resmi: 6285121114667",
            list_button_text="Lihat Menu",
            sections=[
                NormalizedListSection(
                    title="Menu Utama",
                    rows=[
                        NormalizedListRow(id=row_id, title=title[:24], description=desc[:72])
                        for row_id, title, desc in MAIN_MENU_ITEMS
                    ],
                )
            ],
            fallback_text=fallback_text,
            metadata={"phase": "MENU"},
        )

    def build_grouped_catalog_message(self, phone: str) -> NormalizedWhatsAppMessage:
        sections: list[NormalizedListSection] = []
        for _, cat_title, sku_codes in PACKAGE_CATEGORIES:
            rows: list[NormalizedListRow] = []
            for sku in sku_codes:
                pkg = self.pkg_by_code[sku]
                rows.append(
                    NormalizedListRow(
                        id=f"sku:{sku}",
                        title=_row_title_for_spec(pkg),
                        description=_row_desc_for_spec(pkg),
                    )
                )
            sections.append(NormalizedListSection(title=cat_title[:24], rows=rows))

        return NormalizedWhatsAppMessage(
            recipient=phone,
            message_type=NormalizedMessageType.INTERACTIVE_LIST,
            header_text="Katalog Paket WiFi",
            body_text=(
                "Berikut 10 paket resmi BiConnect WiFi.\n"
                "Semua harga tervalidasi langsung dari server BiConnect."
            ),
            footer_text="Ketik 1-10 atau pilih dari daftar",
            list_button_text="Pilih Paket",
            sections=sections,
            fallback_text=format_canonical_catalog_fallback_text(self.spec_by_code),
            metadata={"phase": "CATALOG", "catalog_mode": "GROUPED_10_SKUS"},
        )

    def build_category_menu_message(self, phone: str) -> NormalizedWhatsAppMessage:
        rows = [
            NormalizedListRow(
                id=cat_id,
                title=cat_title[:24],
                description=f"{len(skus)} pilihan paket resmi"[:72],
            )
            for cat_id, cat_title, skus in PACKAGE_CATEGORIES
        ]
        fallback_lines = ["*Kategori Paket BiConnect WiFi*", ""]
        for idx, (_, cat_title, skus) in enumerate(PACKAGE_CATEGORIES, start=1):
            fallback_lines.append(f"{idx}. {cat_title} ({len(skus)} paket)")
        return NormalizedWhatsAppMessage(
            recipient=phone,
            message_type=NormalizedMessageType.INTERACTIVE_LIST,
            header_text="Kategori Paket",
            body_text="Pilih kategori paket WiFi BiConnect yang ingin Anda lihat:",
            footer_text="BiConnect Resmi",
            list_button_text="Pilih Kategori",
            sections=[NormalizedListSection(title="Kategori BiConnect", rows=rows)],
            fallback_text="\n".join(fallback_lines),
            metadata={"phase": "CATEGORY_MENU"},
        )

    def build_category_packages_message(self, phone: str, category_id: str) -> NormalizedWhatsAppMessage:
        matched = next((c for c in PACKAGE_CATEGORIES if c[0] == category_id), None)
        if not matched:
            return self.build_grouped_catalog_message(phone)
        cat_id, cat_title, sku_codes = matched
        rows = []
        lines = [f"*{cat_title}*", ""]
        for idx, sku in enumerate(sku_codes, start=1):
            pkg = self.pkg_by_code[sku]
            spec = self.spec_by_code[sku]
            rows.append(
                NormalizedListRow(
                    id=f"sku:{sku}",
                    title=_row_title_for_spec(pkg),
                    description=_row_desc_for_spec(pkg),
                )
            )
            lines.append(f"{idx}. {spec.title} — {format_idr(pkg.price_idr)} (`{sku}`)")
        rows.append(
            NormalizedListRow(
                id="nav:catalog",
                title="Lihat Semua 10 Paket",
                description="Tampilkan seluruh 10 paket dalam satu daftar",
            )
        )
        return NormalizedWhatsAppMessage(
            recipient=phone,
            message_type=NormalizedMessageType.INTERACTIVE_LIST,
            header_text=cat_title[:60],
            body_text=f"Daftar paket pada kategori *{cat_title}*:",
            footer_text="Ketik kode SKU atau pilih item",
            list_button_text="Pilih Paket",
            sections=[NormalizedListSection(title=cat_title[:24], rows=rows)],
            fallback_text="\n".join(lines),
            metadata={"phase": "CATEGORY_CATALOG", "category_id": cat_id},
        )

    def _verify_local_package_image(self, sku: str) -> tuple[str | None, str | None]:
        img_path = self.repo_root / "integrations" / "meta_catalog" / "images" / f"{sku}.png"
        if not img_path.is_file():
            return None, None
        digest = hashlib.sha256(img_path.read_bytes()).hexdigest()
        return f"integrations/meta_catalog/images/{sku}.png", digest

    def build_package_detail_message(self, phone: str, pkg: InternetPackage) -> NormalizedWhatsAppMessage:
        spec = self.spec_by_code[pkg.code]
        local_img, img_sha256 = self._verify_local_package_image(pkg.code)
        detail_lines = [
            f"*{spec.title}*",
            f"SKU: `{pkg.code}`",
            f"Kuota: {spec.quota_label} | Masa Aktif: {spec.duration_label}",
            f"Perangkat: {spec.max_devices} Perangkat | Speed: s/d {spec.speed_mbps} Mbps",
            f"Harga: *{format_idr(pkg.price_idr)}*",
            "Ketersediaan: Tersedia — Aktivasi Digital",
            "",
            "Deskripsi: Voucher hotspot Wi-Fi BiConnect (cakupan Batalyon B Pelopor); kode dikirim setelah pembayaran terverifikasi.",
            f"Gambar Lokal: {local_img or 'TIDAK_TERSEDIA'}",
        ]
        detail_text = "\n".join(detail_lines)
        return NormalizedWhatsAppMessage(
            recipient=phone,
            message_type=NormalizedMessageType.REPLY_BUTTON,
            header_text=spec.title[:60],
            body_text=detail_text[:1024],
            footer_text="Tanpa kirim fisik · Verifikasi WA resmi",
            reply_buttons=[
                NormalizedReplyButton(id=f"buy:{pkg.code}", title="Beli Sekarang"),
                NormalizedReplyButton(id="nav:catalog", title="Pilih Paket Lain"),
                NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
            ],
            image_https_url=spec.image_link,
            local_image_path=local_img,
            image_sha256=img_sha256,
            fallback_text=detail_text + "\n\nBalas 'Beli' untuk memesan atau 'Paket' untuk lihat daftar.",
            metadata={
                "phase": "DETAIL",
                "sku": pkg.code,
                "price_idr": pkg.price_idr,
                "quota_label": spec.quota_label,
                "duration_label": spec.duration_label,
                "max_devices": pkg.max_devices,
                "availability": spec.availability,
                "native_commerce_product_card_used": False,
                "hosted_image_urls_verified": self.verified_remote_image_urls,
            },
        )

    def _resolve_sku(self, text: str, selected_id: str | None) -> InternetPackage | None:
        sel = (selected_id or "").strip()
        if sel.startswith("sku:"):
            code = sel[4:].strip().upper()
            return self.pkg_by_code.get(code)
        if sel.startswith("buy:"):
            code = sel[4:].strip().upper()
            return self.pkg_by_code.get(code)

        clean_text = (text or "").strip().upper()
        if clean_text in self.pkg_by_code:
            return self.pkg_by_code[clean_text]

        if clean_text.isdigit():
            idx = int(clean_text) - 1
            ordered = [self.pkg_by_code[sku] for _, _, skus in PACKAGE_CATEGORIES for sku in skus]
            if 0 <= idx < len(ordered):
                return ordered[idx]
        return None

    # -------------------------------------------------------------------------
    # Phase 4 & 7: Safe Checkout, STOP_SALE, Sandbox Auth, Payment & Delivery
    # -------------------------------------------------------------------------
    def _create_or_reuse_sandbox_order(
        self,
        phone: str,
        pkg: InternetPackage,
    ) -> tuple[bool, str, OrderSnapshot | None, bool]:
        permitted, reason = self.sandbox_auth.permits_checkout(self.settings, phone)
        if not permitted:
            return False, reason, None, False

        eligible, elig_reason = validate_package_for_commercial_checkout(pkg)
        if not eligible:
            return False, elig_reason or "PACKAGE_NOT_ELIGIBLE", None, False

        now_utc = datetime.now(timezone.utc)
        order_id = f"ORD-SBX-{now_utc.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
        order = (
            OrderSnapshot.from_package(pkg, phone, order_id=order_id)
            .with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.UNPAID)
            .with_payment(
                "DOKU_SANDBOX_QRIS",
                payment_expired_at=(now_utc + timedelta(minutes=15)).isoformat(),
            )
        )
        order, created = self.store.create_order_if_unpaid_for_customer_package(order)
        if not created:
            return True, "REUSED_EXISTING_UNPAID_ORDER", order, True

        if not (
            bool(getattr(self.settings, "doku_checkout_enabled", False))
            and bool(getattr(self.settings, "doku_checkout_access_confirmed", False))
        ):
            self.store.create_order_retrieval_token(order_id)
            return True, "DOKU_CHECKOUT_DISABLED", order, False

        result = CheckoutPaymentAdapter(self.settings).create_payment(order, phone)
        order = order.with_payment(
            payment_method="DOKU_CHECKOUT",
            payment_reference=result.payment_reference,
            payment_expired_at=result.expired_at_iso,
            payment_url=result.payment_url,
        ).with_status(OrderStatus.WAITING_PAYMENT, PaymentStatus.WAITING_CONFIRMATION)
        self.store.save_order(order)
        self.store.create_order_retrieval_token(order_id)
        return (
            True,
            "DOKU_CHECKOUT_CREATED" if result.success and result.payment_url else "DOKU_CHECKOUT_UNAVAILABLE",
            order,
            False,
        )

    def handle_inbound(
        self,
        *,
        sender_phone: str,
        message_id: str,
        text: str = "",
        selected_id: str | None = None,
    ) -> dict[str, Any]:
        """Handles a single inbound WhatsApp message with deduplication and session persistence."""
        phone = normalize_phone(sender_phone)
        if not phone or phone == BOT_NUMBER_E164:
            return {
                "accepted": False,
                "reason": "BOT_NUMBER_CANNOT_BE_CUSTOMER",
                "duplicate": False,
            }
        if self.enforce_recipient_allowlist and phone not in self.allowlisted_recipients:
            return {
                "accepted": False,
                "reason": "RECIPIENT_NOT_ALLOWLISTED",
                "duplicate": False,
            }

        clean_mid = (message_id or "").strip()
        if not clean_mid:
            return {"accepted": False, "reason": "MESSAGE_ID_REQUIRED", "duplicate": False}

        cached, message_id_collision = self._get_dedup_response(clean_mid, phone)
        if message_id_collision:
            return {
                "accepted": False,
                "reason": "MESSAGE_ID_COLLISION",
                "duplicate": False,
            }
        if cached is not None:
            return {**cached, "duplicate": True}

        sess = self._load_session(phone)
        clean_text = (text or "").strip().lower()
        clean_sel = (selected_id or "").strip()

        # Reject malformed/unrecognized interactive payloads without mutating order state
        valid_prefixes = ("menu_", "cat_", "sku:", "buy:", "confirm_pay:", "nav:")
        if clean_sel and not clean_sel.startswith(valid_prefixes):
            msg = NormalizedWhatsAppMessage(
                recipient=phone,
                message_type=NormalizedMessageType.TEXT,
                body_text=(
                    "Pilihan interaktif tidak dikenali atau sudah kedaluwarsa.\n"
                    "Ketik *Halo* untuk membuka Menu Utama BiConnect."
                ),
                fallback_text="Pilihan tidak valid. Ketik Halo untuk Menu Utama BiConnect.",
                metadata={"phase": "INVALID_INTERACTIVE_PAYLOAD", "state": sess["state"]},
            )
            result = self._finalize_turn(phone=phone, message_id=clean_mid, state=sess["state"], msg=msg)
            return result

        # 1. Global Greeting / Menu trigger / Reset
        if clean_text in ("halo", "hi", "hai", "hello", "menu", "mulai", "reset", "batal") or clean_sel == "nav:menu":
            self._save_session(
                phone,
                state="MENU",
                previous_state=sess.get("state"),
                selected_sku=None,
                active_category=None,
                current_order_id=sess.get("current_order_id"),
            )
            msg = self.build_main_menu_message(phone)
            if sess.get("timed_out"):
                msg.metadata["session_timed_out"] = True
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="MENU", msg=msg)

        # 1b. Explicit Back navigation
        if clean_sel == "nav:back" or clean_text in ("kembali", "back"):
            cur_state = sess.get("state")
            if cur_state == "WAITING_PAYMENT" and sess.get("selected_sku") and sess["selected_sku"] in self.pkg_by_code:
                pkg = self.pkg_by_code[sess["selected_sku"]]
                self._save_session(phone, state="DETAIL", previous_state=cur_state, selected_sku=pkg.code, current_order_id=sess.get("current_order_id"))
                return self._finalize_turn(phone=phone, message_id=clean_mid, state="DETAIL", msg=self.build_package_detail_message(phone, pkg))
            if cur_state in ("DETAIL", "CATEGORY_MENU"):
                self._save_session(phone, state="CATALOG", previous_state=cur_state, selected_sku=None, current_order_id=sess.get("current_order_id"))
                return self._finalize_turn(phone=phone, message_id=clean_mid, state="CATALOG", msg=self.build_grouped_catalog_message(phone))
            self._save_session(phone, state="MENU", previous_state=cur_state, selected_sku=None, current_order_id=sess.get("current_order_id"))
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="MENU", msg=self.build_main_menu_message(phone))

        # 1c. Sandbox Payment Confirmation -> Mock Ruijie Voucher Fulfillment
        if clean_sel.startswith("confirm_pay:") or (
            sess.get("state") == "WAITING_PAYMENT"
            and sess.get("current_order_id")
            and clean_text in ("konfirmasi bayar", "bayar sandbox", "bayar sekarang")
        ):
            target_order_id = (
                clean_sel[len("confirm_pay:"):].strip()
                if clean_sel.startswith("confirm_pay:")
                else str(sess.get("current_order_id"))
            )
            order = self.store.get_order(target_order_id)
            if not order or normalize_phone(order.customer_phone) != phone:
                err_text = "Pesanan tidak ditemukan atau tidak dimiliki oleh nomor WhatsApp ini."
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.REPLY_BUTTON,
                    header_text="Akses Pesanan Ditolak",
                    body_text=err_text,
                    reply_buttons=[
                        NormalizedReplyButton(id="menu_check_order", title="Cek Pesanan"),
                        NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                    ],
                    fallback_text=err_text,
                    metadata={"phase": "ORDER_ACCESS_DENIED", "order_id": target_order_id},
                )
                return self._finalize_turn(phone=phone, message_id=clean_mid, state=sess["state"], msg=msg)

            if order.payment_status == PaymentStatus.PAID:
                existing_vouchers = [v for v in self.store.get_all_vouchers_for_customer(phone) if v.order_id == order.order_id]
                fulfilled = bool(existing_vouchers)
                voucher_line = (
                    f"Kode Voucher (MOCK): `{existing_vouchers[0].code}`"
                    if fulfilled
                    else "Voucher sedang disiapkan; silakan cek kembali nanti."
                )
                body_done = (
                    f"*Pembayaran Sudah Terkonfirmasi*\n"
                    f"Order ID: `{order.order_id}`\n"
                    f"Paket: {order.package_code}\n"
                    f"{voucher_line}"
                )
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.REPLY_BUTTON,
                    header_text="Voucher Siap" if fulfilled else "Pembayaran Terkonfirmasi",
                    body_text=body_done[:1024],
                    footer_text="Mode SANDBOX_MOCK" if fulfilled else "Menunggu pemenuhan voucher",
                    reply_buttons=[
                        NormalizedReplyButton(id="menu_check_order", title="Cek Pesanan"),
                        NormalizedReplyButton(id="menu_check_voucher", title="Cek Voucher"),
                        NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                    ],
                    fallback_text=body_done,
                    metadata={
                        "phase": "VOUCHER_FULFILLED" if fulfilled else "PAYMENT_VERIFIED_FULFILLMENT_PENDING",
                        "order_id": order.order_id,
                        "reused_fulfillment": fulfilled,
                    },
                )
                state = "FULFILLED" if fulfilled else "WAITING_FULFILLMENT"
                self._save_session(
                    phone,
                    state=state,
                    previous_state=sess.get("state"),
                    selected_sku=order.package_code,
                    current_order_id=order.order_id,
                )
                return self._finalize_turn(phone=phone, message_id=clean_mid, state=state, msg=msg)

            pending_text = (
                f"*Pembayaran Belum Terverifikasi*\n"
                f"Order ID: `{order.order_id}`\n"
                "Status hanya berubah setelah callback DOKU sandbox yang valid diterima. "
                "Mode mock ini tidak membuat tautan pembayaran aktif."
            )
            msg = NormalizedWhatsAppMessage(
                recipient=phone,
                message_type=NormalizedMessageType.REPLY_BUTTON,
                header_text="Menunggu Pembayaran",
                body_text=pending_text,
                footer_text="Callback DOKU sandbox diperlukan",
                reply_buttons=[
                    NormalizedReplyButton(id="menu_check_order", title="Cek Status"),
                    NormalizedReplyButton(id="nav:catalog", title="Pilih Paket"),
                    NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                ],
                fallback_text=pending_text,
                metadata={
                    "phase": "PAYMENT_PENDING",
                    "order_id": order.order_id,
                    "payment_status": order.payment_status.value,
                    "callback_required": True,
                },
            )
            self._save_session(
                phone,
                state="WAITING_PAYMENT",
                previous_state=sess.get("state"),
                selected_sku=order.package_code,
                current_order_id=order.order_id,
            )
            return self._finalize_turn(
                phone=phone,
                message_id=clean_mid,
                state="WAITING_PAYMENT",
                msg=msg,
            )

        # Explicit interactive SKU / Buy IDs always take precedence over text shortcuts
        if clean_sel.startswith("buy:") or (
            sess.get("selected_sku")
            and sess.get("state") == "DETAIL"
            and clean_text in ("beli", "beli sekarang", "lanjut pesan", "order", "pesan")
        ):
            sku_code = clean_sel[4:].strip().upper() if clean_sel.startswith("buy:") else str(sess.get("selected_sku"))
            pkg = self.pkg_by_code.get(sku_code)
            if not pkg:
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.TEXT,
                    body_text="Paket tidak ditemukan. Ketik *Paket* untuk melihat katalog.",
                    fallback_text="Paket tidak ditemukan.",
                    metadata={"phase": "SKU_NOT_FOUND"},
                )
                return self._finalize_turn(phone=phone, message_id=clean_mid, state=sess["state"], msg=msg)

            ok, reason, order, reused = self._create_or_reuse_sandbox_order(phone, pkg)
            if not ok or not order:
                blocked_text = (
                    "Mohon maaf, pembelian baru sementara dijeda oleh operator (STOP-SALE aktif). "
                    "Silakan lihat info paket resmi di https://biconnect.click/paket."
                )
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.TEXT,
                    body_text=blocked_text,
                    fallback_text=blocked_text,
                    metadata={"phase": "CHECKOUT_BLOCKED", "reason": reason, "sku": pkg.code},
                )
                return self._finalize_turn(phone=phone, message_id=clean_mid, state="DETAIL", msg=msg)

            checkout_ready = bool(order.payment_url)
            pay_text = (
                f"*Pesanan Sandbox Dibuat*\n"
                f"Order ID: `{order.order_id}`\n"
                f"Paket: {pkg.code}\n"
                f"Nominal Server: *{format_idr(order.price_idr)}*\n"
                f"Status: {order.order_status.value} / {order.payment_status.value}\n"
                + (
                    f"Bayar melalui tautan resmi DOKU Sandbox: {order.payment_url}\n"
                    f"Berlaku sampai: {order.payment_expired_at or 'sesuai halaman DOKU'}."
                    if checkout_ready
                    else "Tidak ada tautan checkout aktif. Jangan melakukan pembayaran; hubungi bantuan untuk verifikasi status pesanan."
                )
            )
            msg = NormalizedWhatsAppMessage(
                recipient=phone,
                message_type=NormalizedMessageType.REPLY_BUTTON,
                header_text="Checkout Sandbox",
                body_text=pay_text[:1024],
                footer_text="Pembayaran DOKU Sandbox (Non-Produksi)",
                reply_buttons=[
                    NormalizedReplyButton(id="menu_check_order", title="Cek Pesanan"),
                    NormalizedReplyButton(id="nav:catalog", title="Pilih Paket"),
                    NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                ],
                fallback_text=pay_text,
                metadata={
                    "phase": "CHECKOUT_READY" if checkout_ready else "CHECKOUT_PENDING_OPERATOR_ACTION",
                    "order_id": order.order_id,
                    "sku": pkg.code,
                    "price_idr": order.price_idr,
                    "reused_existing_order": reused,
                    "checkout_url_available": checkout_ready,
                },
            )
            self._save_session(phone, state="WAITING_PAYMENT", selected_sku=pkg.code, current_order_id=order.order_id)
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="WAITING_PAYMENT", msg=msg)

        # In CATALOG state, numeric 1-10 or SKU selects a package directly
        if sess.get("state") == "CATALOG":
            cat_pkg = self._resolve_sku(text, clean_sel)
            if cat_pkg:
                self._save_session(
                    phone,
                    state="DETAIL",
                    selected_sku=cat_pkg.code,
                    current_order_id=sess.get("current_order_id"),
                )
                msg = self.build_package_detail_message(phone, cat_pkg)
                return self._finalize_turn(phone=phone, message_id=clean_mid, state="DETAIL", msg=msg)

        # 2. Main menu items: View Catalog / Buy
        if (
            clean_text in ("lihat paket wifi", "lihat paket", "pilih paket", "paket", "beli voucher", "beli", "katalog")
            or (sess.get("state") != "CATALOG" and clean_text in ("1", "2"))
            or clean_sel in ("menu_view_packages", "menu_buy_voucher", "nav:catalog")
        ):
            self._save_session(phone, state="CATALOG", selected_sku=None, current_order_id=sess.get("current_order_id"))
            msg = self.build_grouped_catalog_message(phone)
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="CATALOG", msg=msg)

        if clean_text in ("detail paket", "detail"):
            selected_sku = sess.get("selected_sku")
            selected_pkg = self.pkg_by_code.get(str(selected_sku)) if selected_sku else None
            if selected_pkg:
                self._save_session(
                    phone,
                    state="DETAIL",
                    selected_sku=selected_pkg.code,
                    current_order_id=sess.get("current_order_id"),
                )
                return self._finalize_turn(
                    phone=phone,
                    message_id=clean_mid,
                    state="DETAIL",
                    msg=self.build_package_detail_message(phone, selected_pkg),
                )
            self._save_session(phone, state="CATALOG", current_order_id=sess.get("current_order_id"))
            return self._finalize_turn(
                phone=phone,
                message_id=clean_mid,
                state="CATALOG",
                msg=self.build_grouped_catalog_message(phone),
            )

        # Optional multi-step category menu navigation
        if clean_text in ("kategori", "pilih kategori") or clean_sel == "nav:categories":
            self._save_session(phone, state="CATEGORY_MENU", selected_sku=None, current_order_id=sess.get("current_order_id"))
            msg = self.build_category_menu_message(phone)
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="CATEGORY_MENU", msg=msg)

        if clean_sel.startswith("cat_"):
            self._save_session(phone, state="CATALOG", active_category=clean_sel, current_order_id=sess.get("current_order_id"))
            msg = self.build_category_packages_message(phone, clean_sel)
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="CATALOG", msg=msg)

        # 3. Check Orders (strictly phone-scoped)
        if clean_text in ("3", "cek pesanan", "pesanan", "status") or clean_sel == "menu_check_order":
            orders = self.store.get_orders_for_customer(phone, limit=5)
            if not orders:
                body = "Belum ada pesanan tercatat untuk nomor WhatsApp Anda.\nKetik *Paket* untuk melihat katalog WiFi."
            else:
                lines = ["*Status Pesanan Terbaru Anda:*", ""]
                for o in orders:
                    lines.append(
                        f"• `{o.order_id}` — {o.package_code} — {format_idr(o.price_idr)} "
                        f"[{o.order_status.value} / {o.payment_status.value}]"
                    )
                body = "\n".join(lines)
            if len(body) <= 1024:
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.REPLY_BUTTON,
                    header_text="Status Pesanan Anda",
                    body_text=body,
                    footer_text="Data khusus nomor Anda",
                    reply_buttons=[
                        NormalizedReplyButton(id="nav:catalog", title="Lihat Paket WiFi"),
                        NormalizedReplyButton(id="menu_check_voucher", title="Cek Voucher"),
                        NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                    ],
                    fallback_text=body,
                    metadata={"phase": "CHECK_ORDER", "order_count": len(orders)},
                )
            else:
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.TEXT,
                    body_text=body[:4096],
                    fallback_text=body[:4096],
                    metadata={"phase": "CHECK_ORDER", "order_count": len(orders)},
                )
            self._save_session(phone, state="CHECK_ORDER", previous_state=sess.get("state"), current_order_id=sess.get("current_order_id"))
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="CHECK_ORDER", msg=msg)

        # 4. Check Vouchers (strictly phone-scoped; no unpaid vouchers revealed)
        if clean_text in ("4", "cek voucher", "voucher") or clean_sel == "menu_check_voucher":
            vouchers = self.store.get_all_vouchers_for_customer(phone)
            if not vouchers:
                body = "Belum ada voucher terverifikasi untuk nomor Anda.\nVoucher hanya diterbitkan setelah pembayaran terverifikasi."
            else:
                lines = ["*Voucher BiConnect Milik Anda:*", ""]
                for v in vouchers[:10]:
                    lines.append(
                        f"• Kode: `{v.code}` ({v.package_code}) · Status: {v.status} · Berlaku s/d: {v.expires_at_iso or '-'}"
                    )
                body = "\n".join(lines)
            if len(body) <= 1024:
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.REPLY_BUTTON,
                    header_text="Voucher BiConnect",
                    body_text=body,
                    footer_text="Khusus nomor WhatsApp ini",
                    reply_buttons=[
                        NormalizedReplyButton(id="nav:catalog", title="Lihat Paket WiFi"),
                        NormalizedReplyButton(id="menu_check_order", title="Cek Pesanan"),
                        NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                    ],
                    fallback_text=body,
                    metadata={"phase": "CHECK_VOUCHER", "voucher_count": len(vouchers)},
                )
            else:
                msg = NormalizedWhatsAppMessage(
                    recipient=phone,
                    message_type=NormalizedMessageType.TEXT,
                    body_text=body[:4096],
                    fallback_text=body[:4096],
                    metadata={"phase": "CHECK_VOUCHER", "voucher_count": len(vouchers)},
                )
            self._save_session(phone, state="CHECK_VOUCHER", previous_state=sess.get("state"), current_order_id=sess.get("current_order_id"))
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="CHECK_VOUCHER", msg=msg)

        # 5. Help
        if clean_text in ("5", "bantuan", "help") or clean_sel == "menu_help":
            body = (
                "*Bantuan Resmi BiConnect WiFi*\n"
                "• Bot Resmi: WhatsApp `6285121114667`\n"
                "• Katalog Web: https://biconnect.click/paket\n"
                "• Cakupan Area: Jaringan Wi-Fi BiConnect (Batalyon B Pelopor)\n"
                "Ketik *Halo* untuk kembali ke Menu Utama."
            )
            msg = NormalizedWhatsAppMessage(
                recipient=phone,
                message_type=NormalizedMessageType.REPLY_BUTTON,
                header_text="Bantuan BiConnect",
                body_text=body,
                footer_text="Bot Resmi: 6285121114667",
                reply_buttons=[
                    NormalizedReplyButton(id="nav:catalog", title="Lihat Paket WiFi"),
                    NormalizedReplyButton(id="menu_check_order", title="Cek Pesanan"),
                    NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                ],
                fallback_text=body,
                metadata={"phase": "HELP"},
            )
            self._save_session(phone, state="HELP", previous_state=sess.get("state"), current_order_id=sess.get("current_order_id"))
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="HELP", msg=msg)

        # Fallback SKU resolution outside explicit CATALOG state (e.g. direct SKU code or sku:BOT_*)
        selected_pkg = self._resolve_sku(text, clean_sel)
        if selected_pkg:
            self._save_session(
                phone,
                state="DETAIL",
                previous_state=sess.get("state"),
                selected_sku=selected_pkg.code,
                current_order_id=sess.get("current_order_id"),
            )
            msg = self.build_package_detail_message(phone, selected_pkg)
            return self._finalize_turn(phone=phone, message_id=clean_mid, state="DETAIL", msg=msg)

        # Recover cleanly for invalid selections within active catalog/detail states
        if sess.get("state") in ("CATALOG", "CATEGORY_MENU", "DETAIL") and (clean_text or clean_sel):
            rec_text = (
                "Pilihan tidak ditemukan pada daftar paket (gunakan nomor 1-10 atau kode SKU resmi).\n"
                "Silakan pilih paket lagi atau kembali ke Menu Utama."
            )
            msg = NormalizedWhatsAppMessage(
                recipient=phone,
                message_type=NormalizedMessageType.REPLY_BUTTON,
                header_text="Pilihan Tidak Valid",
                body_text=rec_text,
                reply_buttons=[
                    NormalizedReplyButton(id="nav:catalog", title="Pilih Paket Lain"),
                    NormalizedReplyButton(id="nav:back", title="Kembali"),
                    NormalizedReplyButton(id="nav:menu", title="Menu Utama"),
                ],
                fallback_text=rec_text,
                metadata={"phase": "INVALID_SELECTION", "state": sess["state"]},
            )
            return self._finalize_turn(phone=phone, message_id=clean_mid, state=sess["state"], msg=msg)

        # Unrecognized input from Menu falls back cleanly to Menu
        self._save_session(phone, state="MENU", previous_state=sess.get("state"), current_order_id=sess.get("current_order_id"))
        msg = self.build_main_menu_message(phone)
        return self._finalize_turn(phone=phone, message_id=clean_mid, state="MENU", msg=msg)

    def _finalize_turn(
        self,
        *,
        phone: str,
        message_id: str,
        state: str,
        msg: NormalizedWhatsAppMessage,
    ) -> dict[str, Any]:
        meta_wire = render_provider_payload(
            "META_CLOUD",
            msg,
            verified_remote_image_urls=self.verified_remote_image_urls,
        )
        api_wire = render_provider_payload(
            "API_CO_ID",
            msg,
            phone_number_id=self.settings.api_co_id_phone_number_id or "mock-api-co-id-phone",
            interactive_capability_verified=False,
            verified_remote_image_urls=self.verified_remote_image_urls,
        )
        resp = {
            "accepted": True,
            "duplicate": False,
            "recipient": phone,
            "state": state,
            "normalized": msg.model_dump(mode="json"),
            "provider_payloads": {
                "meta_cloud": meta_wire,
                "api_co_id": api_wire,
            },
        }
        self._save_dedup_response(message_id, phone, resp)
        return resp

    def process_verified_sandbox_payment(
        self,
        *,
        order_id: str,
        payment_reference: str,
        verified_signature: bool = False,
        paid_amount_idr: int | None = None,
    ) -> dict[str, Any]:
        """Authenticates a sandbox payment event, fulfills mock voucher, and queues notification."""
        if self.settings.environment == "production" or self.settings.doku_mode != "sandbox":
            return {"ok": False, "reason": "SANDBOX_PAYMENT_ONLY"}
        if not verified_signature:
            return {"ok": False, "reason": "UNVERIFIED_PAYMENT_SIGNATURE_REJECTED"}

        order = self.store.get_order(order_id)
        if not order:
            return {"ok": False, "reason": "ORDER_NOT_FOUND"}
        if self.enforce_recipient_allowlist and order.customer_phone not in self.allowlisted_recipients:
            return {"ok": False, "reason": "ORDER_RECIPIENT_NOT_ALLOWLISTED"}

        permitted, auth_reason = self.sandbox_auth.permits_checkout(self.settings, order.customer_phone)
        if not permitted:
            return {"ok": False, "reason": auth_reason}

        if paid_amount_idr is not None and paid_amount_idr != order.price_idr:
            return {"ok": False, "reason": f"AMOUNT_MISMATCH:{paid_amount_idr}!={order.price_idr}"}

        voucher, fulfill_meta = self.fulfillment.fulfill_order(order)
        if not voucher:
            return {"ok": False, "reason": fulfill_meta.get("status", "FULFILLMENT_FAILED")}

        notif_text = (
            f"*Voucher Sandbox BiConnect Siap*\n"
            f"Order ID: `{order.order_id}`\n"
            f"Paket: {order.package_code}\n"
            f"Kode Voucher (MOCK): `{voucher.code}`\n"
            f"Mode: SANDBOX_MOCK (Bukan Wi-Fi aktif nyata)"
        )
        notif_msg = NormalizedWhatsAppMessage(
            recipient=order.customer_phone,
            message_type=NormalizedMessageType.TEXT,
            body_text=notif_text,
            fallback_text=notif_text,
            metadata={
                "phase": "VOUCHER_DELIVERY_MOCK",
                "order_id": order.order_id,
                "payment_reference": payment_reference,
                "fulfillment_status": fulfill_meta.get("status"),
            },
        )
        created_notif, notif_record = self._queue_notification(
            idempotency_key=f"notif:{order.order_id}:voucher_ready",
            order_id=order.order_id,
            phone=order.customer_phone,
            msg=notif_msg,
        )
        meta_wire = render_provider_payload(
            "META_CLOUD",
            notif_msg,
            verified_remote_image_urls=self.verified_remote_image_urls,
        )
        api_wire = render_provider_payload(
            "API_CO_ID",
            notif_msg,
            phone_number_id=self.settings.api_co_id_phone_number_id or "mock-api-co-id-phone",
            interactive_capability_verified=False,
            verified_remote_image_urls=self.verified_remote_image_urls,
        )
        self._save_session(
            order.customer_phone,
            state="FULFILLED",
            selected_sku=order.package_code,
            current_order_id=order.order_id,
        )
        return {
            "ok": True,
            "order_id": order.order_id,
            "payment_status": "PAID",
            "voucher_code": voucher.code,
            "voucher_masked": mask_voucher_code(voucher.code),
            "fulfillment_meta": fulfill_meta,
            "notification_queued": created_notif,
            "notification_record": notif_record,
            "provider_payloads": {
                "meta_cloud": meta_wire,
                "api_co_id": api_wire,
            },
        }
