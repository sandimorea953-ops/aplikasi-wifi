"""Persistent, isolated BICONNECT_DEMO profile. No provider credentials imported."""
import getpass
import json
import re
import secrets
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.admin_auth import hash_admin_password
from app.core.config import Settings
from app.core.local_runtime import LocalProblem, validate_database, validate_mock

BACKEND = Path(__file__).resolve().parents[2]
PROFILE = BACKEND / '.private' / 'biconnect-demo'


def launcher_lock_path(directory=None):
    import hashlib
    directory=Path(directory or PROFILE).resolve()
    private=(BACKEND/'.private').resolve()
    if not directory.is_relative_to(private):raise LocalProblem('DEMO_PROFILE_PATH_INVALID')
    if directory==PROFILE.resolve():return private/'biconnect-demo.launcher.lock'
    return private/('biconnect-demo-'+hashlib.sha256(str(directory).lower().encode()).hexdigest()[:24]+'.launcher.lock')


def validate_profile(config):
    url = validate_database(config)
    options = url.query.get('options', '')
    if not re.fullmatch(r'-csearch_path=biconnect_demo_[a-f0-9]{32}', options):
        raise LocalProblem('DEMO_SCOPE_INVALID: schema demo terisolasi diperlukan.')
    validate_mock(config)
    if (config.admin_data_mode != 'operational' or not config.admin_enabled
            or not config.admin_username or not config.admin_password_hash
            or config.api_co_id_mode != 'MOCK' or config.api_co_id_polling_mode != 'OFF'
            or config.meta_pilot_enabled or config.meta_provider_mode != 'MOCK'
            or config.midtrans_enabled or config.bridge_enabled
            or config.bot_legacy_account_test_enabled):
        raise LocalProblem('DEMO_CONFIG_INVALID: hanya simulator dan provider MOCK diizinkan.')
    return url


def prepare_profile(directory=PROFILE, *, credentials=None):
    """Create once; migrate only this profile's unique schema, never public."""
    directory = Path(directory).resolve()
    if not directory.is_relative_to((BACKEND / '.private').resolve()):
        raise LocalProblem('DEMO_PROFILE_PATH_INVALID')
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'profile.env'
    if not path.exists():
        baseline = Settings()
        url = validate_database(baseline)
        if baseline.ruijie_production_enabled or baseline.ruijie_open_api_transport_mode != 'MOCK':
            raise LocalProblem('DEMO_PRODUCTION_CONFIG_DENIED')
        if credentials is None:
            username = input('Nama admin DEMO (pilih sendiri): ').strip()
            password = getpass.getpass('Password admin DEMO (12-128 ASCII tanpa spasi): ')
            if password != getpass.getpass('Ulangi password admin DEMO: '):
                raise LocalProblem('DEMO_PASSWORD_CONFIRMATION_FAILED')
            operator = getpass.getpass('Kunci operator simulator (32-128 huruf/angka/_/-): ')
            if operator != getpass.getpass('Ulangi kunci operator: '):
                raise LocalProblem('DEMO_OPERATOR_CONFIRMATION_FAILED')
        else:
            username, password, operator = credentials
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', username) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', operator):
            raise LocalProblem('DEMO_IDENTITY_FORMAT_INVALID')
        try: password_hash = hash_admin_password(password)
        except ValueError: raise LocalProblem('DEMO_PASSWORD_FORMAT_INVALID') from None
        schema = 'biconnect_demo_' + uuid.uuid4().hex
        engine = create_engine(url, hide_parameters=True, connect_args={'connect_timeout': 3})
        try:
            with engine.begin() as connection:
                connection.execute(text('CREATE SCHEMA "' + schema + '"'))
        except Exception:
            raise LocalProblem('DEMO_DATABASE_UNAVAILABLE: jalankan PostgreSQL development terlebih dahulu.') from None
        finally: engine.dispose()
        scoped = url.set(query={**url.query, 'options': '-csearch_path=' + schema})
        values = dict(environment='development', database_url=scoped.render_as_string(hide_password=False),
            bot_simulator_enabled=True, bot_simulator_key=operator, bot_encryption_key=Fernet.generate_key().decode(),
            bot_ownership_secret=secrets.token_urlsafe(32), doku_mock_enabled=True,
            doku_mock_webhook_secret=secrets.token_urlsafe(32), ruijie_mock_enabled=True,
            ruijie_mock_encryption_key=Fernet.generate_key().decode(), admin_enabled=True,
            admin_username=username, admin_password_hash=password_hash, session_recovery_mock_enabled=True,
            ruijie_mode='mock', ruijie_production_enabled=False, ruijie_open_api_transport_mode='MOCK',
            api_co_id_mode='MOCK', api_co_id_polling_mode='OFF', meta_provider_mode='MOCK',
            meta_pilot_enabled=False, midtrans_enabled=False, bridge_enabled=False,
            bot_legacy_account_test_enabled=False, admin_data_mode='operational')
        # operational means query persisted rows instead of canned dashboard fixtures;
        # the database scope and payment/provider provenance identify this as DEMO.
        with path.open('x', encoding='utf-8') as handle:
            handle.write('# BICONNECT_DEMO PRIVATE - never commit or print\n')
            for name, value in values.items():
                rendered = str(value).lower() if isinstance(value, bool) else str(value)
                handle.write('BICONNECT_' + name.upper() + '=' + json.dumps(rendered) + '\n')
        del password, password_hash, operator, values
    config = Settings(_env_file=path)
    validate_profile(config)
    engine = create_engine(config.database_url.get_secret_value(), hide_parameters=True, connect_args={'connect_timeout': 3})
    try:
        with engine.begin() as connection:
            cfg = Config(str(BACKEND / 'alembic.ini'))
            cfg.attributes['connection'] = connection
            command.upgrade(cfg, 'head')
    except Exception:
        raise LocalProblem('DEMO_MIGRATION_FAILED: profil dipertahankan; database utama tidak dimigrasi.') from None
    finally: engine.dispose()
    return path
