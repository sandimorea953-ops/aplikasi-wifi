"""Server-authenticated read principal; existing Basic Auth cannot approve LIVE."""
from dataclasses import dataclass
from fastapi import Depends, HTTPException
from .admin_auth import require_admin


@dataclass(frozen=True)
class AdminPrincipal:
    subject: str
    issuer: str
    permissions: frozenset[str]
    individual_identity_verified: bool


def authenticated_admin_principal(authenticated=Depends(require_admin)):
    if authenticated != 'administrator':
        raise HTTPException(403, 'Validated server identity required')
    return AdminPrincipal('legacy-shared-admin', 'server-basic-auth', frozenset({'admin:read'}), False)


def require_ruijie_approver(principal):
    # No trusted individual identity provider / role-assignment authority is wired.
    # Do not accept a claimed permission, header, subject or client-created principal.
    raise HTTPException(403, 'Ruijie approval identity integration is BLOCKED')
