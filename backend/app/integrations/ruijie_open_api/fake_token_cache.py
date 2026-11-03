"""Encrypted fake-token cache contract. Not connected to vendor/token manager."""
from dataclasses import dataclass
import secrets
from uuid import UUID

from cryptography.fernet import Fernet
from pydantic import SecretStr
from sqlalchemy import text
from .offline_gate import GateDenied
from .shared_offline import SCOPE


@dataclass(frozen=True, repr=False)
class FakeAccessToken:
    value: SecretStr

    @classmethod
    def generate(cls):
        return cls(SecretStr('SIMULATION_' + secrets.token_urlsafe(32)))


class FakeSharedTokenCache:
    """Uses existing fenced lease, atomic encrypted publication and DB expiry.

    Key must be supplied securely by a test owner. No default/env key or plaintext
    DB token. Real token type/production configuration is deliberately unsupported.
    """
    def __init__(self, coordinator, encryption_key):
        if type(encryption_key) is not SecretStr:raise GateDenied()
        try:self._cipher = Fernet(encryption_key.get_secret_value().encode())
        except Exception:raise GateDenied() from None
        self.coordinator = coordinator

    def publish(self, permit, owner, fence, token):
        if type(owner) is not UUID or type(fence) is not int or type(token) is not FakeAccessToken:
            raise GateDenied()
        if not token.value.get_secret_value().startswith('SIMULATION_'):raise GateDenied()
        try:
            encrypted = self._cipher.encrypt(token.value.get_secret_value().encode()).decode()
            with self.coordinator.engine.begin() as c:
                self.coordinator._permit(c, permit, permit.plan)
                expiry = c.scalar(text('''UPDATE ruijie_offline_refresh_lease SET owner=NULL,
                    mock_generation=mock_generation+1,lease_until=clock_timestamp(),
                    cache_until=clock_timestamp()+interval '60 seconds'
                    WHERE scope=:s AND owner=:o AND fence=:f AND lease_until>clock_timestamp()
                    RETURNING cache_until'''), dict(s=SCOPE, o=str(owner), f=fence))
                if expiry is None:raise GateDenied()
                c.execute(text('''INSERT INTO ruijie_offline_token_cache(scope,ciphertext,fence,expires_at)
                    VALUES (:s,:c,:f,:e) ON CONFLICT(scope) DO UPDATE
                    SET ciphertext=excluded.ciphertext,fence=excluded.fence,expires_at=excluded.expires_at'''),
                    dict(s=SCOPE, c=encrypted, f=fence, e=expiry))
                self.coordinator._audit(c, permit.permit_id, 'ATTEMPT', correlation=owner)
        except Exception:raise GateDenied() from None

    def get(self, permit):
        try:
            with self.coordinator.engine.begin() as c:
                record, now = self.coordinator._permit(c, permit, permit.plan)
                if not record['consumed']:raise GateDenied()
                row = c.execute(text('SELECT ciphertext FROM ruijie_offline_token_cache WHERE scope=:s AND expires_at>clock_timestamp()'), {'s': SCOPE}).mappings().first()
                if row is None:return None
                plain = self._cipher.decrypt(row['ciphertext'].encode()).decode()
                if not plain.startswith('SIMULATION_'):raise GateDenied()
                return FakeAccessToken(SecretStr(plain))
        except Exception:raise GateDenied() from None
