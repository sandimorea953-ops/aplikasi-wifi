"""Read-only development preflight. No migration, token request or secret output."""
import socket
import subprocess
from pathlib import Path
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.engine import make_url
from alembic.config import Config
from alembic.script import ScriptDirectory


class LocalProblem(Exception):pass


def required_revision():
    config=Config(str(Path(__file__).resolve().parents[2]/'alembic.ini'))
    return ScriptDirectory.from_config(config).get_current_head()


def validate_database(config):
    try:url=make_url(config.database_url.get_secret_value()) if config.database_url else None
    except Exception:raise LocalProblem('Konfigurasi database tidak valid; detail koneksi disembunyikan.') from None
    if config.environment not in ('development','test') or not url or url.drivername!='postgresql+psycopg' or url.host not in ('localhost','127.0.0.1','::1'):
        raise LocalProblem('Gunakan PostgreSQL loopback khusus development/test; production ditolak.')
    name=url.database or ''
    if not (name.endswith(('_dev','_test')) or name.startswith('test_')):
        raise LocalProblem('Nama database harus khusus development/test (_dev, _test, atau test_*). Jangan memakai database operasional.')
    return url


def validate_mock(config):
    if config.environment not in ('development','test') or config.ruijie_mode!='mock' or config.ruijie_production_enabled or config.ruijie_open_api_transport_mode!='MOCK':
        raise LocalProblem('Mode harus lokal MOCK; konfigurasi Ruijie LIVE/production ditolak.')
    if not config.bot_simulator_enabled or not config.doku_mock_enabled or not config.ruijie_mock_enabled:
        raise LocalProblem('Aktifkan bot simulator, DOKU mock dan Ruijie mock pada konfigurasi lokal.')
    keys=[config.bot_simulator_key,config.bot_encryption_key,config.bot_ownership_secret,config.doku_mock_webhook_secret,config.ruijie_mock_encryption_key]
    if any(k is None or len(k.get_secret_value())<32 for k in keys) or len({k.get_secret_value() for k in keys if k})!=5:
        raise LocalProblem('Lima kunci simulator diperlukan, minimal32karakter dan harus berbeda. Nilai tidak ditampilkan.')
    try:
        for key in (config.bot_encryption_key,config.ruijie_mock_encryption_key):Fernet(key.get_secret_value().encode())
    except Exception:raise LocalProblem('Format kunci enkripsi bot/Ruijie mock tidak valid.') from None


def database_readiness(session):
    try:
        session.execute(text('SELECT 1'))
        revision=session.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
        if revision!=required_revision():
            import re
            current=revision if re.fullmatch(r'\d{4}',revision) else 'UNKNOWN'
            raise LocalProblem(f'Schema revision {current}; diperlukan {required_revision()}. Migrasi tidak dijalankan otomatis.')
        columns={'orders':'id,status','voucher_inventory_mock':'id,status,allocated_order_id','voucher_purchases':'id,order_id,inventory_id,stage',
            'notification_jobs_mock':'id,status,scheduled_at,attempts,verified_expiry','notification_preferences_mock':'conversation_id,operational,marketing',
            'voucher_telemetry_mock':'voucher_id,revision,updated_at','network_observations_mock':'id,snapshot_key,observed_at'}
        for table,fields in columns.items():
            session.execute(text('SELECT '+fields+' FROM '+table+' WHERE 1=0')) # fixed allowlist, zero rows/no secrets
        return revision
    except LocalProblem:raise
    except Exception:raise LocalProblem('Database/schema belum siap; periksa konektivitas dan migrasi lokal. Detail sensitif disembunyikan.') from None


def port_owner(port):
    # PID only: never print process command lines (may contain credentials).
    try:
        result=subprocess.run(['netstat','-ano','-p','tcp'],capture_output=True,text=True,timeout=4)
        for line in result.stdout.splitlines():
            fields=line.split()
            if len(fields)>=5 and fields[0]=='TCP' and fields[1].endswith(':'+str(port)) and fields[3]=='LISTENING':return int(fields[4])
    except (OSError,ValueError,subprocess.TimeoutExpired):pass
    return None


def check_ports(ports):
    for port in ports:
        try:
            with socket.socket() as probe:
                if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                probe.bind(('127.0.0.1',port))
        except OSError:
            pid=port_owner(port)
            raise LocalProblem(f'Port {port} sudah digunakan (PID {pid if pid else "UNKNOWN"}). Tidak ada proses dihentikan. Gunakan instance existing yang terverifikasi atau tutup terminal pemilik; jangan jalankan backend kedua.') from None
