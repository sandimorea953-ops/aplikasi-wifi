"""Deterministic voucher intents. No AI, identity lookup or transaction effects."""
import os
import re
from app.domain.packages import PACKAGES, get_active_bot_packages


def normalize(value: str, packages=None) -> str:
    raw=value.strip()
    # Signed reminder payloads are opaque capabilities, not natural language.
    # Preserve their case and bytes for the existing signature/ownership gate.
    if raw.lower().startswith(('b_','n_')):return raw
    text = ' '.join(value.strip().lower().split()).strip('?!.,')
    aliases = {'halo min':'halo','hi':'halo','harga':'paket','pesan':'paket',
        'mau beli wifi':'paket','mau beli voucher':'paket','berapa harga internet':'paket',
        'saya mau beli voucher':'paket','lihat paket':'paket','beli lagi':'paket',
        'perpanjang':'paket','perpanjang paket':'paket','kembali':'menu',
        'ya konfirmasi':'konfirmasi','konfirmasi pesanan':'konfirmasi',
        'kuota':'cek kuota','cek voucher':'voucher saya','bantuan':'bantuan wifi',
        'internet saya tidak bisa digunakan':'bantuan wifi','internet lambat':'bantuan wifi',
        'voucher saya belum masuk':'bantuan wifi','pembayaran pending':'bantuan wifi',
        'pembayaran saya sudah berhasil':'sudah bayar','saya sudah bayar':'sudah bayar'}
    if text in aliases:return aliases[text]
    if packages is None:
        packages = get_active_bot_packages() if os.getenv('BICONNECT_CATALOG_MODE', '').upper() == 'BOT' else PACKAGES
    match = re.fullmatch(r'(?:ada paket|paket|mau beli|saya mau beli yang)\s+(\d+)\s*(gb|hari|jam)', text)
    if match:
        amount,unit=int(match[1]),match[2]
        candidates=[p for p in packages if (p.quota_mb//1024==amount if unit=='gb'
            else p.duration_minutes==amount*(1440 if unit=='hari' else 60))]
        if len(candidates)==1:return candidates[0].code.lower()
        return 'paket'  # ambiguous duration: show choices, never guess a profile
    return text
