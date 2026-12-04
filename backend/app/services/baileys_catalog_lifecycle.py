"""BiConnect M34 Extension — Automatic Post-Pairing Baileys Catalog Lifecycle & Health Manager.

Implements Phases 10–15:
- Phase 10: Pre-activation verification on Baileys `connection.update` (exact 6285121114667 verification,
  valid session check, backend health, 10-SKU canonical registry check, duplicate init prevention,
  operator service enablement, safety posture checks). Wrong account STOPS IMMEDIATELY.
- Phase 11: Automatic loading of all 10 BOT_PACKAGES from CANONICAL_CATALOG_REGISTRY, SKU uniqueness,
  exact commercial price verification (BOT_30HARI_150GB_1HP = Rp35000 per current M57 pricing), existing M33 descriptions &
  existing M33 PNG cards, command registration, and checksum calculation. Zero Meta Commerce calls.
- Phase 12: Reliable Baileys numbered text menu & conversational catalog (Halo, Menu, Paket, Katalog,
  Beli, Cek Pesanan, Cek Voucher, Bantuan) with server-side authoritative pricing.
- Phase 13: Restart recovery preserving authenticated session state, catalog checksum, conversations,
  pending notifications, inbound deduplication, and historical outbound send budgets without requiring
  re-pairing when a valid session remains.
- Phase 14: Read-only WhatsApp & catalog health snapshot without leaking credentials or session secrets.
- Phase 15: Explicit state separation (PAIRED, CATALOG_INITIALIZED, CATALOG_MOCK_VERIFIED,
  LIVE_MESSAGING_AUTHORIZED, LIVE_MESSAGING_ACTIVE) and fail-closed emergency stop/allowlist/budget gates.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import threading
from typing import Any

from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings
from app.domain.customer_store import CustomerDataStore
from app.domain.packages import BOT_PACKAGE_BY_CODE, BOT_PACKAGES, CANONICAL_CATALOG_REGISTRY
from app.domain.whatsapp_contract import normalize_phone
from app.integrations.meta_catalog.specs import build_catalog_products, format_idr
from app.services.whatsapp_catalog_bot import (
    PACKAGE_CATEGORIES,
    SandboxCheckoutAuthorization,
    WhatsAppInteractiveCatalogBot,
    format_canonical_catalog_fallback_text,
    normalized_to_baileys_interactive,
)

REGISTERED_COMMANDS: tuple[str, ...] = (
    "Halo",
    "Menu",
    "Paket",
    "Pilih Paket",
    "Detail Paket",
    "Katalog",
    "Beli",
    "Cek Pesanan",
    "Cek Voucher",
    "Bantuan",
)


def _digits(value: str | None) -> str:
    cleaned = str(value or "").split("@")[0].split(":")[0]
    digits = re.sub(r"\D", "", cleaned)
    if digits.startswith("08"):
        return "62" + digits[1:]
    return digits


class BaileysCatalogLifecycleManager:
    """Thread-safe, SQLite-persisted Baileys post-pairing initialization & catalog orchestrator."""

    def __init__(
        self,
        *,
        settings: Settings,
        store: CustomerDataStore,
        repo_root: Path,
        stop_file_path: Path | None = None,
        allowlisted_customers: tuple[str, ...] = (APPROVED_TEST_CUSTOMER_E164,),
        sandbox_auth: SandboxCheckoutAuthorization | None = None,
        enforce_recipient_allowlist: bool = True,
        baileys_interactive_verified: bool = False,
    ):
        self.settings = settings
        self.store = store
        self.repo_root = repo_root
        self.stop_file_path = stop_file_path or (
            Path(settings.api_co_id_pilot_stop_file)
            if settings.api_co_id_pilot_stop_file
            else repo_root / ".private" / "api-co-id-pilot.stop"
        )
        self.allowlisted_customers = tuple(
            normalize_phone(p) for p in allowlisted_customers if normalize_phone(p)
        )
        self.enforce_recipient_allowlist = bool(enforce_recipient_allowlist)
        self.baileys_interactive_verified = bool(baileys_interactive_verified)
        self.sandbox_auth = sandbox_auth or SandboxCheckoutAuthorization(authorized=False)

        self._init_lock = threading.Lock()
        self._bot = WhatsAppInteractiveCatalogBot(
            settings=self.settings,
            store=self.store,
            repo_root=self.repo_root,
            sandbox_auth=self.sandbox_auth,
            allowlisted_recipients=self.allowlisted_customers,
            verified_remote_image_urls=False,
            enforce_recipient_allowlist=self.enforce_recipient_allowlist,
        )
        self._init_tables()

    def _init_tables(self) -> None:
        with self.store._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m34_lifecycle_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    provider TEXT NOT NULL,
                    connection_status TEXT NOT NULL,
                    authenticated_bot_number TEXT,
                    session_id TEXT,
                    session_valid INTEGER NOT NULL DEFAULT 0,
                    paired INTEGER NOT NULL DEFAULT 0,
                    catalog_initialized INTEGER NOT NULL DEFAULT 0,
                    catalog_mock_verified INTEGER NOT NULL DEFAULT 0,
                    catalog_package_count INTEGER NOT NULL DEFAULT 0,
                    catalog_registry_checksum TEXT,
                    last_successful_initialization TEXT,
                    last_error TEXT,
                    commands_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m34_outbound_budget (
                    budget_id TEXT PRIMARY KEY,
                    pilot_id TEXT,
                    approval_reference TEXT,
                    approved_bot TEXT,
                    approved_customer TEXT,
                    permitted_commands_json TEXT NOT NULL DEFAULT '["Halo","Katalog"]',
                    authorized INTEGER NOT NULL DEFAULT 0,
                    max_outbound INTEGER NOT NULL DEFAULT 0,
                    sent_count INTEGER NOT NULL DEFAULT 0,
                    expires_at TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            for col_def in (
                "pilot_id TEXT",
                "approval_reference TEXT",
                "approved_bot TEXT",
                "approved_customer TEXT",
                "permitted_commands_json TEXT NOT NULL DEFAULT '[\"Halo\",\"Katalog\"]'",
                "expires_at TEXT",
                "emergency_stop_exception_granted INTEGER NOT NULL DEFAULT 0",
            ):
                col_name = col_def.split()[0]
                try:
                    conn.execute(f"ALTER TABLE m34_outbound_budget ADD COLUMN {col_def}")
                except Exception:
                    pass
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m34_audit_log (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            existing = conn.execute("SELECT id FROM m34_lifecycle_state WHERE id = 1").fetchone()
            now_iso = datetime.now(timezone.utc).isoformat()
            if not existing:
                conn.execute(
                    """
                    INSERT INTO m34_lifecycle_state (
                        id, provider, connection_status, authenticated_bot_number, session_id,
                        session_valid, paired, catalog_initialized, catalog_mock_verified,
                        catalog_package_count, catalog_registry_checksum, last_successful_initialization,
                        last_error, commands_json, updated_at
                    ) VALUES (1, 'baileys', 'DISCONNECTED', NULL, NULL, 0, 0, 0, 0, 0, NULL, NULL, NULL, '[]', ?)
                    """,
                    (now_iso,),
                )
            budget = conn.execute(
                "SELECT budget_id FROM m34_outbound_budget WHERE budget_id = 'BAILEYS_LIVE_PILOT'"
            ).fetchone()
            if not budget:
                conn.execute(
                    """
                    INSERT INTO m34_outbound_budget (budget_id, authorized, max_outbound, sent_count, updated_at)
                    VALUES ('BAILEYS_LIVE_PILOT', 0, 0, 0, ?)
                    """,
                    (now_iso,),
                )
            conn.commit()

    def _audit(self, event_type: str, details: dict[str, Any]) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.store._get_connection() as conn:
            conn.execute(
                "INSERT INTO m34_audit_log (event_type, details_json, created_at) VALUES (?, ?, ?)",
                (event_type, json.dumps(details, ensure_ascii=False), now_iso),
            )
            conn.commit()

    def _read_state_row(self) -> dict[str, Any]:
        with self.store._get_connection() as conn:
            row = conn.execute(
                """
                SELECT provider, connection_status, authenticated_bot_number, session_id,
                       session_valid, paired, catalog_initialized, catalog_mock_verified,
                       catalog_package_count, catalog_registry_checksum,
                       last_successful_initialization, last_error, commands_json, updated_at
                FROM m34_lifecycle_state WHERE id = 1
                """
            ).fetchone()
            b = conn.execute(
                """
                SELECT authorized, max_outbound, sent_count, updated_at,
                       pilot_id, approval_reference, approved_bot, approved_customer,
                       permitted_commands_json, expires_at, emergency_stop_exception_granted
                FROM m34_outbound_budget WHERE budget_id = 'BAILEYS_LIVE_PILOT'
                """
            ).fetchone()
        return {
            "provider": row[0],
            "connection_status": row[1],
            "authenticated_bot_number": row[2],
            "session_id": row[3],
            "session_valid": bool(row[4]),
            "paired": bool(row[5]),
            "catalog_initialized": bool(row[6]),
            "catalog_mock_verified": bool(row[7]),
            "catalog_package_count": int(row[8] or 0),
            "catalog_registry_checksum": row[9],
            "last_successful_initialization": row[10],
            "last_error": row[11],
            "commands": json.loads(row[12] or "[]"),
            "updated_at": row[13],
            "budget_authorized": bool(b[0]) if b else False,
            "budget_max": int(b[1] or 0) if b else 0,
            "budget_sent": int(b[2] or 0) if b else 0,
            "pilot_id": b[4] if b else None,
            "approval_reference": b[5] if b else None,
            "approved_bot": b[6] if b else None,
            "approved_customer": b[7] if b else None,
            "permitted_commands": json.loads(b[8] or '["Halo","Katalog"]') if b else ["Halo", "Katalog"],
            "pilot_expires_at": b[9] if b else None,
            "emergency_stop_exception_granted": bool(b[10]) if (b and len(b) > 10) else False,
        }

    def _is_emergency_stop_active(self) -> bool:
        try:
            return self.stop_file_path.is_file()
        except Exception:
            return True

    def _load_and_verify_catalog(self) -> tuple[bool, str, dict[str, Any]]:
        """Phase 11: Loads and validates 10 canonical packages, descriptions & existing M33 PNGs."""
        active_records = [
            CANONICAL_CATALOG_REGISTRY[p.code]
            for p in BOT_PACKAGES
            if p.code in CANONICAL_CATALOG_REGISTRY
        ]
        if len(active_records) != 10:
            return False, f"INVALID_PACKAGE_COUNT:{len(active_records)}", {}

        sku_ids = [rec.package.code for rec in active_records]
        if len(set(sku_ids)) != 10:
            return False, "DUPLICATE_SKU_DETECTED", {}

        if BOT_PACKAGE_BY_CODE["BOT_30HARI_150GB_1HP"].price_idr != 35000:
            return False, "COMMERCIAL_PRICE_MISMATCH:BOT_30HARI_150GB_1HP", {}

        specs = {s.id: s for s in build_catalog_products()}
        images_dir = self.repo_root / "integrations" / "meta_catalog" / "images"
        digest_payload: list[dict[str, Any]] = []

        for rec in active_records:
            pkg = rec.package
            if rec.lifecycle_status != "ACTIVE" or not pkg.price_idr or pkg.quota_mb <= 0 or pkg.duration_minutes <= 0 or pkg.max_devices < 1:
                return False, f"INVALID_PACKAGE_SPEC:{pkg.code}", {}
            spec = specs.get(pkg.code)
            if not spec or not spec.description.strip():
                return False, f"MISSING_M33_DESCRIPTION:{pkg.code}", {}
            png_path = images_dir / f"{pkg.code}.png"
            if not png_path.is_file() or png_path.stat().st_size == 0:
                return False, f"MISSING_M33_IMAGE:{pkg.code}", {}
            img_sha256 = hashlib.sha256(png_path.read_bytes()).hexdigest()
            digest_payload.append(
                {
                    "sku": pkg.code,
                    "price_idr": pkg.price_idr,
                    "quota_mb": pkg.quota_mb,
                    "duration_minutes": pkg.duration_minutes,
                    "max_devices": pkg.max_devices,
                    "img_sha256": img_sha256,
                }
            )

        checksum = hashlib.sha256(
            json.dumps(digest_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return True, "OK", {
            "package_count": 10,
            "checksum": checksum,
            "commands": list(REGISTERED_COMMANDS),
        }

    def handle_connection_update(
        self,
        *,
        connection_status: str,
        authenticated_account: str | None = None,
        session_valid: bool = True,
        session_id: str | None = None,
        operator_service_enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Phase 10 & 11 trigger executed upon Baileys connection.update event."""
        with self._init_lock:
            norm_status = (connection_status or "").strip().lower()
            now_iso = datetime.now(timezone.utc).isoformat()
            prev = self._read_state_row()

            if norm_status in ("close", "closed", "disconnected"):
                with self.store._get_connection() as conn:
                    conn.execute(
                        """
                        UPDATE m34_lifecycle_state
                        SET connection_status = 'DISCONNECTED', paired = 0, session_valid = ?, updated_at = ?
                        WHERE id = 1
                        """,
                        (1 if session_valid else 0, now_iso),
                    )
                    conn.commit()
                self._audit("BAILEYS_CONNECTION_CLOSED", {"session_valid": session_valid})
                return {
                    "activated": False,
                    "connection_status": "DISCONNECTED",
                    "reason": "CONNECTION_CLOSED",
                }

            if norm_status != "open":
                with self.store._get_connection() as conn:
                    conn.execute(
                        "UPDATE m34_lifecycle_state SET connection_status = ?, updated_at = ? WHERE id = 1",
                        (norm_status.upper() or "CONNECTING", now_iso),
                    )
                    conn.commit()
                return {
                    "activated": False,
                    "connection_status": norm_status.upper() or "CONNECTING",
                    "reason": "AWAITING_OPEN_CONNECTION",
                }

            # 1. Exact authenticated bot number verification (CRITICAL GATE)
            auth_digits = _digits(authenticated_account)
            if auth_digits != BOT_NUMBER_E164:
                with self.store._get_connection() as conn:
                    conn.execute(
                        """
                        UPDATE m34_lifecycle_state
                        SET connection_status = 'REJECTED_WRONG_NUMBER',
                            authenticated_bot_number = ?,
                            session_valid = 0,
                            paired = 0,
                            catalog_initialized = 0,
                            catalog_mock_verified = 0,
                            last_error = 'WRONG_BOT_NUMBER_REJECTED',
                            updated_at = ?
                        WHERE id = 1
                        """,
                        (auth_digits or "UNKNOWN", now_iso),
                    )
                    conn.commit()
                self._audit("BAILEYS_WRONG_NUMBER_STOPPED", {"authenticated_digits": auth_digits or "EMPTY"})
                return {
                    "activated": False,
                    "connection_status": "REJECTED_WRONG_NUMBER",
                    "disconnect_required": True,
                    "reason": "WRONG_BOT_NUMBER_REJECTED",
                }

            # 2. Session validity
            if not session_valid:
                self._audit("BAILEYS_INVALID_SESSION", {"bot_number": auth_digits})
                return {"activated": False, "connection_status": "DISCONNECTED", "reason": "INVALID_BAILEYS_SESSION"}

            # 3. Operator enabled intended bot service
            svc_enabled = (
                bool(operator_service_enabled)
                if operator_service_enabled is not None
                else bool(getattr(self.settings, "baileys_bot_catalog_enabled", False))
            )
            if not svc_enabled:
                self._audit("BAILEYS_OPERATOR_SERVICE_DISABLED", {"bot_number": auth_digits})
                return {
                    "activated": False,
                    "connection_status": "CONNECTED",
                    "reason": "OPERATOR_BOT_SERVICE_DISABLED",
                }

            # 4 & 5. Backend health + safety controls check
            if self.settings.doku_mode != "sandbox" or self.settings.ruijie_mode != "mock" or not self.settings.live_writes_disabled:
                return {"activated": False, "connection_status": "BLOCKED", "reason": "SAFETY_CONTROLS_NOT_INTACT"}

            # 6. Load and verify all 10 packages, copy, prices, descriptions & images
            cat_ok, cat_reason, cat_info = self._load_and_verify_catalog()
            if not cat_ok:
                clean_sid_fail = (session_id or prev.get("session_id") or f"baileys-{BOT_NUMBER_E164}").strip()
                with self.store._get_connection() as conn:
                    conn.execute(
                        """
                        UPDATE m34_lifecycle_state
                        SET connection_status = 'OPEN',
                            authenticated_bot_number = ?,
                            session_id = ?,
                            session_valid = 1,
                            paired = 1,
                            catalog_initialized = 0,
                            catalog_mock_verified = 0,
                            last_error = ?,
                            updated_at = ?
                        WHERE id = 1
                        """,
                        (BOT_NUMBER_E164, clean_sid_fail, cat_reason, now_iso),
                    )
                    conn.commit()
                self._audit("CATALOG_INIT_FAILED_PAIRED_PRESERVED", {"reason": cat_reason})
                return {
                    "activated": False,
                    "paired": True,
                    "catalog_initialized": False,
                    "connection_status": "OPEN",
                    "reason": cat_reason,
                }

            checksum = cat_info["checksum"]
            clean_sid = (session_id or prev.get("session_id") or f"baileys-{BOT_NUMBER_E164}").strip()

            # 7. Duplicate initialization prevention for active identical session & checksum
            if (
                prev["connection_status"] == "OPEN"
                and prev["paired"]
                and prev["catalog_initialized"]
                and prev["authenticated_bot_number"] == BOT_NUMBER_E164
                and prev["session_id"] == clean_sid
                and prev["catalog_registry_checksum"] == checksum
            ):
                return {
                    "activated": True,
                    "already_initialized": True,
                    "connection_status": "OPEN",
                    "authenticated_bot_number": BOT_NUMBER_E164,
                    "catalog_initialized": True,
                    "catalog_package_count": 10,
                    "catalog_registry_checksum": checksum,
                }

            with self.store._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE m34_lifecycle_state
                    SET provider = 'baileys',
                        connection_status = 'OPEN',
                        authenticated_bot_number = ?,
                        session_id = ?,
                        session_valid = 1,
                        paired = 1,
                        catalog_initialized = 1,
                        catalog_mock_verified = 1,
                        catalog_package_count = 10,
                        catalog_registry_checksum = ?,
                        last_successful_initialization = ?,
                        last_error = NULL,
                        commands_json = ?,
                        updated_at = ?
                    WHERE id = 1
                    """,
                    (
                        BOT_NUMBER_E164,
                        clean_sid,
                        checksum,
                        now_iso,
                        json.dumps(cat_info["commands"]),
                        now_iso,
                    ),
                )
                conn.commit()

            self._audit(
                "CATALOG_AUTO_INITIALIZED",
                {"bot_number": BOT_NUMBER_E164, "package_count": 10, "checksum": checksum},
            )
            return {
                "activated": True,
                "already_initialized": False,
                "connection_status": "OPEN",
                "authenticated_bot_number": BOT_NUMBER_E164,
                "catalog_initialized": True,
                "catalog_package_count": 10,
                "catalog_registry_checksum": checksum,
                "last_successful_initialization": now_iso,
            }

    def recover_on_restart(
        self,
        *,
        session_valid: bool | None = None,
        operator_service_enabled: bool | None = None,
    ) -> dict[str, Any]:
        """Phase 13: Restores paired session & reloads catalog on restart without re-pairing."""
        prev = self._read_state_row()
        is_valid = prev["session_valid"] if session_valid is None else bool(session_valid)
        if not prev["paired"] and not (prev["authenticated_bot_number"] == BOT_NUMBER_E164 and is_valid):
            return {"recovered": False, "reason": "NO_AUTHENTICATED_SESSION"}

        if prev["authenticated_bot_number"] != BOT_NUMBER_E164:
            return {"recovered": False, "reason": "WRONG_BOT_NUMBER_REJECTED"}

        res = self.handle_connection_update(
            connection_status="open",
            authenticated_account=prev["authenticated_bot_number"],
            session_valid=is_valid,
            session_id=prev.get("session_id"),
            operator_service_enabled=operator_service_enabled,
        )
        return {
            "recovered": bool(res.get("activated")),
            "requires_qr_pairing": False if res.get("activated") else True,
            "already_initialized": bool(res.get("already_initialized")),
            "health": self.get_whatsapp_health(),
        }

    def set_live_messaging_authorization(
        self,
        *,
        authorized: bool,
        max_outbound_budget: int = 6,
    ) -> None:
        """Phase 15: Separate explicit pilot authorization; NEVER resets sent_count."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.store._get_connection() as conn:
            conn.execute(
                """
                UPDATE m34_outbound_budget
                SET authorized = ?, max_outbound = ?, updated_at = ?
                WHERE budget_id = 'BAILEYS_LIVE_PILOT'
                """,
                (1 if authorized else 0, max(0, int(max_outbound_budget)), now_iso),
            )
            conn.commit()
        self._audit("LIVE_OUTBOUND_AUTH_UPDATED", {"authorized": authorized, "max_outbound": max_outbound_budget})

    def _has_scoped_emergency_exception(self, state: dict[str, Any]) -> bool:
        return (
            bool(state.get("emergency_stop_exception_granted"))
            and state.get("pilot_id") == "PILOT-M34-1-CATALOG-001"
            and bool(state.get("budget_authorized"))
            and getattr(self.settings, "environment", "") in ("staging", "test")
            and bool(getattr(self.settings, "stop_sale_enabled", True))
            and bool(getattr(self.settings, "live_writes_disabled", True))
            and getattr(self.settings, "doku_mode", "") == "sandbox"
            and getattr(self.settings, "ruijie_mode", "") == "mock"
        )

    def evaluate_outbound_permission(self, recipient_phone: str) -> tuple[bool, str]:
        """Enforces Phase 15 separation between initialization and real WhatsApp sends."""
        state = self._read_state_row()
        if not state["paired"] or state["connection_status"] != "OPEN":
            return False, "BOT_NOT_PAIRED"
        if not state["catalog_initialized"]:
            return False, "CATALOG_NOT_INITIALIZED"
        scoped_exc = self._has_scoped_emergency_exception(state)
        if self._is_emergency_stop_active() and not scoped_exc:
            return False, "EMERGENCY_STOP_ACTIVE"
        if state["budget_max"] > 0 and state["budget_sent"] >= state["budget_max"]:
            if state["budget_authorized"] or state.get("emergency_stop_exception_granted"):
                self._auto_lock_pilot("OUTBOUND_SEND_BUDGET_EXHAUSTED")
            return False, "OUTBOUND_SEND_BUDGET_EXHAUSTED"
        if not bool(getattr(self.settings, "baileys_live_outbound_authorized", False)) and not state["budget_authorized"]:
            return False, "LIVE_MESSAGING_NOT_AUTHORIZED"
        if not state["budget_authorized"]:
            return False, "PILOT_BUDGET_NOT_AUTHORIZED"

        clean_recipient = normalize_phone(recipient_phone)
        if clean_recipient == BOT_NUMBER_E164 or clean_recipient not in self.allowlisted_customers:
            return False, "RECIPIENT_NOT_ALLOWLISTED"
        if state["approved_customer"] and clean_recipient != normalize_phone(state["approved_customer"]):
            return False, "PILOT_CUSTOMER_MISMATCH"
        if state["pilot_expires_at"]:
            exp_dt = datetime.fromisoformat(state["pilot_expires_at"])
            if datetime.now(timezone.utc) >= exp_dt:
                self._auto_lock_pilot("PILOT_EXPIRED")
                return False, "PILOT_EXPIRED"
        return True, "AUTHORIZED"

    def _auto_lock_pilot(self, reason: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.store._get_connection() as conn:
            conn.execute(
                """
                UPDATE m34_outbound_budget
                SET authorized = 0, emergency_stop_exception_granted = 0, updated_at = ?
                WHERE budget_id = 'BAILEYS_LIVE_PILOT'
                """,
                (now_iso,),
            )
            conn.commit()
        self._audit("PILOT_AUTO_LOCKED_BLOCKED", {"reason": reason})

    def revoke_pilot(self, reason: str = "OPERATOR_REVOKED") -> dict[str, Any]:
        """Immediately revokes active scoped pilot and restores fail-closed messaging block."""
        self._auto_lock_pilot(reason)
        return {"authorized": False, "status": "LOCKED", "reason": reason}

    def propose_pilot_authorization(self) -> dict[str, Any]:
        """M34.1 Section 8: Generates scoped PILOT-M34-1-CATALOG-001 approval proposal (read-only/blocked)."""
        return {
            "pilot_id": "PILOT-M34-1-CATALOG-001",
            "status": "PENDING_OPERATOR_APPROVAL",
            "bot_number": BOT_NUMBER_E164,
            "customer_number": APPROVED_TEST_CUSTOMER_E164,
            "allowed_commands": ["Halo", "Katalog"],
            "max_outbound_replies": 2,
            "max_duration_minutes": 10,
            "constraints": {
                "purchase_allowed": False,
                "payment_allowed": False,
                "voucher_issuance_allowed": False,
                "bulk_messages_allowed": False,
                "other_recipients_allowed": False,
                "historical_m30_4_or_m32_reusable": False,
            },
        }

    def activate_scoped_pilot(
        self,
        *,
        pilot_id: str,
        approval_reference: str,
        max_outbound_replies: int = 2,
        duration_minutes: int = 10,
        permitted_commands: tuple[str, ...] = ("Halo", "Katalog"),
        allow_emergency_stop_pilot_exception: bool = False,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """M34.1 Section 8 & 9: Activates scoped pilot ONLY under fresh approval and verified pairing."""
        clean_pid = (pilot_id or "").strip()
        clean_ref = (approval_reference or "").strip()
        if not clean_pid or clean_pid.upper().startswith(("TRIAL-M30-4", "PILOT-M32")):
            return {"authorized": False, "reason": "HISTORICAL_APPROVAL_CANNOT_BE_REUSED"}
        if clean_pid != "PILOT-M34-1-CATALOG-001":
            return {"authorized": False, "reason": "UNEXPECTED_PILOT_ID"}
        if not clean_ref or clean_ref.upper().startswith(("TRIAL-M30-4", "PILOT-M32")):
            return {"authorized": False, "reason": "FRESH_OPERATOR_APPROVAL_REQUIRED"}
        if max_outbound_replies < 1 or max_outbound_replies > 2:
            return {"authorized": False, "reason": "PILOT_MAX_REPLIES_MUST_BE_1_OR_2"}
        if duration_minutes < 1 or duration_minutes > 10:
            return {"authorized": False, "reason": "PILOT_DURATION_MAX_10_MINUTES"}
        norm_cmds = tuple(str(c).strip() for c in permitted_commands)
        if not norm_cmds or any(c.lower() not in ("halo", "katalog") for c in norm_cmds):
            return {"authorized": False, "reason": "PILOT_COMMANDS_MUST_BE_HALO_OR_KATALOG"}

        state = self._read_state_row()
        if state["budget_sent"] > 0:
            return {"authorized": False, "reason": "PILOT_BUDGET_IMMUTABLE_CANNOT_RESET"}
        if not state["paired"] or state["authenticated_bot_number"] != BOT_NUMBER_E164 or state["connection_status"] != "OPEN":
            return {"authorized": False, "reason": "BOT_NOT_PAIRED_AS_6285121114667"}
        if not state["catalog_initialized"]:
            return {"authorized": False, "reason": "CATALOG_NOT_INITIALIZED"}
        if self._is_emergency_stop_active():
            if not (
                allow_emergency_stop_pilot_exception
                and getattr(self.settings, "environment", "") in ("staging", "test")
                and bool(getattr(self.settings, "stop_sale_enabled", True))
                and bool(getattr(self.settings, "live_writes_disabled", True))
                and getattr(self.settings, "doku_mode", "") == "sandbox"
                and getattr(self.settings, "ruijie_mode", "") == "mock"
            ):
                return {"authorized": False, "reason": "EMERGENCY_STOP_ACTIVE"}
        if self.allowlisted_customers != (APPROVED_TEST_CUSTOMER_E164,):
            return {"authorized": False, "reason": "ALLOWLIST_MUST_CONTAIN_ONLY_6285899221961"}

        ts_now = now_utc or datetime.now(timezone.utc)
        expires_iso = (ts_now + timedelta(minutes=duration_minutes)).isoformat()
        with self.store._get_connection() as conn:
            conn.execute(
                """
                UPDATE m34_outbound_budget
                SET pilot_id = ?,
                    approval_reference = ?,
                    approved_bot = ?,
                    approved_customer = ?,
                    permitted_commands_json = ?,
                    authorized = 1,
                    max_outbound = ?,
                    expires_at = ?,
                    emergency_stop_exception_granted = ?,
                    updated_at = ?
                WHERE budget_id = 'BAILEYS_LIVE_PILOT'
                """,
                (
                    clean_pid,
                    clean_ref,
                    BOT_NUMBER_E164,
                    APPROVED_TEST_CUSTOMER_E164,
                    json.dumps(list(norm_cmds)),
                    max_outbound_replies,
                    expires_iso,
                    1 if allow_emergency_stop_pilot_exception else 0,
                    ts_now.isoformat(),
                ),
            )
            conn.commit()
        self._audit(
            "SCOPED_PILOT_ACTIVATED",
            {
                "pilot_id": clean_pid,
                "expires_at": expires_iso,
                "max_outbound": max_outbound_replies,
                "emergency_stop_exception_granted": bool(allow_emergency_stop_pilot_exception),
            },
        )
        return {"authorized": True, "pilot_id": clean_pid, "expires_at": expires_iso, "max_outbound": max_outbound_replies}

    def record_outbound_dispatch(self, recipient_phone: str, message_id: str) -> dict[str, Any]:
        """Atomically consumes 1 unit from persisted Baileys outbound budget if permitted."""
        with self._init_lock:
            ok, reason = self.evaluate_outbound_permission(recipient_phone)
            if not ok:
                self._audit("OUTBOUND_BLOCKED", {"reason": reason})
                return {"permitted": False, "reason": reason}
            now_iso = datetime.now(timezone.utc).isoformat()
            with self.store._get_connection() as conn:
                conn.execute(
                    """
                    UPDATE m34_outbound_budget
                    SET sent_count = sent_count + 1, updated_at = ?
                    WHERE budget_id = 'BAILEYS_LIVE_PILOT'
                    """,
                    (now_iso,),
                )
                conn.commit()
            state = self._read_state_row()
            self._audit("OUTBOUND_DISPATCH_RECORDED", {"sent_count": state["budget_sent"], "mid": message_id})
            if state["budget_sent"] >= state["budget_max"]:
                self._auto_lock_pilot("OUTBOUND_SEND_BUDGET_EXHAUSTED")
            return {
                "permitted": True,
                "reason": "AUTHORIZED",
                "sent_count": state["budget_sent"],
                "max_outbound": state["budget_max"],
            }

    def _build_baileys_numbered_text(self, normalized_msg: dict[str, Any]) -> str:
        """Phase 12: Reliable numbered Baileys text formatting using canonical shared catalog text."""
        meta = normalized_msg.get("metadata") or {}
        phase = meta.get("phase")
        if phase == "MENU":
            return (
                "Welcome to BiConnect.\n\n"
                "Menu:\n"
                "1. Lihat Paket WiFi\n"
                "2. Beli Voucher\n"
                "3. Cek Pesanan\n"
                "4. Cek Voucher\n"
                "5. Bantuan\n\n"
                "Balas angka 1-5 atau ketik *Katalog*."
            )
        if phase == "CATALOG":
            return format_canonical_catalog_fallback_text()
        return str(normalized_msg.get("fallback_text") or normalized_msg.get("body_text") or "")

    def propose_m35_interactive_pilot(self) -> dict[str, Any]:
        """M35 Phase 10: Prepares new read-only scoped interactive pilot proposal without activating."""
        return {
            "pilot_id": "PILOT-M35-INTERACTIVE-001",
            "status": "PENDING_OPERATOR_APPROVAL",
            "auto_activated": False,
            "bot_number": BOT_NUMBER_E164,
            "customer_number": APPROVED_TEST_CUSTOMER_E164,
            "purpose": "Verify WhatsApp interactive button/list rendering and reply handling on customer device",
            "max_outbound_replies": 4,
            "max_duration_minutes": 10,
            "proposed_commands_and_ids": [
                "Halo",
                "menu_view_packages",
                "sku:BOT_30HARI_150GB_1HP",
                "nav:catalog",
                "nav:menu",
                "Katalog",
            ],
            "fallback_on_rejection": "Single-budget automatic degradation to reliable numbered text without extra send",
            "safety_posture": {
                "stop_sale_enabled": True,
                "live_writes_disabled": True,
                "doku_mode": "sandbox",
                "ruijie_mode": "mock",
                "m34_4_pilot_untouched_exhausted": True,
            },
        }

    def handle_customer_message(
        self,
        *,
        sender_phone: str,
        message_id: str,
        text: str = "",
        selected_id: str | None = None,
        client_supplied_price_idr: int | None = None,  # Explicitly ignored!
    ) -> dict[str, Any]:
        """Phase 12: Processes inbound customer conversation cleanly after post-pairing init."""
        del client_supplied_price_idr  # Server strictly ignores client-supplied price overrides

        state = self._read_state_row()
        if not state["paired"] or not state["catalog_initialized"] or state["connection_status"] != "OPEN":
            return {
                "accepted": False,
                "reason": "CATALOG_NOT_INITIALIZED",
                "outbound_permitted": False,
                "outbound_block_reason": "CATALOG_NOT_INITIALIZED",
            }

        clean_text = (text or "").strip().lower()
        # Normalize explicit Phase 12 commands (`Katalog` -> grouped numbered catalog)
        effective_text = "paket" if clean_text == "katalog" else text
        effective_sel = selected_id
        if clean_text == "beli":
            sess = self._bot._load_session(normalize_phone(sender_phone))
            if sess.get("selected_sku"):
                effective_sel = f"buy:{sess['selected_sku']}"
            else:
                effective_text = "paket"

        bot_resp = self._bot.handle_inbound(
            sender_phone=sender_phone,
            message_id=message_id,
            text=effective_text,
            selected_id=effective_sel,
        )
        if not bot_resp.get("accepted"):
            return {
                **bot_resp,
                "outbound_permitted": False,
                "outbound_block_reason": bot_resp.get("reason", "INBOUND_REJECTED"),
            }

        reliable_text = self._build_baileys_numbered_text(bot_resp["normalized"])
        interactive_contract = normalized_to_baileys_interactive(bot_resp["normalized"], reliable_text)
        baileys_wire: dict[str, Any] = {
            "transport": "baileys",
            "recipient": bot_resp["recipient"],
            "message_type": "text",
            "text": reliable_text,
            "interactive": interactive_contract,
        }
        if self.baileys_interactive_verified and bot_resp["normalized"].get("sections"):
            baileys_wire["interactive_verified"] = True

        outbound_ok, outbound_reason = self.evaluate_outbound_permission(bot_resp["recipient"])
        if outbound_ok and state.get("pilot_id") == "PILOT-M34-1-CATALOG-001":
            allowed_cmds = {str(c).strip().lower() for c in (state.get("permitted_commands") or ["Halo", "Katalog"])}
            if clean_text not in allowed_cmds or selected_id is not None:
                outbound_ok = False
                outbound_reason = "PILOT_COMMAND_OUT_OF_SCOPE_NO_PURCHASE"
        return {
            **bot_resp,
            "baileys_message": baileys_wire,
            "outbound_permitted": outbound_ok,
            "outbound_block_reason": None if outbound_ok else outbound_reason,
        }

    def get_whatsapp_health(self) -> dict[str, Any]:
        """Phase 14 & 15: Read-only health snapshot with strictly zero credential exposure."""
        state = self._read_state_row()
        emergency_stopped = self._is_emergency_stop_active()
        scoped_exc = self._has_scoped_emergency_exception(state)
        expired = False
        if state["pilot_expires_at"]:
            try:
                expired = datetime.now(timezone.utc) >= datetime.fromisoformat(state["pilot_expires_at"])
            except Exception:
                expired = True
        live_auth = (
            bool(getattr(self.settings, "baileys_live_outbound_authorized", False)) or scoped_exc
        ) and state["budget_authorized"]
        live_active = (
            state["paired"]
            and state["catalog_initialized"]
            and state["connection_status"] == "OPEN"
            and live_auth
            and (not emergency_stopped or scoped_exc)
            and not expired
            and state["budget_sent"] < state["budget_max"]
        )
        return {
            "provider": "baileys",
            "connection_status": state["connection_status"],
            "authenticated_bot_number": state["authenticated_bot_number"],
            "catalog_initialized": state["catalog_initialized"],
            "catalog_package_count": state["catalog_package_count"],
            "catalog_registry_checksum": state["catalog_registry_checksum"],
            "last_successful_initialization": state["last_successful_initialization"],
            "inbound_processing_enabled": bool(state["paired"] and state["catalog_initialized"] and state["connection_status"] == "OPEN"),
            "outbound_messaging_enabled": live_active,
            "stop_sale_enabled": bool(getattr(self.settings, "stop_sale_enabled", True)),
            "live_writes_disabled": bool(getattr(self.settings, "live_writes_disabled", True)),
            "emergency_stop_active": emergency_stopped,
            "states": {
                "PAIRED": state["paired"],
                "CATALOG_INITIALIZED": state["catalog_initialized"],
                "CATALOG_MOCK_VERIFIED": state["catalog_mock_verified"],
                "LIVE_MESSAGING_AUTHORIZED": live_auth,
                "LIVE_MESSAGING_ACTIVE": live_active,
            },
            "commands_registered": state["commands"],
            "outbound_budget_used": state["budget_sent"],
            "outbound_budget_limit": state["budget_max"],
            "pilot_id": state["pilot_id"],
            "pilot_expires_at": state["pilot_expires_at"],
            "last_error": state["last_error"],
        }

    def get_whatsapp_catalog_health(self) -> dict[str, Any]:
        """Phase 14: Read-only WhatsApp conversational catalog health snapshot."""
        base = self.get_whatsapp_health()
        items = [
            {
                "sku": p.code,
                "price_idr": p.price_idr,
                "quota_mb": p.quota_mb,
                "duration_minutes": p.duration_minutes,
                "max_devices": p.max_devices,
            }
            for p in BOT_PACKAGES
        ]
        return {
            **base,
            "catalog_categories": [
                {"id": cid, "title": title, "skus": list(skus)}
                for cid, title, skus in PACKAGE_CATEGORIES
            ],
            "catalog_items": items if base["catalog_initialized"] else [],
        }
