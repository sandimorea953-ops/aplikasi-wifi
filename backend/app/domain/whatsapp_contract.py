"""Provider-Independent WhatsApp Commerce Engine Domain Contracts.

Decouples transport-specific WhatsApp protocols (API.CO.ID, Meta Cloud API,
Local Simulator) from core customer commerce operations and conversational FSM.
"""
from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
import re
import time
from typing import Any
import uuid


class CustomerMessageType(str, Enum):
    TEXT = "text"
    INTERACTIVE_LIST_REPLY = "interactive_list_reply"
    INTERACTIVE_BUTTON_REPLY = "interactive_button_reply"
    SYSTEM_COMMAND = "system_command"
    UNKNOWN = "unknown"


def normalize_phone(phone: str) -> str:
    """Normalizes phone number to digits-only format."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("08"):
        digits = "628" + digits[2:]
    return digits


@dataclass(frozen=True)
class CustomerInboundMessage:
    """Provider-agnostic inbound message received from a customer."""
    phone: str
    message_id: str
    message_type: CustomerMessageType
    text: str = ""
    selected_id: str | None = None
    timestamp: float = field(default_factory=time.time)
    raw_payload: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_simulator(
        cls,
        phone: str,
        text: str = "",
        selected_id: str | None = None,
        message_id: str | None = None,
    ) -> "CustomerInboundMessage":
        clean_phone = normalize_phone(phone)
        m_id = message_id or f"sim-{uuid.uuid4().hex[:12]}"
        m_type = CustomerMessageType.INTERACTIVE_BUTTON_REPLY if selected_id else CustomerMessageType.TEXT
        return cls(
            phone=clean_phone,
            message_id=m_id,
            message_type=m_type,
            text=(text or "").strip(),
            selected_id=(selected_id or "").strip() or None,
            raw_payload={"source": "simulator", "phone": clean_phone},
        )

    @classmethod
    def from_api_co_id(cls, payload: dict[str, Any]) -> "CustomerInboundMessage":
        """Parses an inbound webhook payload from API.CO.ID."""
        # API.CO.ID webhook structure:
        # { "event": "message", "data": { "from": "62895618314660", "message": "...", "button_response": ... } }
        data = payload.get("data") or payload
        sender = str(data.get("from") or data.get("sender") or data.get("phone") or "")
        clean_phone = normalize_phone(sender)
        m_id = str(data.get("id") or data.get("message_id") or data.get("wamid") or uuid.uuid4().hex[:12])

        text = ""
        selected_id = None
        m_type = CustomerMessageType.TEXT

        # Check interactive button or list reply
        if "button_response" in data and isinstance(data["button_response"], dict):
            btn = data["button_response"]
            selected_id = btn.get("id") or btn.get("button_id") or ""
            text = btn.get("title") or btn.get("text") or selected_id
            m_type = CustomerMessageType.INTERACTIVE_BUTTON_REPLY
        elif "list_response" in data and isinstance(data["list_response"], dict):
            lst = data["list_response"]
            selected_id = lst.get("id") or lst.get("row_id") or ""
            text = lst.get("title") or lst.get("text") or selected_id
            m_type = CustomerMessageType.INTERACTIVE_LIST_REPLY
        elif "selected_id" in data:
            selected_id = str(data["selected_id"])
            text = str(data.get("text") or selected_id)
            m_type = CustomerMessageType.INTERACTIVE_BUTTON_REPLY
        else:
            text = str(data.get("message") or data.get("body") or data.get("text") or "")
            m_type = CustomerMessageType.TEXT

        return cls(
            phone=clean_phone,
            message_id=m_id,
            message_type=m_type,
            text=text,
            selected_id=selected_id or None,
            raw_payload=payload,
        )

    @classmethod
    def from_meta(cls, payload: dict[str, Any]) -> list["CustomerInboundMessage"]:
        """Parses inbound webhook messages from Meta WhatsApp Cloud API."""
        results: list["CustomerInboundMessage"] = []
        try:
            entry_list = payload.get("entry", [])
            for entry in entry_list:
                for change in entry.get("changes", []):
                    value = change.get("value", {})
                    messages = value.get("messages", [])
                    for msg in messages:
                        sender = msg.get("from", "")
                        clean_phone = normalize_phone(sender)
                        m_id = msg.get("id", "")
                        m_type_raw = msg.get("type", "text")

                        text = ""
                        selected_id = None
                        m_type = CustomerMessageType.TEXT

                        if m_type_raw == "text":
                            text = (msg.get("text", {}).get("body") or "").strip()
                            m_type = CustomerMessageType.TEXT
                        elif m_type_raw == "interactive":
                            interactive = msg.get("interactive", {})
                            itype = interactive.get("type")
                            if itype == "button_reply":
                                br = interactive.get("button_reply", {})
                                selected_id = br.get("id")
                                text = br.get("title", "")
                                m_type = CustomerMessageType.INTERACTIVE_BUTTON_REPLY
                            elif itype == "list_reply":
                                lr = interactive.get("list_reply", {})
                                selected_id = lr.get("id")
                                text = lr.get("title", "")
                                m_type = CustomerMessageType.INTERACTIVE_LIST_REPLY
                            else:
                                text = str(interactive)
                        else:
                            text = f"[{m_type_raw}]"
                            m_type = CustomerMessageType.UNKNOWN

                        results.append(cls(
                            phone=clean_phone,
                            message_id=m_id,
                            message_type=m_type,
                            text=text,
                            selected_id=selected_id,
                            timestamp=float(msg.get("timestamp", time.time())),
                            raw_payload=msg,
                        ))
        except Exception:
            pass
        return results


@dataclass
class CustomerOutboundMessage:
    """Provider-agnostic outbound message to be dispatched to a customer."""
    recipient_phone: str
    body_text: str
    phase: str
    state: str
    interactive: dict[str, Any] | None = None
    fallback_text: str | None = None
    order_id: str | None = None
    timestamp: float = field(default_factory=time.time)

    def to_simulator_wire(self) -> dict[str, Any]:
        """Renders payload for the Local Developer / Admin Simulator."""
        actions: list[dict[str, str]] = []
        interactive_type = None

        if self.interactive:
            interactive_type = self.interactive.get("type")
            if interactive_type == "list":
                for section in self.interactive.get("action", {}).get("sections", []):
                    for row in section.get("rows", []):
                        actions.append({
                            "id": row.get("id", ""),
                            "title": row.get("title", ""),
                            "description": row.get("description", ""),
                            "kind": "list_row",
                        })
            elif interactive_type == "button":
                for btn in self.interactive.get("action", {}).get("buttons", []):
                    reply = btn.get("reply", {})
                    actions.append({
                        "id": reply.get("id", ""),
                        "title": reply.get("title", ""),
                        "description": "",
                        "kind": "button",
                    })

        return {
            "recipient": self.recipient_phone,
            "body": self.body_text,
            "phase": self.phase,
            "state": self.state,
            "has_interactive": bool(self.interactive),
            "interactive_type": interactive_type,
            "actions": actions,
            "order_id": self.order_id,
            "timestamp": self.timestamp,
        }

    def to_api_co_id_wire(self) -> dict[str, Any]:
        """Renders payload for API.CO.ID native WhatsApp outbound."""
        if self.interactive and self.interactive.get("type") in ("button", "list"):
            # Native interactive format supported by API.CO.ID
            return {
                "phone": self.recipient_phone,
                "type": "interactive",
                "interactive": self.interactive,
            }
        return {
            "phone": self.recipient_phone,
            "type": "text",
            "message": self.body_text,
        }

    def to_meta_wire(self) -> dict[str, Any]:
        """Renders payload for Meta WhatsApp Cloud API wire."""
        if self.interactive and self.interactive.get("type") in ("button", "list"):
            return {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": self.recipient_phone,
                "type": "interactive",
                "interactive": self.interactive,
            }
        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": self.recipient_phone,
            "type": "text",
            "text": {"preview_url": False, "body": self.body_text},
        }
