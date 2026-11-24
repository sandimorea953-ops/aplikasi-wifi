"""Host-local cross-provider exclusion. Does not grant permission to send messages.

Not a multi-host deployment lock: production remains blocked pending shared storage.
"""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import sqlite3
import time
import uuid


REGISTRY = Path(__file__).resolve().parents[4] / '.private' / 'whatsapp-transports.sqlite'


@contextmanager
def sender_lease(sender, path=REGISTRY, *, exclusive_host=False, provider='META_CLOUD'):
    if provider not in ('META_CLOUD', 'API_CO_ID'):
        raise RuntimeError('UNSUPPORTED_PROVIDER')
    if not isinstance(sender, str) or not sender.isdigit() or not 8 <= len(sender) <= 15:
        raise RuntimeError('SENDER_IDENTITY_REQUIRED')
    owner = uuid.uuid4().hex
    # Initial real pilot permits ONE active transport on this host. This stricter
    # guard also prevents a misconfigured phone-number/phone-ID mapping bypass.
    resource = 'BICONNECT_REAL_TRANSPORT' if exclusive_host else sender
    digest = hashlib.sha256(resource.encode()).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=3)
    try:
        if path.exists():
            try:
                os.chmod(path, 0o660)
            except OSError:
                pass
        db.execute('CREATE TABLE IF NOT EXISTS sender_leases(sender TEXT PRIMARY KEY,provider TEXT NOT NULL,owner TEXT NOT NULL,expires REAL NOT NULL)')
        at = time.time()
        db.execute("INSERT INTO sender_leases VALUES(?,?,?,?) ON CONFLICT(sender) DO UPDATE SET provider=excluded.provider,owner=excluded.owner,expires=excluded.expires WHERE sender_leases.expires<=?", (digest, provider, owner, at + (120 if exclusive_host else 30), at))
        db.commit()
        if not db.execute('SELECT 1 FROM sender_leases WHERE sender=? AND owner=? AND expires>?', (digest, owner, at)).fetchone():
            raise RuntimeError('SENDER_ALREADY_ACTIVE')
        yield
    finally:
        db.execute('DELETE FROM sender_leases WHERE sender=? AND owner=?', (digest, owner))
        db.commit(); db.close()
