"""Voucher-first local checkout and inventory allocation; no real provider transport."""
import hashlib
import hmac
import json
import uuid
from cryptography.fernet import Fernet,InvalidToken
from fastapi import HTTPException,Response
from sqlalchemy import select,func,or_
from app.api.orders import OrderCreate,create_order
from app.core.encryption import encrypt_password
from app.core.security import is_valid_hotspot_password
from app.db.models import (VoucherInventory,VoucherStockBatch,VoucherPurchase,BotAccount,BotOrder,BotOwnership,
    MockHotspotVoucher,MockCredentialDelivery,Order,Payment,DokuMockEvent,now)
from app.domain.packages import PACKAGES
from app.services import bot
from app.services import inventory_audit as audit
from sqlalchemy.exc import DBAPIError
from app.services.doku import create_mock_intent,mock_payment
from app.services.ruijie_mock import eligible_job,validate_profile,deliver_mock_credentials
from app.integrations.ruijie_mock import MockVoucherUnavailable

WARNING='SIMULASI - BUKAN PEMBAYARAN NYATA. Voucher MOCK bukan akses Wi-Fi aktif.'

def ensure_mock(config):
    if config.environment not in ('development','test') or config.ruijie_mode!='mock' or config.ruijie_production_enabled:
        raise HTTPException(503,'Pembelian voucher hanya mendukung MOCK lokal')

def latest(session,conversation):
    return session.scalar(select(VoucherPurchase).where(VoucherPurchase.conversation_id==conversation.id).order_by(VoucherPurchase.sequence.desc()).limit(1))

def confirm(session,config,conversation,*,context=None):
    ensure_mock(config)
    sequence=context['sequence'] if context else conversation.sequence
    package_code=context['package_code'] if context else conversation.package_code
    purchase=session.scalar(select(VoucherPurchase).where(VoucherPurchase.conversation_id==conversation.id,VoucherPurchase.sequence==sequence))
    if purchase is None:
        if not package_code:raise HTTPException(409,'Pilih paket lebih dahulu')
        number='081'+str(int(conversation.id.hex,16)%10**9).zfill(9)
        order=create_order(OrderCreate(whatsapp_number=number,package_code=package_code),Response(),bot.scope(conversation),
            'voucher-'+conversation.id.hex+'-'+str(sequence),session)
        purchase=VoucherPurchase(conversation_id=conversation.id,sequence=sequence,order_id=order.id)
        session.add(purchase);session.commit()
    payment=create_mock_intent(session,purchase.order_id,bot.scope(conversation))
    if conversation.sequence==sequence:conversation.state='ORDER'
    if purchase.stage in ('ORDER_CREATED','PENDING_PAYMENT'):
        purchase.stage={'PENDING':'PENDING_PAYMENT','SUCCESS':'PAYMENT_VERIFIED','FAILED':'PAYMENT_FAILED','EXPIRED':'PAYMENT_EXPIRED','CANCELLED':'PAYMENT_CANCELLED'}[payment.status]
    session.commit()
    return f'{WARNING}\nOrder voucher {purchase.order_id}: {package_code}, Rp{payment.amount_idr:,}. Referensi {payment.merchant_order_id}. Setelah SUCCESS terverifikasi, voucher dialokasikan dari inventory; jika stok kosong dibuat Ruijie MOCK. Tidak perlu memilih username. Klaim sudah bayar tidak mengubah status.'

def transition(session,config,conversation,value):
    from app.domain.conversation_intents import normalize
    ensure_mock(config);command=normalize(value)
    from app.services.self_service import command as self_service_command
    reply,command=self_service_command(session,config,conversation,command)
    if reply is not None:
        if command in ('menu','halo','hai','mulai'):conversation.state='MENU';conversation.package_code=None
        return reply
    if command in ('beli','pesan') and conversation.state=='CONFIRM' and conversation.package_code:
        p=next(p for p in PACKAGES if p.code==conversation.package_code)
        return 'Ringkasan SIMULASI: '+bot.package_description(p)+' Ketik konfirmasi atau batal. Belum ada pembayaran nyata.'
    if command in ('beli paket','beli'):command='paket'
    import re
    history_match=re.fullmatch(r'riwayat(?: halaman)? (\d{1,3})',command)
    if history_match:
        from app.services import voucher_operations as operations
        page=int(history_match[1])
        if page<1:return 'Halaman riwayat harus mulai dari 1.'
        result=operations.history(session,conversation,page=page)
        return f'Riwayat SIMULASI halaman {page} (total {result["total"]}):\n'+'\n'.join(f'{r["order_id"]} | {r["package_code"]} | Rp{r["amount_idr"]:,} | {r["payment_status"]}' for r in result['items'])
    if command in ('riwayat','riwayat pembelian','pembayaran','pengiriman','kirim ulang','batalkan pesanan'):
        from app.services import voucher_operations as operations
        if command in ('riwayat','riwayat pembelian'):
            rows=operations.history(session,conversation)['items']
            return 'Riwayat SIMULASI:\n'+'\n'.join(f"{r['order_id']} | {r['package_code']} | Rp{r['amount_idr']:,} | {r['payment_status']} | {r['delivery_status']}" for r in rows) if rows else 'Belum ada riwayat pembelian voucher.'
        current=latest(session,conversation)
        if not current:return 'Belum ada pesanan voucher.'
        if command=='batalkan pesanan':
            operations.cancel(session,config,conversation,current.order_id)
            return 'Pesanan belum dibayar dibatalkan (SIMULASI).'
        if command=='kirim ulang':return 'Gunakan tombol Kirim ulang MOCK pada detail pesanan. Kepemilikan sesi diperiksa; voucher yang sama digunakan, tanpa alokasi baru.'
        result=operations.projection(session,current)
        return f"SIMULASI: pembayaran {result['payment_status']}; pengiriman {result['delivery_status']}. Aktivasi, kuota tersisa, dan kedaluwarsa: UNKNOWN."
    if command in ('voucher sedang digunakan','login ulang','pemulihan sesi'):
        return 'Bantuan voucher sedang digunakan: gunakan panel Pemulihan sesi MOCK. Verifikasi kepemilikan voucher diperlukan; mengetahui kode saja bukan izin. Pemeriksaan -> Kick Offline untuk sesi tersangkut tanpa trafik -> Unbind MAC terpisah bila perlu. Kuota dan masa aktif tidak direset. Tidak ada tindakan gateway otomatis dari pesan ini.'
    if command in ('halo','hai','hi','menu','mulai'):
        conversation.state='MENU';conversation.package_code=None
        return 'Halo! BiConnect SIMULATOR voucher hotspot. Pilih paket -> konfirmasi -> DOKU mock -> alokasi inventory atau pembuatan Ruijie mock -> pengiriman simulasi. Tidak perlu username. Ketik paket, status, batal, atau admin. Penggunaan nyata harus dalam jangkauan Wi-Fi BiConnect di Batalyon B Pelopor.'
    if command in ('sudah bayar','sudah transfer','paid'):return 'Status tidak diubah. Backend menunggu notifikasi SUCCESS simulator terautentikasi.'
    if command=='admin':
        conversation.state='HANDOFF';return 'Handoff dicatat untuk pemeriksaan admin lokal. Tidak mengirim WhatsApp nyata.'
    if command=='batal':
        if conversation.state=='ORDER':return 'Pesanan sudah tercatat. Membatalkan chat tidak mengubah pembayaran; periksa status.'
        conversation.state='MENU';conversation.package_code=None
        return 'Pilihan dibatalkan sebelum konfirmasi. Belum ada order baru.'
    if command=='status':
        purchase=latest(session,conversation)
        if not purchase:return 'Belum ada pesanan voucher dalam percakapan ini.'
        order=session.get(Order,purchase.order_id);payment=mock_payment(session,order.id)
        return f'Order voucher {order.id}: {order.package_code}, Rp{order.price_idr:,}; {order.status.value}; pembayaran {payment.status if payment else "BELUM_ADA"}; proses {purchase.stage}. Semua SIMULASI.'
    if command=='paket':conversation.state='PACKAGE';return bot.catalog()+'\nPilih nomor 1-8 atau kode paket; tidak perlu username. Beli lagi membuat voucher baru, bukan memperpanjang voucher lama.'
    if command.isdigit() and conversation.state not in ('PACKAGE','CONFIRM'):
        return 'Pilihan angka di luar katalog aktif. Ketik Paket atau Menu.'
    package=next((p for i,p in enumerate(PACKAGES) if command in (str(i+1),p.code.lower())),None)
    if package:
        conversation.sequence+=1;conversation.package_code=package.code;conversation.state='CONFIRM';conversation.username=None
        return f'Ringkasan voucher: {package.code}, {package.quota_mb//1024} GB, {package.duration_minutes} menit, Rp{package.price_idr:,}, 5 Mbps, {package.max_devices} perangkat. Ketik konfirmasi atau batal. Tidak perlu memilih username.'
    if command=='konfirmasi' and conversation.state in ('CONFIRM','ORDER'):return confirm(session,config,conversation)
    return 'Pesan belum dikenali. Pilih paket, konfirmasi, status, batal atau admin. Pembelian voucher tidak meminta username.'

def make_stock(session,config,package,adapter,batch_id=None,seed=None):
    for _ in range(5):
        identifier=seed or uuid.uuid4();candidate=adapter.prepare(identifier)
        code=candidate.password.get_secret_value()
        if candidate.username!='mock-'+identifier.hex or not is_valid_hotspot_password(code):raise MockVoucherUnavailable('Invalid mock voucher code')
        fingerprint=bot.digest(config,'inventory-code-v1:'+code)
        if session.scalar(select(VoucherInventory.id).where(VoucherInventory.code_fingerprint==fingerprint)):
            seed=None;continue
        stock=VoucherInventory(id=uuid.uuid4(),batch_id=batch_id,package_code=package.code,user_group_id=package.user_group_id,
            quota_mb=package.quota_mb,duration_minutes=package.duration_minutes,speed_mbps=package.speed_mbps,max_devices=package.max_devices,
            code_ciphertext=encrypt_password(code,config.ruijie_mock_encryption_key.get_secret_value()),code_fingerprint=fingerprint,status='AVAILABLE')
        session.add(stock);session.flush()
        audit.record(session,package.code,'STOCK_CREATED_MOCK','OPERATOR_BATCH' if batch_id else 'EMPTY_INVENTORY_FALLBACK',stock=stock,after='AVAILABLE')
        if batch_id:audit.record(session,package.code,'STOCK_IMPORTED','OPERATOR_BATCH',stock=stock,after='AVAILABLE')
        return stock
    raise MockVoucherUnavailable('Mock code collision retry limit')

def seed_stock(session,config,package_code,quantity,request_key,adapter):
    ensure_mock(config)
    package=next((p for p in PACKAGES if p.code==package_code),None)
    if package is None:raise HTTPException(422,'Kode paket tidak valid')
    fingerprint=hashlib.sha256(json.dumps([package_code,quantity]).encode()).hexdigest()
    batch=session.scalar(select(VoucherStockBatch).where(VoucherStockBatch.request_key==request_key))
    if batch:
        if batch.fingerprint!=fingerprint:raise HTTPException(409,'Stock request key berkonflik')
        return {'mode':'MOCK','batch_id':batch.id,'quantity':quantity,'duplicate':True}
    try:audit.coordinate(session,package_code)
    except audit.InventoryBusy:
        session.rollback();raise HTTPException(503,'Inventory sedang digunakan; retry batch yang sama') from None
    batch=VoucherStockBatch(request_key=request_key,fingerprint=fingerprint);session.add(batch);session.flush()
    try:
        for _ in range(quantity):make_stock(session,config,package,adapter,batch.id)
        session.commit()
    except Exception:
        session.rollback();raise HTTPException(503,'Pembuatan stok MOCK gagal; retry batch yang sama') from None
    return {'mode':'MOCK','batch_id':batch.id,'quantity':quantity,'duplicate':False}

def inventory_summary(session):
    rows=session.execute(select(VoucherInventory.package_code,VoucherInventory.status,func.count()).where(or_(VoucherInventory.status!='AVAILABLE',VoucherInventory.expires_at.is_(None),VoucherInventory.expires_at>now())).group_by(VoucherInventory.package_code,VoucherInventory.status)).all()
    return {'mode':'MOCK','items':[{'package_code':p.code,'available':sum(n for code,status,n in rows if code==p.code and status=='AVAILABLE'),
        'allocated':sum(n for code,status,n in rows if code==p.code and status=='ALLOCATED')} for p in PACKAGES]}

def process(session,config,conversation,adapter,recipient,transport,*,selected=None):
    ensure_mock(config);purchase=selected or latest(session,conversation)
    if purchase and purchase.conversation_id!=conversation.id:raise HTTPException(404,'Pesanan tidak ditemukan')
    if not purchase:raise HTTPException(404,'Belum ada order voucher')
    order=session.get(Order,purchase.order_id)
    try:
        job=eligible_job(session,order);validate_profile(order)
    except Exception:raise HTTPException(409,'Pembayaran DOKU mock terverifikasi dan profil valid diperlukan') from None
    if not session.scalar(select(DokuMockEvent.id).join(Payment,Payment.id==DokuMockEvent.payment_id).where(Payment.order_id==order.id,Payment.paid_at.is_not(None),DokuMockEvent.status=='SUCCESS')):
        raise HTTPException(409,'Bukti verifikasi pembayaran belum tersedia')
    if purchase.inventory_id is None:
        stock=None;source=None;checking_stock=False;empty_confirmed=False;reserved_existing=False
        try:
            stock=audit.candidate(session,order.package_code)
            source='INVENTORY'
            while stock is not None and stock.expires_at is not None:
                from datetime import timezone
                expiry=stock.expires_at.replace(tzinfo=timezone.utc) if stock.expires_at.tzinfo is None else stock.expires_at
                if expiry>now():break
                stock.status='DISABLED'
                audit.record(session,order.package_code,'STOCK_EXPIRED','STOCK_EXPIRY_REACHED',stock,order,job,'AVAILABLE','DISABLED')
                session.flush();stock=audit.candidate(session,order.package_code)
            if stock is None:
                available_count=audit.count_available(session,order.package_code)
                if available_count!=0:raise audit.InventoryBusy()
                empty_confirmed=True;empty_decision_at=now()
                audit.record(session,order.package_code,'STOCK_EMPTY_CONFIRMED','NO_AVAILABLE_ROWS',order=order,job=job,count=0,at=empty_decision_at)
                audit.record(session,order.package_code,'FALLBACK_REQUESTED','NO_AVAILABLE_ROWS',order=order,job=job,count=0,at=empty_decision_at)
                package=next(p for p in PACKAGES if p.code==order.package_code)
                stock=make_stock(session,config,package,adapter,seed=order.id);source='RUIJIE_MOCK_CREATED'
            checking_stock=True
            if (stock.user_group_id,stock.quota_mb,stock.duration_minutes,stock.speed_mbps,stock.max_devices)!=(order.user_group_id,order.quota_mb,order.duration_minutes,5,order.max_devices):
                raise ValueError('Stock profile mismatch')
            decoded=Fernet(config.ruijie_mock_encryption_key.get_secret_value().encode()).decrypt(stock.code_ciphertext.encode()).decode()
            if not is_valid_hotspot_password(decoded) or not hmac.compare_digest(stock.code_fingerprint,bot.digest(config,'inventory-code-v1:'+decoded)):
                raise ValueError('Invalid encrypted stock')
            del decoded
            checking_stock=False
            # All allocation/ownership/job/outbox records commit atomically. No code is exposed in metadata.
            audit.record(session,order.package_code,'STOCK_RESERVED','VERIFIED_PAYMENT',stock,order,job,'AVAILABLE','RESERVED')
            audit.record(session,order.package_code,'STOCK_ALLOCATED','VERIFIED_PAYMENT',stock,order,job,'RESERVED','ALLOCATED')
            if source=='RUIJIE_MOCK_CREATED':audit.record(session,order.package_code,'FALLBACK_COMPLETED','MOCK_CREATED',stock,order,job)
            reserved_existing=source=='INVENTORY'
            stock.status='ALLOCATED';stock.allocated_order_id=order.id;stock.allocated_at=now()
            purchase.inventory_id=stock.id;purchase.allocation_source=source;purchase.stage='VOUCHER_ALLOCATED'
            voucher=MockHotspotVoucher(order_id=order.id,job_id=job.id,username='mock-stock-'+stock.id.hex,
                password_ciphertext=stock.code_ciphertext,package_code=order.package_code,user_group_id=order.user_group_id,
                quota_mb=order.quota_mb,duration_minutes=order.duration_minutes,speed_mbps=5,max_devices=order.max_devices)
            session.add(voucher);session.flush();session.add(MockCredentialDelivery(voucher_id=voucher.id))
            # Technical UUID bridge preserves the already-tested recovery joins. Never looked up by user-selected username.
            bridge=BotAccount(username='stock_'+stock.id.hex[:20],creator_id=conversation.id,active=True)
            session.add(bridge);session.flush()
            session.add(BotOrder(conversation_id=conversation.id,sequence=purchase.sequence,order_id=order.id,account_id=bridge.id,kind='NEW',stage='MOCK_COMPLETED'))
            session.add(BotOwnership(conversation_id=conversation.id,account_id=bridge.id))
            job.status='MOCK_COMPLETED';job.result_reference='MOCK-INVENTORY-'+stock.id.hex;job.attempts+=1
            session.commit()
        except Exception as error:
            locked=isinstance(error,audit.InventoryBusy) or (isinstance(error,DBAPIError) and getattr(error.orig,'sqlstate',None)=='55P03')
            session.rollback()
            fallback_failure='ALLOCATION_TRANSACTION_FAILED' if source=='RUIJIE_MOCK_CREATED' else 'MOCK_FACTORY_FAILED'
            reason='RETRY_AFTER_LOCK' if locked else (fallback_failure if empty_confirmed else ('PROFILE_OR_CIPHERTEXT_CHECK_FAILED' if checking_stock else 'STOCK_CHECK_OR_TRANSACTION_FAILED'))
            audit.record(session,order.package_code,'STOCK_LOCKED' if locked else 'ALLOCATION_FAILED',reason,order=order,job=job)
            if reserved_existing:
                audit.record(session,order.package_code,'STOCK_RELEASED','ALLOCATION_TRANSACTION_ROLLED_BACK',stock,order,job,'RESERVED','AVAILABLE')
            if not locked and checking_stock and source=='INVENTORY':
                try:
                    with session.begin_nested():
                        audit.coordinate(session,order.package_code)
                        damaged=session.scalar(select(VoucherInventory).where(VoucherInventory.id==stock.id).with_for_update(nowait=True).execution_options(populate_existing=True))
                        if damaged.status=='AVAILABLE':
                            audit.record(session,order.package_code,'STOCK_INVALIDATED','PROFILE_OR_CIPHERTEXT_CHECK_FAILED',damaged,order,job,'AVAILABLE','DISABLED')
                            damaged.status='DISABLED'
                except (audit.InventoryBusy,DBAPIError):
                    audit.record(session,order.package_code,'STOCK_LOCKED','QUARANTINE_DEFERRED',order=order,job=job)
            if not locked and empty_confirmed:
                audit.record(session,order.package_code,'STOCK_EMPTY_CONFIRMED','NO_AVAILABLE_ROWS',order=order,job=job,count=0,at=empty_decision_at)
                audit.record(session,order.package_code,'FALLBACK_REQUESTED','NO_AVAILABLE_ROWS',order=order,job=job,count=0,at=empty_decision_at)
                audit.record(session,order.package_code,'FALLBACK_FAILED',fallback_failure,order=order,job=job)
            purchase.stage='INVENTORY_DEFERRED' if locked else 'ALLOCATION_FAILED';session.commit()
            raise HTTPException(503,'Inventory sedang dikunci; fulfillment ditunda. Retry order yang sama setelah lock dilepas.' if locked else 'Alokasi/pembuatan voucher MOCK gagal; retry order yang sama',headers={'Retry-After':'2'}) from None
    try:deliver_mock_credentials(session,order.id,bot.scope(conversation),config.ruijie_mock_encryption_key,recipient)
    except Exception:
        session.rollback();purchase.stage='DELIVERY_FAILED';session.commit()
        raise HTTPException(503,'Pengiriman MOCK gagal; alokasi tersimpan, retry tidak mengambil stok baru') from None
    voucher=session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==order.id))
    notice=bot.add_outbox(session,config,conversation,'VOUCHER',str(order.id),'Voucher MOCK #'+voucher.id.hex[:8]+' siap. Pengiriman simulasi selesai. Simpan bukti kepemilikan dari panel voucher; kode tidak dimasukkan ke chat. Bukan voucher Wi-Fi aktif.')
    session.commit()
    try:bot.run_outbox(session,notice,transport)
    except Exception:
        purchase.stage='DELIVERY_FAILED';session.commit()
        raise
    purchase.stage='MOCK_DELIVERED';session.commit()
    return bot.decrypt(config,notice.body_ciphertext)

def snapshot(session,config,conversation):
    result=bot.snapshot(session,config,conversation,_legacy_projection=True)
    result.pop('username',None);result['flow']='VOUCHER'
    result['greeting']='Halo! Pilih paket -> konfirmasi -> DOKU mock -> alokasi voucher -> pengiriman simulasi. Tidak perlu username.'
    result['ownership_count']=session.scalar(select(func.count()).select_from(BotOwnership).where(BotOwnership.conversation_id==conversation.id))
    purchase=latest(session,conversation);result['order']=None
    if purchase:
        order=session.get(Order,purchase.order_id);payment=mock_payment(session,order.id)
        voucher=session.scalar(select(MockHotspotVoucher).where(MockHotspotVoucher.order_id==order.id))
        result['order']={'order_id':str(order.id),'package_code':order.package_code,'amount_idr':order.price_idr,'order_status':order.status.value,
            'payment_status':payment.status if payment else 'NOT_CREATED','stage':purchase.stage,'kind':'VOUCHER_PURCHASE',
            'voucher_id':str(voucher.id) if voucher else None,'allocation_source':purchase.allocation_source}
    return result

def owned_target(session,conversation,voucher_id,creator_only=False):
    voucher=session.get(MockHotspotVoucher,voucher_id)
    binding=session.scalar(select(BotOrder).where(BotOrder.order_id==voucher.order_id,BotOrder.kind=='NEW')) if voucher else None
    bridge=session.get(BotAccount,binding.account_id) if binding else None
    if not bridge or not bot.owns(session,conversation,bridge) or (creator_only and bridge.creator_id!=conversation.id):
        raise HTTPException(404,'Voucher tidak ditemukan atau kepemilikan belum terverifikasi')
    return voucher,bridge

def proof_key(session,config,voucher,bridge):
    stock=session.scalar(select(VoucherInventory).where(VoucherInventory.allocated_order_id==voucher.order_id))
    return bot.digest(config,'voucher-ownership-v1:'+voucher.id.hex) if stock else bot.ownership_key(config,bridge)

def claim(session,config,conversation,voucher_id,proof):
    if conversation.verify_failures>=5:raise HTTPException(429,'Batas verifikasi tercapai; hubungi admin')
    voucher=session.get(MockHotspotVoucher,voucher_id)
    binding=session.scalar(select(BotOrder).where(BotOrder.order_id==voucher.order_id,BotOrder.kind=='NEW')) if voucher else None
    bridge=session.get(BotAccount,binding.account_id) if binding else None
    valid=bridge and hmac.compare_digest(proof.encode(),proof_key(session,config,voucher,bridge).encode())
    if not valid:
        conversation.verify_failures+=1;session.commit();raise HTTPException(403,'Bukti kepemilikan voucher tidak valid')
    if not bot.owns(session,conversation,bridge):session.add(BotOwnership(conversation_id=conversation.id,account_id=bridge.id))
    conversation.verify_failures=0;session.commit()
    return {'mode':'MOCK','reply':'Kepemilikan voucher terverifikasi. Bantuan login ulang tersedia tanpa username atau pembelian baru.'}

def reveal_code(session,config,conversation,voucher_id):
    voucher,bridge=owned_target(session,conversation,voucher_id)
    stock=session.scalar(select(VoucherInventory).where(VoucherInventory.allocated_order_id==voucher.order_id,VoucherInventory.status=='ALLOCATED'))
    delivery=session.scalar(select(MockCredentialDelivery).where(MockCredentialDelivery.voucher_id==voucher.id,MockCredentialDelivery.status=='MOCK_DELIVERED'))
    if not stock or not delivery:raise HTTPException(409,'Kode voucher belum tersedia untuk pengungkapan terbatas')
    try:
        code=Fernet(config.ruijie_mock_encryption_key.get_secret_value().encode()).decrypt(stock.code_ciphertext.encode()).decode()
        if not is_valid_hotspot_password(code) or not hmac.compare_digest(stock.code_fingerprint,bot.digest(config,'inventory-code-v1:'+code)):raise ValueError()
    except (InvalidToken,ValueError,UnicodeError):raise HTTPException(503,'Kode MOCK tidak dapat dibuka; kredensial tidak dicetak') from None
    return {'mode':'MOCK','voucher_id':str(voucher.id),'code':code,'warning':'KODE VOUCHER MOCK - bukan akses Wi-Fi aktif. Jangan kirim ke chat/log.'}
