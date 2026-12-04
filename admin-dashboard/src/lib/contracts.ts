import type { DeviceSnapshot } from './types.ts'

export class ContractError extends Error { constructor() { super('Respons backend tidak sesuai kontrak. Data tidak ditampilkan.') } }
const fail = (): never => { throw new ContractError() }
const obj = (v: unknown): Record<string, unknown> => v !== null && typeof v === 'object' && !Array.isArray(v) ? v as Record<string, unknown> : fail()
const str = (v: unknown) => typeof v === 'string' || fail()
const num = (v: unknown) => (typeof v === 'number' && Number.isSafeInteger(v) && v >= 0) || fail()
const bool = (v: unknown) => typeof v === 'boolean' || fail()
const list = (v: unknown): unknown[] => Array.isArray(v) ? v : fail()
const choice = (v: unknown, choices: readonly unknown[]) => choices.includes(v) || fail()
const nullable = (v: unknown, check: (x: unknown) => unknown) => v === null || check(v)
const date = (v: unknown) => (typeof v === 'string' && /(?:Z|[+-]\d\d:\d\d)$/.test(v) && Number.isFinite(Date.parse(v))) || fail()
const ip = (v: unknown) => {
  if (typeof v!=='string') return fail()
  if (/^(?:[0-9]{1,3}\.){3}[0-9]{1,3}$/.test(v)) return v.split('.').every(p=>Number(p)<=255 && (p==='0'||!p.startsWith('0'))) || fail()
  if (!v.includes(':')) return fail()
  try { return new URL('http://['+v+']/').hostname.startsWith('[') || fail() } catch { return fail() }
}
const uuid = (v: unknown) => (typeof v === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v)) || fail()
function secretFree(value: unknown) {
  if (Array.isArray(value)) { value.forEach(secretFree); return }
  if (value === null || typeof value !== 'object') return
  for (const [key,v] of Object.entries(value)) {
    if (['password','password_ciphertext','code_ciphertext','accessToken','access_token','server_key','secret','voucherCode','codeNo'].includes(key)) fail()
    secretFree(v)
  }
}
function provenance(r: Record<string, unknown>, required = false) {
  if (r.source === undefined && !required) return // Legacy DB projections: no fabricated provenance.
  choice(r.source,['MOCK','DATABASE','RUIJIE_READ_ONLY'])
  choice(r.verification_status,['VERIFIED','UNVERIFIED','ASSOCIATION_UNVERIFIED','UNKNOWN'])
  nullable(r.evidence,str);nullable(r.observed_at,date);date(r.fetched_at)
  choice(r.freshness_status,['FRESH','STALE','UNKNOWN'])
  nullable(r.tenant_id,str);nullable(r.network_id,num)
  if (r.verification_status==='VERIFIED' && !r.evidence) fail()
  if (r.observed_at===null && r.freshness_status!=='UNKNOWN') fail()
  if (typeof r.observed_at==='string') {
    const age=(Date.parse(r.fetched_at as string)-Date.parse(r.observed_at))/1000
    const expected=age < -5 ? 'UNKNOWN' : age>120 ? 'STALE' : 'FRESH'
    if(r.freshness_status!==expected) fail()
  }
  // No trusted active live capability exists in this milestone. Never downgrade to MOCK.
  if (r.source==='RUIJIE_READ_ONLY') fail()
}
export function parseDeviceSnapshot(value: unknown): DeviceSnapshot {
  secretFree(value);const r=obj(value);provenance(r,true)
  choice(r.contract_version,['2']);choice(r.source,['MOCK']);choice(r.mode,['MOCK']);choice(r.live_verified,[false])
  choice(r.identity_source,['DATABASE']);choice(r.entitlement_source,['DATABASE'])
  uuid(r.voucher_id);str(r.package_code);str(r.package_name)
  for (const k of ['account_id','remote_voucher_uuid','remote_account_uuid','profile_id']) nullable(r[k],str)
  for (const k of ['quota_total_mb','duration_minutes','max_devices','max_device_count']) nullable(r[k],num)
  if (r.max_devices===0 || r.max_device_count!==r.max_devices) fail()
  for (const k of ['quota_used_mb','quota_remaining_mb','online_count','bound_client_count','bound_device_count','network_client_count','unverified_client_count','returned_count','total_count']) nullable(r[k],num)
  if (r.bound_device_count!==r.bound_client_count) fail()
  choice(r.quota_unit,['MB','UNKNOWN']);choice(r.accounting_unit,['MB','UNKNOWN']);choice(r.duration_unit,['MINUTES','UNKNOWN'])
  if (r.quota_unit==='UNKNOWN' && r.quota_total_mb!==null) fail()
  if (r.duration_unit==='UNKNOWN' && r.duration_minutes!==null) fail()
  if (r.accounting_unit==='UNKNOWN' && (r.quota_used_mb!==null || r.quota_remaining_mb!==null)) fail()
  if (typeof r.quota_used_mb==='number' && typeof r.quota_total_mb==='number' && r.quota_used_mb>r.quota_total_mb) fail()
  if (typeof r.quota_total_mb==='number' && typeof r.quota_used_mb==='number' && typeof r.quota_remaining_mb==='number' && r.quota_remaining_mb!==r.quota_total_mb-r.quota_used_mb) fail()
  nullable(r.activated_at,date);nullable(r.expires_at,date);date(r.updated_at)
  choice(r.collection_status,['COMPLETE','PARTIAL','UNKNOWN']);choice(r.availability,['AVAILABLE','UNAVAILABLE']);str(r.association_status)
  if (r.collection_status!=='COMPLETE' && ['online_count','network_client_count','bound_client_count','total_count'].some(k=>r[k]!==null)) fail()
  const devices=list(r.devices);const seen=new Set<string>()
  for (const item of devices) {
    const d=obj(item);nullable(d.client_id,uuid);nullable(d.ip,ip);nullable(d.mac,str);choice(d.status,['ONLINE','OFFLINE','UNKNOWN']);nullable(d.last_seen,date);nullable(d.hostname,str);nullable(d.gateway,str)
    if (d.mac!==null && !/^[0-9A-F]{2}:\*\*:\*\*:\*\*:[0-9A-F]{2}:[0-9A-F]{2}$/.test(d.mac as string)) fail()
    // Only an explicit opaque ID is a deduplication key; IP/masked MAC are not identity proof.
    if (typeof d.client_id==='string') { if(seen.has(d.client_id)) fail();seen.add(d.client_id) }
  }
  if ((r.verification_status!=='VERIFIED' || r.association_status!=='ASSOCIATION_VERIFIED_MOCK') && devices.length) fail()
  if (r.availability==='UNAVAILABLE' && (devices.length || ['online_count','network_client_count','bound_client_count','unverified_client_count'].some(k=>r[k]!==null))) fail()
  return value as DeviceSnapshot
}
function order(v: unknown) { const r=obj(v);uuid(r.id);date(r.created_at);str(r.package_code);num(r.amount_idr);str(r.status);list(r.providers).forEach(str) }
function payment(v: unknown) { const r=obj(v);uuid(r.id);uuid(r.order_id);str(r.provider);str(r.status);str(r.mode);num(r.amount_idr);bool(r.verified);num(r.verified_event_count) }
function voucher(v: unknown) { const r=obj(v);uuid(r.id);uuid(r.order_id);str(r.package_code);str(r.username);nullable(r.user_group_id,num);num(r.max_devices);str(r.mode);str(r.provisioning_status);str(r.delivery_status) }
export function validateAdminResponse(path: string, value: unknown): unknown {
  secretFree(value);const route=path.split('?')[0]
  if (/^\/vouchers\/[^/]+\/devices$/.test(route)) return parseDeviceSnapshot(value)
  if (route==='/network-devices' || route==='/network-clients') {
    const r=obj(value);provenance(r,true);choice(r.source,['MOCK']);choice(r.live_transport_active,[false]);num(r.requested_network_id)
    choice(r.collection_kind,[route==='/network-devices'?'NETWORK_DEVICES':'NETWORK_CLIENTS'])
    const page=obj(r.pagination);['start','page_size','returned_count'].forEach(k=>num(page[k]));nullable(page.total_count,num);choice(page.completeness,['COMPLETE','PARTIAL','UNKNOWN'])
    const items=list(r.items)
    if (page.returned_count!==items.length || page.page_size===0 || items.length>(page.page_size as number)) fail()
    const expected=page.total_count===null?'UNKNOWN':page.start===0 && page.total_count===items.length?'COMPLETE':'PARTIAL'
    if (page.completeness!==expected || (typeof page.total_count==='number' && page.total_count<items.length)) fail()
    const identities=new Set<string>()
    for(const item of items) {
      const d=obj(item);nullable(d.observed_at,date);nullable(d.mac,str)
      if(d.mac!==null && !/^[0-9A-F]{2}:\*\*:\*\*:\*\*:[0-9A-F]{2}:[0-9A-F]{2}$/.test(d.mac as string)) fail()
      if(route==='/network-devices') {
        ['device_id','name','product_model','common_type','vendor_online_status','firmware'].forEach(k=>nullable(d[k],str));nullable(d.group_id,num);nullable(d.local_ip,ip);choice(d.online_status,['ONLINE','OFFLINE','UNKNOWN'])
        if(typeof d.device_id==='string'){if(identities.has(d.device_id)) fail();identities.add(d.device_id)}
      } else {
        nullable(d.ip,ip);['hostname','gateway_ap_id','gateway_ap_name'].forEach(k=>nullable(d[k],str));choice(d.online_status,['ONLINE']);choice(d.association_status,['ASSOCIATION_UNVERIFIED'])
        for(const key of ['remote_voucher_uuid','remote_account_uuid','profile_id'])choice(d[key],[null])
      }
    }
    return value
  }
  if (route.split('?')[0] === '/packages') {
    list(value).forEach(v=>{ const r=obj(v);str(r.code);['price_idr','quota_mb','duration_minutes','max_devices','speed_mbps'].forEach(k=>num(r[k]));nullable(r.user_group_id,num) });return value
  }
  if (route.startsWith('/simulator')) {
    return value
  }
  const r=obj(value)
  // Connector health, Network AI, and Real Inventory have their own provenance/vocabulary.
  if(route!=='/whatsapp-status' && !route.startsWith('/network-ai') && route !== '/real-inventory') provenance(r)
  const databaseRoute=['/overview','/orders','/payments','/vouchers','/inventory','/provisioning-jobs','/deliveries','/voucher-recovery','/real-inventory'].includes(route) || /^\/orders\/[^/]+$/.test(route)
  if (databaseRoute && r.source!==undefined && r.source!=='DATABASE') fail()
  if (route==='/ruijie-readiness' && r.source!==undefined && r.source!=='MOCK') fail()
  if (route==='/me') { choice(r.role,['administrator']);choice(r.read_only,[true]) }
  else if (route==='/settings') { ['whatsapp','service_area','environment','data_mode'].forEach(k=>str(r[k]));list(r.providers).forEach(v=>{const p=obj(v);str(p.name);str(p.mode);bool(p.enabled)});str(obj(r.gateway).expected_model) }
  else if (route==='/overview') { ['total_orders','pending_orders','verified_payments','real_revenue_idr','mock_vouchers','production_credential_records','pending_deliveries'].forEach(k=>num(r[k]));str(r.revenue_note);date(r.generated_at);list(r.chart).forEach(v=>{const p=obj(v);str(p.date);num(p.orders);num(p.verified_payments)}) }
  else if (['/orders','/payments','/vouchers','/provisioning-jobs','/deliveries'].includes(route)) {
    num(r.total);num(r.page);num(r.page_size)
    list(r.items).forEach(v=>route==='/orders'?order(v):route==='/payments'?payment(v):route==='/vouchers'?voucher(v):str(obj(v).status))
    if ((r.items as unknown[]).length>(r.total as number) || r.page===0 || r.page_size===0) fail()
  }
  else if (/^\/orders\/[^/]+$/.test(route)) { order(r);if(r.fulfillment!=null){const f=obj(r.fulfillment);if(f.mode!=='MOCK'||!['ACCOUNT','VOUCHER'].includes(String(f.flow)))fail();str(f.stage);if(typeof f.requires_attention!=='boolean')fail();str(f.provisioning_status);str(f.delivery_status);nullable(f.renewal_status,str)}list(r.payments).forEach(payment);str(r.history_note);list(r.history).forEach(v=>{ const h=obj(v);str(h.label);str(h.source);date(h.time) }) }
  else if (route==='/inventory') { num(r.total);str(r.history_note);list(r.items).forEach(v=>{const i=obj(v);str(i.package_code);num(i.available);num(i.allocated)});list(r.events).forEach(v=>{const e=obj(v);uuid(e.id);date(e.created_at);str(e.action);str(e.reason);nullable(e.available_count,num)}) }
  else if (route==='/voucher-recovery') { num(r.total);num(r.mock_session_count);list(r.items);list(obj(r.checklist).items).forEach(v=>{const c=obj(v);str(c.name);str(c.status)}) }
  else if (route==='/ruijie-readiness') {
    choice(r.mode,['MOCK/DRY_RUN']);str(obj(r.document).version);str(obj(r.document).updated)
    Object.values(obj(r.configuration)).forEach(bool);Object.values(obj(r.flags)).forEach(bool)
    if (obj(r.flags).live_transport_enabled!==false || obj(r.fixture_result).live_evidence!==false) fail()
    if (r.read_only_transport!==undefined) { const t=obj(r.read_only_transport);choice(t.requested_mode,['MOCK','LIVE']);choice(t.live_active,[false]);choice(t.permit_issuer_available,[false]);str(t.allowed_host);bool(t.approval_reference_present) }
    if (r.read_only_capabilities!==undefined) list(r.read_only_capabilities).forEach(v=>{const c=obj(v);str(c.capability);str(c.method);str(c.path);choice(c.status,['PREPARED','BLOCKED']);str(c.note)})
    str(obj(r.network).live_status);str(obj(r.gateway).status);str(obj(r.recovery).note)
    list(r.profiles).forEach(v=>{const p=obj(v);str(p.package_code);nullable(p.user_group_id,num);nullable(p.auth_profile_id,str)})
    list(r.endpoints);list(r.support_questions).forEach(str);list(obj(r.reconciliation).items)
  }
  else if (route==='/m7/overview') {
    choice(r.mode,['MOCK']);const n=obj(r.network);choice(n.mode,['MOCK']);choice(n.source,['MOCK']);list(n.devices).forEach(v=>{const d=obj(v);str(d.id_masked);str(d.alias);str(d.kind);choice(d.status,['ONLINE','OFFLINE','UNKNOWN']);nullable(d.cpu_percent,x=>typeof x==='number'&&x>=0&&x<=100||fail());nullable(d.memory_percent,x=>typeof x==='number'&&x>=0&&x<=100||fail())});nullable(n.online_clients,num);str(n.freshness_status);str(n.daily_definition);list(r.notifications).forEach(v=>{const j=obj(v);uuid(j.id);str(j.kind);str(j.status);num(j.attempts)});list(r.audit)
  }
  else if (route==='/operations/events') {
    choice(r.mode,['MOCK']);list(r.items).forEach(v=>{const e=obj(v);uuid(e.id);date(e.created_at);uuid(e.order_id);str(e.action);str(e.actor);str(e.outcome)})
  }
  else if (route==='/operations') {
    choice(r.mode,['MOCK']);choice(r.dry_run,[true]);num(r.total);num(r.page);num(r.page_size)
    list(r.items).forEach(v=>{const i=obj(v);uuid(i.order_id);date(i.created_at);str(i.package_code);num(i.amount_idr);str(i.payment_status);str(i.allocation_status);str(i.delivery_status);list(i.issues).forEach(str);choice(i.usage_status,['UNKNOWN']);choice(i.expires_at,[null]);choice(i.remaining_quota_mb,[null])})
  }
  else if (route==='/whatsapp-status') {
    choice(r.source,['DATABASE','MOCK','BAILEYS']);choice(r.mode,['DISABLED','MOCK','TEST']);choice(r.state,['DISABLED','UNAVAILABLE','MOCK_READY','DISCONNECTED','CONNECTING','PAIRING_REQUIRED','PAIRING_CODE_UNAVAILABLE','CONNECTED','LOGGED_OUT','BUDGET_EXHAUSTED','STOPPED']);date(r.checked_at);choice(r.real_whatsapp_verified,[false]);choice(r.live_commerce,[false]);list(r.queue).forEach(v=>{const q=obj(v);choice(q.status,['QUEUED','SENDING','UNKNOWN','FAILED','SENT','DELIVERED','READ','MOCK_DELIVERED']);num(q.count)})
  }
  else if (route==='/customers') {
    choice(r.source,['DATABASE']);choice(r.mode,['MOCK']);num(r.total);num(r.page);list(r.items).forEach(v=>{const i=obj(v);uuid(i.id);date(i.created_at);num(i.owned_vouchers);choice(i.mode,['MOCK'])})
  }
  else if (route==='/mac-requests' || route==='/mac-requests/decision') {
    const entry=(value:unknown)=>{const i=obj(value);choice(i.mode,['MOCK']);choice(i.source,['DATABASE']);uuid(i.id);uuid(i.voucher_id);uuid(i.customer_id);date(i.created_at);choice(i.status,['REQUESTED','APPROVED','REJECTED','MOCK_COMPLETED','MANUAL_ACTION_REQUIRED']);choice(i.reason,['MAC_STILL_BOUND','CHANGE_DEVICE','DEVICE_HELP']);nullable(i.result,str);nullable(i.accounting_preserved,bool);for(const field of ['snapshot','current_snapshot']) nullable(i[field],v=>{const s=obj(v);bool(s.online);bool(s.mac_bound);choice(s.traffic_state,['ACTIVE','IDLE','UNKNOWN']);num(s.revision);num(s.quota_total_bytes);num(s.quota_used_bytes);date(s.activated_at);date(s.expires_at)});nullable(i.decision,v=>{const d=obj(v);choice(d.decision,['APPROVED','REJECTED']);str(d.actor);str(d.note);date(d.at)})}
    if(route==='/mac-requests/decision') entry(r)
    else {choice(r.mode,['MOCK']);choice(r.source,['DATABASE']);num(r.total);num(r.page);num(r.page_size);list(r.items).forEach(entry)}
  }
  else if (route === '/network-ai/capabilities') {
    choice(r.mode, ['MOCK']); choice(r.source, ['DATABASE']); num(r.total); list(r.items)
  }
  else if (route === '/network-ai/telemetry') {
    choice(r.mode, ['MOCK']); choice(r.source, ['DATABASE']); obj(r.snapshot)
  }
  else if (route === '/network-ai/state') {
    choice(r.mode, ['MOCK']); choice(r.source, ['DATABASE'])
    obj(r.controller_state); obj(r.telemetry_snapshot); obj(r.congestion_analysis); list(r.recommendations)
  }
  else if (route === '/network-ai/history') {
    choice(r.mode, ['MOCK']); choice(r.source, ['DATABASE']); num(r.total_simulations); list(r.simulations); bool(r.rollback_available)
  }
  else if (route === '/network-ai/scenarios') {
    choice(r.mode, ['MOCK']); choice(r.source, ['DATABASE']); list(r.items)
  }
  else if (route === '/ops-health-panel') {
    date(r.generated_at); bool(r.read_only)
    const doku = obj(r.doku_status); str(doku.mode); bool(doku.production_enabled); bool(doku.checkout_enabled)
    obj(r.outbox_stats); num(r.awaiting_stock_count)
    list(r.incident_alerts); list(r.refunds); list(r.audit_logs)
  }
  else if (route === '/real-inventory') {
    date(r.generated_at); num(r.awaiting_stock_count)
    const totals = obj(r.totals)
    ;['total', 'available', 'reserved', 'assigned', 'issued', 'invalid', 'quarantined'].forEach(k => num(totals[k]))
    list(r.packages).forEach(v => {
      const p = obj(v)
      str(p.package_code); str(p.display_name); bool(p.low_stock_warning)
      ;['price_idr', 'quota_mb', 'duration_minutes', 'max_devices', 'speed_mbps', 'available', 'reserved', 'assigned', 'invalid', 'quarantined', 'total'].forEach(k => num(p[k]))
    })
    list(r.batch_history).forEach(v => {
      const b = obj(v)
      str(b.batch_id); num(b.total_count); date(b.imported_at)
    })
    list(r.recent_items).forEach(v => {
      const it = obj(v)
      str(it.inventory_id); str(it.package_code); str(it.masked_voucher_code); str(it.status); str(it.assigned_order_id); date(it.created_at)
    })
    list(r.audit_logs).forEach(v => {
      const a = obj(v)
      str(a.ledger_id); date(a.created_at); str(a.action); str(a.package_code); str(a.operator_id); str(a.reason)
      nullable(a.before_status, str); nullable(a.after_status, str); str(a.order_id)
    })
    if (r.replenishment !== undefined) {
      const rep = obj(r.replenishment)
      str(rep.circuit_breaker_status); bool(rep.live_writes_disabled); bool(rep.auto_replenishment_enabled); bool(rep.stop_sale_enabled)
      num(rep.daily_created_count); num(rep.daily_creation_limit); num(rep.pending_approvals_count); str(rep.reconciliation_status)
      list(rep.proposals).forEach(v => {
        const pr = obj(v)
        str(pr.package_code); str(pr.display_name); str(pr.urgency); str(pr.notes)
        ;['current_available_stock', 'staged_stock', 'low_stock_threshold', 'target_batch_size', 'max_inventory_cap', 'proposed_quantity', 'user_group_id'].forEach(k => num(pr[k]))
        str(pr.auth_profile_id)
      })
      list(rep.staged_vouchers).forEach(v => {
        const st = obj(v)
        str(st.staging_id); str(st.operation_id); str(st.package_code); num(st.user_group_id); str(st.provider_uuid)
        str(st.masked_code); str(st.code_hash); str(st.status); bool(st.is_sellable); date(st.created_at)
        nullable(st.approved_by, str); nullable(st.approved_at, str)
      })
    }
  }
  else if (route === '/replenishment/proposals' || route === '/replenishment/overview') {
    str(r.status); str(r.circuit_breaker); bool(r.auto_replenishment_enabled); bool(r.stop_sale_enabled); date(r.generated_at)
    list(r.proposals).forEach(v => {
      const pr = obj(v)
      str(pr.package_code); str(pr.display_name); str(pr.urgency); str(pr.notes)
      ;['current_available_stock', 'staged_stock', 'low_stock_threshold', 'target_batch_size', 'max_inventory_cap', 'proposed_quantity', 'user_group_id'].forEach(k => num(pr[k]))
      str(pr.auth_profile_id)
    })
  }
  else fail()
  return value
}
