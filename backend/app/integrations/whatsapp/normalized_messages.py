"""BiConnect M33.1 — Normalized WhatsApp Message Contract, Image Hosting Plan & Provider Adapters.

Supports:
- TEXT
- INTERACTIVE_LIST (Meta limits: <=10 sections, <=10 rows total, title <=24, desc <=72, button <=20)
- REPLY_BUTTON (Meta limits: <=3 buttons, title <=20, id <=256, optional text/verified-HTTPS image header)
- IMAGE (HTTPS media asset + caption <=1024 + text fallback)

Enforces:
- Zero native Meta Commerce ecommerce (`product` / `product_list`) messages while COMMERCE_NOT_ELIGIBLE.
- API.CO.ID capability check: falls back cleanly to structured text when native interactive support is unverified.
- Zero Baileys transport usage.
- Read-only Meta/API.CO.ID + policy readiness aggregation without sending live WhatsApp messages.
"""
from __future__ import annotations

from enum import Enum
import hashlib
from pathlib import Path
import re
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import APPROVED_TEST_CUSTOMER_E164, BOT_NUMBER_E164, Settings
from app.domain.interactive_messages import validate_wire
from app.integrations.meta_catalog.policy import evaluate_meta_commerce_policy
from app.integrations.meta_catalog.specs import PLANNED_IMAGE_BASE_URL, build_catalog_products
from app.services.official_channel_readiness import evaluate_official_channel_readiness


class NormalizedMessageType(str, Enum):
    TEXT = "TEXT"
    INTERACTIVE_LIST = "INTERACTIVE_LIST"
    REPLY_BUTTON = "REPLY_BUTTON"
    IMAGE = "IMAGE"


class ProviderContractError(ValueError):
    """Raised when a message violates platform constraints or prohibited policy rules."""


class NormalizedListRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=24)
    description: str | None = Field(default=None, max_length=72)


class NormalizedListSection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: str = Field(min_length=1, max_length=24)
    rows: list[NormalizedListRow] = Field(min_length=1, max_length=10)


class NormalizedReplyButton(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1, max_length=256)
    title: str = Field(min_length=1, max_length=20)


class NormalizedWhatsAppMessage(BaseModel):
    """Provider-independent outbound WhatsApp message contract with official platform validation."""

    model_config = ConfigDict(extra="forbid")

    recipient: str = Field(pattern=r"^[0-9]{7,15}$")
    message_type: NormalizedMessageType
    body_text: str = Field(min_length=1, max_length=4096)
    fallback_text: str = Field(min_length=1, max_length=4096)
    header_text: str | None = Field(default=None, min_length=1, max_length=60)
    footer_text: str | None = Field(default=None, min_length=1, max_length=60)
    list_button_text: str = Field(default="Lihat Menu", min_length=1, max_length=20)
    sections: list[NormalizedListSection] = Field(default_factory=list, max_length=10)
    reply_buttons: list[NormalizedReplyButton] = Field(default_factory=list, max_length=3)
    image_https_url: str | None = Field(default=None, max_length=2048)
    local_image_path: str | None = Field(default=None, max_length=512)
    image_sha256: str | None = Field(default=None, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_platform_limits(self) -> "NormalizedWhatsAppMessage":
        if self.recipient == BOT_NUMBER_E164:
            raise ProviderContractError("BOT_NUMBER_CANNOT_BE_RECIPIENT")

        if self.image_https_url:
            parsed = urlsplit(self.image_https_url)
            if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
                raise ProviderContractError("INVALID_HTTPS_IMAGE_URL")

        if self.message_type == NormalizedMessageType.INTERACTIVE_LIST:
            if not self.sections:
                raise ProviderContractError("INTERACTIVE_LIST_REQUIRES_SECTIONS")
            rows = [r for s in self.sections for r in s.rows]
            if len(rows) > 10:
                raise ProviderContractError(f"INTERACTIVE_LIST_MAX_10_ROWS_EXCEEDED:{len(rows)}")
            if len({r.id for r in rows}) != len(rows):
                raise ProviderContractError("INTERACTIVE_LIST_DUPLICATE_ROW_IDS")
        elif self.message_type == NormalizedMessageType.REPLY_BUTTON:
            if not self.reply_buttons or len(self.reply_buttons) > 3:
                raise ProviderContractError("REPLY_BUTTON_REQUIRES_1_TO_3_BUTTONS")
            if len(self.body_text) > 1024:
                raise ProviderContractError("REPLY_BUTTON_BODY_MAX_1024")
            if len({b.id for b in self.reply_buttons}) != len(self.reply_buttons):
                raise ProviderContractError("REPLY_BUTTON_DUPLICATE_IDS")
        elif self.message_type == NormalizedMessageType.IMAGE:
            if len(self.body_text) > 1024:
                raise ProviderContractError("IMAGE_CAPTION_MAX_1024")
            if not self.image_https_url and not self.local_image_path:
                raise ProviderContractError("IMAGE_REQUIRES_ASSET_REFERENCE")
        return self


def to_meta_cloud_payload(
    msg: NormalizedWhatsAppMessage,
    *,
    verified_remote_image_urls: bool = False,
) -> dict[str, Any]:
    """Converts normalized message to official Meta WhatsApp Cloud API Graph payload.

    - Ordinary customer-care/catalog conversations (TEXT, INTERACTIVE_LIST, REPLY_BUTTON, IMAGE)
      do NOT require Meta Commerce Manager catalog attachment.
    - If hosted HTTPS image URLs are unverified (e.g. HTTP 404), degrades image headers/messages
      cleanly to safe text-only interactive or text fallbacks instead of referencing broken URLs.
    """
    base = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": msg.recipient,
    }

    if msg.message_type == NormalizedMessageType.TEXT:
        return {
            **base,
            "type": "text",
            "text": {"preview_url": False, "body": msg.body_text},
        }

    if msg.message_type == NormalizedMessageType.INTERACTIVE_LIST:
        interactive_dict: dict[str, Any] = {
            "type": "list",
            "body": {"text": msg.body_text},
            "action": {
                "button": msg.list_button_text,
                "sections": [
                    {
                        "title": s.title,
                        "rows": [
                            {
                                "id": r.id,
                                "title": r.title,
                                **({"description": r.description} if r.description else {}),
                            }
                            for r in s.rows
                        ],
                    }
                    for s in msg.sections
                ],
            },
        }
        if msg.header_text:
            interactive_dict["header"] = {"type": "text", "text": msg.header_text}
        if msg.footer_text:
            interactive_dict["footer"] = {"text": msg.footer_text}
        validated = validate_wire(interactive_dict)
        return {**base, "type": "interactive", "interactive": validated}

    if msg.message_type == NormalizedMessageType.REPLY_BUTTON:
        interactive_btn: dict[str, Any] = {
            "type": "button",
            "body": {"text": msg.body_text},
            "action": {
                "buttons": [
                    {"type": "reply", "reply": {"id": b.id, "title": b.title}}
                    for b in msg.reply_buttons
                ]
            },
        }
        if msg.footer_text:
            interactive_btn["footer"] = {"text": msg.footer_text}
        if verified_remote_image_urls and msg.image_https_url:
            # Image header is permitted directly in WhatsApp Cloud interactive button messages
            validate_wire(interactive_btn)
            interactive_btn["header"] = {
                "type": "image",
                "image": {"link": msg.image_https_url},
            }
            return {**base, "type": "interactive", "interactive": interactive_btn}

        if msg.header_text:
            interactive_btn["header"] = {"type": "text", "text": msg.header_text}
        validated = validate_wire(interactive_btn)
        return {**base, "type": "interactive", "interactive": validated}

    # IMAGE message type
    if verified_remote_image_urls and msg.image_https_url:
        return {
            **base,
            "type": "image",
            "image": {
                "link": msg.image_https_url,
                "caption": msg.body_text[:1024],
            },
        }

    # Unhosted asset fallback: return clean text payload instead of broken 404 media link
    return {
        **base,
        "type": "text",
        "text": {"preview_url": False, "body": msg.fallback_text[:4096]},
    }


def to_api_co_id_payload(
    msg: NormalizedWhatsAppMessage,
    *,
    phone_number_id: str,
    interactive_capability_verified: bool = False,
    verified_remote_image_urls: bool = False,
) -> dict[str, Any]:
    """Converts normalized message to documented API.CO.ID Chat API payload or verified text fallback.

    Per `api_co_id_interactive.py` and repository contract audit:
    - Text outbound (`message_type: "text"`) via `https://chat.api.co.id/api/v1/public/messages/send`
      is verified in repo integration fixtures.
    - Interactive & media outbound capability MUST NOT be assumed active unless explicitly verified
      (`interactive_capability_verified=True`); otherwise degrades safely to structured text (`fallback_text`).
    """
    if not phone_number_id or not phone_number_id.strip():
        raise ProviderContractError("API_CO_ID_PHONE_NUMBER_ID_REQUIRED")

    base = {
        "phone_number": msg.recipient,
        "channel": "whatsapp",
        "whatsapp_phone_number_id": phone_number_id.strip(),
    }

    if msg.message_type == NormalizedMessageType.TEXT:
        return {**base, "message_type": "text", "content": msg.body_text}

    if msg.message_type in (NormalizedMessageType.INTERACTIVE_LIST, NormalizedMessageType.REPLY_BUTTON):
        if interactive_capability_verified:
            meta_interactive = to_meta_cloud_payload(
                msg, verified_remote_image_urls=False
            )["interactive"]
            return {
                **base,
                "message_type": "interactive",
                "interactive": meta_interactive,
            }
        return {
            **base,
            "message_type": "text",
            "content": msg.fallback_text[:4096],
            "fallback_applied": "API_CO_ID_INTERACTIVE_UNVERIFIED",
        }

    # IMAGE handling on API.CO.ID
    if interactive_capability_verified and verified_remote_image_urls and msg.image_https_url:
        return {
            **base,
            "message_type": "image",
            "media_url": msg.image_https_url,
            "content": msg.body_text[:1024],
        }

    return {
        **base,
        "message_type": "text",
        "content": msg.fallback_text[:4096],
        "fallback_applied": "API_CO_ID_IMAGE_TEXT_FALLBACK",
    }


def render_provider_payload(
    provider: Literal["META_CLOUD", "API_CO_ID", "BAILEYS"],
    msg: NormalizedWhatsAppMessage,
    *,
    phone_number_id: str = "",
    interactive_capability_verified: bool = False,
    verified_remote_image_urls: bool = False,
) -> dict[str, Any]:
    """Unified provider adapter dispatcher rejecting Baileys cleanly."""
    if provider == "BAILEYS":
        raise ProviderContractError("BAILEYS_PROHIBITED_FOR_BOT_NUMBER")
    if provider == "META_CLOUD":
        return to_meta_cloud_payload(
            msg, verified_remote_image_urls=verified_remote_image_urls
        )
    if provider == "API_CO_ID":
        return to_api_co_id_payload(
            msg,
            phone_number_id=phone_number_id,
            interactive_capability_verified=interactive_capability_verified,
            verified_remote_image_urls=verified_remote_image_urls,
        )
    raise ProviderContractError(f"UNSUPPORTED_PROVIDER:{provider}")


def build_whatsapp_image_hosting_plan(repo_root: Path) -> dict[str, Any]:
    """Audits M33 generated PNG assets and defines the safe public HTTPS hosting plan (no deploy)."""
    products = build_catalog_products()
    images_dir = repo_root / "integrations" / "meta_catalog" / "images"
    assets: list[dict[str, Any]] = []
    all_local_ready = True

    for spec in products:
        png_path = images_dir / f"{spec.id}.png"
        exists = png_path.is_file()
        sha256 = hashlib.sha256(png_path.read_bytes()).hexdigest() if exists else None
        size_bytes = png_path.stat().st_size if exists else 0
        if not exists or size_bytes == 0:
            all_local_ready = False
        assets.append(
            {
                "sku": spec.id,
                "local_png_path": f"integrations/meta_catalog/images/{spec.id}.png",
                "exists": exists,
                "size_bytes": size_bytes,
                "sha256": sha256,
                "target_https_url": f"{PLANNED_IMAGE_BASE_URL}/{spec.id}.png",
                "recommended_content_type": "image/png",
                "recommended_cache_control": "public, max-age=86400, immutable",
            }
        )

    return {
        "all_local_pngs_verified": all_local_ready,
        "sku_count": len(assets),
        "target_base_url": PLANNED_IMAGE_BASE_URL,
        "currently_deployed": False,
        "live_text_fallback_active": True,
        "deployment_steps": [
            "1. Obtain explicit operator deployment approval before modifying production web hosting.",
            "2. Publish only integrations/meta_catalog/images/BOT_*.png to https://biconnect.click/catalog-assets/images/{SKU}.png (HTTPS TLS, image/png, no auth redirect).",
            "3. Verify HTTP 200 across all 10 URLs using `python backend/scripts/sync_meta_catalog.py --probe-images`.",
            "4. Enable `verified_remote_image_urls=True` in WhatsApp interactive detail cards only after HTTP 200 verification.",
        ],
        "assets": assets,
    }


def evaluate_m33_1_provider_readiness(
    settings: Settings,
    *,
    repo_root: Path,
    probe_external: bool = False,
    meta_transport: Any = None,
    api_co_id_transport: Any = None,
) -> dict[str, Any]:
    """Combines M32.2 official channel readiness with M33 Commerce Policy & M33.1 interactive status."""
    channel_report = evaluate_official_channel_readiness(
        settings,
        probe_external=probe_external,
        meta_transport=meta_transport,
        api_co_id_transport=api_co_id_transport,
    )
    commerce_policy = evaluate_meta_commerce_policy()
    hosting_plan = build_whatsapp_image_hosting_plan(repo_root)

    statuses = channel_report.get("statuses") or {}
    outbound_ok = statuses.get("OUTBOUND_READINESS") == "VERIFIED"
    inbound_ok = statuses.get("INBOUND_READINESS") == "VERIFIED"
    emergency_stopped = statuses.get("EMERGENCY_STOP_STATUS") == "ACTIVE_STOPPED"

    return {
        "bot_number": BOT_NUMBER_E164,
        "approved_test_customer": APPROVED_TEST_CUSTOMER_E164,
        "ordinary_service_messaging_policy": {
            "permitted_in_24h_customer_care_window": True,
            "distinction": (
                "Conversational WhatsApp customer-care lists, reply buttons, and service information "
                "messages inside the 24-hour customer-initiated window are ordinary WhatsApp Business "
                "Platform messaging, distinct from native Meta Commerce Manager shop/catalog ecommerce listings."
            ),
            "requires_active_waba_and_clear_131031": True,
        },
        "native_commerce_catalog_policy": commerce_policy.to_dict(),
        "live_messaging_ready": bool(outbound_ok and inbound_ok and not emergency_stopped),
        "live_messaging_status": (
            "READY_FOR_SCOPED_PILOT"
            if (outbound_ok and inbound_ok and not emergency_stopped)
            else "BLOCKED"
        ),
        "channel_statuses": statuses,
        "channel_safety_posture": channel_report.get("safety_posture"),
        "image_hosting_plan_summary": {
            "all_local_pngs_verified": hosting_plan["all_local_pngs_verified"],
            "sku_count": hosting_plan["sku_count"],
            "hosted_urls_deployed": False,
        },
    }
