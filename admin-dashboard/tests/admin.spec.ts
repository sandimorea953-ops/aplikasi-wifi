import { test, expect, type Page } from '@playwright/test'
const order = { id: '11111111-1111-4111-8111-111111111111', created_at: '2026-10-25T07:00:00Z', package_code: '7HARI_25GB', amount_idr: 40000, status: 'PAID', providers: ['doku_mock'] }

test('communications show real connector state and reject secret-bearing responses', async ({ page }) => {
  await fixture(page)
  await page.route('**/api/admin/whatsapp-status', route => route.fulfill({ json: { source: 'MOCK', mode: 'MOCK', state: 'MOCK_READY', checked_at: order.created_at, real_whatsapp_verified: false, live_commerce: false, queue: [{ status: 'MOCK_DELIVERED', count: 1 }] } }))
  await page.route('**/api/admin/customers?*', route => route.fulfill({ json: { source: 'DATABASE', mode: 'MOCK', verification_status: 'UNVERIFIED', evidence: null, observed_at: null, fetched_at: order.created_at, freshness_status: 'UNKNOWN', tenant_id: null, network_id: null, total: 1, page: 1, items: [{ id: order.id, created_at: order.created_at, owned_vouchers: 1, mode: 'MOCK' }] } }))
  await login(page); await navigate(page, 'WhatsApp & Pelanggan')
  await expect(page.getByRole('heading', { name: 'Koneksi WhatsApp' })).toBeVisible()
  await expect(page.getByText('MOCK_READY', { exact: true })).toBeVisible()
  await expect(page.getByRole('cell', { name: '11111111', exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.route('**/api/admin/whatsapp-status', route => route.fulfill({ json: { access_token: 'private-canary-must-not-be-rendered' } }))
  await page.getByRole('button', { name: 'Segarkan', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('tidak sesuai kontrak')
  await expect(page.locator('body')).not.toContainText('private-canary-must-not-be-rendered')
})
test('M7 network intelligence preserves UNKNOWN and mock notification states', async ({ page }) => {
  await fixture(page)
  await page.route('**/api/admin/m7/overview?*', route => route.fulfill({ json: { mode: 'MOCK', network: { mode: 'MOCK', source: 'MOCK', devices: [], online_clients: null, freshness_status: 'UNKNOWN', daily_definition: 'DATA_INCOMPLETE', upload_mb: null, download_mb: null }, notifications: [{ id: order.id, kind: 'EXPIRY_H24', status: 'SENT', attempts: 1, failure: null }], audit: [] } }))
  await login(page); await navigate(page, 'Network Intelligence')
  await expect(page.getByRole('heading', { name: 'Network Intelligence MOCK' })).toBeVisible()
  await expect(page.getByText('DATA_INCOMPLETE', { exact: true })).toBeVisible()
  await expect(page.getByText('EXPIRY_H24 · SENT · attempt 1 · Tidak ada failure tercatat', { exact: true })).toBeVisible()
  await page.route('**/api/admin/m7/commands', route => route.fulfill({ json: { mode: 'MOCK', message: 'SIMULASI RINGKASAN_JARINGAN: LIVE BLOCKED' } }))
  await page.getByRole('button', { name: 'Jalankan perintah read-only MOCK', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('LIVE BLOCKED')
})
test('M5 operational reconciliation is read-only until explicit mock capability', async ({ page }) => {
  await fixture(page)
  await page.route('**/api/admin/operations?*', route => route.fulfill({ json: { mode: 'MOCK', dry_run: true, total: 1, page: 1, page_size: 10, items: [{ order_id: order.id, created_at: order.created_at, package_code: order.package_code, amount_idr: 40000, payment_status: 'SUCCESS', allocation_status: 'ALLOCATION_PENDING', delivery_status: 'DELIVERY_PENDING', usage_status: 'UNKNOWN', expires_at: null, remaining_quota_mb: null, issues: ['PAID_NOT_ALLOCATED'] }] } }))
  await login(page)
  await navigate(page, 'Operasi Voucher')
  await expect(page.getByRole('heading', { name: 'Operasi voucher MOCK' })).toBeVisible()
  await expect(page.getByText('PAID_NOT_ALLOCATED', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Konfirmasi retry MOCK', exact: true })).toHaveCount(0)
  await page.getByText('Aktifkan aksi operator lokal MOCK', { exact: true }).click()
  await page.getByLabel('Kapabilitas operator MOCK', { exact: true }).fill('fake-ui-capability-not-a-real-key')
  await page.route('**/api/admin/operations/orders/*/actions', async route => {
    expect(route.request().postDataJSON().action).toBe('RETRY_MOCK')
    await route.fulfill({ json: { mode: 'MOCK', status: 'MOCK_DELIVERED' } })
  })
  await page.getByRole('button', { name: 'Konfirmasi retry MOCK', exact: true }).click()
  await expect(page.getByRole('status')).toContainText('Aksi MOCK selesai')
})
function deviceFixture(data: Record<string, unknown>) {
  const devices = data.devices as Record<string, unknown>[]
  return { ...data, contract_version:'2', mode:'MOCK', source:'MOCK', identity_source:'DATABASE', entitlement_source:'DATABASE', live_verified:false,
    verification_status:'VERIFIED', evidence:'MOCK_EXPLICIT_VOUCHER_LINK', observed_at:null, fetched_at:order.created_at,freshness_status:'UNKNOWN',tenant_id:null,network_id:null,
    voucher_id:order.id,account_id:null,remote_voucher_uuid:null,remote_account_uuid:null,profile_id:null,package_code:'30HARI_140GB_2HP',
    quota_unit:'MB',accounting_unit:'UNKNOWN',duration_unit:'MINUTES',max_device_count:data.max_devices,bound_device_count:data.bound_client_count,
    collection_status:'COMPLETE',returned_count:data.network_client_count,total_count:data.network_client_count,
    devices:devices.map((d,i)=>({...d,client_id:'22222222-2222-4222-8222-'+String(i+1).padStart(12,'0'),mac:typeof d.mac==='string'?d.mac.slice(0,2)+':**:**:**:'+d.mac.slice(-5):null})) }
}
async function fixture(page: Page, failure = false) {
  await page.route('**/api/admin/**', async route => {
    const url = new URL(route.request().url())
    if (!route.request().headers().authorization) { await route.fulfill({ status: 401, json: {} }); return }
    const path = url.pathname.replace('/api/admin', '')
    if (failure && path === '/overview') { await route.fulfill({ status: 503, json: {} }); return }
    let data: unknown = {}
    if (path === '/me') data = { role: 'administrator', read_only: true, data_mode: 'demo' }
    if (path === '/settings') data = { whatsapp: '085121114667', service_area: 'Batalyon B Pelopor', environment: 'test', data_mode: 'demo', providers: [{ name: 'DOKU simulator', mode: 'MOCK', enabled: true }], gateway: { expected_model: 'EG310GH-P-E', verified: false } }
    if (path === '/overview') data = { total_orders: 1, pending_orders: 0, verified_payments: 1, real_revenue_idr: 0, simulation_revenue_idr: 40000, revenue_note: 'Simulasi bukan pendapatan nyata.', mock_vouchers: 1, production_credential_records: 0, pending_deliveries: 1, generated_at: order.created_at, chart: [{ date: '2026-10-25', orders: 1, verified_payments: 1 }] }
    if (['/orders', '/payments', '/vouchers', '/provisioning-jobs', '/deliveries'].includes(path)) data = { items: path === '/orders' && !url.searchParams.has('q') ? [order] : [], total: path === '/orders' ? 1 : 0, page: 1, page_size: 10 }
    if (path.startsWith('/orders/')) data = { ...order, payments: [], history_note: 'Event tersimpan, bukan ledger lengkap.', history: [{ time: order.created_at, label: 'Order dibuat', source: 'orders' }] }
    if (path === '/voucher-recovery') data = { items: [], total: 0, mock_session_count: 0, checklist: { items: [{ name: 'Idle Client Timeout', status: 'BELUM_DIVERIFIKASI' }] } }
    if (path === '/ruijie-readiness') data = { mode: 'MOCK/DRY_RUN', document: { version: 'V2.0.3', updated: '2026-05-27' }, configuration: { app_id_present: false, secret_present: false }, flags: { readonly_requested: false, live_transport_enabled: false, production_create_enabled: false }, network: { expected_group_id: 8141116, expected_name: 'BiConnect', region: 'Asia/Jakarta', tenant_status: 'UNKNOWN', live_status: 'UNKNOWN' }, gateway: { expected_model: 'EG310GH-P-E', status: 'UNKNOWN' }, profiles: [{ package_code: '1HARI_5GB', user_group_id: 436676, auth_profile_id: null, live_status: 'UNKNOWN', fixture_status: 'IMPLEMENTED_MOCK' }], endpoints: [{ section: '2.3.1', method: 'POST', path: '/service/api/open/auth/voucher/create/{groupId}', documentation_status: 'DOCUMENTED', implementation_status: 'IMPLEMENTED_MOCK', note: 'Production hard-disabled' }], recovery: { status: 'UNSUPPORTED', documentation_status: 'NOT_DOCUMENTED', note: 'Kick/unbind not documented' }, fixture_result: { status: 'IMPLEMENTED_MOCK', user_groups: 6, remote_vouchers: 3, live_evidence: false }, reconciliation: { writes: 0, items: [] }, support_questions: ['Confirm profile and bandwidth units with Ruijie Support.'] }
    if (path === '/inventory') data = { items: [], events: [], total: 0, history_note: 'Ledger dimulai pada migrasi 0008.' }
    if (path === '/packages') data = [{ code: '7HARI_25GB', price_idr: 40000, user_group_id: 430317, quota_mb: 25600, duration_minutes: 10080, speed_mbps: 5, max_devices: 1 }]
    await route.fulfill({ json: data })
  })
}
async function login(page: Page) { await page.goto('/'); await page.getByLabel('Nama pengguna').fill('test-admin'); await page.getByLabel('Password admin').fill('browser-test-only'); await page.getByRole('button', { name: 'Masuk ke Dashboard' }).click(); await expect(page.getByRole('heading', { name: 'Overview operasional' })).toBeVisible() }
async function navigate(page: Page, label: string) { const menu = page.getByRole('button', { name: 'Buka menu' }); if (await menu.isVisible()) await menu.click(); await page.getByRole('navigation').getByRole('link', { name: label, exact: true }).click() }

test('login dibutuhkan dan kredensial tidak dipersistenkan', async ({ page }) => { await fixture(page); await page.goto('/'); await expect(page.getByRole('heading', { name: 'Selamat datang kembali.' })).toBeVisible(); await login(page); expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0); await page.reload(); await expect(page.getByLabel('Password admin')).toBeVisible() })
test('overview nyata dibedakan dari fixture DEMO', async ({ page }) => { await fixture(page); await login(page); await expect(page.getByText('DEMO — data uji terisolasi, bukan transaksi nyata.')).toBeVisible(); await expect(page.getByText('Pendapatan nyata terverifikasi')).toBeVisible(); await expect(page.getByRole('img', { name: /Grafik jumlah/ })).toBeVisible(); expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true) })
test('navigasi enam halaman dan katalog read-only', async ({ page }) => { await fixture(page); await login(page); for (const label of ['Pesanan', 'Pembayaran', 'Voucher Hotspot', 'Paket Internet', 'Pengaturan']) { await navigate(page, label); await expect(page.getByRole('heading', { name: label, exact: true }).first()).toBeVisible() } await expect(page.getByText('085121114667')).toBeVisible(); await expect(page.getByText('Batalyon B Pelopor', { exact: true })).toBeVisible(); await navigate(page, 'Paket Internet'); await expect(page.getByText('430317')).toBeVisible(); await expect(page.getByRole('button', { name: /PAID|Bayar|Simpan/ })).toHaveCount(0) })
test('detail riwayat dan penutupan keyboard', async ({ page }) => { await fixture(page); await login(page); await page.getByRole('button', { name: 'Detail pesanan ' + order.id }).click(); await expect(page.getByRole('dialog')).toBeVisible(); await expect(page.getByText('Order dibuat')).toBeVisible(); await page.keyboard.press('Escape'); await expect(page.getByRole('dialog')).toHaveCount(0) })
test('pencarian diteruskan ke backend dan empty state', async ({ page }) => { await fixture(page); await login(page); await navigate(page, 'Pesanan'); await page.getByRole('textbox', { name: 'Cari ID atau paket' }).fill('tidak-ada'); const request = page.waitForRequest(r => r.url().includes('q=tidak-ada')); await page.getByRole('button', { name: 'Cari', exact: true }).click(); await request; await expect(page.getByRole('heading', { name: 'Belum ada pesanan yang sesuai' })).toBeVisible() })
test('error backend tidak diganti angka contoh', async ({ page }) => { await fixture(page, true); await login(page); await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByText('Pendapatan nyata terverifikasi')).toHaveCount(0) })
test('login salah ditolak tanpa membuka data', async ({ page }) => { await page.route('**/api/admin/**', r => r.fulfill({ status: 401, json: {} })); await page.goto('/'); await page.getByLabel('Nama pengguna').fill('bad'); await page.getByLabel('Password admin').fill('wrong'); await page.getByRole('button', { name: 'Masuk ke Dashboard' }).click(); await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByRole('heading', { name: 'Overview operasional' })).toHaveCount(0) })

test('loading state selama query backend', async ({ page }) => { await fixture(page); await page.route('**/api/admin/overview', async route => { await new Promise(resolve => setTimeout(resolve, 800)); await route.fulfill({ status: 503, json: {} }) }); await login(page); await expect(page.getByRole('status')).toBeVisible(); await expect(page.getByRole('alert')).toBeVisible() })
test('sesi ditolak backend kembali ke login', async ({ page }) => { await fixture(page); await login(page); await expect(page.getByText('Pendapatan nyata terverifikasi')).toBeVisible(); await page.route('**/api/admin/**', route => route.fulfill({ status: 401, json: {} })); await page.getByRole('button', { name: 'Segarkan' }).click({ noWaitAfter: true }); await expect(page.getByLabel('Password admin')).toBeVisible(); await expect(page.getByRole('heading', { name: 'Overview operasional' })).toHaveCount(0) })
test('aksesibilitas dan snapshot DEMO', async ({ page }) => { await fixture(page); await login(page); await page.addScriptTag({ path: 'node_modules/axe-core/axe.min.js' }); const violations = await page.evaluate(async () => { const axe = (window as unknown as { axe: { run: (options: unknown) => Promise<{ violations: { id: string; impact: string; nodes: {target: string[]}[] }[] }> } }).axe; return (await axe.run({ runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] } })).violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.map(n => n.target) })) }); expect(violations).toEqual([]); await page.screenshot({ path: 'test-results/overview-' + test.info().project.name + '.png', fullPage: true }) })

test('rancangan pemulihan admin tidak menawarkan reset atau tindakan aktif', async ({ page }) => { await fixture(page); await login(page); await navigate(page, 'Voucher Hotspot'); await expect(page.getByRole('heading', { name: 'Review pemulihan sesi voucher' })).toBeVisible(); await expect(page.getByRole('button', { name: 'Kick Offline (rancangan)', exact: true })).toBeDisabled(); await expect(page.getByRole('button', { name: 'Unbind MAC (rancangan)', exact: true })).toBeDisabled(); await expect(page.getByText('Idle Client Timeout:', { exact: false })).toBeVisible(); await expect(page.getByRole('button', { name: /Reset Voucher/ })).toHaveCount(0) })


test('inventory ledger read-only dengan batas riwayat yang jelas', async ({ page }) => {
  await fixture(page); await login(page); await navigate(page, 'Voucher Hotspot')
  await expect(page.getByRole('heading', { name: 'Inventory voucher MOCK' })).toBeVisible()
  await expect(page.getByText('Ledger dimulai pada migrasi 0008.', { exact: false })).toBeVisible()
  await expect(page.getByLabel('Filter paket')).toBeVisible()
  await expect(page.getByText('Belum ada event inventory pada filter ini.')).toBeVisible()
})


test('ledger berisi fallback dan referensi aman tetap responsif', async ({ page }) => {
  await fixture(page)
  await page.route('**/api/admin/inventory?**', route => route.fulfill({ json: {
    items: [{ package_code: '7HARI_25GB', available: 1, allocated: 1, disabled: 0, expired: 0, invalid: 0, mock_created: 2 }],
    events: [{ id: order.id, created_at: order.created_at, package_code: '7HARI_25GB', inventory_id: order.id,
      order_id: order.id, job_id: order.id, action: 'FALLBACK_COMPLETED', reason: 'MOCK_CREATED', before_status: null,
      after_status: 'AVAILABLE', available_count: 0, job_status: 'MOCK_COMPLETED', delivery_status: 'MOCK_DELIVERED' }],
    total: 1, history_note: 'DEMO terisolasi.'
  } }))
  await login(page); await navigate(page, 'Voucher Hotspot')
  await expect(page.getByText('FALLBACK_COMPLETED', { exact: true })).toBeVisible()
  await expect(page.getByText('MOCK_CREATED', { exact: true })).toBeVisible()
  await expect(page.getByRole('cell',{name:'- / Tersedia',exact:true})).toBeVisible()
  await expect(page.getByText('MOCK_COMPLETED / MOCK_DELIVERED', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})


test('Ruijie readiness membedakan fixture dari bukti live tanpa aksi write', async ({ page }) => {
  await fixture(page); await login(page); await navigate(page, 'Ruijie Readiness')
  await expect(page.getByRole('heading', { name: 'Ruijie Integration Readiness' })).toBeVisible()
  await expect(page.getByText('Belum diperoleh', { exact: true })).toBeVisible()
  await expect(page.getByText('POST /service/api/open/auth/voucher/create/{groupId}', { exact: true })).toBeVisible()
  await expect(page.getByText('Production hard-disabled', { exact: true })).toBeVisible()
  await expect(page.getByText('NOT_DOCUMENTED / UNSUPPORTED:', { exact: false })).toBeVisible()
  await expect(page.getByRole('button', { name: /create|generate|kick|unbind|aktifkan/i })).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})


test('monitoring voucher MOCK hanya snapshot admin dengan refresh manual dan MAC disamarkan', async ({ page }) => {
  await fixture(page)
  await page.route('**/api/admin/vouchers?**', route => route.fulfill({ json: { items: [{ id:order.id, order_id:order.id, username:'mock-stock-metadata-only', package_code:'30HARI_140GB_2HP', user_group_id:null,quota_mb:143360,duration_minutes:43200,speed_mbps:5,max_devices:2,mode:'MOCK',created_at:order.created_at,provisioning_status:'MOCK_COMPLETED',delivery_status:'MOCK_DELIVERED' }],total:1,page:1,page_size:10 } }))
  let reads=0
  await page.route('**/api/admin/vouchers/*/devices', route => {
    reads++
    return route.fulfill({ json: deviceFixture({ source:'MOCK_FIXTURE_NOT_LIVE_TELEMETRY',package_name:'140 GB · 2 HP · 30 Hari',quota_total_mb:143360,quota_used_mb:null,quota_remaining_mb:null,duration_minutes:43200,activated_at:null,expires_at:null,max_devices:2,online_count:reads===1?2:1,network_client_count:3,bound_client_count:1,unverified_client_count:1,association_status:'ASSOCIATION_VERIFIED_MOCK',availability:'AVAILABLE',updated_at:order.created_at,devices:[{ ip:reads===1?'192.168.110.101':'192.168.110.105',mac:'02:00:00:00:12:34',status:'ONLINE',last_seen:order.created_at,hostname:null,gateway:'MOCK-EG310GH-P-E' },{ ip:'192.168.110.102',mac:'02:00:00:00:56:78',status:reads===1?'ONLINE':'OFFLINE',last_seen:order.created_at,hostname:null,gateway:null }] }) })
  })
  await login(page);await navigate(page,'Voucher Hotspot')
  await page.getByRole('button',{name:'Lihat Perangkat',exact:true}).click()
  const dialog=page.getByRole('dialog');await expect(dialog.locator('.device-metrics > div').filter({hasText:'Perangkat online'}).locator('dd')).toHaveText('2')
  await expect(dialog.locator('.device-metrics > div').filter({hasText:'Perangkat terikat'}).locator('dd')).toHaveText('1')
  await expect(dialog.locator('.device-metrics > div').filter({hasText:'Kapasitas maksimal voucher'}).locator('dd')).toHaveText('2')
  await expect(dialog).toContainText('Relasi terverifikasi (Simulasi)')
  await expect(dialog).not.toContainText('ASSOCIATION_VERIFIED_MOCK')
  await expect(dialog).not.toContainText('AVAILABLE')
  await expect(dialog).toContainText('SIMULASI / MOCK')
  await expect(dialog).toContainText('192.168.110.101');await expect(dialog).toContainText('02:**:**:**:12:34')
  await expect(dialog).not.toContainText('02:00:00:00:12:34')
  expect(reads).toBe(1)
  await page.getByRole('button',{name:'Refresh data perangkat'}).click()
  await expect(dialog).toContainText('192.168.110.105');await expect(dialog.getByText('Offline',{exact:true})).toBeVisible()
  await expect(dialog.locator('.device-metrics > div').filter({hasText:'Perangkat online'}).locator('dd')).toHaveText('1');expect(reads).toBe(2)
  for (const width of [320,360,390,1440]) {
    await page.setViewportSize({width,height:width<500?740:1000})
    expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true)
    expect(await dialog.locator('.device-modal-content').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true)
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
    const close=dialog.getByRole('button',{name:'Tutup detail'})
    const bounds=await close.boundingBox();expect(bounds!.width).toBeGreaterThanOrEqual(44);expect(bounds!.height).toBeGreaterThanOrEqual(44)
    await expect(close).toBeInViewport()
    await dialog.getByRole('button',{name:'Refresh data perangkat'}).scrollIntoViewIfNeeded()
    const refreshBounds=await dialog.getByRole('button',{name:'Refresh data perangkat'}).boundingBox()
    expect(refreshBounds!.height).toBeGreaterThanOrEqual(44)
  }
  await dialog.getByRole('button',{name:'Tutup detail'}).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByRole('button',{name:'Lihat Perangkat',exact:true})).toBeFocused()
})


async function monitorCase(page: Page, payload: unknown) {
  await fixture(page)
  await page.route('**/api/admin/vouchers?**',route=>route.fulfill({json:{items:[{id:order.id,order_id:order.id,username:'mock-stock-metadata-only',package_code:'30HARI_140GB_2HP',user_group_id:null,quota_mb:143360,duration_minutes:43200,speed_mbps:5,max_devices:2,mode:'MOCK',created_at:order.created_at,provisioning_status:'MOCK_COMPLETED',delivery_status:'MOCK_DELIVERED'}],total:1,page:1,page_size:10}}))
  await page.route('**/api/admin/vouchers/*/devices',route=>route.fulfill({json:payload}))
  await login(page);await navigate(page,'Voucher Hotspot');await page.getByRole('button',{name:'Lihat Perangkat',exact:true}).click()
  return page.getByRole('dialog')
}
function emptySnapshot() {
  return deviceFixture({package_name:'Fixture',quota_total_mb:143360,quota_used_mb:null,quota_remaining_mb:null,duration_minutes:43200,activated_at:null,expires_at:null,max_devices:2,online_count:0,bound_client_count:0,network_client_count:0,unverified_client_count:0,association_status:'ASSOCIATION_UNVERIFIED',availability:'AVAILABLE',updated_at:order.created_at,devices:[]})
}
test('invalid monitoring response fails closed without invented simulation',async({page})=>{
  const dialog=await monitorCase(page,{})
  await expect(dialog.getByRole('alert')).toContainText('tidak sesuai kontrak')
  await expect(dialog.locator('.device-snapshot')).toHaveCount(0)
  await expect(dialog.getByText('SIMULASI / MOCK',{exact:true})).toHaveCount(0)
})
test('LIVE source cannot replace an inactive MOCK route or fallback to simulation',async({page})=>{
  const dialog=await monitorCase(page,{...emptySnapshot(),source:'RUIJIE_READ_ONLY',live_verified:true})
  await expect(dialog.getByRole('alert')).toContainText('tidak sesuai kontrak')
  await expect(dialog.getByText('SIMULASI / MOCK',{exact:true})).toHaveCount(0)
})
test('partial stale unverified data stays unknown while confirmed zero stays zero',async({page})=>{
  const dialog=await monitorCase(page,{...emptySnapshot(),verification_status:'ASSOCIATION_UNVERIFIED',evidence:null,collection_status:'PARTIAL',observed_at:'2026-10-24T00:00:00Z',freshness_status:'STALE',online_count:null,bound_client_count:null,bound_device_count:null,network_client_count:null,total_count:null})
  await expect(dialog).toContainText('Data usang (stale)')
  await expect(dialog).toContainText('Relasi belum terverifikasi')
  await expect(dialog.locator('.device-metrics > div').filter({hasText:'Perangkat online'}).locator('dd')).toHaveText('Belum tersedia')
  await expect(dialog.locator('.device-snapshot')).toHaveCount(0)
  await page.route('**/api/admin/vouchers/*/devices',route=>route.fulfill({json:{...emptySnapshot(),verification_status:'ASSOCIATION_UNVERIFIED',evidence:null}}))
  await dialog.getByRole('button',{name:'Refresh data perangkat'}).click()
  await expect(dialog.locator('.device-metrics > div').filter({hasText:'Perangkat online'}).locator('dd')).toHaveText('0')
  await expect(dialog).toContainText('Kesegaran belum tersedia')
})


test('M4 failed mock fulfillment is visible without a manual PAID control',async({page})=>{
  await fixture(page)
  await page.route('**/api/admin/orders/*',route=>route.fulfill({json:{...order,payments:[],history:[],history_note:'Recorded events only.',fulfillment:{mode:'MOCK',flow:'VOUCHER',stage:'ALLOCATION_FAILED',requires_attention:true,provisioning_status:'MOCK_QUEUED',delivery_status:'NOT_SCHEDULED',renewal_status:null}}}))
  await login(page)
  await navigate(page,'Pesanan')
  await page.getByRole('button',{name:'Detail pesanan '+order.id}).click()
  await expect(page.getByRole('heading',{name:'Pemenuhan SIMULASI'})).toBeVisible()
  await expect(page.getByText('Perlu pemeriksaan admin: proses belum selesai.')).toBeVisible()
  await expect(page.getByText('ALLOCATION_FAILED',{exact:true})).toBeVisible()
  await expect(page.getByRole('button',{name:/ubah.*PAID/i})).toHaveCount(0)
})


test('M10 menu admin native read-only memakai autentikasi dashboard', async ({ page }) => {
  await fixture(page)
  await page.route('**/api/admin/interactive/menu', route => route.fulfill({ json: { mode: 'MOCK', read_only: true, context_id: 'offline', interactive: { type: 'list', body: { text: 'Menu admin MOCK' }, action: { button: 'Menu Admin', sections: [{ rows: [{ id: 'ad10.offline.admin_orders', title: 'Daftar Pesanan', description: 'Read-only' }] }] } } } }))
  await page.route('**/api/admin/interactive/select', route => route.fulfill({ json: { mode: 'MOCK', read_only: true, live_mutation: false, text: 'Pesanan DATABASE: 1' } }))
  await login(page); await navigate(page, 'WhatsApp & Pelanggan')
  await page.getByRole('button', { name: 'Buka Menu Admin Interaktif', exact: true }).click()
  await page.getByRole('button', { name: 'Daftar Pesanan', exact: true }).click()
  await expect(page.getByText('Pesanan DATABASE: 1', { exact: true })).toBeVisible()
})

test('same-origin CF_Authorization cookie diteruskan ke /api/admin/me dan error 401 ditangani tanpa redirect 302', async ({ page, context }) => {
  const apiHitsOnLoad: string[] = []
  let accessRedirectHits = 0
  await page.route('https://holy-flower-ec42.cloudflareaccess.com/**', async route => {
    accessRedirectHits++
    await route.abort()
  })

  await context.addCookies([{ name: 'CF_Authorization', value: 'valid-access-jwt-fixture', url: 'http://127.0.0.1:4175/' }])
  let seenCookie = ''
  let seenAuth = ''
  await page.route('**/api/admin/**', async route => {
    apiHitsOnLoad.push(route.request().url())
    const headers = route.request().headers()
    seenCookie = headers.cookie ?? ''
    seenAuth = headers.authorization ?? ''
    if (!seenCookie.includes('CF_Authorization=valid-access-jwt-fixture')) {
      await route.fulfill({ status: 302, headers: { Location: 'https://holy-flower-ec42.cloudflareaccess.com/login' } })
      return
    }
    if (seenAuth !== 'Basic ' + btoa('biconnect_ops:ValidTestPass123!')) {
      await route.fulfill({ status: 401, json: { detail: 'Invalid admin credentials' } })
      return
    }
    await route.fulfill({ json: { role: 'administrator', read_only: true, data_mode: 'operational' } })
  })

  // 1. Initial load must NOT make any automatic /api/admin/* call before login submit
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Selamat datang kembali.' })).toBeVisible()
  expect(apiHitsOnLoad).toEqual([])

  // 2. Submit with valid Access cookie + wrong Basic password -> backend 401, NOT 302
  await page.getByLabel('Nama pengguna').fill('biconnect_ops')
  await page.getByLabel('Password admin').fill('wrong-password-123')
  await page.getByRole('button', { name: 'Masuk ke Dashboard' }).click()
  await expect(page.getByRole('alert')).toContainText('Sesi tidak valid. Silakan masuk kembali.')
  expect(seenCookie).toContain('CF_Authorization=valid-access-jwt-fixture')
  expect(seenAuth).toBe('Basic ' + btoa('biconnect_ops:wrong-password-123'))
  expect(accessRedirectHits).toBe(0)

  // 3. Submit when Access cookie missing -> 302 rejected without following redirect cross-origin
  await context.clearCookies()
  await page.getByRole('button', { name: 'Masuk ke Dashboard' }).click()
  await expect(page.getByRole('alert')).toContainText('Sesi Cloudflare Access')
  expect(accessRedirectHits).toBe(0)

  // 4. Restore cookie and valid Basic credentials -> authenticated dashboard overview
  await context.addCookies([{ name: 'CF_Authorization', value: 'valid-access-jwt-fixture', url: 'http://127.0.0.1:4175/' }])
  await page.getByLabel('Password admin').fill('ValidTestPass123!')
  await page.getByRole('button', { name: 'Masuk ke Dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Overview operasional' })).toBeVisible()
})
