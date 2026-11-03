"""Session-only adapter. No reset, provision, gateway client or network dependency."""
from dataclasses import dataclass, replace
from datetime import datetime

class RecoveryProductionDisabled(RuntimeError):pass

@dataclass(frozen=True)
class SessionSnapshot:
    voucher_id: str
    account_id: str
    entitlement_order_id: str
    package_code: str
    quota_total_bytes: int
    quota_used_bytes: int
    activated_at: datetime
    expires_at: datetime
    voucher_status: str
    session_id: str
    device_mac: str
    bound_mac: str | None
    online: bool
    traffic_state: str
    last_traffic_at: datetime | None
    identity_confirmed: bool
    revision: int

    @property
    def protected(self):
        return (self.voucher_id,self.account_id,self.entitlement_order_id,self.package_code,
            self.quota_total_bytes,self.quota_used_bytes,self.activated_at,self.expires_at,self.voucher_status,
            self.session_id,self.device_mac,self.traffic_state,self.last_traffic_at,self.identity_confirmed)

class SessionRecoveryMock:
    def read_session(self, state):
        return SessionSnapshot(**{name: (str(getattr(state,name)) if name in ('voucher_id','account_id','entitlement_order_id') else getattr(state,name)) for name in SessionSnapshot.__dataclass_fields__})
    def kick_offline(self, snapshot):
        return replace(snapshot,online=False,revision=snapshot.revision+1)
    def unbind_mac(self, snapshot):
        return replace(snapshot,bound_mac=None,revision=snapshot.revision+1)

class SessionRecoveryProductionDisabled:
    def read_session(self,*args,**kwargs):
        raise RecoveryProductionDisabled('Official EG310GH-P-E session API/permissions and accounting invariants are unverified')
    kick_offline=read_session
    unbind_mac=read_session
