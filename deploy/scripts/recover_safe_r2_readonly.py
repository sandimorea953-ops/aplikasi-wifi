"""Fetch an audited code-only Safe R2 subset over read-only SSH; never fetch data/secrets."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

RELEASE = '/opt/biconnect/releases/v2026.11.11-m11-m14-safe-r2'
FILES = [
    'backend/app/domain/customer_store.py', 'backend/app/domain/order_snapshot.py',
    'backend/app/domain/packages.py', 'backend/app/domain/voucher_inventory.py',
    'backend/app/domain/interactive_messages.py', 'backend/app/core/config.py',
    'backend/app/core/voucher_crypto.py', 'backend/app/integrations/whatsapp/channel_registry.py', 'backend/app/services/outbox_worker.py',
    'backend/app/services/reminder_service.py', 'backend/app/services/voucher_fulfillment.py',
    'backend/scripts/migrate_customer_vault_to_postgres.py', 'backend/requirements.txt',
    'deploy/nginx/biconnect-api.conf', 'deploy/nginx/biconnect-admin.conf',
    'deploy/systemd/biconnect-backend.service', 'deploy/systemd/biconnect-worker.service',
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='biconnectadmin@139.190.99.196')
    parser.add_argument('--identity', default=str(Path.home() / '.ssh/biconnect_ed25519'))
    parser.add_argument('--output', type=Path, default=Path(tempfile.gettempdir()) / 'biconnect-m151-safe-r2')
    args = parser.parse_args()
    # All remote operations are readlink, lstat, resolve and read_bytes on this allowlist.
    remote = """import base64,hashlib,json
from pathlib import Path
root=Path(RELEASE)
active=str(Path('/opt/biconnect/current').resolve())
assert active==RELEASE, 'Active release differs'
items={}
for relative in FILES:
 p=root/relative
 assert not p.is_symlink() and p.resolve().is_relative_to(root), relative
 data=p.read_bytes()
 assert len(data)<1048576, relative
 items[relative]={'sha256':hashlib.sha256(data).hexdigest(),'data':base64.b64encode(data).decode()}
assert str(Path('/opt/biconnect/current').resolve())==active
print(json.dumps({'active':active,'files':items}))
"""
    remote = 'RELEASE=' + repr(RELEASE) + '\nFILES=' + repr(FILES) + '\n' + remote
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                             '-o', 'ConnectTimeout=10', '-i', args.identity, args.host,
                             'sudo -n python3 -'], input=remote, text=True,
                            capture_output=True, timeout=60, check=True)
    payload = json.loads(result.stdout)
    assert set(payload['files']) == set(FILES)
    args.output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for relative, item in payload['files'].items():
        data = base64.b64decode(item['data'], validate=True)
        assert hashlib.sha256(data).hexdigest() == item['sha256']
        target = args.output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        hashes[relative] = item['sha256']
    provenance = {'release': RELEASE, 'active': payload['active'], 'host': args.host,
                  'retrieved_utc': datetime.now(timezone.utc).isoformat(),
                  'method': 'SSH strict host key; sudo read-only allowlist; SHA256 of received bytes',
                  'excluded': ['environment', '.private', 'database', 'customer data', 'logs', 'keys'],
                  'sha256': hashes}
    (args.output / 'provenance.json').write_text(json.dumps(provenance, indent=2) + '\n')
    print(json.dumps({'snapshot': str(args.output), 'provenance': provenance}, indent=2))


if __name__ == '__main__':
    main()
