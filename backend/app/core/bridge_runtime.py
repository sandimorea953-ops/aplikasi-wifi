"""Launcher-only private bridge profile. Never passes secrets in process arguments."""
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
from datetime import datetime, timezone
from dotenv import dotenv_values
from app.core.local_runtime import LocalProblem

KEY_NAMES = ('BICONNECT_BRIDGE_UI_KEY', 'BICONNECT_BRIDGE_INTERNAL_KEY', 'BICONNECT_BRIDGE_ENCRYPTION_KEY')


def validate_keys(values, config):
    for name in KEY_NAMES[:2]:
        if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', values.get(name) or ''):
            label = 'UI' if name.endswith('UI_KEY') else 'internal'
            raise LocalProblem(f'Kunci {label} bridge tersimpan/environment tidak valid: gunakan 32-128 huruf ASCII, angka, underscore atau tanda minus. Nilai tidak ditampilkan; konfigurasi tidak diganti.')
    if not re.fullmatch(r'[a-f0-9]{64}', values.get(KEY_NAMES[2]) or ''):
        raise LocalProblem('Kunci enkripsi bridge tidak valid: diperlukan 64 karakter heksadesimal kecil. Pulihkan profil asli; jangan mengganti kunci sesi yang sudah ada.')
    unique = [values[name] for name in KEY_NAMES]
    if len(set(unique + [config.bot_simulator_key.get_secret_value()])) != 4:
        raise LocalProblem('Kunci bridge wajib terpisah satu sama lain dan dari kunci simulator. Konfigurasi tidak diganti.')


def private_profile(path, values):
    """Protect before writing secrets; publish atomically without replacing a file.

    Hard-link publication is exclusive on both NTFS and POSIX. If another launcher
    won the race, the caller reads/validates that winner instead of overwriting it.
    """
    staging = None
    try:
        descriptor, name = tempfile.mkstemp(prefix='.env.bridge.local.init-', suffix='.tmp', dir=path.parent)
        staging = Path(name)
        os.close(descriptor)
        if os.name == 'nt':
            identity = subprocess.run(['whoami'], capture_output=True, text=True, check=True, timeout=5).stdout.strip()
            result = subprocess.run(['icacls', str(staging), '/inheritance:r', '/grant:r', identity + ':(F)'], capture_output=True, timeout=5)
            if result.returncode: raise OSError('Private ACL unavailable')
        else:
            staging.chmod(0o600)
        with staging.open('w', encoding='utf-8') as file:
            file.write('# PRIVATE BRIDGE CONFIGURATION - never publish\n')
            for name, value in values.items(): file.write(name + '=' + value + '\n')
            file.flush(); os.fsync(file.fileno())
        try: os.link(staging, path)
        except FileExistsError: pass  # A concurrent launcher owns the saved keys.
    except (OSError, subprocess.SubprocessError):
        raise LocalProblem('Profil bridge tidak dapat dibuat secara aman. Periksa izin folder/ACL dan filesystem lokal; file existing tidak ditimpa, nilai kunci tidak ditampilkan.') from None
    finally:
        if staging is not None:
            try: staging.unlink(missing_ok=True)
            except OSError:
                raise LocalProblem('File staging bridge privat tidak dapat dibersihkan. Periksa izin folder; jangan unggah file .env.*. Nilai credential disembunyikan.') from None


def prepare(config, backend: Path, mode, check=False):
    path = backend / '.env.bridge.local'
    if not path.exists():
        if check or mode != 'mock': raise LocalProblem('Profil .env.bridge.local belum tersedia. Jalankan mode MOCK untuk inisialisasi aman satu kali; TEST memerlukan profil dan persetujuan privat.')
        # A missing profile must never cause replacement of encryption keys for
        # an existing session store, even if the operator repeats startup.
        try:
            stores = backend.parent / '.private' / 'whatsapp-bridge'
            if any((stores / name).exists() for name in ('mock.sqlite', 'test.sqlite')):
                raise LocalProblem('Profil bridge hilang tetapi penyimpanan sesi sudah ada. Pulihkan .env.bridge.local asli; tidak ada kunci baru atau sesi yang direset.')
        except OSError:
            raise LocalProblem('Penyimpanan sesi bridge tidak dapat diperiksa. Periksa izin folder privat; inisialisasi dihentikan agar kunci existing tidak terganti.') from None
        values = {name: os.environ[name] for name in KEY_NAMES if name in os.environ}
        # An explicitly supplied invalid key must not silently become a new key.
        values.setdefault(KEY_NAMES[0], secrets.token_urlsafe(32))
        values.setdefault(KEY_NAMES[1], secrets.token_urlsafe(32))
        values.setdefault(KEY_NAMES[2], secrets.token_hex(32))
        validate_keys(values, config)
        private_profile(path, values)
    try:
        values = dict(dotenv_values(path, interpolate=False))
    except (OSError, UnicodeError):
        raise LocalProblem('Profil bridge tidak dapat dibaca. Periksa izin/encoding UTF-8; konfigurasi dan sesi tidak diubah.') from None
    validate_keys(values, config)
    if mode == 'whatsapp-test':
        try:
            numbers = [values.get(name) or '' for name in ('BICONNECT_BRIDGE_TEST_SENDER', 'BICONNECT_BRIDGE_TEST_RECIPIENT')]
            if len(set(numbers)) != 2 or '6285121114667' in numbers or any(not re.fullmatch(r'[1-9][0-9]{7,14}', number) for number in numbers): raise ValueError()
            for name in ('BICONNECT_BRIDGE_APPROVAL_REFERENCE', 'BICONNECT_BRIDGE_CONSENT_REFERENCE'):
                if not re.fullmatch(r'[A-Za-z0-9_.:/-]{3,128}', values.get(name) or ''): raise ValueError()
            expiry = datetime.fromisoformat(values.get('BICONNECT_BRIDGE_EXPIRES_AT') or '')
            if expiry.tzinfo is None or not 0 < (expiry - datetime.now(timezone.utc)).total_seconds() <= 3600: raise ValueError()
        except Exception: raise LocalProblem('TEST BLOCKED: isi nomor uji khusus, satu penerima opt-in, referensi izin/consent, TTL maksimal satu jam pada profil privat. Tidak ada pairing dilakukan.') from None
    # Saved profile is authoritative. Stale TEST/recipient/key variables in the
    # terminal must not leak into a restart using this profile.
    env = {k: v for k, v in os.environ.items() if not k.startswith('BICONNECT_BRIDGE_')}
    env.update({k: v for k, v in values.items() if v and k.startswith('BICONNECT_BRIDGE_')})
    env['BICONNECT_BRIDGE_MODE'] = 'MOCK' if mode == 'mock' else 'TEST'
    env['BICONNECT_BRIDGE_OPERATOR_KEY'] = config.bot_simulator_key.get_secret_value()
    return env, values['BICONNECT_BRIDGE_INTERNAL_KEY'], values['BICONNECT_BRIDGE_UI_KEY']
