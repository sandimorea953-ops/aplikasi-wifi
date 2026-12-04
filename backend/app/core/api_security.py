"""Origin host-aware fail-closed API boundary and anti-spoofing ASGI middleware.

Enforces defense-in-depth directly at the FastAPI origin (127.0.0.1:8792),
independent of remote-managed Cloudflare Tunnel rules or upstream proxies:
- Rejects duplicate/malformed Host headers, override headers, and conflicting forwarded hosts.
- Canonicalizes percent-encoded/dot-segment paths before zone evaluation.
- Enforces an explicit public API allowlist on `api.biconnect.click` (blocking `/admin*`,
  `/docs*`, `/redoc*`, `/openapi.json`, `/ready`, `GET /webhooks/api-co-id*`, `/bot*`,
  `/ruijie*`, `/doku/mock*`, `/debug*`, `/metrics*`, `/internal*`, etc. with HTTP 404).
- Restricts `admin.biconnect.click` strictly to `/admin` and `/admin/*`.
- Preserves internal `/ready` and test/dev diagnostics only for non-proxied loopback traffic.
"""

from __future__ import annotations

import json
import posixpath
import re
from typing import Iterable
from urllib.parse import unquote

from starlette.types import ASGIApp, Message, Receive, Scope, Send

API_HOSTNAME = "api.biconnect.click"
ADMIN_HOSTNAME = "admin.biconnect.click"
STAGING_WEBHOOK_HOSTNAME = "staging-wa.biconnect.internal"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

_HOST_VALUE_RE = re.compile(
    r"^(?:\[[0-9a-fA-F:]+\]|[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*)(?::\d{1,5})?$"
)
_FORWARDED_HOST_PARAM_RE = re.compile(r'(?:^|[;,])\s*host\s*=\s*"?([^";,\s]+)"?', re.IGNORECASE)
_UUID_SEGMENT = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_ORDER_ITEM_RE = re.compile(rf"^/orders/{_UUID_SEGMENT}$")
_PAYMENT_QRIS_RE = re.compile(rf"^/payments/orders/{_UUID_SEGMENT}/qris$")

_FORBIDDEN_OVERRIDE_HEADERS = frozenset(
    {
        b"x-original-url",
        b"x-rewrite-url",
        b"x-forwarded-prefix",
        b"x-original-host",
        b"x-host",
    }
)
_PROXY_OR_EDGE_HEADERS = frozenset(
    {
        b"cf-connecting-ip",
        b"cf-ray",
        b"cf-visitor",
        b"cf-ipcountry",
        b"x-forwarded-for",
        b"x-real-ip",
        b"x-forwarded-host",
        b"forwarded",
    }
)

_PUBLIC_API_EXACT_ALLOWLIST: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/health"),
        ("HEAD", "/health"),
        ("GET", "/packages"),
        ("POST", "/orders"),
        ("POST", "/payments/midtrans/webhook"),
        ("POST", "/api/v1/payments/doku/notify"),
        ("POST", "/api/v1/payments/doku/snap-va/notify"),
        ("POST", "/api/v1/payments/mayar/notify"),
        ("POST", "/mayar/webhook"),
        ("POST", "/checkout/notifications"),
        ("POST", "/doku/webhook"),
        ("POST", "/doku/notify"),
        ("POST", "/doku/va/notifications"),
        ("POST", "/webhooks/api-co-id/native"),
        ("POST", "/webhooks/api-co-id"),
        ("POST", "/webhook/api-co-id/native"),
        ("GET", "/webhooks/meta"),
        ("POST", "/webhooks/meta"),
        ("POST", "/network-ai/telemetry/report"),
    }
)


def _normalize_host(raw_value: str) -> str | None:
    value = raw_value.strip().lower()
    if not value or not _HOST_VALUE_RE.fullmatch(value):
        return None
    if value.startswith("["):
        end_idx = value.find("]")
        return value[: end_idx + 1] if end_idx != -1 else None
    return value.split(":", 1)[0]


def _extract_forwarded_hosts(forwarded_values: Iterable[bytes]) -> tuple[bool, list[str]]:
    hosts: list[str] = []
    for raw_bytes in forwarded_values:
        try:
            text = raw_bytes.decode("latin-1")
        except UnicodeDecodeError:
            return False, []
        for match in _FORWARDED_HOST_PARAM_RE.finditer(text):
            normalized = _normalize_host(match.group(1))
            if normalized is None:
                return False, []
            hosts.append(normalized)
    return True, hosts


def _canonicalize_path(raw_path: str) -> tuple[bool, str, bool]:
    """Decode percent-encoding repeatedly, strip matrix params, and detect dot traversal."""
    current = raw_path
    for _ in range(3):
        if "%" not in current:
            break
        decoded = unquote(current)
        if decoded == current:
            break
        current = decoded

    if "\x00" in current or "\\" in current or "%" in current:
        return False, "/", True

    raw_segments = current.split("/")
    has_traversal = any(seg in (".", "..") or ";" in seg for seg in raw_segments if seg)
    cleaned_segments = [seg.split(";", 1)[0] for seg in raw_segments]
    rebuilt = "/" + "/".join(seg for seg in cleaned_segments if seg)
    normalized = posixpath.normpath(rebuilt)
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    return True, normalized.lower(), has_traversal


def is_public_api_allowed(method: str, canonical_path: str) -> bool:
    """Strict allowlist check for requests exposed via `api.biconnect.click`."""
    upper_method = method.upper()
    if (upper_method, canonical_path) in _PUBLIC_API_EXACT_ALLOWLIST:
        return True
    if upper_method == "GET" and _ORDER_ITEM_RE.fullmatch(canonical_path):
        return True
    if upper_method in ("GET", "POST") and _PAYMENT_QRIS_RE.fullmatch(canonical_path):
        return True
    return False


_DEFAULT_SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
)


async def _send_json_error(send: Send, status: int, detail: str, head_only: bool = False) -> None:
    payload = b"" if head_only else json.dumps({"detail": detail}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        *_DEFAULT_SECURITY_HEADERS,
        (b"content-length", str(len(payload)).encode("ascii")),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": payload})


def _with_default_security_headers(headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    present = {name.lower() for name, _ in headers}
    merged = list(headers)
    for key, value in _DEFAULT_SECURITY_HEADERS:
        if key not in present:
            merged.append((key, value))
    return merged


class OriginBoundaryMiddleware:
    """Pure ASGI middleware enforcing fail-closed host and route isolation."""

    def __init__(self, app: ASGIApp, environment: str) -> None:
        self.app = app
        self.environment = environment

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        head_only = method == "HEAD"

        header_map: dict[bytes, list[bytes]] = {}
        for name, val in scope.get("headers") or ():
            header_map.setdefault(name.lower(), []).append(val)

        # 1. Reject proxy override/path-rewrite smuggling headers unconditionally.
        if any(key in header_map for key in _FORBIDDEN_OVERRIDE_HEADERS):
            await _send_json_error(send, 403, "Untrusted proxy override header", head_only=head_only)
            return

        # 2. Enforce unambiguous, syntactically valid Host header.
        host_headers = header_map.get(b"host", [])
        if len(host_headers) != 1:
            await _send_json_error(send, 400, "Invalid Host header", head_only=head_only)
            return
        try:
            raw_host = host_headers[0].decode("ascii")
        except UnicodeDecodeError:
            await _send_json_error(send, 400, "Invalid Host header", head_only=head_only)
            return
        canonical_host = _normalize_host(raw_host)
        if canonical_host is None:
            await _send_json_error(send, 400, "Invalid Host header", head_only=head_only)
            return

        # 3. Reject conflicting X-Forwarded-Host or Forwarded host= spoofing attempts.
        if b"x-forwarded-host" in header_map:
            xfh_vals = header_map[b"x-forwarded-host"]
            if len(xfh_vals) != 1:
                await _send_json_error(send, 403, "Conflicting forwarded host header", head_only=head_only)
                return
            try:
                xfh_raw = xfh_vals[0].decode("ascii")
            except UnicodeDecodeError:
                await _send_json_error(send, 403, "Conflicting forwarded host header", head_only=head_only)
                return
            if "," in xfh_raw:
                await _send_json_error(send, 403, "Conflicting forwarded host header", head_only=head_only)
                return
            xfh_host = _normalize_host(xfh_raw)
            if xfh_host is None or xfh_host != canonical_host:
                await _send_json_error(send, 403, "Conflicting forwarded host header", head_only=head_only)
                return

        if b"forwarded" in header_map:
            ok_fwd, fwd_hosts = _extract_forwarded_hosts(header_map[b"forwarded"])
            if not ok_fwd or any(fh != canonical_host for fh in fwd_hosts):
                await _send_json_error(send, 403, "Conflicting forwarded host header", head_only=head_only)
                return

        # 4. Canonicalize both ASGI raw_path and path to defeat traversal/encoding tricks.
        raw_path_bytes = scope.get("raw_path")
        raw_path_str = raw_path_bytes.decode("latin-1") if isinstance(raw_path_bytes, (bytes, bytearray)) else scope.get("path", "/")
        ok_raw, norm_raw, trav_raw = _canonicalize_path(raw_path_str)
        ok_path, norm_path, trav_path = _canonicalize_path(scope.get("path", "/"))
        if not ok_raw or not ok_path or trav_raw or trav_path or norm_raw != norm_path:
            await _send_json_error(send, 404, "Not found", head_only=head_only)
            return

        client = scope.get("client")
        client_host = client[0] if client else ""
        has_proxy_or_edge = any(k in header_map for k in _PROXY_OR_EDGE_HEADERS)

        # 5. Prevent real TCP/Cloudflare requests from claiming TestClient virtual host.
        if canonical_host == "testserver" and (client_host != "testclient" or has_proxy_or_edge):
            await _send_json_error(send, 403, "Invalid Host header", head_only=head_only)
            return

        # 6. Classify origin boundary zone.
        if canonical_host == API_HOSTNAME:
            if not is_public_api_allowed(method, norm_path):
                await _send_json_error(send, 404, "Not found", head_only=head_only)
                return
        elif canonical_host == ADMIN_HOSTNAME:
            if norm_path != "/admin" and not norm_path.startswith("/admin/"):
                await _send_json_error(send, 404, "Not found", head_only=head_only)
                return
        elif canonical_host == STAGING_WEBHOOK_HOSTNAME and self.environment == "staging":
            if not (norm_path == "/health" or norm_path.startswith("/webhooks/staging/")):
                await _send_json_error(send, 404, "Not found", head_only=head_only)
                return
        elif self.environment in ("production", "staging"):
            is_trusted_testclient = canonical_host == "testserver" and client_host == "testclient" and not has_proxy_or_edge
            is_trusted_loopback = (
                canonical_host in _LOOPBACK_HOSTS
                and client_host in ("127.0.0.1", "::1", "testclient")
                and not has_proxy_or_edge
            )
            if not (is_trusted_testclient or is_trusted_loopback):
                await _send_json_error(send, 403, "Invalid Host header", head_only=head_only)
                return

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message = {
                    **message,
                    "headers": _with_default_security_headers(list(message.get("headers") or ())),
                }
            await send(message)

        await self.app(scope, receive, send_with_security_headers)
