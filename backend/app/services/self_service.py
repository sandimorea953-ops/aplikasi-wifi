"""M7 customer projection and shared WhatsApp commands; no provider sockets."""
from datetime import datetime,timedelta,timezone
import json
import uuid
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select
from app.db.models import (VoucherTelemetryMock,NotificationPreference,MockHotspotVoucher,
    BotOutbox,NotificationJob,now)
from app.domain.m7 import Usage
from app.services import bot,voucher_purchase


def stamp(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
def wib(value):return value.astimezone(ZoneInfo('Asia/Jakarta')).strftime('%d-%m-%Y %H:%M WIB') if value else 'Masa berlaku belum dapat dipastikan'


def audit(session,config,actor,action,reference,outcome='OK',actor_kind='CUSTOMER_CAPABILITY'):
    row=bot.add_outbox(session,config,actor,'M7_AUDIT',uuid.uuid4().hex,
        json.dumps({'action':action,'reference':str(reference),'outcome':outcome,'actor':actor_kind}))
    row.status='RECORDED'


def usage(session,config,actor,voucher_id,at=None):
    voucher_purchase.ensure_mock(config);at=at or now()
    voucher,_=voucher_purchase.owned_target(session,actor,voucher_id)
    row=session.get(VoucherTelemetryMock,voucher.id)
    try:
        value=Usage.model_validate_json(row.payload) if row else Usage(voucher_id=voucher.id,status='UNUSED',
            total_mb=voucher.quota_mb,max_clients=voucher.max_devices,evidence='MOCK_UNACTIVATED_DEFAULT_NOT_LIVE')
    except Exception:raise HTTPException(503,'Telemetry MOCK tidak valid; tidak mengganti dengan data rekaan') from None
    age=(at-value.observed_at).total_seconds() if value.observed_at else None
    fresh=age is not None and -5<=age<=1800
    complete=value.collection_status=='COMPLETE'
    anomalies=[];remaining=None
    if value.total_mb==0 and not value.unlimited_verified:anomalies.append('ZERO_QUOTA_SEMANTICS_UNVERIFIED')
    if value.used_mb is not None and value.total_mb is not None and not value.unlimited_verified and value.used_mb>value.total_mb:anomalies.append('USED_EXCEEDS_TOTAL')
    if value.current_clients is not None and value.max_clients is not None and value.current_clients>value.max_clients:anomalies.append('CLIENT_LIMIT_EXCEEDED')
    if fresh and complete and value.units_verified and not anomalies and not value.unlimited_verified and value.total_mb is not None and value.used_mb is not None:remaining=value.total_mb-value.used_mb
    valid_lifecycle=(fresh and complete and value.lifecycle_verified and value.activated_at is not None
        and value.expires_at is not None and value.expires_at>value.activated_at and value.status!='UNUSED')
    expiry=value.expires_at if valid_lifecycle else None
    status=value.status if (fresh and complete) or row is None else 'UNKNOWN'
    if expiry and expiry<=at:status='EXPIRED'
    return dict(mode='MOCK',source='MOCK',voucher_id=str(voucher.id),package_code=voucher.package_code,
        status=status,reported_status=value.status,total_mb=value.total_mb if value.units_verified or row is None else None,
        used_mb=value.used_mb if value.units_verified and fresh and complete else None,remaining_mb=remaining,
        quota_label='Tidak dibatasi' if value.unlimited_verified and fresh and complete else ('UNKNOWN' if remaining is None else str(remaining)+' MB'),
        active_devices=value.current_clients if fresh and complete else None,max_devices=value.max_clients,
        activated_at=value.activated_at if valid_lifecycle else None,expires_at=expiry,
        expires_wib=wib(expiry),remaining_seconds=max(0,int((expiry-at).total_seconds())) if expiry else None,
        lifecycle_verified=bool(valid_lifecycle),observed_at=value.observed_at,fetched_at=at,
        freshness_status='FRESH' if fresh else ('STALE' if age is not None and age>=0 else 'UNKNOWN'),
        collection_status=value.collection_status,anomalies=anomalies,evidence=value.evidence)


def save_usage(session,config,actor,value):
    voucher_purchase.ensure_mock(config);voucher_purchase.owned_target(session,actor,value.voucher_id)
    row=session.get(VoucherTelemetryMock,value.voucher_id)
    if row:
        old=Usage.model_validate_json(row.payload)
        if old.observed_at and (not value.observed_at or value.observed_at<old.observed_at):raise HTTPException(409,'Snapshot lama ditolak')
        row.payload=value.model_dump_json();row.revision+=1;row.updated_at=now()
    else:session.add(VoucherTelemetryMock(voucher_id=value.voucher_id,payload=value.model_dump_json()))
    audit(session,config,actor,'MOCK_TELEMETRY',value.voucher_id);session.commit()
    return usage(session,config,actor,value.voucher_id)


def activate(session,config,actor,voucher_id,activated_at,event_id):
    voucher,_=voucher_purchase.owned_target(session,actor,voucher_id)
    row=session.get(VoucherTelemetryMock,voucher_id)
    if row:
        old=Usage.model_validate_json(row.payload)
        if old.activation_event_id==event_id:return usage(session,config,actor,voucher_id)
        if old.activated_at:raise HTTPException(409,'Voucher sudah diaktivasi; tidak memperpanjang atau reset kuota')
    return save_usage(session,config,actor,Usage(voucher_id=voucher_id,status='IN_USE',total_mb=voucher.quota_mb,
        used_mb=0,units_verified=True,lifecycle_verified=True,activation_event_id=event_id,
        activated_at=activated_at,expires_at=activated_at+timedelta(minutes=voucher.duration_minutes),
        current_clients=0,max_clients=voucher.max_devices,observed_at=now(),evidence='VERIFIED_FAKE_ACTIVATION_NOT_RUIJIE_LIVE'))


def owned_vouchers(session,config,actor,page=1):
    # Reuse ownership repository, including valid recovery claims; never a phone lookup.
    from app.db.models import BotOrder,BotOwnership
    from sqlalchemy import func
    query=select(MockHotspotVoucher).join(BotOrder,BotOrder.order_id==MockHotspotVoucher.order_id).join(BotOwnership,BotOwnership.account_id==BotOrder.account_id).where(BotOwnership.conversation_id==actor.id)
    total=session.scalar(select(func.count()).select_from(query.subquery()))
    rows=session.scalars(query.order_by(MockHotspotVoucher.created_at.desc()).offset((page-1)*10).limit(10)).all()
    return {'mode':'MOCK','page':page,'total':total,'items':[usage(session,config,actor,v.id) for v in rows]}


def preferences(session,config,actor,operational=None,marketing=None):
    row=session.get(NotificationPreference,actor.id)
    if operational is not None or marketing is not None:
        if row is None:row=NotificationPreference(conversation_id=actor.id,operational=False,marketing=False);session.add(row)
        if operational is not None:row.operational=operational
        if marketing is not None:row.marketing=marketing
        row.updated_at=now();audit(session,config,actor,'NOTIFICATION_CONSENT',actor.id);session.commit()
    return {'mode':'MOCK','operational':row.operational if row else False,'marketing':row.marketing if row else False}


MENU='SIMULASI BiConnect:\n1. Beli Voucher\n2. Daftar Paket\n3. Voucher Saya\n4. Cek Kuota\n5. Masa Aktif\n6. Perangkat Saya\n7. Laporkan MAC Terikat\n8. Riwayat Pembelian\n9. Bantuan WiFi\nKetik nama menu, Status Permintaan, Kirim Ulang Voucher, Hubungi Admin atau Pengaturan Notifikasi. Tidak perlu username.'


def command(session,config,actor,text):
    lower=text.strip().lower()
    if actor.state=='MENU':
        lower={'1':'beli voucher','2':'daftar paket','3':'voucher saya','4':'cek kuota','5':'cek masa aktif','6':'perangkat saya','7':'laporkan mac terikat','8':'riwayat pembelian','9':'bantuan wifi'}.get(lower,lower)
    if lower=='voucher sedang digunakan':return None,lower # Preserve verified session-recovery command.
    aliases={'beli voucher':'paket','daftar paket':'paket','riwayat pembelian':'riwayat','kirim ulang voucher':'kirim ulang','hubungi admin':'admin'}
    if lower in aliases:return None,aliases[lower]
    if lower in ('menu','halo','hai','mulai'):return MENU,lower
    if lower=='voucher saya':
        rows=owned_vouchers(session,config,actor)['items']
        return ('Voucher milik Anda (SIMULASI):\n'+'\n'.join(i['voucher_id']+' | '+i['package_code']+' | '+i['status'] for i in rows) if rows else 'Belum ada voucher milik Anda.'),lower
    if lower in ('status permintaan','periksa status permintaan'):
        from app.services import mac_requests
        rows=session.scalars(select(BotOutbox).where(BotOutbox.kind=='MAC_REQUEST',BotOutbox.conversation_id==actor.id).order_by(BotOutbox.created_at.desc()).limit(10)).all()
        return ('Permohonan MAC MOCK:\n'+'\n'.join(str(r.id)+' | '+mac_requests.view(session,config,r)['status'] for r in rows) if rows else 'Belum ada permohonan MAC pada percakapan ini.'),lower
    if lower in ('cek status mac','status mac','laporkan mac terikat','laporkan mac masih terikat','ajukan pelepasan mac','lepas mac lama','bantuan penggantian perangkat'):
        from app.services import mac_requests,session_recovery
        voucher_purchase.ensure_mock(config)
        if not config.session_recovery_mock_enabled:return 'Bantuan MAC MOCK belum diaktifkan. Hubungi admin; gateway nyata tidak diubah.',lower
        rows=owned_vouchers(session,config,actor)['items']
        selected=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M7_SELECTION',BotOutbox.reference==actor.id.hex))
        identifier=uuid.UUID(bot.decrypt(config,selected.body_ciphertext)) if selected else uuid.UUID(rows[0]['voucher_id']) if len(rows)==1 else None
        if not identifier:return ('Belum ada voucher milik Anda.' if not rows else 'Pilih voucher dengan mengetik voucher <ID>:\n'+'\n'.join(i['voucher_id'] for i in rows)),lower
        if lower in ('cek status mac','status mac'):
            session_recovery.authorized(session,actor,identifier,'MAC_STATUS')
            from app.db.models import VoucherSessionMock
            state=session.scalar(select(VoucherSessionMock).where(VoucherSessionMock.voucher_id==identifier))
            if not state:return 'Sesi dan binding MAC: UNKNOWN. Data Ruijie nyata belum tersedia; minta pemeriksaan admin.',lower
            return f"MOCK: sesi {'ONLINE' if state.online else 'OFFLINE'}; MAC {'BOUND' if state.bound_mac else 'UNBOUND'}; trafik {state.traffic_state}. Offline belum berarti MAC terlepas. Kuota dan masa aktif tidak diubah.",lower
        reason='CHANGE_DEVICE' if lower=='bantuan penggantian perangkat' else 'MAC_STILL_BOUND'
        request=mac_requests.submit(session,config,actor,identifier,uuid.uuid4().hex,reason)
        return f"Permohonan MAC MOCK {request['id']} tercatat: {request['status']}. Tunggu pemeriksaan admin. Tidak ada sesi diputus, reset kuota, atau perubahan gateway.",lower
    if lower.startswith(('b_','n_')):
        from app.services.notifications import choose
        return choose(session,config,actor,text.strip()),lower
    if lower in ('status jaringan','gateway','top traffic','cpu/ram','wan/lan','laporan harian','inventaris jaringan'):
        return 'Akses ditolak: perintah jaringan memerlukan autentikasi admin terpisah.',lower
    if lower in ('notifikasi aktif','notifikasi nonaktif','promosi aktif','promosi nonaktif'):
        preferences(session,config,actor,operational=lower=='notifikasi aktif' if lower.startswith('notifikasi') else None,
            marketing=lower=='promosi aktif' if lower.startswith('promosi') else None)
        return 'Preferensi notifikasi MOCK disimpan. Opt-out dihormati; tidak ada pesan nyata.',lower
    if lower=='pengaturan notifikasi':
        p=preferences(session,config,actor)
        return f"Notifikasi operasional: {p['operational']}; promosi: {p['marketing']}. Ketik notifikasi aktif/nonaktif atau promosi aktif/nonaktif. Persetujuan terpisah, default nonaktif.",lower
    if lower in ('bantuan wifi','voucher tidak bisa digunakan','kode voucher tidak diterima','internet lambat','wifi tidak terhubung','voucher kedaluwarsa','bantuan pembayaran'):
        case=uuid.uuid4().hex[:12];audit(session,config,actor,'SUPPORT_CASE',case)
        from app.services.voucher_operations import projection
        from app.services.network_intelligence import cached_snapshot,view
        from app.domain.m7 import NetworkSnapshot
        purchase=voucher_purchase.latest(session,actor)
        if purchase:
            info=projection(session,purchase)
            order_note=f"Pembayaran {info['payment_status']}; pengiriman {info['delivery_status']}. "
        else:order_note='Belum ada pesanan pada sesi ini. '
        cached=cached_snapshot(session,config)
        network_note='UNKNOWN'
        if cached:
            report=view(NetworkSnapshot.model_validate_json(cached.payload),now())
            network_note=','.join(d['status'] for d in report['devices'] if d['kind']=='Gateway') or 'UNKNOWN'
        return f'Kasus MOCK {case}: {order_note}Status Gateway MOCK: {network_note}. Pastikan dalam jangkauan Wi-Fi BiConnect; periksa riwayat. Login ulang memerlukan ownership, bukan reset voucher. Kondisi jaringan belum membuktikan penyebab lag. Pilih kirim ulang, login ulang, atau hubungi admin. Tidak ada perbaikan gateway otomatis.',lower
    wanted=lower in ('cek kuota','cek masa aktif','masa aktif','status voucher','cek status voucher','perangkat aktif','cek perangkat aktif','perangkat saya','cek perangkat saya')
    if lower.startswith('voucher '):
        try:identifier=uuid.UUID(text.split(' ',1)[1])
        except ValueError:return 'ID voucher tidak valid; gunakan daftar voucher milik Anda.',lower
        voucher_purchase.owned_target(session,actor,identifier)
        selection=bot.add_outbox(session,config,actor,'M7_SELECTION',actor.id.hex,str(identifier))
        selection.body_ciphertext=bot.encrypt(config,str(identifier));selection.status='SELECTED'
        return 'Voucher dipilih. Ketik Cek Kuota atau Cek Masa Aktif.',lower
    if wanted:
        rows=owned_vouchers(session,config,actor)['items']
        if not rows:return 'Belum ada voucher milik Anda.',lower
        selected=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M7_SELECTION',BotOutbox.reference==actor.id.hex))
        if selected:info=usage(session,config,actor,uuid.UUID(bot.decrypt(config,selected.body_ciphertext)))
        elif len(rows)==1:info=rows[0]
        else:return 'Pilih voucher dengan mengetik voucher <ID>:\n'+'\n'.join(i['voucher_id']+' | '+i['package_code'] for i in rows),lower
        total=info['total_mb'] if info['total_mb'] is not None else 'UNKNOWN'
        used=info['used_mb'] if info['used_mb'] is not None else 'UNKNOWN'
        observed=wib(info['observed_at']) if info['observed_at'] else 'UNKNOWN'
        return (f"SIMULASI {info['package_code']}: status {info['status']}; total {total} MB; digunakan {used} MB; sisa {info['quota_label']}. Perangkat aktif {info['active_devices'] if info['active_devices'] is not None else 'UNKNOWN'} / maksimal {info['max_devices'] if info['max_devices'] is not None else 'UNKNOWN'}. Berlaku: {info['expires_wib']}. Sumber MOCK, observasi {observed}; {info['freshness_status']}; {info['collection_status']}. Anomali: {', '.join(info['anomalies']) or 'tidak terdeteksi'}.",lower)
    return None,lower
