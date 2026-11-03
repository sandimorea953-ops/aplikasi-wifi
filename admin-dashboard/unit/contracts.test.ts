import test from 'node:test'
import assert from 'node:assert/strict'
import { ContractError, parseDeviceSnapshot, validateAdminResponse } from '../src/lib/contracts.ts'
import { maskMac, sourceLabel } from '../src/lib/devices.ts'

test('communications contracts reject invented delivery and credentials', () => {
  const view={source:'MOCK',mode:'MOCK',state:'MOCK_READY',checked_at:'2026-10-28T00:00:00Z',real_whatsapp_verified:false,live_commerce:false,queue:[{status:'MOCK_DELIVERED',count:1}]}
  assert.equal(validateAdminResponse('/whatsapp-status',view),view)
  assert.throws(()=>validateAdminResponse('/whatsapp-status',{...view,real_whatsapp_verified:true}),ContractError)
  assert.throws(()=>validateAdminResponse('/whatsapp-status',{...view,access_token:'fixture-private'}),ContractError)
  const requests={mode:'MOCK',source:'DATABASE',verification_status:'UNVERIFIED',evidence:null,observed_at:null,fetched_at:'2026-10-28T00:00:00Z',freshness_status:'UNKNOWN',tenant_id:null,network_id:null,items:[],total:0,page:1,page_size:10}
  assert.equal(validateAdminResponse('/mac-requests',requests),requests)
  assert.throws(()=>validateAdminResponse('/mac-requests',{mode:'LIVE',source:'DATABASE',items:[],total:0,page:1,page_size:10}),ContractError)
})
test('M7 network projections reject LIVE and preserve unknown counts',()=>{
  const value={mode:'MOCK',network:{mode:'MOCK',source:'MOCK',devices:[],online_clients:null,freshness_status:'UNKNOWN',daily_definition:'DATA_INCOMPLETE'},notifications:[],audit:[]}
  assert.equal(validateAdminResponse('/m7/overview',value),value)
  assert.throws(()=>validateAdminResponse('/m7/overview',{...value,network:{...value.network,source:'RUIJIE_READ_ONLY'}}),ContractError)
})
test('M5 operations reject LIVE substitution and invented usage',()=>{
  const view={mode:'MOCK',dry_run:true,total:0,page:1,page_size:10,items:[]}
  assert.equal(validateAdminResponse('/operations',view),view)
  assert.throws(()=>validateAdminResponse('/operations',{...view,mode:'LIVE'}),ContractError)
  assert.throws(()=>validateAdminResponse('/operations',{...view,items:[{order_id:'11111111-1111-4111-8111-111111111111',created_at:'2026-10-28T00:00:00Z',package_code:'8JAM_2GB',amount_idr:6000,payment_status:'SUCCESS',allocation_status:'ALLOCATED',delivery_status:'DELIVERED',issues:[],usage_status:'UNKNOWN',expires_at:'2026-11-01',remaining_quota_mb:0}]}),ContractError)
})

function snapshot(): Record<string, unknown> {
  return {contract_version:'2',mode:'MOCK',source:'MOCK',identity_source:'DATABASE',entitlement_source:'DATABASE',live_verified:false,
    verification_status:'VERIFIED',evidence:'MOCK_EXPLICIT_VOUCHER_LINK',observed_at:null,fetched_at:'2026-10-27T01:00:00Z',freshness_status:'UNKNOWN',tenant_id:null,network_id:null,
    voucher_id:'11111111-1111-4111-8111-111111111111',account_id:null,remote_voucher_uuid:null,remote_account_uuid:null,profile_id:null,
    package_code:'1HARI_5GB',package_name:'fixture',quota_total_mb:5120,quota_used_mb:null,quota_remaining_mb:null,quota_unit:'MB',accounting_unit:'UNKNOWN',duration_minutes:1440,duration_unit:'MINUTES',
    activated_at:null,expires_at:null,max_devices:1,max_device_count:1,online_count:0,bound_client_count:0,bound_device_count:0,network_client_count:0,unverified_client_count:0,
    collection_status:'COMPLETE',returned_count:0,total_count:0,association_status:'ASSOCIATION_VERIFIED_MOCK',availability:'AVAILABLE',updated_at:'2026-10-27T01:00:00Z',devices:[]}
}
function device() { return {client_id:'22222222-2222-4222-8222-222222222222',ip:'192.168.110.101',mac:'02:**:**:**:12:34',status:'ONLINE',last_seen:null,hostname:null,gateway:null} }
test('zero remains zero; unknown counters stay nullable',()=>{
  assert.equal(parseDeviceSnapshot(snapshot()).online_count,0)
  const r=snapshot();Object.assign(r,{online_count:null,bound_client_count:null,bound_device_count:null,network_client_count:null,unverified_client_count:null,total_count:null,collection_status:'UNKNOWN'})
  assert.equal(parseDeviceSnapshot(r).online_count,null)
})
test('required missing field and wrong primitive rejected',()=>{
  for(const field of ['source','fetched_at','observed_at','online_count','devices']){const r=snapshot();delete r[field];assert.throws(()=>parseDeviceSnapshot(r),ContractError)}
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),online_count:'0'}),ContractError)
})
test('partial pagination never becomes a complete network count',()=>{
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),collection_status:'PARTIAL'}),ContractError)
  assert.equal(parseDeviceSnapshot({...snapshot(),collection_status:'PARTIAL',online_count:null,network_client_count:null,bound_client_count:null,bound_device_count:null,total_count:null}).online_count,null)
})
test('missing observation is unknown, not fetched time',()=>{
  const r=parseDeviceSnapshot(snapshot());assert.equal(r.observed_at,null);assert.equal(r.freshness_status,'UNKNOWN')
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),freshness_status:'FRESH'}),ContractError)
})
test('stale snapshot and source are explicit',()=>{
  assert.equal(parseDeviceSnapshot({...snapshot(),observed_at:'2026-10-26T00:00:00Z',freshness_status:'STALE'}).freshness_status,'STALE')
  assert.match(sourceLabel('DATABASE'),/bukan bukti Production/)
  assert.equal(sourceLabel('MOCK'),'SIMULASI / MOCK')
})
test('unknown quota unit never produces guessed remaining quota',()=>{
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),quota_used_mb:0}),ContractError)
  assert.equal(parseDeviceSnapshot({...snapshot(),accounting_unit:'MB',quota_used_mb:0,quota_remaining_mb:5120}).quota_used_mb,0)
})
test('duplicate explicit identity rejected; masked MAC not identity proof',()=>{
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),devices:[device(),device()]}),ContractError)
  const second={...device(),client_id:'33333333-3333-4333-8333-333333333333'}
  assert.equal(parseDeviceSnapshot({...snapshot(),devices:[device(),second]}).devices.length,2)
})
test('association unverified never displays verified devices',()=>{
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),verification_status:'ASSOCIATION_UNVERIFIED',evidence:null,association_status:'ASSOCIATION_UNVERIFIED',devices:[device()]}),ContractError)
})
test('LIVE mismatch is rejected without any mock fallback',()=>{
  assert.throws(()=>validateAdminResponse('/vouchers/11111111-1111-4111-8111-111111111111/devices',{...snapshot(),source:'RUIJIE_READ_ONLY',live_verified:true}),ContractError)
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),source:'DATABASE'}),ContractError)
})
test('raw MAC, invalid IP and secret payload rejected',()=>{
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),devices:[{...device(),mac:'02:00:00:00:12:34'}]}),ContractError)
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),devices:[{...device(),ip:'999.1.1.1'}]}),ContractError)
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),accessToken:'fixture-only'}),ContractError)
  assert.equal(maskMac('02:**:**:**:12:34'),'02:**:**:**:12:34')
})
test('invalid legacy response fails instead of rendering invented values',()=>{
  assert.throws(()=>validateAdminResponse('/overview',{}),ContractError)
  assert.throws(()=>validateAdminResponse('/orders',{items:[],page:1,page_size:10,total:null}),ContractError)
})
test('unavailable snapshot cannot keep partial counters',()=>{
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),availability:'UNAVAILABLE'}),ContractError)
})


test('database collections cannot claim a mock or live provenance',()=>{
  const meta=snapshot()
  assert.throws(()=>validateAdminResponse('/orders',{...meta,items:[],total:0,page:1,page_size:10}),ContractError)
})

test('unknown quota duration and capacity remain nullable without conversion',()=>{
  const r=parseDeviceSnapshot({...snapshot(),quota_total_mb:null,quota_unit:'UNKNOWN',duration_minutes:null,duration_unit:'UNKNOWN',max_devices:null,max_device_count:null})
  assert.equal(r.quota_total_mb,null);assert.equal(r.max_device_count,null)
  assert.throws(()=>parseDeviceSnapshot({...snapshot(),quota_unit:'UNKNOWN'}),ContractError)
})


function networkEnvelope() {
  const s=snapshot()
  return {source:'MOCK',verification_status:'UNVERIFIED',evidence:null,observed_at:null,fetched_at:s.fetched_at,freshness_status:'UNKNOWN',tenant_id:'fixture-tenant',network_id:8141116,requested_network_id:8141116,live_transport_active:false,
    collection_kind:'NETWORK_DEVICES',requested_device_type:'Gateway',pagination:{start:0,page_size:20,returned_count:1,total_count:1,completeness:'COMPLETE'},
    items:[{device_id:'MOCK-GATEWAY-001',name:'Fixture Gateway',product_model:'MOCK-MODEL',common_type:'Gateway',group_id:8141116,local_ip:'192.168.110.1',mac:null,online_status:'UNKNOWN',vendor_online_status:'ON',firmware:null,observed_at:null}]}
}
test('network inventory contract is separate and supports nullable unknown data',()=>{
  const value=networkEnvelope();assert.equal(validateAdminResponse('/network-devices',value),value)
  assert.throws(()=>validateAdminResponse('/network-devices',{...value,source:'RUIJIE_READ_ONLY',live_transport_active:true}),ContractError)
})
test('network clients do not become voucher devices even with a matching IP',()=>{
  const value={...networkEnvelope(),collection_kind:'NETWORK_CLIENTS',verification_status:'ASSOCIATION_UNVERIFIED',items:[{ip:'192.168.110.101',mac:'02:**:**:**:12:34',hostname:null,gateway_ap_id:null,gateway_ap_name:null,online_status:'ONLINE',observed_at:null,remote_voucher_uuid:null,remote_account_uuid:null,profile_id:null,association_status:'ASSOCIATION_UNVERIFIED'}]}
  assert.equal(validateAdminResponse('/network-clients',value),value)
  assert.throws(()=>validateAdminResponse('/network-clients',{...value,items:[{...value.items[0],remote_voucher_uuid:'11111111-1111-4111-8111-111111111111'}]}),ContractError)
})
test('network pagination keeps partial and unknown totals distinct from zero',()=>{
  const value=networkEnvelope();value.pagination={start:0,page_size:20,returned_count:1,total_count:9,completeness:'PARTIAL'}
  assert.equal(validateAdminResponse('/network-devices',value),value)
  assert.throws(()=>validateAdminResponse('/network-devices',{...value,pagination:{...value.pagination,completeness:'COMPLETE'}}),ContractError)
})
test('duplicate network device identity is rejected',()=>{
  const value=networkEnvelope()
  assert.throws(()=>validateAdminResponse('/network-devices',{...value,items:[...value.items,...value.items],pagination:{start:0,page_size:20,returned_count:2,total_count:2,completeness:'COMPLETE'}}),ContractError)
})


test('fulfillment is optional for compatibility and strictly MOCK when present',()=>{
  const row={id:'11111111-1111-4111-8111-111111111111',created_at:'2026-10-27T00:00:00Z',package_code:'14HARI_50GB',amount_idr:65000,status:'PAID',providers:['doku_mock'],payments:[],history:[],history_note:'recorded'}
  assert.equal(validateAdminResponse('/orders/'+row.id,row),row)
  const fulfillment={mode:'MOCK',flow:'VOUCHER',stage:'ALLOCATION_FAILED',requires_attention:true,provisioning_status:'MOCK_QUEUED',delivery_status:'NOT_SCHEDULED',renewal_status:null}
  assert.doesNotThrow(()=>validateAdminResponse('/orders/'+row.id,{...row,fulfillment}))
  assert.throws(()=>validateAdminResponse('/orders/'+row.id,{...row,fulfillment:{...fulfillment,mode:'PRODUCTION'}}),ContractError)
  assert.throws(()=>validateAdminResponse('/orders/'+row.id,{...row,fulfillment:{...fulfillment,requires_attention:'yes'}}),ContractError)
})
