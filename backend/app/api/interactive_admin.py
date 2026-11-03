"""Server-authenticated native admin menu, read-only MOCK. No phone authorization."""
import hmac
import time
import secrets
from fastapi import APIRouter,Depends,Request,HTTPException
from sqlalchemy import select,func
from app.core.admin_auth import require_admin
from app.api.bot import Strict
from app.db.session import get_session
from app.db.models import Order,Payment,MockHotspotVoucher,BotOutbox
from app.services import bot,voucher_purchase
from app.domain.interactive_messages import list_message
from pydantic import Field

router=APIRouter(dependencies=[Depends(require_admin)])
CHOICES=[('admin_network','Monitoring Jaringan'),('admin_devices','Status Perangkat'),
    ('admin_bandwidth','Top Bandwidth'),('admin_orders','Daftar Pesanan'),('admin_pending','Pending Payment'),
    ('admin_vouchers','Voucher'),('admin_unbind','Permintaan Unbind'),('admin_support','Tiket Bantuan'),('admin_bot','Status Bot')]
class Selection(Strict):
    context_id:str=Field(min_length=1,max_length=180)
    selection_id:str=Field(min_length=1,max_length=200)

def scope(config):
    voucher_purchase.ensure_mock(config)
    if not config.bot_ownership_secret or not config.admin_username:raise HTTPException(503,'Menu admin MOCK belum dikonfigurasi')
    return config.admin_username
def signature(config,value):return bot.digest(config,'native-admin:'+scope(config)+':'+value)

@router.post('/interactive/menu')
def menu(request:Request):
    config=request.app.state.settings;scope(config)
    value=str(int(time.time()))+'.'+secrets.token_hex(8)
    token=value+'.'+signature(config,value)
    rows=[{'id':'ad10.'+token+'.'+i,'title':title,'description':'Read-only · MOCK / DATABASE'} for i,title in CHOICES]
    return {'mode':'MOCK','read_only':True,'context_id':token,'interactive':list_message('Menu administrator terautentikasi. Tidak ada reset, refund, kick atau unbind nyata.',rows,'Menu Admin','BiConnect Admin')}

@router.post('/interactive/select')
def choose(payload:Selection,request:Request,session=Depends(get_session)):
    config=request.app.state.settings;scope(config)
    try:
        stamp,nonce,sig=payload.context_id.split('.')
        age=time.time()-int(stamp)
        if not 0<=age<600 or not hmac.compare_digest(sig,signature(config,stamp+'.'+nonce)):raise ValueError()
        prefix='ad10.'+payload.context_id+'.'
        if not payload.selection_id.startswith(prefix):raise ValueError()
        action=payload.selection_id[len(prefix):]
        if action not in dict(CHOICES):raise ValueError()
    except (ValueError,TypeError):raise HTTPException(403,'Konteks/otorisasi menu admin tidak valid') from None
    if action=='admin_orders':text='Pesanan DATABASE: '+str(session.scalar(select(func.count()).select_from(Order)))
    elif action=='admin_pending':text='Pembayaran DATABASE PENDING (semua provider; bukan pendapatan): '+str(session.scalar(select(func.count()).select_from(Payment).where(Payment.status=='PENDING')))
    elif action=='admin_vouchers':text='Voucher MOCK: '+str(session.scalar(select(func.count()).select_from(MockHotspotVoucher)))
    elif action in ('admin_unbind','admin_support'):
        kind='MAC_REQUEST' if action=='admin_unbind' else 'M7_AUDIT'
        text='Catatan audit MOCK untuk diperiksa di dashboard: '+str(session.scalar(select(func.count()).select_from(BotOutbox).where(BotOutbox.kind==kind)))
    elif action=='admin_bot':text='DEMO/MOCK. Kanal API.CO.ID LIVE terpisah dan tidak diaktifkan oleh menu ini.'
    else:
        from app.services.network_intelligence import command
        text=command(session,config,{'admin_network':'RINGKASAN_JARINGAN','admin_devices':'GATEWAY','admin_bandwidth':'TOP_TRAFFIC'}[action])['message']
    return {'mode':'MOCK','read_only':True,'action':action,'text':text,'live_mutation':False}
