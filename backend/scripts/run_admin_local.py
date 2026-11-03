"""Local admin launcher. No credentials written to disk, no data seeded."""
import getpass
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.admin_auth import hash_admin_password
from app.core.config import Settings
import uvicorn

if __name__ == '__main__':
    config = Settings()
    if config.environment != 'development':
        raise SystemExit('This launcher requires the development environment.')
    username = input('Nama pengguna admin lokal: ').strip()
    if not username.isascii() or not username or ':' in username or len(username) > 64:
        raise SystemExit('Use 1-64 ASCII characters without a colon.')
    password = getpass.getpass('Password admin (12-128 ASCII, tanpa spasi): ')
    confirmation = getpass.getpass('Ulangi password: ')
    if password != confirmation:
        raise SystemExit('Password tidak cocok.')
    try:
        encoded = hash_admin_password(password)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    os.environ['BICONNECT_ADMIN_ENABLED'] = 'true'
    os.environ['BICONNECT_ADMIN_USERNAME'] = username
    os.environ['BICONNECT_ADMIN_PASSWORD_HASH'] = encoded
    del password, confirmation, encoded
    print('Admin read-only pada loopback. Tidak ada transaksi atau data demo dibuat.')
    uvicorn.run('app.main:app', host='127.0.0.1', port=8000, proxy_headers=False, access_log=False)
