"""Text-only information pilot. No customer identity mapping or commerce capability.

MOCK bridge uses the existing authenticated voucher simulator APIs. Real test
traffic can only reach this signed, local, read-only information boundary.
"""
import hashlib
import hmac
import time
from fastapi import APIRouter, Header, HTTPException, Request
from app.services import bot

router = APIRouter()


@router.post('/bridge/information')
async def information(request: Request, x_bridge_time: str = Header(default=''), x_bridge_signature: str = Header(default='')):
    config = request.app.state.settings
    if (not config.bridge_enabled or config.environment not in ('test', 'development')
            or not config.bridge_internal_key or len(config.bridge_internal_key.get_secret_value()) < 32
            or config.environment == 'development' and request.client and request.client.host not in ('127.0.0.1', '::1')):
        raise HTTPException(503, 'Bridge informasi belum diizinkan')
    # Fixed command set: no identity, free text, payment or customer data in this API.
    raw = b''
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > 64: raise HTTPException(413, 'Payload bridge terlalu besar')
    if len(raw) > 64 or x_bridge_time.isdigit() is False or abs(time.time() - int(x_bridge_time)) > 60:
        raise HTTPException(403, 'Permintaan bridge ditolak')
    expected = hmac.new(config.bridge_internal_key.get_secret_value().encode(), x_bridge_time.encode() + b'.' + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, x_bridge_signature): raise HTTPException(403, 'Signature bridge ditolak')
    if raw not in (b'MENU', b'PACKAGES', b'HELP'): raise HTTPException(422, 'Perintah informasi tidak didukung')
    return {'mode': 'INFORMATION_TEST', 'commerce_enabled': False, 'reply': bot.catalog() if raw == b'PACKAGES' else
        'BiConnect - TEST nomor operator. 1. Daftar Paket  2. Bantuan. Pembelian, pembayaran, akses voucher dan notifikasi nyata belum diaktifkan.'}
