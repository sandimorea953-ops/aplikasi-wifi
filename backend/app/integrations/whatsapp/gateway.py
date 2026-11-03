"""Unified WhatsApp Gateway Interface and Adapters.

Provides a clean abstract gateway pattern supporting:
- Meta WhatsApp Cloud API (Graph API v18.0+)
- API.CO.ID Legacy/Bridge Adapter
- Offline / Mock Adapter for automated testing

Guarantees:
- Zero credential leakage in exception messages or logs.
- Cross-transport mutual exclusion using sender_lease().
- Validation of official Meta limits (List <= 10 items, Buttons <= 3).
- Strict non-automatic retry on ambiguous 5xx or network timeouts.
"""
from abc import ABC, abstractmethod
from contextlib import nullcontext
import json
import re
from typing import Literal

import httpx
from pydantic import SecretStr

from .channel_registry import sender_lease
from app.domain.interactive_messages import list_message, buttons_message, validate_wire


class GatewayProblem(Exception):
    """Base exception for gateway failures; never leaks headers, URLs or payloads."""
    def __init__(self, code: str, retry_after: int | None = None):
        self.code = code
        self.retry_after = retry_after
        super().__init__(code)


class RateLimited(GatewayProblem):
    pass


class AuthenticationFailed(GatewayProblem):
    pass


class AmbiguousSend(GatewayProblem):
    """Raised when transport state is unknown (e.g. timeout, 5xx). Never auto-retry."""
    pass


class MessageRejected(GatewayProblem):
    pass


class WhatsAppAdapterInterface(ABC):
    """Unified interface for WhatsApp transport adapters."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Name of provider: META_CLOUD, API_CO_ID, or MOCK."""
        pass

    @abstractmethod
    def send_text(self, recipient: str, text: str) -> str:
        """Send standard text message. Returns outbound message ID / WAMID."""
        pass

    @abstractmethod
    def send_interactive_list(
        self,
        recipient: str,
        body: str,
        rows: list[dict],
        button_text: str = "Pilih Menu",
        header: str = "BiConnect",
        footer: str | None = None,
    ) -> str:
        """Send interactive list message (max 10 rows). Returns WAMID."""
        pass

    @abstractmethod
    def send_interactive_buttons(
        self,
        recipient: str,
        body: str,
        buttons: list[tuple[str, str]],
        footer: str | None = None,
    ) -> str:
        """Send interactive button message (max 3 buttons). Returns WAMID."""
        pass

    @abstractmethod
    def send_template(
        self,
        recipient: str,
        template_name: str,
        language_code: str = "id",
        components: list[dict] | None = None,
    ) -> str:
        """Send pre-approved message template (for 24h window re-engagement / H-1)."""
        pass


class MetaCloudAdapter(WhatsAppAdapterInterface):
    """Official Meta WhatsApp Cloud API Adapter (Graph API v18.0+)."""

    def __init__(
        self,
        phone_number_id: str,
        access_token: SecretStr | str,
        graph_version: str = "v18.0",
        transport: httpx.Client | httpx.MockTransport | None = None,
        sender_e164: str | None = None,
        timeout_seconds: float = 5.0,
        enforce_lease: bool = True,
    ):
        if not re.fullmatch(r"[0-9]{5,32}", phone_number_id):
            raise GatewayProblem("INVALID_PHONE_NUMBER_ID")
        if not re.fullmatch(r"v[1-9][0-9]{0,2}\.0", graph_version):
            raise GatewayProblem("INVALID_GRAPH_VERSION")

        self._phone_number_id = phone_number_id
        self._token = access_token.get_secret_value() if isinstance(access_token, SecretStr) else access_token
        self._version = graph_version
        self._transport = transport
        self._sender_e164 = sender_e164
        self._timeout = timeout_seconds
        self._enforce_lease = enforce_lease

    @property
    def provider_name(self) -> str:
        return "META_CLOUD"

    def _post(self, payload: dict) -> str:
        """Execute HTTP POST with lease lock, strict headers and safe error mapping."""
        url = f"https://graph.facebook.com/{self._version}/{self._phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

        # Apply host-exclusive sender lease if sender E.164 is configured
        lease_ctx = (
            sender_lease(self._sender_e164, exclusive_host=True, provider="META_CLOUD")
            if (self._enforce_lease and self._sender_e164 and re.fullmatch(r"[0-9]{8,15}", self._sender_e164))
            else nullcontext()
        )

        try:
            with lease_ctx:
                if isinstance(self._transport, httpx.Client):
                    response = self._transport.post(url, headers=headers, json=payload)
                elif isinstance(self._transport, httpx.MockTransport):
                    with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                        response = client.post(url, headers=headers, json=payload)
                else:
                    with httpx.Client(timeout=self._timeout, follow_redirects=False, trust_env=False) as client:
                        response = client.post(url, headers=headers, json=payload)
        except httpx.TransportError:
            raise AmbiguousSend("AMBIGUOUS_SEND_NO_AUTOMATIC_RETRY") from None
        except RuntimeError as exc:
            if "SENDER_ALREADY_ACTIVE" in str(exc):
                raise GatewayProblem("SENDER_LEASE_ACTIVE_CONFLICT") from None
            raise GatewayProblem("SENDER_LEASE_FAILED") from None

        if response.status_code == 429:
            retry_val = response.headers.get("Retry-After", "60")
            delay = int(retry_val) if retry_val.isdigit() else 60
            raise RateLimited("RATE_LIMITED", min(86400, max(1, delay)))

        if response.status_code in (401, 403):
            raise AuthenticationFailed("AUTHORIZATION_FAILED")

        if response.status_code >= 500:
            raise AmbiguousSend("SERVER_ERROR_AMBIGUOUS_SEND")

        if response.status_code != 200:
            err_detail = ""
            try:
                err_json = response.json().get("error", {})
                err_code = err_json.get("code")
                err_subcode = err_json.get("error_subcode")
                err_msg = err_json.get("message")
                parts = []
                if err_code:
                    parts.append(f"CODE_{err_code}")
                if err_subcode:
                    parts.append(f"SUBCODE_{err_subcode}")
                if err_msg:
                    parts.append(err_msg)
                if parts:
                    err_detail = " - " + " ".join(parts)
            except Exception:
                pass
            raise MessageRejected(f"MESSAGE_REJECTED_STATUS_{response.status_code}{err_detail}")

        try:
            body = response.json()
            messages = body.get("messages")
            if not isinstance(messages, list) or len(messages) == 0:
                raise ValueError()
            wamid = messages[0].get("id")
            if not isinstance(wamid, str) or not 1 <= len(wamid) <= 256:
                raise ValueError()
            return wamid
        except (ValueError, KeyError, TypeError):
            raise GatewayProblem("INVALID_PROVIDER_RESPONSE") from None

    def send_text(self, recipient: str, text: str) -> str:
        clean_recipient = recipient.replace("+", "").strip()
        if not re.fullmatch(r"[0-9]{7,15}", clean_recipient):
            raise GatewayProblem("INVALID_RECIPIENT_E164")
        if not isinstance(text, str) or not 1 <= len(text) <= 4096:
            raise GatewayProblem("INVALID_TEXT_LENGTH")

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_recipient,
            "type": "text",
            "text": {
                "body": text,
                "preview_url": False,
            },
        }
        return self._post(payload)

    def send_interactive_list(
        self,
        recipient: str,
        body: str,
        rows: list[dict],
        button_text: str = "Pilih Menu",
        header: str = "BiConnect",
        footer: str | None = None,
    ) -> str:
        clean_recipient = recipient.replace("+", "").strip()
        if not re.fullmatch(r"[0-9]{7,15}", clean_recipient):
            raise GatewayProblem("INVALID_RECIPIENT_E164")

        # Validate wire contract through Pydantic
        wire = list_message(body=body, rows=rows, button=button_text, header=header)
        if footer:
            wire["footer"] = {"text": footer[:60]}

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_recipient,
            "type": "interactive",
            "interactive": wire,
        }
        return self._post(payload)

    def send_interactive_buttons(
        self,
        recipient: str,
        body: str,
        buttons: list[tuple[str, str]],
        footer: str | None = None,
    ) -> str:
        clean_recipient = recipient.replace("+", "").strip()
        if not re.fullmatch(r"[0-9]{7,15}", clean_recipient):
            raise GatewayProblem("INVALID_RECIPIENT_E164")

        wire = buttons_message(body=body, buttons=buttons)
        if footer:
            wire["footer"] = {"text": footer[:60]}

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_recipient,
            "type": "interactive",
            "interactive": wire,
        }
        return self._post(payload)

    def send_template(
        self,
        recipient: str,
        template_name: str,
        language_code: str = "id",
        components: list[dict] | None = None,
    ) -> str:
        clean_recipient = recipient.replace("+", "").strip()
        if not re.fullmatch(r"[0-9]{7,15}", clean_recipient):
            raise GatewayProblem("INVALID_RECIPIENT_E164")
        if not re.fullmatch(r"[a-z0-9_]{1,128}", template_name):
            raise GatewayProblem("INVALID_TEMPLATE_NAME")

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_recipient,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": components or [],
            },
        }
        return self._post(payload)


class ApiCoIdUnifiedAdapter(WhatsAppAdapterInterface):
    """Adapter wrapping API.CO.ID to conform to WhatsAppAdapterInterface.
    
    Provides text fallback formatting for interactive messages when the
    downstream provider does not support native Meta interactive payloads.
    """

    def __init__(self, api_co_id_adapter):
        self._inner = api_co_id_adapter

    @property
    def provider_name(self) -> str:
        return "API_CO_ID"

    def send_text(self, recipient: str, text: str) -> str:
        return self._inner.send(recipient, text)

    def send_interactive_list(
        self,
        recipient: str,
        body: str,
        rows: list[dict],
        button_text: str = "Pilih Menu",
        header: str = "BiConnect",
        footer: str | None = None,
    ) -> str:
        # Fallback to structured text
        lines = [f"*{header}*", "", body, ""]
        for idx, r in enumerate(rows, 1):
            title = r.get("title", "")
            desc = f" ({r.get('description')})" if r.get("description") else ""
            lines.append(f"*{idx}*. {title}{desc}")
        if footer:
            lines.extend(["", f"_{footer}_"])
        lines.append(f"\n_Balas nomor 1-{len(rows)} untuk memilih._")
        return self.send_text(recipient, "\n".join(lines))

    def send_interactive_buttons(
        self,
        recipient: str,
        body: str,
        buttons: list[tuple[str, str]],
        footer: str | None = None,
    ) -> str:
        lines = [body, ""]
        for idx, (bid, title) in enumerate(buttons, 1):
            lines.append(f"• Ketik *{idx}* atau *{title}*")
        if footer:
            lines.extend(["", f"_{footer}_"])
        return self.send_text(recipient, "\n".join(lines))

    def send_template(
        self,
        recipient: str,
        template_name: str,
        language_code: str = "id",
        components: list[dict] | None = None,
    ) -> str:
        # API.CO.ID template fallback to notification text
        return self.send_text(recipient, f"[NOTIFIKASI: {template_name}] Pengingat voucher BiConnect.")

