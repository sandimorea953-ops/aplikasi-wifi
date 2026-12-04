"""Information-only native navigation. No database/payment/provisioning imports."""
import os
import uuid
from datetime import datetime,timedelta,timezone
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from typing import Literal
from app.domain.packages import ALL_PACKAGES, BOT_PACKAGES, PACKAGES, get_active_bot_packages
from app.domain.interactive_messages import list_message,buttons_message,validate_wire
from .api_co_id import ProviderProblem

SCOPE='NATIVE_INTERACTIVE_INFORMATION_ONLY'
PACKAGE_IDS={p.code:'pkg_'+p.code.lower() for p in ALL_PACKAGES}
MENU=[('menu_packages','Paket Internet'),('menu_buy','Beli Voucher'),('menu_quota','Cek Kuota'),
      ('menu_expiry','Masa Aktif'),('menu_devices','Perangkat / MAC'),('menu_history','Status & Riwayat'),
      ('menu_repurchase','Beli Lagi'),('menu_support','Bantuan Admin')]

class Inbound(BaseModel):
    """Internal normalized contract, explicitly NOT an API.CO.ID native envelope."""
    model_config=ConfigDict(extra='forbid',strict=True,hide_input_in_errors=True)
    id:str=Field(min_length=1,max_length=200)
    at:datetime
    kind:Literal['TEXT','LIST_REPLY','BUTTON_REPLY']
    text:str|None=Field(default=None,max_length=4096)
    selected_id:str|None=Field(default=None,max_length=200)
    @field_validator('at')
    @classmethod
    def aware(cls,v):
        if v.tzinfo is None:raise ValueError('Aware timestamp required')
        return v.astimezone(timezone.utc)
    @model_validator(mode='after')
    def content(self):
        if self.kind=='TEXT':
            if not self.text or self.selected_id is not None:raise ValueError('Invalid text event')
        elif not self.selected_id or self.text is not None:raise ValueError('Invalid selection event')
        return self

def compose(event,state,*,at=None):
    """Pure allowlist; returns wire + state or denies. Never invokes purchase FSM."""
    at=at or datetime.now(timezone.utc)
    phase='MENU';code=None;notice=None;catalog_packages=PACKAGES
    if event.kind=='TEXT':
        command=event.text.strip().lower()
        if command in ('stop','berhenti','unsubscribe'):raise ProviderProblem('RECIPIENT_OPTED_OUT')
        if command in ('halo','hai','hi','menu','mulai','kembali','batal','p','ping','tes','test'):pass
        elif command in ('paket','katalog'):phase='PACKAGES'
        elif command in ('paket bot','katalog bot','bot'):phase='PACKAGES';notice='BOT_CATALOG'
        elif command in ('bantuan','help'):phase='HELP'
        elif command in ('perangkat','perangkat saya','mac','cek perangkat','ajukan unbind'):
            phase='DEVICES'
        elif command in ('cek kuota','kuota','masa aktif','cek masa aktif','status','riwayat'):
            phase='HELP';notice='Pilot informasi: detail voucher memerlukan verifikasi kepemilikan. Kuota/masa aktif nyata belum diakses; gunakan layanan pelanggan terverifikasi.'
        elif command.isascii() and command.isdigit():
            if not state or datetime.fromisoformat(state['expires_at'])<=at:raise ProviderProblem('SESSION_EXPIRED')
            choices=state.get('legacy',[]);index=int(command)-1 if len(command)<=3 else -1
            if not 0<=index<len(choices):raise ProviderProblem('INVALID_SELECTION')
            code=choices[index];phase='DETAIL'
        else:raise ProviderProblem('ACTION_OUT_OF_SCOPE')
    else:
        if not state or datetime.fromisoformat(state['expires_at'])<=at:raise ProviderProblem('SESSION_EXPIRED')
        prefix='ni.'+state['context']+'.'
        if not event.selected_id.startswith(prefix):raise ProviderProblem('STALE_OR_FORGED_SELECTION')
        action=event.selected_id[len(prefix):]
        if action not in state['actions']:raise ProviderProblem('INVALID_SELECTION')
        if event.kind!=state['reply_kind']:raise ProviderProblem('SELECTION_TYPE_MISMATCH')
        if action=='menu':pass
        elif action in ('back','menu_packages'):phase='PACKAGES'
        elif action=='menu_support':phase='HELP'
        elif action=='menu_devices':phase='DEVICES'
        elif action=='unbind_info':
            phase='HELP';notice='Permohonan Unbind memerlukan kepemilikan terverifikasi dan pemeriksaan admin. Pilot ini tidak membuat tiket atau mengubah MAC, kuota maupun masa aktif.'
        elif action in PACKAGE_IDS.values():
            code=next(k for k,v in PACKAGE_IDS.items() if v==action);phase='DETAIL'
        elif action in ('buy','menu_buy','menu_repurchase'):
            phase='HELP';notice='Pembelian dinonaktifkan pada pilot informasi. Tidak ada order, pembayaran atau voucher dibuat.'
        elif action in dict(MENU):
            phase='HELP';notice='Pilot ini hanya informasi paket. Data akun, kuota dan perangkat nyata tidak diakses.'
        else:raise ProviderProblem('ACTION_OUT_OF_SCOPE')
    context=uuid.uuid4().hex;actions=[]
    def identifier(action):actions.append(action);return 'ni.'+context+'.'+action
    if phase=='MENU':
        wire=list_message('Halo! Selamat datang di BiConnect. Pilot navigasi informasi; transaksi tidak diaktifkan.',
            [{'id':identifier(i),'title':title,'description':'Informasi saja; tanpa transaksi'} for i,title in MENU])
    elif phase=='PACKAGES':
        rows=[]
        use_bot = (state and state.get('catalog') == 'BOT') or (notice == 'BOT_CATALOG') or os.getenv('BICONNECT_CATALOG_MODE', '').upper() == 'BOT'
        catalog_packages = get_active_bot_packages() if use_bot else PACKAGES
        for p in sorted(catalog_packages,key=lambda p:(p.quota_mb, p.duration_minutes, p.price_idr)):
            duration=f'{p.duration_minutes//1440} hari' if p.duration_minutes>=1440 else f'{p.duration_minutes//60} jam'
            rows.append({'id':identifier(PACKAGE_IDS[p.code]),'title':f'{p.quota_mb//1024} GB / {duration}',
                         'description':f'Rp{p.price_idr:,}'.replace(',','.')+f' / {p.max_devices} perangkat'+(' / MOCK ONLY' if p.mock_only else '')})
        title_hdr = f'{len(catalog_packages)} paket BiConnect, 5 Mbps. Informasi katalog; bukan aktivasi layanan.' if len(catalog_packages) != 8 else 'Delapan paket BiConnect, 5 Mbps. Informasi katalog; bukan aktivasi layanan.'
        wire=list_message(title_hdr,rows,'Pilih Paket')
    elif phase=='DETAIL':
        p=next((p for p in ALL_PACKAGES if p.code==code),None)
        if p is None or ((state and state.get('catalog') == 'BOT') and p not in BOT_PACKAGES):raise ProviderProblem('PACKAGE_UNAVAILABLE')
        duration=f'{p.duration_minutes//1440} hari' if p.duration_minutes>=1440 else f'{p.duration_minutes//60} jam'
        body=f'{p.code}: {p.quota_mb//1024} GB / {duration} / Rp{p.price_idr:,} / {p.max_devices} perangkat / 5 Mbps.'.replace(',','.')
        body+=' Informasi saja; pembelian tidak aktif.'+(' Profil MOCK ONLY; Ruijie LIVE BLOCKED.' if p.mock_only else '')
        wire=buttons_message(body,[(identifier(i),title) for i,title in [('buy','Beli Paket'),('back','Kembali'),('menu','Menu')]])
    elif phase=='DEVICES':
        wire=buttons_message('Perangkat/MAC: data nyata tidak diakses pada pilot. Kick Offline dan Unbind MAC berbeda; Offline bukan Unbound. Jangan reset voucher untuk login ulang.',
            [(identifier('unbind_info'),'Ajukan Lepas'),(identifier('back'),'Kembali'),(identifier('menu'),'Menu')])
    else:
        wire=buttons_message(notice or 'Bantuan BiConnect: pilot ini hanya navigasi. Tidak ada transaksi atau tindakan perangkat.',
                             [(identifier('back'),'Kembali'),(identifier('menu'),'Menu')])
    wire['footer']={'text':'Pilot informasi; transaksi tidak diaktifkan'}
    wire=validate_wire(wire)
    return wire,{'context':context,'phase':phase,'actions':actions,'reply_kind':'LIST_REPLY' if wire['type']=='list' else 'BUTTON_REPLY',
                 'expires_at':(at+timedelta(minutes=10)).isoformat(),
                 'catalog':'BOT' if catalog_packages==BOT_PACKAGES else 'LEGACY',
                 'legacy':[p.code for p in catalog_packages] if phase=='PACKAGES' else [] if phase=='MENU' else state.get('legacy',[]) if state else []}
