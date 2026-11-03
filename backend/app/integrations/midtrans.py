"""Midtrans Core API QRIS, exclusively Sandbox. No production URL override.

References: https://docs.midtrans.com/reference/qris and
https://docs.midtrans.com/reference/get-transaction-status
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import re
import time
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

SANDBOX_URL = "https://api.sandbox.midtrans.com"


class MidtransUnavailable(Exception):
    """Safe to retry later with the SAME merchant order ID."""


class MidtransNotFound(Exception):
    pass


def rupiah(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,12}(?:\.0{1,2})?", value):
        raise ValueError("Invalid integer IDR amount")
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount <= 0:
            raise ValueError("Invalid IDR amount")
        return int(amount)
    except InvalidOperation:
        raise ValueError("Invalid IDR amount") from None


def safe_qr_url(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.netloc == "api.sandbox.midtrans.com"
                and not url.query and not url.fragment
                and re.fullmatch(r"/v[24]/qris/[A-Za-z0-9_-]{1,128}/qr-code", url.path)):
            return value
    except ValueError:
        pass
    raise MidtransUnavailable()


@dataclass(frozen=True)
class Transaction:
    merchant_order_id: str
    transaction_id: str
    amount_idr: int
    status: str
    status_code: str
    fraud_status: str | None = None
    qr_code_url: str | None = None


class MidtransGateway(Protocol):
    def status(self, merchant_order_id: str) -> Transaction: ...
    def charge(self, merchant_order_id: str, amount_idr: int) -> Transaction: ...


def valid_signature(order_id: str, status_code: str, gross_amount: str,
                    signature: str, key: SecretStr) -> bool:
    expected = hashlib.sha512((order_id + status_code + gross_amount + key.get_secret_value()).encode()).hexdigest()
    return bool(re.fullmatch(r"[a-f0-9]{128}", signature)) and hmac.compare_digest(expected, signature)


class SandboxMidtrans:
    def __init__(self, key: SecretStr, timeout: float = 5,
                 transport: httpx.BaseTransport | None = None):
        if not key.get_secret_value().startswith("SB-Mid-server-"):
            raise MidtransUnavailable()
        self._key = key
        self._timeout = timeout
        self._transport = transport

    def _request(self, method: str, path: str, payload=None) -> dict:
        # Redirects/environment proxies are disabled: never forward Basic Auth elsewhere.
        try:
            with httpx.Client(base_url=SANDBOX_URL, timeout=self._timeout,
                              auth=httpx.BasicAuth(self._key.get_secret_value(), ""),
                              transport=self._transport, follow_redirects=False, trust_env=False) as client:
                response = client.request(method, path, json=payload,
                                          headers={"Accept": "application/json"})
            if len(response.content) > 65536:
                raise MidtransUnavailable()
            data = response.json()
            if not isinstance(data, dict):
                raise MidtransUnavailable()
            code = str(data.get("status_code", ""))
            if method == "GET" and (response.status_code == 404 or code == "404"):
                raise MidtransNotFound()
            if response.status_code not in (200, 201) or code not in ("200", "201", "202"):
                raise MidtransUnavailable()
            return data
        except (httpx.HTTPError, ValueError, TypeError):
            # Do not log HTTP exceptions, headers, upstream bodies or key values.
            raise MidtransUnavailable() from None

    def status(self, merchant_order_id: str) -> Transaction:
        self._identifier(merchant_order_id)
        for attempt in range(3):
            try:
                return self._parse(self._request("GET", f"/v2/{merchant_order_id}/status"))
            except MidtransUnavailable:
                if attempt == 2:
                    raise
                time.sleep(0.05 * (2 ** attempt))
        raise MidtransUnavailable()

    def charge(self, merchant_order_id: str, amount_idr: int) -> Transaction:
        self._identifier(merchant_order_id)
        payload = {"payment_type": "qris",
                   "transaction_details": {"order_id": merchant_order_id, "gross_amount": amount_idr},
                   "qris": {"acquirer": "gopay"}}
        try:
            return self._parse(self._request("POST", "/v2/charge", payload))
        except MidtransUnavailable:
            # Timeout, duplicate 406 or error: reconcile first. Never blindly retry POST.
            try:
                return self.status(merchant_order_id)
            except MidtransNotFound:
                raise MidtransUnavailable() from None

    @staticmethod
    def _identifier(value: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise MidtransUnavailable()

    @staticmethod
    def _parse(data: dict) -> Transaction:
        try:
            if data["currency"] != "IDR" or data["payment_type"] != "qris":
                raise ValueError()
            order_id = data["order_id"]
            tx_id = data["transaction_id"]
            SandboxMidtrans._identifier(order_id)
            if not isinstance(tx_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", tx_id):
                raise ValueError()
            status = data["transaction_status"]
            if status not in {"pending", "settlement", "expire", "cancel", "deny", "failure", "capture"}:
                raise ValueError()
            qr_url = None
            for action in data.get("actions", []):
                if action.get("name") == "generate-qr-code" and action.get("method") == "GET":
                    qr_url = safe_qr_url(action["url"])
            if qr_url is None and status == "pending":
                # Documented QRIS v2 action URL, useful when GET Status omits actions.
                qr_url = f"{SANDBOX_URL}/v2/qris/{tx_id}/qr-code"
            return Transaction(order_id, tx_id, rupiah(data["gross_amount"]), status,
                               str(data["status_code"]), data.get("fraud_status"), qr_url)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise MidtransUnavailable() from None
