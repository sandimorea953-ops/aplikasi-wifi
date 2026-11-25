import { test, expect, type Page } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const repoRoot = path.resolve(__dirname, '../..')
const screenshotsDir = path.resolve(repoRoot, 'docs/screenshots')

const order = {
  id: '11111111-1111-4111-8111-111111111111',
  created_at: '2026-10-25T07:00:00Z',
  package_code: '7HARI_25GB',
  amount_idr: 40000,
  status: 'PAID',
  providers: ['doku_mock'],
}

async function fixture(page: Page) {
  await page.route('**/api/admin/**', async (route) => {
    const url = new URL(route.request().url())
    if (!route.request().headers().authorization) {
      await route.fulfill({ status: 401, json: {} })
      return
    }
    const pathname = url.pathname.replace('/api/admin', '')
    let data: unknown = {}
    if (pathname === '/me') data = { role: 'administrator', read_only: true, data_mode: 'demo' }
    if (pathname === '/settings')
      data = {
        whatsapp: '085121114667',
        service_area: 'Batalyon B Pelopor',
        environment: 'test',
        data_mode: 'demo',
        providers: [
          { name: 'DOKU simulator', mode: 'MOCK', enabled: true },
          { name: 'Mayar API v2', mode: 'SANDBOX', enabled: true },
        ],
        gateway: { expected_model: 'EG310GH-P-E', verified: false },
      }
    if (pathname === '/overview')
      data = {
        total_orders: 128,
        pending_orders: 3,
        verified_payments: 125,
        real_revenue_idr: 0,
        simulation_revenue_idr: 4850000,
        revenue_note: 'Simulasi bukan pendapatan nyata.',
        mock_vouchers: 125,
        production_credential_records: 40,
        pending_deliveries: 0,
        generated_at: order.created_at,
        chart: [
          { date: '2026-11-12', orders: 8, verified_payments: 8 },
          { date: '2026-11-14', orders: 12, verified_payments: 11 },
          { date: '2026-11-16', orders: 15, verified_payments: 15 },
          { date: '2026-11-18', orders: 20, verified_payments: 19 },
          { date: '2026-11-20', orders: 18, verified_payments: 18 },
          { date: '2026-11-22', orders: 25, verified_payments: 24 },
          { date: '2026-11-24', orders: 30, verified_payments: 30 },
        ],
      }
    if (pathname === '/orders')
      data = {
        items: [
          order,
          {
            id: '22222222-2222-4222-8222-222222222222',
            created_at: '2026-11-25T08:00:00Z',
            package_code: 'BOT_30HARI_80GB',
            amount_idr: 100000,
            status: 'SETTLEMENT_VERIFICATION_PENDING',
            providers: ['mayar'],
          },
          {
            id: '33333333-3333-4333-8333-333333333333',
            created_at: '2026-11-25T09:30:00Z',
            package_code: 'BOT_1HARI_5GB',
            amount_idr: 10000,
            status: 'PENDING_PAYMENT',
            providers: ['doku_mock'],
          },
        ],
        total: 3,
        page: 1,
        page_size: 10,
      }
    if (pathname === '/packages')
      data = [
        { code: 'BOT_8JAM_2GB', price_idr: 5000, quota_mb: 2048, duration_minutes: 480, speed_mbps: 5, max_devices: 1 },
        { code: 'BOT_1HARI_5GB', price_idr: 10000, quota_mb: 5120, duration_minutes: 1440, speed_mbps: 5, max_devices: 1 },
        { code: 'BOT_3HARI_15GB', price_idr: 20000, quota_mb: 15360, duration_minutes: 4320, speed_mbps: 5, max_devices: 1 },
        { code: 'BOT_7HARI_30GB', price_idr: 40000, quota_mb: 30720, duration_minutes: 10080, speed_mbps: 5, max_devices: 1 },
        { code: 'BOT_14HARI_50GB', price_idr: 70000, quota_mb: 51200, duration_minutes: 20160, speed_mbps: 5, max_devices: 1 },
        { code: 'BOT_30HARI_80GB', price_idr: 100000, quota_mb: 81920, duration_minutes: 43200, speed_mbps: 5, max_devices: 1 },
      ]
    await route.fulfill({ json: data })
  })
}

async function login(page: Page) {
  await page.goto('/')
  await page.getByLabel('Nama pengguna').fill('test-admin')
  await page.getByLabel('Password admin').fill('browser-test-only')
  await page.getByRole('button', { name: 'Masuk ke Dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Overview operasional' })).toBeVisible()
}

test('capture redesign evidence screenshots across viewports', async ({ page }) => {
  await fixture(page)

  // 1. Desktop 1440px - Overview
  await page.setViewportSize({ width: 1440, height: 900 })
  await login(page)
  await page.screenshot({ path: path.join(screenshotsDir, 'redesign_overview_desktop_1440.png'), fullPage: true })

  // 2. Desktop 1440px - Analisis Finansial
  await page.evaluate(() => { window.location.hash = '#financial_analysis' })
  await page.getByRole('button', { name: 'Unit Economics (10 Paket)' }).click()
  await expect(page.getByRole('heading', { name: 'Tabel Unit Economics & Margin Per Paket (10 Paket BOT Resmi)' })).toBeVisible()
  await page.screenshot({ path: path.join(screenshotsDir, 'redesign_financial_analysis_desktop_1440.png'), fullPage: true })

  // 3. Desktop 1440px - Pesanan
  await page.evaluate(() => { window.location.hash = '#orders' })
  await expect(page.getByRole('heading', { name: 'Pesanan' }).first()).toBeVisible()
  await page.screenshot({ path: path.join(screenshotsDir, 'redesign_orders_desktop_1440.png'), fullPage: true })

  // 4. Tablet 768px - Overview
  await page.setViewportSize({ width: 768, height: 1024 })
  await page.evaluate(() => { window.location.hash = '#overview' })
  await expect(page.getByRole('heading', { name: 'Overview operasional' })).toBeVisible()
  await page.screenshot({ path: path.join(screenshotsDir, 'redesign_overview_tablet_768.png'), fullPage: true })

  // 5. Mobile 390px - Overview
  await page.setViewportSize({ width: 390, height: 844 })
  await page.screenshot({ path: path.join(screenshotsDir, 'redesign_overview_mobile_390.png'), fullPage: true })

  // 6. Mobile 375px - Analisis Finansial
  await page.setViewportSize({ width: 375, height: 667 })
  await page.evaluate(() => { window.location.hash = '#financial_analysis' })
  await page.getByRole('button', { name: 'Unit Economics (10 Paket)' }).click()
  await expect(page.getByRole('heading', { name: 'Tabel Unit Economics & Margin Per Paket (10 Paket BOT Resmi)' })).toBeVisible()
  await page.screenshot({ path: path.join(screenshotsDir, 'redesign_financial_analysis_mobile_375.png'), fullPage: true })
})
