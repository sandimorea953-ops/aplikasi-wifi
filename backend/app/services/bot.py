"""Persistent local conversation engine; no WhatsApp or gateway network calls."""
from contextlib import contextmanager
import hashlib
import hmac
import json
import re
from threading import RLock
import uuid
from datetime import datetime, timezone, timedelta

from cryptography.fernet import Fernet
from fastapi import HTTPException, Response
from sqlalchemy import select, text
from app.api.orders import create_order, OrderCreate
from app.db.models import (BotConversation, BotAccount, BotOwnership, BotOrder, BotRenewal,
    BotMessage, BotOutbox, Order, MockHotspotVoucher, MockProvisioningRequest, MockCredentialDelivery, HotspotCredential)
from app.domain.packages import PACKAGES
from app.services.doku import create_mock_intent, mock_payment
from app.services.ruijie_mock import provision_mock_voucher, deliver_mock_credentials
from app.integrations.whatsapp import MockTransport

_local_lock=RLock()
USERNAME=re.compile(r'^[a-z][a-z0-9_]{3,19}$')
WARNING='SIMULASI - BUKAN PEMBAYARAN NYATA. Voucher MOCK tidak memberi akses Wi-Fi.'

def ensure_legacy_fixture(config):
    """Historical account regression only; never a customer purchase capability."""
    if config.environment!='test' or not config.bot_legacy_account_test_enabled:
        raise HTTPException(410,'Pembelian akun legacy dinonaktifkan. Gunakan pembelian voucher tanpa username.')

@contextmanager
def serialize(session):
    # Local simulator deliberately serializes transitions, including service commits.
    # PostgreSQL session advisory lock survives those commits and spans processes.
    if session.bind.dialect.name=='postgresql':
        with session.bind.connect() as connection:
            connection.execute(text("SELECT pg_advisory_lock(hashtext(CAST(current_schema() AS text) || '/bot-simulator-v1'))"));connection.commit()
            try: yield
            finally:
                session.rollback()
                connection.execute(text("SELECT pg_advisory_unlock(hashtext(CAST(current_schema() AS text) || '/bot-simulator-v1'))"));connection.commit()
    else:
        with _local_lock: yield

def encrypt(config, value):
    return Fernet(config.bot_encryption_key.get_secret_value().encode()).encrypt(value.encode()).decode()

def decrypt(config, value):
    return Fernet(config.bot_encryption_key.get_secret_value().encode()).decrypt(value.encode()).decode()

def digest(config, value):
    return hmac.new(config.bot_ownership_secret.get_secret_value().encode(),value.encode(),hashlib.sha256).hexdigest()

def ownership_key(config, account):
    return digest(config,'ownership:MOCK:v1:'+account.id.hex)

def owns(session, conversation, account):
    return session.scalar(select(BotOwnership.id).where(BotOwnership.conversation_id==conversation.id,BotOwnership.account_id==account.id)) is not None

def username_reserved(session, username):
    return (session.scalar(select(MockHotspotVoucher.id).where(MockHotspotVoucher.username==username)) is not None
        or session.scalar(select(HotspotCredential.id).where(HotspotCredential.username==username)) is not None)

def account_for(session, username):
    return session.scalar(select(BotAccount).where(BotAccount.username==username))

def latest(session, conversation):
    return session.scalar(select(BotOrder).where(BotOrder.conversation_id==conversation.id).order_by(BotOrder.sequence.desc()).limit(1))

def scope(conversation):return 'bot_mock:'+conversation.id.hex

def menu():
    return 'Halo! Selamat datang di BiConnect SIMULATOR. Pilih Beli Paket (ketik beli paket), status, batal, atau admin. Untuk menggunakan internet, pelanggan harus dalam jangkauan Wi-Fi BiConnect di Batalyon B Pelopor. Tidak ada afiliasi lokasi yang dinyatakan.'

def catalog():
    return '\n'.join(f'{i+1}. '+package_description(p)+(' [MOCK ONLY; Ruijie LIVE BLOCKED]' if p.mock_only else '') for i,p in enumerate(PACKAGES))

def package_description(p):
    """Shared catalogue text, no customer lookup or order side effects."""
    return f'{p.code}: {p.quota_mb//1024} GB, {str(p.duration_minutes//1440)+" hari" if p.duration_minutes>=1440 else str(p.duration_minutes//60)+" jam"}' + f', Rp{p.price_idr:,}. 5 Mbps, {p.max_devices} perangkat.'

def pilot_information(value):
    """Real-channel informational subset. Never calls MOCK checkout/account services."""
    text=value.strip().lower()
    unavailable='Pembelian voucher otomatis belum tersedia. Jangan melakukan pembayaran melalui bot ini. Tidak ada pesanan atau voucher dibuat.'
    if text in ('paket','katalog','packages','beli voucher','lihat paket'):
        return 'Katalog informasi BiConnect (belum dapat dibeli otomatis):\n'+'\n'.join(f'{i+1}. '+package_description(p)+(' Khusus simulasi, belum tersedia untuk layanan nyata.' if p.mock_only else '') for i,p in enumerate(PACKAGES))+'\n'+unavailable
    package=next((p for i,p in enumerate(PACKAGES) if text in (p.code.lower(),str(i+1))),None)
    if package:return package_description(package)+(' Profil khusus simulasi, belum tersedia untuk layanan nyata.' if package.mock_only else '')+'\n'+unavailable
    if text in ('bantuan','help','admin','hubungi admin'):
        return 'Bantuan BiConnect: WhatsApp bisnis 085121114667. Hotspot hanya dalam jangkauan Wi-Fi BiConnect di Batalyon B Pelopor; nama area tidak menyatakan afiliasi. Balasan ini pilot informasi, belum memeriksa akun, voucher atau jaringan nyata.'
    if text in ('halo','hai','hi','menu','mulai','menu utama'):
        return 'Halo! Selamat datang di BiConnect. Pilot informasi: pilih Paket atau Bantuan. Pembelian otomatis belum tersedia. Ketik STOP untuk berhenti.'
    if any(word in text for word in ('beli','bayar','paid','transfer','konfirmasi','voucher','kuota','masa aktif','perangkat','riwayat')):return unavailable+' Data voucher/kuota nyata belum terhubung; data simulator tidak digunakan.'
    return 'Pesan belum dikenali. Ketik Menu, Paket atau Bantuan. Pembelian otomatis belum tersedia. Ketik STOP untuk berhenti.'

def add_outbox(session, config, conversation, kind, reference, body):
    row=session.scalar(select(BotOutbox).where(BotOutbox.kind==kind,BotOutbox.reference==reference))
    if row is None:
        row=BotOutbox(conversation_id=conversation.id,kind=kind,reference=reference,body_ciphertext=encrypt(config,body))
        session.add(row);session.flush()
    return row

def run_outbox(session, row, transport):
    if row.status!='MOCK_DELIVERED':
        row.attempts+=1
        try: transport.deliver(row.id.hex)
        except Exception:
            row.status='MOCK_FAILED';session.commit()
            raise HTTPException(503,'Pengiriman simulasi gagal; retry aman') from None
        row.status='MOCK_DELIVERED';session.commit()
    return row

def confirm(session, config, conversation, *, context=None):
    ensure_legacy_fixture(config)
    sequence=context['sequence'] if context else conversation.sequence
    username=context['username'] if context else conversation.username
    package_code=context['package_code'] if context else conversation.package_code
    if not username or not USERNAME.fullmatch(username) or package_code not in {p.code for p in PACKAGES}:
        raise HTTPException(409,'Pilih paket dan username valid sebelum konfirmasi')
    binding=session.scalar(select(BotOrder).where(BotOrder.conversation_id==conversation.id,BotOrder.sequence==sequence))
    if binding is None:
        account=account_for(session,username)
        if account and account.creator_id!=conversation.id and not owns(session,conversation,account):
            raise HTTPException(403,'Verifikasi kepemilikan diperlukan')
        if account is None:
            if username_reserved(session,username):raise HTTPException(409,'Username tercatat di namespace lain; handoff admin diperlukan')
            account=BotAccount(username=username,creator_id=conversation.id)
            session.add(account);session.commit()
        prior=session.scalar(select(BotOrder.id).where(BotOrder.account_id==account.id))
        kind='RENEWAL' if account.active or prior else 'NEW'
        if kind=='RENEWAL' and not owns(session,conversation,account):
            raise HTTPException(403,'Verifikasi kepemilikan diperlukan')
        # Synthetic database customer identifier, never used to infer account ownership.
        number='081'+str(int(conversation.id.hex,16)%10**9).zfill(9)
        order=create_order(OrderCreate(whatsapp_number=number,package_code=package_code),Response(),
            scope(conversation),'bot-'+conversation.id.hex+'-'+str(sequence),session)
        binding=BotOrder(conversation_id=conversation.id,sequence=sequence,order_id=order.id,account_id=account.id,kind=kind)
        session.add(binding);session.commit()
    payment=create_mock_intent(session,binding.order_id,scope(conversation))
    if conversation.sequence==sequence:conversation.state='ORDER'
    if binding.stage in ('ORDER_CREATED','PENDING_PAYMENT'):
        binding.stage={'PENDING':'PENDING_PAYMENT','SUCCESS':'PAYMENT_VERIFIED','FAILED':'PAYMENT_FAILED','EXPIRED':'PAYMENT_EXPIRED','CANCELLED':'PAYMENT_CANCELLED'}[payment.status]
    session.commit()
    return f'{WARNING}\nOrder {binding.order_id}\nUsername {username}, {package_code}, Rp{payment.amount_idr:,}. Referensi {payment.merchant_order_id}. Gunakan kontrol pembayaran simulator. Teks sudah bayar bukan bukti pembayaran.'

def transition(session, config, conversation, value):
    if conversation.purchase_flow=='VOUCHER':
        from app.services.voucher_purchase import transition as voucher_transition
        return voucher_transition(session,config,conversation,value)
    ensure_legacy_fixture(config)
    command=value.strip().lower()
    if command in ('beli paket','beli'):command='paket'
    if command in ('voucher sedang digunakan','login ulang','pemulihan sesi'):
        return 'Bantuan voucher sedang digunakan: gunakan panel Pemulihan sesi MOCK. Verifikasi kepemilikan diperlukan; kode voucher atau nomor WhatsApp saja bukan izin. Pemeriksaan -> Kick Offline untuk sesi tersangkut tanpa trafik -> Unbind MAC terpisah bila perlu. Kuota dan masa aktif tidak direset. Jika sesi masih mengirim trafik atau identitas tidak pasti, hubungi admin. Tidak ada tindakan gateway otomatis dari pesan ini.'
    if command in ('halo','hai','hi','menu','mulai'):return menu()
    if command in ('sudah bayar','sudah transfer','paid'):
        return 'Status tidak diubah. Backend menunggu notifikasi SUCCESS simulator yang terautentikasi. Ketik status.'
    if command=='admin':
        conversation.state='HANDOFF'
        return 'Handoff dicatat sebagai permintaan bantuan lokal. Tidak ada pesan WhatsApp nyata dikirim. Hubungi pengelola melalui jalur yang Anda verifikasi sendiri.'
    if command=='batal':
        if conversation.state=='ORDER':return 'Pesanan sudah tercatat; pembatalan percakapan tidak mengubah pembayaran atau order. Gunakan status. Paket baru dapat dipilih melalui menu paket.'
        conversation.state='MENU';conversation.package_code=None;conversation.username=None
        return 'Pilihan sebelum konfirmasi dibatalkan. Belum ada order baru. Ketik paket.'
    if command=='status':
        binding=latest(session,conversation)
        if binding is None:return 'Belum ada pesanan dalam percakapan ini.'
        order=session.get(Order,binding.order_id);payment=mock_payment(session,order.id)
        return f'Order {order.id}: {order.status.value}; pembayaran {payment.status if payment else "BELUM_ADA"}; proses {binding.stage}. Status kuota dan masa aktif Ruijie nyata belum dapat diverifikasi.'
    current=latest(session,conversation)
    if current and current.stage not in ('MOCK_DELIVERED','PAYMENT_FAILED','PAYMENT_EXPIRED','PAYMENT_CANCELLED'):
        if command=='paket' or any(command in (str(i+1),p.code.lower()) for i,p in enumerate(PACKAGES)):
            return 'Selesaikan pesanan yang belum selesai atau periksa status sebelum memilih paket baru.'
    if command=='paket':
        conversation.state='PACKAGE';return catalog()+'\nPilih nomor 1-'+str(len(PACKAGES))+' atau kode paket.'
    package=next((p for i,p in enumerate(PACKAGES) if command in (str(i+1),p.code.lower())),None)
    if package:
        conversation.package_code=package.code;conversation.username=None;conversation.sequence+=1;conversation.state='USERNAME'
        return 'Masukkan username hotspot: 4-20 karakter, diawali huruf kecil, hanya a-z, 0-9, dan underscore. Jangan kirim password atau secret melalui chat.'
    if conversation.state=='USERNAME':
        if not USERNAME.fullmatch(command):return 'Format username tidak valid. Gunakan 4-20 karakter a-z, 0-9, underscore; awali huruf.'
        previous=latest(session,conversation)
        if previous:
            persistent=session.get(BotAccount,previous.account_id)
            if persistent.username!=command:
                return 'Percakapan ini memakai akun persisten. Gunakan username akun sebelumnya untuk perpanjangan atau hubungi admin; akun tidak diganti.'
        account=account_for(session,command);conversation.username=command
        if not account and username_reserved(session,command):
            conversation.state='HANDOFF'
            return 'Username sudah tercatat pada repository lain. Kepemilikan tidak dapat diverifikasi oleh simulator; hubungi admin. Tidak membuat akun duplikat.'
        if account and not (account.creator_id==conversation.id and not account.active and session.scalar(select(BotOrder.id).where(BotOrder.account_id==account.id)) is None):
            conversation.state='VERIFY'
            return 'Username sudah terdaftar pada repository MOCK. Gunakan jalur perpanjangan dan formulir verifikasi kunci kepemilikan. Nomor pengirim bukan bukti kepemilikan. Kuota/masa aktif nyata belum dapat diverifikasi.'
        conversation.state='CONFIRM'
        p=next(p for p in PACKAGES if p.code==conversation.package_code)
        return f'Username tersedia pada repository MOCK (bukan pemeriksaan Ruijie nyata). Buat akun baru {command}, {p.code}, {p.quota_mb//1024} GB, {p.duration_minutes} menit, Rp{p.price_idr:,}. Ketik konfirmasi atau batal.'
    if command=='konfirmasi' and conversation.state in ('CONFIRM','ORDER'):
        return confirm(session,config,conversation)
    if conversation.state=='VERIFY':return 'Verifikasi kepemilikan melalui formulir aman; jangan menempelkan kunci ke riwayat chat.'
    return 'Pesan belum dikenali. Ketik paket, status, batal, atau admin.'

def message(session, config, conversation, message_id, body, transport):
    if conversation.purchase_flow!='VOUCHER':ensure_legacy_fixture(config)
    fingerprint=digest(config,body)
    expired=False
    row=session.scalar(select(BotMessage).where(BotMessage.conversation_id==conversation.id,BotMessage.message_id==message_id))
    if row and row.fingerprint!=fingerprint:raise HTTPException(409,'Message ID dipakai untuk payload berbeda')
    if row is None:
        context=None
        expired=False
        if conversation.state in (('PACKAGE','CONFIRM') if conversation.purchase_flow=='VOUCHER' else ('PACKAGE','USERNAME','VERIFY','CONFIRM')):
            last=session.scalar(select(BotMessage.created_at).where(BotMessage.conversation_id==conversation.id).order_by(BotMessage.created_at.desc()).limit(1)) or conversation.created_at
            last=last.replace(tzinfo=timezone.utc) if last.tzinfo is None else last
            expired=datetime.now(timezone.utc)-last>timedelta(minutes=10 if conversation.purchase_flow=='VOUCHER' else 30)
            if expired:
                conversation.state='MENU';conversation.username=None;conversation.package_code=None
        from app.domain.conversation_intents import normalize
        confirmation=normalize(body) if conversation.purchase_flow=='VOUCHER' else body.strip().lower()
        if confirmation=='konfirmasi' and conversation.state in ('CONFIRM','ORDER'):
            data={'sequence':conversation.sequence,'package_code':conversation.package_code}
            if conversation.purchase_flow!='VOUCHER':data['username']=conversation.username
            context=encrypt(config,json.dumps(data))
        row=BotMessage(conversation_id=conversation.id,message_id=message_id,fingerprint=fingerprint,body_ciphertext=encrypt(config,body),checkout_context_ciphertext=context)
        session.add(row);session.commit()
    outbox=session.scalar(select(BotOutbox).where(BotOutbox.kind=='REPLY',BotOutbox.reference==str(row.id)))
    if outbox is None:
        if conversation.purchase_flow=='VOUCHER' and row.checkout_context_ciphertext:
            from app.services.voucher_purchase import confirm as confirm_voucher
            reply=confirm_voucher(session,config,conversation,context=json.loads(decrypt(config,row.checkout_context_ciphertext)))
        elif conversation.purchase_flow!='VOUCHER' and row.checkout_context_ciphertext:
            reply=confirm(session,config,conversation,context=json.loads(decrypt(config,row.checkout_context_ciphertext)))
        elif expired:
            minutes=10 if conversation.purchase_flow=='VOUCHER' else 30
            reply=f'Pilihan percakapan kedaluwarsa setelah {minutes} menit tanpa aktivitas. Ketik beli paket untuk memulai lagi; pembayaran/order lama tidak diubah.'
        else:
            reply=transition(session,config,conversation,body)
        outbox=add_outbox(session,config,conversation,'REPLY',str(row.id),reply)
        row.status='COMPLETED';session.commit()
    run_outbox(session,outbox,transport)
    return {'reply':decrypt(config,outbox.body_ciphertext),'message_id':message_id,'delivery_status':outbox.status}

def process_voucher(session, config, conversation, adapter, recipient, transport):
    if conversation.purchase_flow=='VOUCHER':
        from app.services.voucher_purchase import process
        return process(session,config,conversation,adapter,recipient,transport)
    ensure_legacy_fixture(config)
    binding=latest(session,conversation)
    if not binding:raise HTTPException(404,'Belum ada order')
    order=session.get(Order,binding.order_id)
    if order.status.value!='PAID':raise HTTPException(409,'Pembayaran belum terverifikasi')
    account=session.get(BotAccount,binding.account_id)
    if binding.kind=='RENEWAL':
        if not owns(session,conversation,account):raise HTTPException(403,'Kepemilikan diperlukan')
        renewal=session.scalar(select(BotRenewal).where(BotRenewal.order_id==order.id))
        if renewal is not None and renewal.status=='ACTIVATED_MOCK':
            notice=session.scalar(select(BotOutbox).where(BotOutbox.kind=='VOUCHER',BotOutbox.reference==str(order.id)))
            if notice:run_outbox(session,notice,transport)
            binding.stage='MOCK_DELIVERED';session.commit()
            return 'Perpanjangan MOCK sudah diproses; akun dan voucher lama tetap satu. Tidak ada pengiriman ganda.'
        if renewal is None:
            renewal=BotRenewal(account_id=account.id,order_id=order.id);session.add(renewal)
        binding.stage='RENEWAL_QUEUED';session.commit()
        return 'Perpanjangan MOCK masuk antrean. Paket lama tidak ditimpa. Aktivasi menunggu konfirmasi habis dari adapter mock; Ruijie nyata belum diverifikasi.'
    binding.stage='PROVISIONING';session.commit()
    try:
        provision_mock_voucher(session,order.id,scope(conversation),config.ruijie_mock_encryption_key,adapter,requested_username=account.username)
    except Exception:
        session.rollback();binding.stage='PROVISIONING_FAILED';session.commit()
        raise HTTPException(503,'Provisioning mock gagal; retry order yang sama') from None
    binding.stage='MOCK_VOUCHER_READY';account.active=True
    if not owns(session,conversation,account):session.add(BotOwnership(conversation_id=conversation.id,account_id=account.id))
    session.commit()
    try:deliver_mock_credentials(session,order.id,scope(conversation),config.ruijie_mock_encryption_key,recipient)
    except Exception:
        session.rollback();binding.stage='DELIVERY_FAILED';session.commit()
        raise HTTPException(503,'Delivery mock gagal; retry aman') from None
    notice=add_outbox(session,config,conversation,'VOUCHER',str(order.id),
        'Voucher MOCK siap untuk akun '+account.username+'. Pengiriman simulasi; tidak ada WhatsApp nyata. Password tidak diungkap melalui chat. Bukan voucher Wi-Fi aktif.')
    session.commit()
    try:run_outbox(session,notice,transport)
    except Exception:
        binding.stage='DELIVERY_FAILED';session.commit()
        raise
    binding.stage='MOCK_DELIVERED';session.commit()
    return decrypt(config,notice.body_ciphertext)

def snapshot(session, config, conversation, *, _legacy_projection=False):
    if conversation.purchase_flow=='VOUCHER' and not _legacy_projection:
        from app.services.voucher_purchase import snapshot as voucher_snapshot
        return voucher_snapshot(session,config,conversation)
    messages=session.scalars(select(BotMessage).where(BotMessage.conversation_id==conversation.id).order_by(BotMessage.created_at.desc(),BotMessage.id.desc()).limit(100)).all()
    history=[]
    for row in reversed(messages):
        history.append({'role':'customer','text':decrypt(config,row.body_ciphertext),'id':str(row.id),'time':row.created_at.isoformat()})
        reply=session.scalar(select(BotOutbox).where(BotOutbox.kind=='REPLY',BotOutbox.reference==str(row.id)))
        if reply:history.append({'role':'bot','text':decrypt(config,reply.body_ciphertext),'id':str(reply.id),'delivery_status':reply.status,'time':reply.created_at.isoformat()})
    notices=session.scalars(select(BotOutbox).where(BotOutbox.conversation_id==conversation.id,BotOutbox.kind=='VOUCHER').order_by(BotOutbox.created_at).limit(100)).all()
    for notice in notices:history.append({'role':'bot','text':decrypt(config,notice.body_ciphertext),'id':str(notice.id),'delivery_status':notice.status,'time':notice.created_at.isoformat()})
    history.sort(key=lambda item:item['time'])
    binding=latest(session,conversation)
    status=None
    if binding:
        order=session.get(Order,binding.order_id);payment=mock_payment(session,order.id)
        status={'order_id':str(order.id),'package_code':order.package_code,'amount_idr':order.price_idr,'order_status':order.status.value,
            'payment_status':payment.status if payment else 'NOT_CREATED','stage':binding.stage,'kind':binding.kind,
            'username':session.get(BotAccount,binding.account_id).username}
    return {'simulation':True,'greeting':menu(),'label':conversation.label,'state':conversation.state,'username':conversation.username,'history':history,'order':status,'warning':WARNING}
