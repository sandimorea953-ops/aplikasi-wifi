"""Context-bound native menus on the existing voucher FSM and encrypted outbox."""
import json
import uuid
from datetime import timedelta,timezone
from fastapi import HTTPException
from sqlalchemy import select
from app.db.models import BotOutbox,BotMessage,VoucherSessionMock,now
from app.domain.packages import PACKAGES
from app.domain.interactive_messages import list_message,buttons_message
from app.services import bot,voucher_purchase,self_service

PACKAGE_IDS={
    '8JAM_2GB':'pkg_2gb_8h','1HARI_5GB':'pkg_5gb_1d','3HARI_12GB':'pkg_12gb_3d',
    '7HARI_25GB':'pkg_25gb_7d','14HARI_50GB':'pkg_50gb_14d','30HARI_80GB':'pkg_80gb_30d',
    '30HARI_140GB_2HP':'pkg_140gb_30d','30HARI_190GB_3HP':'pkg_190gb_30d'}
MENU=[('menu_packages','Paket Internet','Lihat delapan paket','paket'),
    ('menu_buy','Beli Voucher','Pilih paket SIMULASI','paket'),
    ('menu_quota','Cek Kuota','Data milik pelanggan','@quota'),
    ('menu_expiry','Masa Aktif','Status aktivasi MOCK','@expiry'),
    ('menu_devices','Perangkat / MAC','Pemeriksaan dan permohonan','@devices'),
    ('menu_history','Status & Riwayat','Pesanan milik sesi ini','riwayat 1'),
    ('menu_repurchase','Beli Lagi','Voucher baru, bukan renewal','paket'),
    ('menu_support','Bantuan Admin','Laporan atau handoff','@support')]

def fingerprint(session,config,actor):
    latest=session.scalar(select(BotMessage.id).where(BotMessage.conversation_id==actor.id).order_by(BotMessage.created_at.desc(),BotMessage.id.desc()).limit(1))
    purchase=voucher_purchase.latest(session,actor)
    selected=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M7_SELECTION',BotOutbox.reference==actor.id.hex))
    state=None;selected_id=None
    if selected:
        selected_id=uuid.UUID(bot.decrypt(config,selected.body_ciphertext))
        state=session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id==selected_id))
    return bot.digest(config,json.dumps([str(actor.id),actor.state,actor.sequence,actor.package_code,str(latest),
        str(purchase.order_id) if purchase else None,purchase.stage if purchase else None,str(selected_id),
        [str(state.voucher_id),state.revision,state.session_id] if state else None]))

def device_snapshot(session,actor,identifier):
    voucher_purchase.owned_target(session,actor,uuid.UUID(identifier))
    return session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id==uuid.UUID(identifier)))

def masked(mac):return ':'.join(['**']*3+mac.split(':')[-3:]) if mac else 'UNKNOWN'

def public(view):
    return {k:view[k] for k in ('context_id','phase','interactive','expires_at','fallback_text')} | {'mode':'MOCK','native_live_verified':False}

def build(session,config,actor,phase=None,body=None,purpose=None):
    voucher_purchase.ensure_mock(config)
    if actor.purchase_flow!='VOUCHER':raise HTTPException(409,'Menu interaktif hanya alur voucher')
    phase=phase or {'PACKAGE':'PACKAGES','CONFIRM':'DETAIL','ORDER':'ORDER'}.get(actor.state,'MENU')
    identifier=uuid.uuid4().hex;actions={}
    def add(logical,command):
        actions[logical]=command;return 'm10.'+identifier+'.'+logical
    def buttons(text,items):return buttons_message(text,[(add(i,c),t) for i,t,c in items])
    navigation=[('back','Kembali','paket'),('main','Menu','menu')]
    if phase=='MENU':
        rows=[{'id':add(i,c),'title':t,'description':d} for i,t,d,c in MENU]
        payload=list_message('Selamat datang di BiConnect. Pilih layanan voucher internet. Semua transaksi di sini SIMULASI.',rows)
    elif phase=='PACKAGES':
        rows=[]
        for p in sorted(PACKAGES,key=lambda p:p.quota_mb):
            duration=f'{p.duration_minutes//1440} hari' if p.duration_minutes>=1440 else f'{p.duration_minutes//60} jam'
            price=f'{p.price_idr:,}'.replace(',','.')
            rows.append({'id':add(PACKAGE_IDS[p.code],p.code),'title':f'{p.quota_mb//1024} GB / {duration}',
                'description':f'Rp{price} · {p.max_devices} perangkat'+(' · MOCK ONLY' if p.mock_only else '')})
        payload=list_message('Delapan paket SIMULASI, 5 Mbps. Pilihan list memakai ID paket; nomor katalog teks lama tetap berlaku.',rows,'Pilih Paket','Paket BiConnect')
    elif phase in ('DETAIL','CONFIRM'):
        package=next((p for p in PACKAGES if p.code==actor.package_code),None)
        if package is None:return build(session,config,actor,'MENU')
        text='SIMULASI: '+bot.package_description(package)+(' Ruijie LIVE BLOCKED.' if package.mock_only else '')
        payload=buttons(text,[('buy','Beli Paket','@confirm')]+navigation if phase=='DETAIL' else
            [('confirm','Konfirmasi','konfirmasi'),('change','Ubah Paket','paket'),('cancel','Batal','batal')])
    elif phase=='VOUCHERS':
        rows=self_service.owned_vouchers(session,config,actor)['items']
        if not rows:return build(session,config,actor,'SUPPORT','Belum ada voucher milik sesi ini.')
        payload=list_message('Pilih voucher milik Anda (maksimal 10 terbaru). Riwayat teks tersedia untuk halaman lain.',
            [{'id':add('voucher_'+r['voucher_id'].replace('-',''),'@voucher:'+r['voucher_id']+':'+purpose),
              'title':r['package_code'][:15]+' '+r['voucher_id'][:6],'description':'MOCK · '+r['status']} for r in rows], 'Pilih Voucher','Voucher Saya')
    elif phase=='UNBIND_CONFIRM':
        payload=buttons('Ajukan permohonan Unbind MAC untuk voucher terpilih? Ini tiket pemeriksaan MOCK, bukan Kick Offline atau pelepasan MAC nyata. Kuota/masa aktif tidak diubah.',
            [('request_unbind','Konfirmasi','laporkan mac terikat'),('cancel_request','Batal','@devices'),('main','Menu','menu')])
    elif phase=='DEVICE_LIST':
        selected=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M7_SELECTION',BotOutbox.reference==actor.id.hex))
        state=device_snapshot(session,actor,bot.decrypt(config,selected.body_ciphertext)) if selected else None
        if state is None:return build(session,config,actor,'SUPPORT','Perangkat/MAC: UNKNOWN. Belum ada snapshot sesi MOCK terverifikasi; gunakan pemeriksaan operator, bukan reset voucher.')
        payload=list_message('Pilih perangkat pada snapshot MOCK milik voucher ini. Kapasitas voucher bukan jumlah perangkat online.',
            [{'id':add('device_'+bot.digest(config,state.session_id)[:16],'@device:'+str(state.voucher_id)),
                'title':'Perangkat MOCK 1','description':masked(state.device_mac)+' · '+('Online' if state.online else 'Offline')}], 'Pilih Perangkat','Perangkat / MAC')
    elif phase=='DEVICES':
        payload=buttons((body or 'Perangkat/MAC: UNKNOWN. Perlu pemeriksaan kepemilikan.')[:1024],
            [('request','Ajukan Lepas','@unbind')]+navigation)
    elif phase in ('QUOTA','EXPIRY'):
        payload=buttons((body or 'Informasi belum tersedia.')[:1024],[('again','Cek Lagi','@'+phase.lower()),('repurchase','Beli Lagi','paket'),('main','Menu','menu')])
    elif phase=='SUPPORT':
        payload=buttons((body or 'Bantuan SIMULASI. Tidak ada refund/reset/perubahan gateway otomatis.')[:1024],
            [('report','Buat Laporan','bantuan wifi'),('admin','Hubungi Admin','admin'),('main','Menu','menu')])
    else:
        payload=buttons((body or 'Periksa status order. Pembayaran hanya MOCK terverifikasi, bukan klaim dari pesan.')[:1024],
            [('status','Cek Status','status'),('main','Menu','menu'),('support','Bantuan','@support')])
    view={'context_id':identifier,'phase':phase,'interactive':payload,'actions':actions,
        'fingerprint':fingerprint(session,config,actor),'expires_at':(now()+timedelta(minutes=10)).isoformat(),
        'fallback_text':payload['body']['text']+' Ketik Paket, Menu, Status, Kuota atau Bantuan untuk navigasi teks.'}
    row=bot.add_outbox(session,config,actor,'M10_VIEW',identifier,json.dumps(view));row.status='PRESENTED_MOCK'
    session.commit();return view

def open_view(session,config,actor):
    row=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M10_VIEW',BotOutbox.conversation_id==actor.id).order_by(BotOutbox.created_at.desc(),BotOutbox.id.desc()).limit(1))
    if row:
        view=json.loads(bot.decrypt(config,row.body_ciphertext))
        if valid_view(session,config,actor,view):return public(view)
    return public(build(session,config,actor))

def valid_view(session,config,actor,view):
    from datetime import datetime
    newest=session.scalar(select(BotOutbox.reference).where(BotOutbox.kind=='M10_VIEW',BotOutbox.conversation_id==actor.id).order_by(BotOutbox.created_at.desc(),BotOutbox.id.desc()).limit(1))
    return newest==view['context_id'] and datetime.fromisoformat(view['expires_at'])>now() and view['fingerprint']==fingerprint(session,config,actor)

def click(session,config,actor,context_id,selection_id,message_id,transport):
    voucher_purchase.ensure_mock(config)
    reference=bot.digest(config,actor.id.hex+':'+message_id)
    old=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M10_CLICK',BotOutbox.reference==reference))
    claim={'context_id':context_id,'selection_id':selection_id}
    if old:
        saved=json.loads(bot.decrypt(config,old.body_ciphertext))
        if saved['claim']!=claim:raise HTTPException(409,'Message ID interaktif berkonflik')
        if old.status=='COMPLETED_MOCK':return saved['result']
        command=saved['command']
        processed=session.scalar(select(BotMessage.id).where(BotMessage.conversation_id==actor.id,BotMessage.message_id=='m10-'+reference[:32]))
        if not processed and saved['fingerprint']!=fingerprint(session,config,actor):
            raise HTTPException(409,'Konteks berubah sebelum aksi selesai; periksa pesanan')
    else:
        row=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M10_VIEW',BotOutbox.reference==context_id,BotOutbox.conversation_id==actor.id))
        if not row:raise HTTPException(403,'Konteks interaktif bukan milik pelanggan')
        view=json.loads(bot.decrypt(config,row.body_ciphertext))
        if not valid_view(session,config,actor,view):raise HTTPException(409,'Menu kedaluwarsa atau sudah berubah; buka menu baru')
        prefix='m10.'+context_id+'.'
        if not selection_id.startswith(prefix):raise HTTPException(403,'Selection tidak cocok konteks')
        logical=selection_id[len(prefix):]
        command=view['actions'].get(logical)
        if command is None:raise HTTPException(403,'Selection tidak tersedia')
        # Snapshot the command only after ownership/context validation; replay
        # recovers via the same existing BotMessage checkout context, not state guesses.
        saved={'claim':claim,'command':command,'fingerprint':view['fingerprint']}
        old=bot.add_outbox(session,config,actor,'M10_CLICK',reference,json.dumps(saved));old.status='PENDING_MOCK';session.commit()
    message='m10-'+reference[:32]
    phase=None;reply=None;purpose=None
    if command in ('@quota','@expiry','@devices'):
        purpose=command[1:];rows=self_service.owned_vouchers(session,config,actor)['items']
        if len(rows)!=1:
            phase='VOUCHERS' if rows else 'SUPPORT';reply='Belum ada voucher milik sesi ini.'
        else:
            self_service.command(session,config,actor,'voucher '+rows[0]['voucher_id'])
            command={'quota':'cek kuota','expiry':'cek masa aktif','devices':'perangkat saya'}[purpose]
            phase='DEVICE_LIST' if purpose=='devices' else purpose.upper()
    elif command.startswith('@voucher:'):
        _,identifier,purpose=command.split(':')
        self_service.command(session,config,actor,'voucher '+identifier)
        command={'quota':'cek kuota','expiry':'cek masa aktif','devices':'perangkat saya'}[purpose];phase='DEVICE_LIST' if purpose=='devices' else purpose.upper()
    elif command.startswith('@device:'):
        state=device_snapshot(session,actor,command.split(':',1)[1])
        if state is None:raise HTTPException(409,'Snapshot perangkat tidak tersedia')
        phase='DEVICES'
        reply=f'MOCK: MAC {masked(state.device_mac)}; sesi {"Online" if state.online else "Offline"}; binding {masked(state.bound_mac) if state.bound_mac else "UNBOUND"}. Offline bukan Unbind. Kick Offline terpisah melalui panel pemulihan berverifikasi; tombol berikut hanya membuat permohonan Unbind, tanpa reset kuota/masa aktif.'
    elif command=='@confirm':phase='CONFIRM'
    elif command=='@support':phase='SUPPORT'
    elif command=='@unbind':phase='UNBIND_CONFIRM'
    if not command.startswith('@'):
        response=bot.message(session,config,actor,message,command,transport);reply=response['reply']
        if command=='laporkan mac terikat':phase='SUPPORT'
        if command in ('bantuan wifi','admin'):phase='SUPPORT'
        if command.startswith('riwayat'):phase='ORDER'
    view=build(session,config,actor,phase,reply,purpose)
    result=public(view);saved['result']=result
    old.body_ciphertext=bot.encrypt(config,json.dumps(saved));old.status='COMPLETED_MOCK';session.commit()
    return result
