#!/usr/bin/env python3
"""Synthetic-only end-to-end check for the local Nginx to capture proxy."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

SECRET_FILE = Path("/etc/biconnect/api-co-id-capture.secret")
UNIT_FILE = Path("/etc/systemd/system/biconnect-api-co-id-capture.service")
CAPTURE_FILE = Path("/run/biconnect-api-co-id-capture/captures.json")
BASE = "http://127.0.0.1:8794/webhooks/api-co-id/capture"
HOST = "api.biconnect.click"


def request(method: str, body: bytes = b"", signature: str | None = None) -> tuple[int, bytes]:
    headers = {"Host": HOST, "Content-Type": "application/json"}
    if signature is not None:
        headers["X-Webhook-Signature"] = signature
    req = urllib.request.Request(BASE, data=body if method == "POST" else None,
                                headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read(2048)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(2048)


def main() -> int:
    secret = SECRET_FILE.read_bytes()
    unit = UNIT_FILE.read_text(encoding="utf-8")
    allowed = next(line.split("=", 1)[1] for line in unit.splitlines()
                   if line.startswith("Environment=BICONNECT_CAPTURE_ALLOWED_RECIPIENT="))
    body = json.dumps({
        "event": "message.received",
        "timestamp": "synthetic-ingress-check",
        "data": {
            "message_id": "synthetic-ingress-check-id",
            "customer_id": "synthetic-customer",
            "customer_phone": allowed,
            "channel": "whatsapp",
            "direction": "inbound",
            "message_type": "text",
            "content": "synthetic-only-ingress-check",
        },
    }, separators=(",", ":")).encode()
    signature = hmac.new(secret, body, hashlib.sha256).hexdigest()
    unauthorized = json.loads(body)
    unauthorized["data"]["customer_phone"] = "6280000000000"
    unauthorized_body = json.dumps(unauthorized, separators=(",", ":")).encode()
    unauthorized_signature = hmac.new(secret, unauthorized_body, hashlib.sha256).hexdigest()

    get_status, _ = request("GET")
    bad_hmac_status, _ = request("POST", body, "0" * 64)
    allowlist_status, allowlist_body = request("POST", unauthorized_body, unauthorized_signature)
    accepted_status, accepted_body = request("POST", body, signature)
    data = CAPTURE_FILE.read_bytes() if CAPTURE_FILE.exists() else b""
    sanitized = all(value not in data for value in (
        allowed.encode(), b"synthetic-customer", b"synthetic-only-ingress-check",
        b"synthetic-ingress-check-id",
    ))
    accepted = accepted_status == 200 and json.loads(accepted_body).get("accepted") is True
    print(f"GET_POST_ONLY={get_status == 404}")
    print(f"BAD_HMAC_REJECTED={bad_hmac_status == 403}")
    try:
        ignored = json.loads(allowlist_body)
    except Exception:
        ignored = {}
    print(f"SIGNED_UNAUTHORIZED_IGNORED={allowlist_status == 200 and ignored == {'accepted': False, 'ignored': True}}")
    print(f"SIGNED_ALLOWLISTED_ACK={accepted}")
    print(f"SIGNED_ALLOWLISTED_HTTP={accepted_status}")
    print(f"CAPTURE_FILE_PRESENT={CAPTURE_FILE.exists()}")
    print(f"CAPTURE_SANITIZED={sanitized}")
    return 0 if (get_status == 404 and bad_hmac_status == 403 and allowlist_status == 200
                 and ignored == {"accepted": False, "ignored": True}
                 and accepted and sanitized) else 1


if __name__ == "__main__":
    raise SystemExit(main())
