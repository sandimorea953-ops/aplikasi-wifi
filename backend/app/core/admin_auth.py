"""Dedicated admin Basic Auth. Passwords and Authorization headers are never logged."""
import base64
import hashlib
import hmac
import secrets
from threading import Lock
import time

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials

ITERATIONS = 600_000
basic = HTTPBasic(auto_error=False)


def hash_admin_password(password: str) -> str:
    if not 12 <= len(password) <= 128 or any(not 33 <= ord(char) <= 126 for char in password):
        raise ValueError("Use 12 to 128 printable ASCII characters without spaces")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_admin_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt, expected = encoded.split("$")
        count = int(iterations)
        if algorithm != "pbkdf2_sha256" or not ITERATIONS <= count <= 2_000_000 or len(password) > 128:
            return False
        raw_salt = base64.b64decode(salt, validate=True)
        raw_expected = base64.b64decode(expected, validate=True)
        if len(raw_salt) != 16 or len(raw_expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), raw_salt, count)
        return hmac.compare_digest(actual, raw_expected)
    except (ValueError, TypeError):
        return False


class AdminAuthLimiter:
    def __init__(self):
        self.failures = {}
        self.lock = Lock()

    def blocked(self, address):
        with self.lock:
            timestamp, count = self.failures.get(address, (0, 0))
            return time.monotonic() - timestamp < 60 and count >= 5

    def record(self, address, success):
        with self.lock:
            if success:
                self.failures.pop(address, None)
                return
            timestamp, count = self.failures.get(address, (0, 0))
            if time.monotonic() - timestamp >= 60:
                timestamp, count = time.monotonic(), 0
            if len(self.failures) >= 4096:
                self.failures.pop(next(iter(self.failures)))
            self.failures[address] = timestamp, count + 1


def require_admin(request: Request, credentials: HTTPBasicCredentials | None = Depends(basic)):
    config = request.app.state.settings
    if not config.admin_enabled or not config.admin_username or config.admin_password_hash is None:
        raise HTTPException(503, "Admin access is not configured")
    if config.environment in ("production", "staging") and request.url.scheme != "https":
        raise HTTPException(403, "HTTPS is required for admin access")
    if config.environment == "development" and request.client and request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "Development admin access is loopback only")
    address = request.client.host if request.client else "unknown"
    limiter = request.app.state.admin_auth_limiter
    if limiter.blocked(address):
        raise HTTPException(429, "Too many authentication attempts", headers={"Retry-After": "60"})
    valid = False
    if credentials is not None:
        password_valid = verify_admin_password(credentials.password, config.admin_password_hash.get_secret_value())
        valid = hmac.compare_digest(credentials.username.encode(), config.admin_username.encode()) and password_valid
    limiter.record(address, valid)
    if not valid:
        raise HTTPException(401, "Invalid admin credentials")
    return "administrator"
