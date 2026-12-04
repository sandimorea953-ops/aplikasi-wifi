"""Build/verify an atomic code-only M17.1 archive from the local runtime import closure."""
import ast
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def resolve(module):
    if module.startswith('app.') or module == 'app':
        base = ROOT / 'backend' / module.replace('.', '/')
    elif module.startswith('local_agent'):
        base = ROOT / module.replace('.', '/')
    else:
        return None
    for candidate in (base.with_suffix('.py'), base / '__init__.py'):
        if candidate.is_file():
            return candidate


def runtime_files():
    selected = {}
    pending = [
        'app.main',
        'app.services.outbox_worker',
        'app.domain.voucher_lifecycle',
        'app.services.smart_fup',
        'app.domain.voucher_inventory',
        'app.services.voucher_fulfillment',
    ]
    visited = set()
    while pending:
        module = pending.pop()
        if module in visited:
            continue
        visited.add(module)
        source = resolve(module)
        if source is None:
            continue
        selected[source.relative_to(ROOT).as_posix()] = 'runtime static import closure'
        parent = module.rpartition('.')[0]
        if parent:
            pending.append(parent)
        package = module if source.name == '__init__.py' else parent
        for node in ast.walk(ast.parse(source.read_text(encoding='utf-8-sig'))):
            if isinstance(node, ast.Import):
                pending.extend(item.name for item in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported = node.module or ''
                if node.level:
                    imported = importlib.util.resolve_name('.' * node.level + imported, package)
                pending.append(imported)
                pending.extend(imported + '.' + item.name for item in node.names if item.name != '*')
    explicit = [
        'backend/requirements.txt',
        'backend/scripts/run_biconnect_worker.py',
        'backend/scripts/inventory_cli.py',
        'deploy/scripts/deploy_release.sh',
        'deploy/scripts/rollback.sh',
        'deploy/scripts/release_common.sh',
        'deploy/scripts/healthcheck.sh',
        'deploy/scripts/verify_runtime_dependencies.py',
        'deploy/scripts/verify_release_manifest.py',
        'backend/scripts/migrate_customer_vault_to_postgres.py',
        'deploy/scripts/backup_sqlite.sh',
        'deploy/scripts/verify_restore_sqlite.sh',
        'deploy/systemd/biconnect-backend.service',
        'deploy/systemd/biconnect-worker.service',
        'deploy/nginx/biconnect-api.conf',
        'deploy/nginx/biconnect-admin.conf',
        'deploy/logrotate/biconnect',
        'backend/alembic.ini',
        'backend/meta_alembic.ini',
    ]
    for relative in explicit:
        selected[relative] = 'reviewed deployment/runtime support allowlist'
    for folder in ('backend/alembic', 'backend/meta_alembic'):
        for file in (ROOT / folder).rglob('*'):
            if file.is_file() and file.suffix in ('.py', '.mako'):
                selected[file.relative_to(ROOT).as_posix()] = 'existing application schema support'
    for file in (ROOT / 'admin-dashboard/dist').rglob('*'):
        if file.is_file():
            assert file.suffix in ('.html', '.js', '.css', '.svg', '.woff', '.woff2', '.json', '.png', '.ico'), file
            selected[file.relative_to(ROOT).as_posix()] = 'locally rebuilt admin static asset'
    assert 'admin-dashboard/dist/index.html' in selected
    return selected


def safe_bytes(relative):
    name = PurePosixPath(relative)
    assert not name.is_absolute() and '..' not in name.parts
    assert not any(part.startswith('.env') or part in ('.private', '.git', 'node_modules', '__pycache__') for part in name.parts)
    file = ROOT / relative
    assert file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(ROOT.resolve())
    data = file.read_bytes()
    if file.suffix in ('.py', '.sh', '.conf', '.service', '.ini', '.mako', '.txt', '.html', '.js', '.css', '.svg') or relative == 'deploy/logrotate/biconnect':
        data = data.replace(b'\r\n', b'\n')
    assert not re.search(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----\r?\n[A-Za-z0-9+/=]{32}', data), relative
    assert not re.search(rb'eyJ[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{24,}', data), relative
    return data


def main():
    reasons = runtime_files()
    contents = {name: safe_bytes(name) for name in sorted(reasons)}
    digest = hashlib.sha256(b''.join(name.encode() + hashlib.sha256(data).digest() for name, data in contents.items())).hexdigest()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    release_date = datetime.now(timezone.utc).strftime('%Y.%m.%d')
    tag = f'v{release_date}-m17.1-{stamp}-{digest[:10]}'
    output = ROOT / 'backend/test-output/releases' / tag
    output.mkdir(parents=True, exist_ok=False)
    tracked = set(subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0'))
    from verify_safe_r2_sqlite import verify_snapshot
    provenance = verify_snapshot(Path(tempfile.gettempdir()) / 'biconnect-m151-safe-r2-verified')
    manifest = {
        'release_tag': tag,
        'source_sha256': digest,
        'safe_r2_provenance': provenance,
        'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        'workspace_dirty': True,
        'text_normalization': 'LF',
        'production_deployment': 'NOT_PERFORMED',
        'required_safety_flags': {
            'BICONNECT_STOP_SALE_ENABLED': 'true',
            'BICONNECT_API_CO_ID_MODE': 'MOCK',
            'BICONNECT_RUIJIE_MODE': 'mock',
        },
        'files': {
            name: {
                'sha256': hashlib.sha256(data).hexdigest(),
                'bytes': len(data),
                'tracked': name in tracked,
                'reason': reasons[name],
            }
            for name, data in contents.items()
        },
    }
    encoded = (json.dumps(manifest, indent=2) + '\n').encode()
    archive = output / (tag + '.tar.gz')
    # Freeze and compare every input before publication; no staging source symlinks.
    assert all(safe_bytes(name) == data for name, data in contents.items())
    with archive.open('xb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as zipped, tarfile.open(fileobj=zipped, mode='w') as tar:
        for name, data in {**contents, 'MANIFEST.json': encoded}.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith('.sh') else 0o644
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        assert len({m.name for m in members}) == len(members)
        assert set(m.name for m in members) == set(contents) | {'MANIFEST.json'}
        for member in members:
            path = PurePosixPath(member.name)
            assert member.isfile() and not path.is_absolute() and '..' not in path.parts
            data = tar.extractfile(member).read()
            assert data == (encoded if member.name == 'MANIFEST.json' else contents[member.name])
        with tempfile.TemporaryDirectory(prefix='biconnect-release-smoke-') as directory:
            tar.extractall(directory, filter='data')
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith('BICONNECT_')}
            site_pkgs = str(ROOT / 'backend' / '.venv' / 'Lib' / 'site-packages')
            pp = os.pathsep.join([str(Path(directory) / 'backend'), site_pkgs]) if os.path.isdir(site_pkgs) else str(Path(directory) / 'backend')
            env.update(PYTHONPATH=pp, BICONNECT_ENVIRONMENT='test',
                       BICONNECT_VAULT_DB_PATH=str(Path(directory) / 'smoke.sqlite'))
            smoke = "from app.core.config import Settings; Settings.model_config['env_file']=None; from app.main import create_app; from fastapi.testclient import TestClient; from app.services.outbox_worker import BiConnectOutboxWorker; c=TestClient(create_app(Settings(_env_file=None,environment='test'))); assert c.get('/health').json()['status']=='ok'; assert c.get('/ready').json()['status']=='ready'; print('ARCHIVE_IMPORT_HEALTH_READINESS_SMOKE: PASS')"
            subprocess.run([sys.executable, '-c', smoke], env=env, cwd=directory, check=True)
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / 'MANIFEST.json').write_bytes(encoded)
    (output / (archive.name + '.sha256')).write_text(archive_sha + '  ' + archive.name + '\n')
    result = {
        'release_tag': tag,
        'archive': str(archive),
        'sha256': archive_sha,
        'manifest': str(output / 'MANIFEST.json'),
        'file_count': len(contents),
        'untracked_runtime_allowlist_count': sum(name not in tracked for name in contents),
    }
    print(json.dumps(result, indent=2))
    return result


if __name__ == '__main__':
    main()
