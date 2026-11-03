"""Individual server-side sessions/RBAC foundation. Offline enrollment only."""
from contextlib import contextmanager
from datetime import timedelta
import hashlib
import secrets
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import text
from .admin_auth import hash_admin_password, verify_admin_password
from app.integrations.ruijie_open_api.offline_gate import GateDenied, smoke_plan
from app.integrations.ruijie_open_api.shared_offline import fingerprint


def digest(token):
    if type(token) is not SecretStr:raise GateDenied()
    return hashlib.sha256(token.get_secret_value().encode()).hexdigest()


class IndividualIdentity:
    """No user creation/role-grant API or default accounts. No LIVE issuer."""
    def __init__(self, config, engine):
        if config.environment != 'test' or config.ruijie_open_api_transport_mode != 'MOCK' or engine.dialect.name != 'postgresql':
            raise GateDenied()
        self.engine = engine
        self._dummy = hash_admin_password(secrets.token_urlsafe(32))

    @contextmanager
    def transaction(self, action=None):
        try:
            with self.engine.begin() as c:yield c
        except Exception:
            if action:
                try:
                    with self.engine.begin() as denial:
                        self.audit(denial, None, action, 'DENY')
                except Exception:
                    pass  # unavailable audit cannot be logged to itself; execution stays denied
            raise GateDenied() from None

    def audit(self, c, subject, action, outcome='ALLOW', reference=None):
        c.execute(text('INSERT INTO ruijie_identity_audit(subject,action,outcome,reference) VALUES (:s,:a,:o,:r)'),
            dict(s=subject, a=action, o=outcome, r=str(reference) if reference else None))

    def login(self, username, password):
        with self.transaction('LOGIN') as c:
            row = c.execute(text('SELECT * FROM ruijie_individuals WHERE username=:u FOR UPDATE'), {'u': username}).mappings().first()
            valid = type(password) is SecretStr and verify_admin_password(password.get_secret_value(), row['password_hash'] if row else self._dummy)
            if not valid or not row or not row['active'] or not row['test_only']:
                self.audit(c, None, 'LOGIN', 'DENY')
                session = None
            else:
                session = SecretStr(secrets.token_urlsafe(48))
                c.execute(text('INSERT INTO ruijie_identity_sessions(digest,subject,expires_at,auth_epoch) VALUES (:d,:s,clock_timestamp()+interval \'10 minutes\',:e)'),
                    dict(d=digest(session), s=row['id'], e=row['auth_epoch']))
                self.audit(c, row['id'], 'LOGIN')
        if session is None:raise GateDenied()
        return session

    def _authenticate_digest(self, c, key, role=None):
        # Fresh server data every time; never trust caller-provided role/principal.
        row = c.execute(text('''SELECT u.*,s.digest AS session_digest FROM ruijie_identity_sessions s
            JOIN ruijie_individuals u ON u.id=s.subject WHERE s.digest=:d AND NOT s.revoked
            AND s.expires_at>clock_timestamp() AND s.auth_epoch=u.auth_epoch AND u.active AND u.test_only
            FOR SHARE OF s,u'''), {'d': key}).mappings().first()
        if row is None or (role and row['role'] != role):raise GateDenied()
        return row

    def whoami(self, session):
        with self.transaction() as c:
            row = self._authenticate_digest(c, digest(session))
            return {k: row[k] for k in ('id','role','tenant','network')}

    def logout(self, session):
        with self.transaction('LOGOUT') as c:
            row = self._authenticate_digest(c, digest(session))
            c.execute(text('UPDATE ruijie_identity_sessions SET revoked=true WHERE digest=:d'), {'d': digest(session)})
            self.audit(c, row['id'], 'LOGOUT')

    def _scope(self, row, plan):
        if plan != smoke_plan() or row['tenant'] != plan.tenant or row['network'] != plan.network:raise GateDenied()

    def request(self, session, plan):
        with self.transaction('REQUEST') as c:
            row = self._authenticate_digest(c, digest(session), 'operator')
            self._scope(row, plan)
            key = str(uuid4())
            c.execute(text('INSERT INTO ruijie_identity_approvals(id,request_session,plan_hash,expires_at) VALUES (:i,:d,:h,clock_timestamp()+interval \'5 minutes\')'),
                dict(i=key, d=digest(session), h=fingerprint(plan)))
            self.audit(c, row['id'], 'REQUEST', reference=key)
            return key

    def approve(self, session, approval, plan):
        with self.transaction('APPROVE') as c:
            request = c.execute(text('SELECT * FROM ruijie_identity_approvals WHERE id=:i AND expires_at>clock_timestamp() FOR UPDATE'), {'i': str(approval)}).mappings().first()
            actor = self._authenticate_digest(c, digest(session), 'approver')
            self._scope(actor, plan)
            if request is None or request['approve_session'] is not None or request['consumed'] or request['plan_hash'] != fingerprint(plan):raise GateDenied()
            requester = self._authenticate_digest(c, request['request_session'], 'operator')
            self._scope(requester, plan)
            if actor['id'] == requester['id']:raise GateDenied()
            c.execute(text('UPDATE ruijie_identity_approvals SET approve_session=:d WHERE id=:i'), dict(d=digest(session), i=str(approval)))
            self.audit(c, actor['id'], 'APPROVE', reference=approval)

    def revoke_identity(self, session, subject):
        with self.transaction('REVOKE') as c:
            actor = self._authenticate_digest(c, digest(session), 'approver')
            target = c.execute(text('SELECT * FROM ruijie_individuals WHERE id=:i FOR UPDATE'), {'i': str(subject)}).mappings().first()
            if not target or actor['id'] == target['id'] or (actor['tenant'],actor['network']) != (target['tenant'],target['network']):raise GateDenied()
            c.execute(text('UPDATE ruijie_individuals SET active=false,auth_epoch=auth_epoch+1 WHERE id=:i'), {'i': str(subject)})
            self.audit(c, actor['id'], 'REVOKE', reference=subject)

    def context(self, approval, executor_session):
        return IdentityExecution(self, str(approval), executor_session)


class IdentityExecution:
    def __init__(self, identity, approval, session):
        self.identity, self.approval, self.session = identity, approval, session

    def _check(self, c, plan, consume):
        row = c.execute(text('SELECT * FROM ruijie_identity_approvals WHERE id=:i AND expires_at>clock_timestamp() FOR UPDATE'), {'i': self.approval}).mappings().first()
        if row is None or row['plan_hash'] != fingerprint(plan) or row['approve_session'] is None:raise GateDenied()
        executor = self.identity._authenticate_digest(c, digest(self.session), 'executor')
        requester = self.identity._authenticate_digest(c, row['request_session'], 'operator')
        approver = self.identity._authenticate_digest(c, row['approve_session'], 'approver')
        if len({executor['id'],requester['id'],approver['id']}) != 3:raise GateDenied()
        for principal in (executor,requester,approver):self.identity._scope(principal, plan)
        if consume:
            if row['consumed']:raise GateDenied()
            c.execute(text('UPDATE ruijie_identity_approvals SET consumed=true,executor=:e WHERE id=:i'), {'e': executor['id'], 'i': self.approval})
            self.identity.audit(c, executor['id'], 'CONSUME', reference=self.approval)
        elif not row['consumed'] or row['executor'] != executor['id']:raise GateDenied()

    def consume(self, plan, correlation):
        with self.identity.transaction('CONSUME') as c:self._check(c, plan, True)

    def check(self, plan):
        with self.identity.transaction('CONSUME') as c:self._check(c, plan, False)
