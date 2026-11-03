"""M7 MOCK-only monitoring. Saved observations are evidence, not live polling."""
from datetime import timedelta
import hashlib,json,secrets,uuid
from fastapi import HTTPException
from sqlalchemy import select,func
from app.db.models import NetworkObservationMock,BotConversation,BotOutbox,NotificationJob,now
from app.domain.m7 import NetworkSnapshot
from app.services import bot,voucher_purchase,notifications,self_service
from app.services.voucher_operations import reconciliation


COMMANDS=('RINGKASAN_JARINGAN','GATEWAY','ACCESS_POINTS','SWITCH','PENGGUNA_ONLINE','TRAFIK','TOP_TRAFFIC',
    'CPU_RAM','WAN_LAN','PORT_POE','RIWAYAT_GANGGUAN','INVENTORY','VOUCHER_STATUS','PESANAN_BERMASALAH','LAPORAN_HARIAN','BANTUAN')


def cached_snapshot(session,config):
    # Config scope changes must not relabel cached data from another tenant/network.
    for row in session.scalars(select(NetworkObservationMock).order_by(NetworkObservationMock.observed_at.desc()).limit(500)):
        value=NetworkSnapshot.model_validate_json(row.payload)
        if value.tenant_id==config.ruijie_open_api_expected_tenant_id and value.network_id==config.ruijie_open_api_group_id:return row
    return None


def context(session,config):
    row=session.scalar(select(BotOutbox).where(BotOutbox.kind=='M7_ADMIN',BotOutbox.reference=='offline-network'))
    if row:return session.get(BotConversation,row.conversation_id)
    actor=BotConversation(purchase_flow='VOUCHER',token_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),label='M7 admin audit context')
    session.add(actor);session.flush();row=bot.add_outbox(session,config,actor,'M7_ADMIN','offline-network','ADMIN_CONTEXT_NOT_CUSTOMER');row.status='BOUND';return actor


def save(session,config,value):
    voucher_purchase.ensure_mock(config)
    if value.tenant_id!=config.ruijie_open_api_expected_tenant_id or value.network_id!=config.ruijie_open_api_group_id:raise HTTPException(403,'Tenant/network MOCK tidak cocok')
    if not value.observed_at or value.observed_at>now()+timedelta(seconds=5):raise HTTPException(422,'Observasi valid diperlukan')
    if len({d.device_id for d in value.devices})!=len(value.devices):raise HTTPException(422,'Device ID duplikat')
    existing=session.scalar(select(NetworkObservationMock).where(NetworkObservationMock.snapshot_key==value.snapshot_key))
    if existing:
        if json.loads(existing.payload)!=json.loads(value.model_dump_json()):raise HTTPException(409,'Snapshot key berkonflik')
        return {'mode':'MOCK','duplicate':True,'cached':True}
    last=cached_snapshot(session,config)
    # Conservative local policy; NOT vendor reset semantics. UTC rolling 24h.
    count=session.scalar(select(func.count()).select_from(NetworkObservationMock).where(NetworkObservationMock.created_at>=now()-timedelta(hours=24)))
    if count>=config.m7_mock_daily_budget:raise HTTPException(429,'Budget MOCK rolling24h habis; tidak ada API vendor dipanggil')
    if last and (now()-self_service.stamp(last.created_at)).total_seconds()<config.m7_mock_min_poll_seconds:
        raise HTTPException(429,'Interval polling MOCK minimum',headers={'Retry-After':str(config.m7_mock_min_poll_seconds)})
    if last and value.observed_at<=self_service.stamp(last.observed_at):raise HTTPException(409,'Snapshot harus lebih baru')
    row=NetworkObservationMock(snapshot_key=value.snapshot_key,observed_at=value.observed_at,payload=value.model_dump_json());session.add(row);session.flush()
    detect(session,config,last,row)
    actor=context(session,config);self_service.audit(session,config,actor,'NETWORK_SNAPSHOT',row.id,'ADMIN_READ_ONLY_MOCK',actor_kind='AUTHENTICATED_ADMIN')
    session.commit();return {'mode':'MOCK','duplicate':False,'cached':False}


def view(value,at):
    age=(at-value.observed_at).total_seconds() if value.observed_at else None
    fresh=age is not None and 0<=age<=300 and value.collection_status=='COMPLETE'
    devices=[]
    for d in value.devices:
        okay=fresh and d.observed_at is not None and 0<=(at-d.observed_at).total_seconds()<=300
        devices.append({'id_masked':d.device_id[:2]+'***'+d.device_id[-2:],'kind':d.kind,'alias':d.alias,'model':d.model,
            'status':d.status if okay else 'UNKNOWN','reported_status':d.status,'observed_at':d.observed_at,'last_online':d.last_online,
            'freshness_status':'FRESH' if okay else 'STALE','cpu_percent':d.cpu_percent if okay else None,
            'memory_percent':d.memory_percent if okay else None,'wan':d.wan if okay else 'UNKNOWN','lan':d.lan if okay else 'UNKNOWN','poe_available':d.poe_available if okay else None,
            'ports':[dict(port=p.port,status=p.status if okay else 'UNKNOWN',poe_enabled=p.poe_enabled if okay else None,
                power_watts=p.power_watts if okay and p.units_verified else None) for p in d.ports]})
    return {'mode':'MOCK','source':'MOCK','devices':devices,'observed_at':value.observed_at,'fetched_at':at,
        'freshness_status':'FRESH' if fresh else 'STALE','collection_status':value.collection_status,
        'online_clients':value.online_clients if fresh else None,'client_definition':'CURRENT_SNAPSHOT_NOT_DAILY_UNIQUE',
        'ssids':value.ssids if fresh else [],'upload_mb':value.upload_mb if fresh and value.flow_unit_verified else None,
        'download_mb':value.download_mb if fresh and value.flow_unit_verified else None,
        'traffic_period':value.traffic_period,'traffic_kind':'CUMULATIVE_NOT_REALTIME_BANDWIDTH',
        'top_anonymous_traffic_mb':sorted(value.top_traffic_mb,reverse=True) if fresh and value.flow_unit_verified else [],
        'events':value.events,'diagnosis':'POSSIBLE_CAUSE_ONLY_NOT_A_LAG_DIAGNOSIS','live_status':'BLOCKED'}


def overview(session,config,at=None):
    at=at or now();last=cached_snapshot(session,config)
    snapshot=view(NetworkSnapshot.model_validate_json(last.payload),at) if last else {'mode':'MOCK','source':'MOCK','devices':[],'online_clients':None,'freshness_status':'UNKNOWN','collection_status':'UNKNOWN','live_status':'BLOCKED'}
    snapshot['inventory']=voucher_purchase.inventory_summary(session)
    snapshot['operations']=reconciliation(session,config=config)
    snapshot['device_counts']={kind:{'snapshot_total':sum(d['kind']==kind for d in snapshot['devices']) if snapshot['collection_status']=='COMPLETE' else None,
        'online':sum(d['kind']==kind and d['status']=='ONLINE' for d in snapshot['devices']) if snapshot['freshness_status']=='FRESH' else None} for kind in ('Gateway','AP','Switch')}
    from app.db.models import VoucherTelemetryMock
    from app.domain.m7 import Usage
    counts={'IN_USE':0,'EXPIRED':0,'UNUSED':0,'UNKNOWN':0}
    for row in session.scalars(select(VoucherTelemetryMock).limit(500)):
        try:
            value=Usage.model_validate_json(row.payload)
            fresh=value.observed_at and 0<=(at-value.observed_at).total_seconds()<=1800 and value.collection_status=='COMPLETE'
            status=value.status if fresh else 'UNKNOWN'
            if fresh and value.lifecycle_verified and value.expires_at and value.expires_at<=at:status='EXPIRED'
            counts[status]+=1
        except Exception:counts['UNKNOWN']+=1
    snapshot['voucher_observation_counts']=counts
    snapshot['voucher_observation_scope']='AT_MOST_500_STORED_MOCK_SNAPSHOTS_NOT_LIVE_TOTAL'
    snapshot['daily_definition']='DATA_INCOMPLETE: observations are not continuous daily measurements'
    return snapshot


def detect(session,config,previous,current):
    current_value=NetworkSnapshot.model_validate_json(current.payload);at=now()
    old=NetworkSnapshot.model_validate_json(previous.payload) if previous else None
    old_map={d.device_id:d for d in old.devices} if old else {}
    if old and (current_value.observed_at-old.observed_at)>timedelta(minutes=15):old_map={}
    stale=current_value.observed_at<at-timedelta(minutes=5) or current_value.collection_status!='COMPLETE'
    if stale:
        notifications.enqueue(session,config,'STALE:'+at.strftime('%Y%m%d%H'),'NETWORK_STALE','SIMULASI: data monitoring stale/partial; status perangkat belum dapat dipastikan.',at)
        return
    for device in current_value.devices:
        prior=old_map.get(device.device_id)
        if not device.observed_at or not 0<=(at-device.observed_at).total_seconds()<=300:continue
        reason=None
        if prior and device.status!=prior.status and device.status in ('ONLINE','OFFLINE') and prior.status in ('ONLINE','OFFLINE'):
            reason=prior.status+'_'+device.status
        elif device.status=='OFFLINE' and prior and prior.status=='OFFLINE':reason='PERSISTENT_OFFLINE'
        if prior and device.restart_count is not None and prior.restart_count is not None and device.restart_count-prior.restart_count>=2:reason='REPEATED_RESTART'
        if not reason:continue
        # First observation is a baseline, never an outage transition.
        kind='NETWORK_ALERT';recent=session.scalar(select(NotificationJob).where(NotificationJob.kind==kind).order_by(NotificationJob.created_at.desc()).limit(1))
        if reason=='PERSISTENT_OFFLINE' and recent and at-self_service.stamp(recent.created_at)<timedelta(minutes=15):continue
        notifications.enqueue(session,config,device.device_id+':'+reason+':'+str(int(at.timestamp())//900),kind,
            f'SIMULASI {device.kind} {device.alias}: {reason}. Observasi {self_service.wib(device.observed_at)}. Periksa manual; tidak ada mutasi gateway.',at)


def operational_alerts(session,config,at):
    inventory=voucher_purchase.inventory_summary(session)
    # One condition alert per package per hour; repeat snapshots do not spam.
    for item in inventory['items']:
        if item['available']<=config.m7_stock_alert_threshold:
            condition='OUT_OF_STOCK' if item['available']==0 else 'LOW_STOCK'
            notifications.enqueue(session,config,'STOCK:'+item['package_code']+':'+condition+':'+at.strftime('%Y%m%d%H'),
                'STOCK_ALERT',f"SIMULASI {condition}: {item['package_code']}, tersedia {item['available']}.",at)
    for item in reconciliation(session,config=config)['items']:
        if any(i in item['issues'] for i in ('PAID_NOT_ALLOCATED','DELIVERY_FAILED','ALLOCATED_NOT_DELIVERED')):
            notifications.enqueue(session,config,'OPS:'+item['order_id']+':'+at.strftime('%Y%m%d%H'),'OPERATIONS_ALERT',
                'SIMULASI order '+item['order_id']+' memerlukan pemeriksaan: '+', '.join(item['issues']),at)
    report=overview(session,config,at)
    if report['freshness_status']!='FRESH':
        notifications.enqueue(session,config,'STALE_CHECK:'+at.strftime('%Y%m%d%H'),'NETWORK_STALE',
            'SIMULASI monitoring stale/UNKNOWN; tidak menyatakan perangkat ONLINE dari snapshot lama.',at)
    daily=['SIMULASI ringkasan harian DATA_INCOMPLETE. Klien snapshot (bukan unik harian): '+str(report['online_clients']),
        'Device observations: '+json.dumps(report['device_counts']),
        'Traffic MB upload/download: '+str(report.get('upload_mb'))+'/'+str(report.get('download_mb'))+'; bukan realtime/uptime harian.',
        'Stok AVAILABLE: '+', '.join(i['package_code']+'='+str(i['available']) for i in inventory['items']),
        'Order membutuhkan review (halaman pertama): '+str(sum(bool(i['issues']) for i in report['operations']['items'])),
        'Gangguan terakhir: '+', '.join(report.get('events',[]))+'; histori belum kontinu.']
    notifications.enqueue(session,config,'DAILY:'+at.astimezone(__import__('zoneinfo').ZoneInfo('Asia/Jakarta')).strftime('%Y%m%d'),
        'DAILY_SUMMARY','\n'.join(daily)[:3500],at)
    session.commit()


def command(session,config,name):
    if name not in COMMANDS:raise HTTPException(403,'Perintah admin/mutasi tidak diizinkan')
    actor=context(session,config)
    recent=session.scalar(select(func.count()).select_from(BotOutbox).where(BotOutbox.kind=='M7_AUDIT',BotOutbox.conversation_id==actor.id,BotOutbox.created_at>=now()-timedelta(minutes=1)))
    if recent>=30:raise HTTPException(429,'Batas perintah admin MOCK 30/menit',headers={'Retry-After':'60'})
    self_service.audit(session,config,actor,'ADMIN_COMMAND',name,'AUTHORIZED_READ_ONLY',actor_kind='AUTHENTICATED_ADMIN');session.commit()
    result=overview(session,config)
    lines=['SIMULASI '+name+' - LIVE BLOCKED.']
    lines.extend(f"{d['kind']} {d['alias']}: {d['status']}; CPU {d['cpu_percent']}%, RAM {d['memory_percent']}%; WAN/LAN {d['wan']}/{d['lan']}" for d in result['devices'])
    lines.append('Klien snapshot (bukan unik harian): '+str(result['online_clients']))
    lines.append('Traffic upload/download MB: '+str(result.get('upload_mb'))+'/'+str(result.get('download_mb'))+'; bukan bandwidth realtime.')
    if name=='TOP_TRAFFIC':lines.append('Peringkat trafik kumulatif anonim MB: '+str(result.get('top_anonymous_traffic_mb',[]))+'; bukan konsumsi voucher atau identitas pelanggan.')
    if name in ('TRAFIK','LAPORAN_HARIAN'):lines.append('Periode: '+str(result.get('traffic_period','UNKNOWN'))+'; peak realtime dan aplikasi: UNKNOWN tanpa kontrak/data yang sesuai.')
    if name in ('INVENTORY','RINGKASAN_JARINGAN','LAPORAN_HARIAN'):
        lines.append('Stok AVAILABLE/ALLOCATED: '+', '.join(i['package_code']+'='+str(i['available'])+'/'+str(i['allocated']) for i in result['inventory']['items']))
    if name=='VOUCHER_STATUS':lines.append('Observasi voucher MOCK: '+str(result['voucher_observation_counts'])+'; '+result['voucher_observation_scope'])
    if name=='PESANAN_BERMASALAH':lines.extend(i['order_id']+':'+','.join(i['issues']) for i in result['operations']['items'] if i['issues'])
    if name=='RIWAYAT_GANGGUAN':lines.append('Event snapshot MOCK terakhir: '+str(result.get('events',[]))+'; bukan histori gateway lengkap.')
    if name=='PORT_POE':lines.extend(d['alias']+': PoE '+str(d['poe_available'])+'; ports '+str(d['ports']) for d in result['devices'])
    if name=='BANTUAN':lines.append('Read-only MOCK. Periksa freshness, tenant/network dan kondisi perangkat. CPU bukan bukti tunggal penyebab lag; reset/kick/unbind LIVE BLOCKED.')
    lines.append(result['daily_definition'])
    return {'mode':'MOCK','command':name,'read_only':True,'summary':result,'message':'\n'.join(lines)[:3500]}
