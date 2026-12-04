"""Isolated, no-reply API.CO.ID webhook contract capture utility.

This app is not mounted by BiConnect. It is disabled by default and binds only
to loopback when run directly. Persisted records contain field names and types,
with scalar values replaced, so captures can be shared as sanitized fixtures.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import stat
import tempfile
import time
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

try:
    from scripts.capture_secret_file import read_capture_secret_file
except ModuleNotFoundError:  # direct uvicorn startup from this scripts directory
    from capture_secret_file import read_capture_secret_file

MAX_BODY_BYTES = 64 * 1024
MAX_CAPTURE_COUNT = 8
DEFAULT_TTL_SECONDS = 900
SAFE_ENUMS = {"message.received", "message.sent", "message.delivered", "message.read",
              "message.failed", "whatsapp", "inbound", "outbound", "text", "interactive"}
_logger = logging.getLogger("biconnect.api_co_id.capture")
_ignored_log_count = 0


class CaptureCapacityError(Exception):
    """The bounded diagnostic store reached its capture limit for this TTL window."""


def _phone_digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _has_allowlisted_sender(payload: Any, allowed_recipient: str) -> bool:
    """Match only phone-like metadata keys, never arbitrary message contents."""
    sender_keys = {
        "customerphone", "senderphone", "from", "fromphone", "fromnumber",
        "waid", "whatsappid", "phone", "phonenumber", "mobilenumber",
        "msisdn", "remotejid",
    }
    context_keys = {"sender", "customer", "contact", "from", "participant", "author", "source"}
    nested_sender_keys = {"id", "number", "value", "address", "jid"}
    stack = [(payload, False)]
    while stack:
        value, sender_context = stack.pop()
        if isinstance(value, dict):
            for key, child in value.items():
                normalized_key = re.sub(r"[^a-z0-9]", "", str(key).lower())
                in_sender_context = sender_context or normalized_key in context_keys
                is_sender_field = normalized_key in sender_keys or (
                    sender_context and normalized_key in nested_sender_keys
                )
                if is_sender_field and isinstance(child, (str, int)) and not isinstance(child, bool):
                    if _phone_digits(str(child)) == allowed_recipient:
                        return True
                if isinstance(child, (dict, list)):
                    stack.append((child, in_sender_context))
        elif isinstance(value, list):
            stack.extend((child, sender_context) for child in value[:100] if isinstance(child, (dict, list)))
    return False


def _allowlisted_sender_fields(payload: Any, allowed_recipient: str) -> list[str]:
    """Return matched schema field names only; never return sender values."""
    matched: set[str] = set()
    sender_keys = {"customerphone", "senderphone", "from", "fromphone", "fromnumber",
                   "waid", "whatsappid", "phone", "phonenumber", "mobilenumber",
                   "msisdn", "remotejid"}
    stack = [(payload, False)]
    while stack:
        value, sender_context = stack.pop()
        if isinstance(value, dict):
            for key, child in value.items():
                normalized_key = re.sub(r"[^a-z0-9]", "", str(key).lower())
                in_context = sender_context or normalized_key in {"sender", "customer", "contact", "from", "participant", "author", "source"}
                candidate = normalized_key in sender_keys or (sender_context and normalized_key in {"id", "number", "value", "address", "jid"})
                if candidate and isinstance(child, (str, int)) and not isinstance(child, bool):
                    if _phone_digits(str(child)) == allowed_recipient:
                        matched.add(normalized_key)
                if isinstance(child, (dict, list)):
                    stack.append((child, in_context))
        elif isinstance(value, list):
            stack.extend((child, sender_context) for child in value[:100] if isinstance(child, (dict, list)))
    return sorted(matched)


def _safe_shape(value: Any, limit: int = 40) -> list[str]:
    fields: list[str] = []
    stack = [(value, "", 0)]
    while stack and len(fields) < limit:
        node, prefix, depth = stack.pop()
        if depth > 6:
            continue
        if isinstance(node, dict):
            for key, child in node.items():
                safe_key = re.sub(r"[^A-Za-z0-9_.-]", "_", str(key))[:40] or "<key>"
                path = f"{prefix}.{safe_key}" if prefix else safe_key
                enum = child if normalized_field(path.rsplit('.', 1)[-1]) in {"event", "event_type", "channel", "direction", "message_type", "type"} and isinstance(child, str) and child in SAFE_ENUMS else None
                fields.append(f"{path}:{enum if enum is not None else type(child).__name__}")
                if isinstance(child, (dict, list)):
                    stack.append((child, path, depth + 1))
                if len(fields) >= limit:
                    break
        elif isinstance(node, list):
            for index, child in enumerate(node[:10]):
                path = f"{prefix}[{index}]"
                fields.append(f"{path}:{type(child).__name__}")
                if isinstance(child, (dict, list)):
                    stack.append((child, path, depth + 1))
    return fields


def normalized_field(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _ack_ignored(reason: str = "unsupported", payload: Any = None,
                 sender_fields: list[str] | None = None) -> JSONResponse:
    global _ignored_log_count
    if _ignored_log_count < MAX_CAPTURE_COUNT:
        _ignored_log_count += 1
        shape = ",".join(_safe_shape(payload)) if payload is not None else "unavailable"
        _logger.warning("authenticated diagnostic event ignored reason=%s sender_fields=%s shape=%s",
                        reason, ",".join(sender_fields or []), shape)
    return JSONResponse(status_code=200, content={"accepted": False, "ignored": True},
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def _schema(value: Any, strings: dict[str, str] | None = None) -> Any:
    """Return JSON-shaped data with values redacted but repeated strings mapped consistently."""
    strings = strings if strings is not None else {}
    if isinstance(value, dict):
        return {str(key)[:80]: _schema(child, strings) for key, child in value.items()}
    if isinstance(value, list):
        return [_schema(child, strings) for child in value[:20]]
    if isinstance(value, str):
        if value in SAFE_ENUMS:
            return value
        if value not in strings:
            strings[value] = f"<STRING_{len(strings) + 1}>"
        return strings[value]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return f"<{type(value).__name__.upper()}>"
    return f"<{type(value).__name__.upper()}>"


def _load_capture_settings() -> tuple[str, str, Path, int]:
    if os.getenv("BICONNECT_CAPTURE_ENABLED", "").lower() != "true":
        raise HTTPException(503, "Diagnostic capture is disabled")
    secret_file = os.getenv("BICONNECT_CAPTURE_WEBHOOK_SECRET_FILE", "")
    secret = os.getenv("BICONNECT_CAPTURE_WEBHOOK_SECRET", "")
    if secret_file:
        try:
            secret = read_capture_secret_file(secret_file)
        except (OSError, UnicodeError):
            raise HTTPException(503, "Diagnostic capture credential is unavailable") from None
    recipient = os.getenv("BICONNECT_CAPTURE_ALLOWED_RECIPIENT", "")
    storage = os.getenv("BICONNECT_CAPTURE_STORAGE_PATH", "")
    if len(secret) < 16 or not re.fullmatch(r"628[0-9]{7,12}", _phone_digits(recipient)) or not storage:
        raise HTTPException(503, "Diagnostic capture configuration is incomplete")
    try:
        ttl = int(os.getenv("BICONNECT_CAPTURE_TTL_SECONDS", str(DEFAULT_TTL_SECONDS)))
    except ValueError:
        raise HTTPException(503, "Diagnostic capture configuration is invalid") from None
    if not 60 <= ttl <= DEFAULT_TTL_SECONDS:
        raise HTTPException(503, "Diagnostic capture TTL is outside the allowed range")
    return secret, _phone_digits(recipient), Path(storage), ttl


def _persist_sanitized(path: Path, capture: dict[str, Any], ttl: int) -> None:
    parent = path.parent
    for candidate in (path, *path.parents):
        if candidate.exists() and candidate.is_symlink():
            raise OSError("capture path components must not be symlinks")
    if not parent.exists():
        parent.mkdir(parents=True, mode=0o700)
    if os.name != "nt" and stat.S_IMODE(parent.stat().st_mode) & 0o077:
        raise OSError("capture directory permissions must be private")
    now = time.time()
    entries: list[dict[str, Any]] = []
    if path.exists():
        if not path.is_file():
            raise OSError("capture store must be a regular file")
        if os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise OSError("capture store permissions must be private")
        existing = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(existing, list):
            raise OSError("capture store format is invalid")
        entries = [row for row in existing if isinstance(row, dict)
                   and isinstance(row.get("_expires"), (int, float)) and row["_expires"] > now]
    if any(row.get("capture_id") == capture.get("capture_id") for row in entries):
        return
    if len(entries) >= MAX_CAPTURE_COUNT:
        raise CaptureCapacityError()
    capture["_expires"] = now + ttl
    entries.append(capture)
    fd, temporary = tempfile.mkstemp(prefix=".capture-", suffix=".tmp", dir=parent)
    try:
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(entries, stream, ensure_ascii=True, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
            os.chmod(path, 0o600)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.post("/capture/api-co-id")
async def capture_webhook(request: Request, signature: str | None = Header(default=None, alias="X-Webhook-Signature")):
    secret, allowed_recipient, store_path, ttl = _load_capture_settings()
    body_parts = bytearray()
    try:
        async with asyncio.timeout(3):
            async for chunk in request.stream():
                if len(body_parts) + len(chunk) > MAX_BODY_BYTES:
                    raise HTTPException(413, "Webhook is too large")
                body_parts.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, "Webhook body timeout") from None
    body = bytes(body_parts)
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not signature or not re.fullmatch(r"[a-fA-F0-9]{64}", signature) or not hmac.compare_digest(expected, signature.lower()):
        raise HTTPException(403, "Invalid webhook signature")
    try:
        payload = json.loads(body)
    except (ValueError, TypeError, RecursionError):
        return _ack_ignored("invalid_json")
    if not isinstance(payload, dict):
        return _ack_ignored("root_not_object")
    event_kind = payload.get("event", payload.get("event_type"))
    if event_kind != "message.received":
        return _ack_ignored("event_mismatch", payload,
                            _allowlisted_sender_fields(payload, allowed_recipient))
    data = payload.get("data")
    if not isinstance(data, dict):
        return _ack_ignored("data_missing", payload,
                            _allowlisted_sender_fields(payload, allowed_recipient))
    channel = data.get("channel")
    direction = data.get("direction")
    if channel is not None and str(channel).casefold() != "whatsapp":
        return _ack_ignored("channel_mismatch", payload)
    if direction is not None and str(direction).casefold() not in {"inbound", "incoming"}:
        return _ack_ignored("direction_mismatch", payload)
    if not _has_allowlisted_sender(payload, allowed_recipient):
        return _ack_ignored("sender_not_allowlisted", payload,
                            _allowlisted_sender_fields(payload, allowed_recipient))

    # Hash the exact signed body for idempotent replay suppression without
    # depending on an undocumented WAMID field path or storing any raw value.
    capture_id = hashlib.sha256(body).hexdigest()[:16]
    record = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "capture_id": capture_id,
        "schema": _schema(payload),
    }
    try:
        async with asyncio.timeout(2):
            await run_in_threadpool(_persist_sanitized, store_path, record, ttl)
    except TimeoutError:
        raise HTTPException(503, "Diagnostic capture storage timed out") from None
    except CaptureCapacityError:
        raise HTTPException(429, "Diagnostic capture limit reached for this retention window") from None
    except (OSError, ValueError, TypeError):
        raise HTTPException(503, "Diagnostic capture storage unavailable") from None
    return JSONResponse(status_code=200, content={"accepted": True, "capture_id": capture_id},
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


if __name__ == "__main__":
    import uvicorn
    # The tool stays local unless a separately reviewed operator runs it in an
    # authorized, isolated test environment with a controlled ingress path.
    uvicorn.run("api_co_id_webhook_capture:app", host="127.0.0.1", port=8795,
                workers=1, access_log=False, log_level="warning")
