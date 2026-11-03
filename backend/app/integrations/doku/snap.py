"""SNAP QRIS boundary, deliberately separate from Checkout and simulator.

Only the documented OUTGOING B2B request signing primitive is implemented.
SNAP token exchange, QRIS notifications and transport require merchant approval.
"""
import base64
import hashlib
import hmac
import json

from pydantic import SecretStr

from app.integrations.doku.checkout import DokuNotReady

SANDBOX_URL = "https://api-sandbox.doku.com"
GENERATE_PATH = "/snap-adapter/b2b/v1.0/qr/qr-mpm-generate"
QUERY_PATH = "/snap-adapter/b2b/v1.0/qr/qr-mpm-query"


def snap_request_signature(method: str, target: str, access_token: SecretStr,
                           body: dict, timestamp: str, client_secret: SecretStr) -> str:
    """Not a notification verifier. Token is included only for this B2B variant."""
    compact = json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    digest = hashlib.sha256(compact).hexdigest()
    canonical = f"{method.upper()}:{target}:{access_token.get_secret_value()}:{digest}:{timestamp}"
    return base64.b64encode(hmac.new(client_secret.get_secret_value().encode(), canonical.encode(), hashlib.sha512).digest()).decode()


class SnapQrisSandboxClient:
    def __init__(self, settings):
        self.settings = settings

    def create_intent(self, *args, **kwargs):
        config = self.settings
        if not (config.doku_snap_access_confirmed and config.doku_snap_client_id
                and config.doku_snap_client_secret and config.doku_snap_private_key
                and config.doku_snap_merchant_id):
            raise DokuNotReady("SNAP access, merchant mapping and key exchange must be confirmed")
        raise DokuNotReady("SNAP token exchange, transport and notifications are not activated")
