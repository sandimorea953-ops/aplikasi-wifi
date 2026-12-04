import { test, expect } from '@playwright/test'
import { createRequire } from 'node:module'
import { readFileSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { pages } from '../src/content/pages'
import { BUSINESS_WHATSAPP, whatsAppUrl } from '../src/config/business'

const require = createRequire(import.meta.url)
for (const route of pages) {
  test(`${route.path}: static content, metadata, accessibility and responsive layout`, async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    const response = await page.goto(route.path)
    expect(response?.status()).toBe(200)
    await expect(page).toHaveTitle(`${route.title} | BiConnect`)
    await expect(page.locator('h1')).toHaveCount(1)
    await expect(page.locator('h1')).toBeVisible()
    expect(await page.locator('meta[name="description"]').getAttribute('content')).toBe(route.description)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') })
    const violations = await page.evaluate(async () => {
      const axe = (window as unknown as { axe: { run: (context: Document, options: object) => Promise<{ violations: { id: string; impact: string; nodes: { target: string[] }[] }[] }> } }).axe
      const result = await axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa'] } })
      return result.violations.map(value => ({ id: value.id, impact: value.impact, targets: value.nodes.map(node => node.target) }))
    })
    expect(violations).toEqual([])
    expect(errors).toEqual([])
  })
}

test('ten packages, safe ordering, Escape and focus restoration', async ({ page }) => {
  await page.goto('/paket')
  await expect(page.locator('.package-grid .package-card')).toHaveCount(10)
  const trigger = page.getByRole('button', { name: 'Pilih Paket 80 GB, 30 hari', exact: true })
  await trigger.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('BOT_30HARI_80GB')
  await expect(dialog).toContainText('Rp80.000')
  await expect(dialog.getByRole('link', { name: 'Pesan melalui WhatsApp' })).toHaveAttribute('href', /^https:\/\/wa\.me\/6285121114667\?text=/)
  await expect(dialog).toContainText('Pembayaran otomatis di website belum aktif.')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('menu navigation and legal links work', async ({ page }) => {
  await page.goto('/')
  const toggle = page.locator('button[aria-controls="primary-nav"]')
  if (await toggle.isVisible()) {
    await toggle.click()
    await expect(toggle).toHaveAttribute('aria-expanded', 'true')
  }
  await page.getByRole('navigation', { name: 'Navigasi utama' }).getByRole('link', { name: 'Paket Internet', exact: true }).click()
  await expect(page).toHaveURL(/\/paket\/?$/)
  await page.locator('footer').getByRole('link', { name: 'Kebijakan Privasi' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Kebijakan Privasi')
  await expect(page.getByText('Draf — perlu persetujuan pemilik usaha')).toBeVisible()
})

test('prerendered HTML works without JavaScript and all internal links have a target', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('http://127.0.0.1:4173/paket')
  await expect(page.locator('h1')).toContainText('Kebutuhanmu')
  await expect(page.locator('.package-card')).toHaveCount(10)
  await context.close()
  for (const route of pages) {
    const source = readFileSync(resolve('dist', `.${route.path}`, 'index.html'), 'utf8')
    expect(source).toContain('<h1')
    for (const match of source.matchAll(/href="(\/[^"#?]*)/g)) {
      const target = match[1]
      expect(existsSync(resolve('dist', `.${target}`)) || existsSync(resolve('dist', `.${target}`, 'index.html'))).toBe(true)
    }
  }
})

test('reduced motion and preview indexing defaults', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex, nofollow')
  expect(await page.locator('.signal-hub').evaluate(element => getComputedStyle(element).animationName)).toBe('none')
  await expect(page.locator('.nav-contact')).toHaveAttribute('href', whatsAppUrl())
})

test('all ten approved packages generate correctly encoded messages for the official number', async ({ page }) => {
  await page.goto('/paket')
  const cases = [
    ['BOT_8JAM_2GB', '2', '8 jam', 'Rp5.000', 'Pilih Paket 2 GB, 8 jam'],
    ['BOT_1HARI_5GB', '5', '1 hari', 'Rp10.000', 'Pilih Paket 5 GB, 1 hari'],
    ['BOT_3HARI_15GB', '15', '3 hari', 'Rp20.000', 'Pilih Paket 15 GB, 3 hari'],
    ['BOT_7HARI_30GB', '30', '7 hari', 'Rp30.000', 'Pilih Paket 30 GB, 7 hari'],
    ['BOT_14HARI_50GB', '50', '14 hari', 'Rp50.000', 'Pilih Paket 50 GB, 14 hari'],
    ['BOT_30HARI_80GB', '80', '30 hari', 'Rp80.000', 'Pilih Paket 80 GB, 30 hari'],
    ['BOT_30HARI_100GB', '100', '30 hari', 'Rp100.000', 'Pilih Paket 100 GB, 30 hari'],
    ['BOT_30HARI_150GB_1HP', '150', '30 hari', 'Rp35.000', 'Pilih Paket 150 GB, 30 hari'],
    ['BOT_2AKUN_150GB', '150', '30 hari', 'Rp150.000', 'Pilih Paket 150 GB, 30 hari, 2 perangkat'],
    ['BOT_3AKUN_200GB', '200', '30 hari', 'Rp200.000', 'Pilih Paket 200 GB, 30 hari, 3 perangkat'],
  ]
  for (const [code, quota, duration, price, buttonName] of cases) {
    await page.getByRole('button', { name: buttonName, exact: true }).click()
    const link = page.getByRole('dialog').getByRole('link', { name: 'Pesan melalui WhatsApp' })
    const href = await link.getAttribute('href')
    const url = new URL(href!)
    expect(url.origin).toBe('https://wa.me')
    expect(url.pathname).toBe(`/${BUSINESS_WHATSAPP}`)
    expect(url.searchParams.get('text')).toBe(`Halo BiConnect, saya ingin memesan paket ${code}: ${quota} GB, masa aktif ${duration}, harga ${price}. Mohon informasi cakupan hotspot dan instruksi pembeliannya.`)
    expect(url.searchParams.size).toBe(1)
    expect(url.hash).toBe('')
    await expect(link).toHaveAttribute('target', '_blank')
    await expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    await page.keyboard.press('Escape')
  }
})

test('header and contact WhatsApp actions are active without exposing payment claims', async ({ page }) => {
  await page.goto('/kontak')
  await expect(page.locator('.nav-contact')).toHaveAttribute('href', whatsAppUrl())
  await expect(page.locator('.contact-value')).toHaveText(`+${BUSINESS_WHATSAPP}`)
  const button = page.getByRole('link', { name: 'Buka WhatsApp' })
  await expect(button).toBeVisible()
  await expect(button).toHaveAttribute('rel', 'noopener noreferrer')
  const url = new URL((await button.getAttribute('href'))!)
  expect(url.pathname).toBe(`/${BUSINESS_WHATSAPP}`)
  expect(url.searchParams.get('text')).toContain('paket dan cakupan hotspot')
  await expect(page.getByText('Kontak pemesanan belum dikonfigurasi.')).toHaveCount(0)
})

test('visual snapshots', async ({ page }, testInfo) => {
  await page.goto('/')
  await page.evaluate(() => document.fonts.ready)
  await page.screenshot({ path: `test-results/home-${testInfo.project.name}.png`, fullPage: true, animations: 'disabled' })
  await page.screenshot({ path: `test-results/home-viewport-${testInfo.project.name}.png`, animations: 'disabled' })
})

test('coverage is factual on all four pages and does not imply an affiliation', async ({ page }) => {
  for (const path of ['/', '/tentang', '/kontak', '/cara-pembelian']) {
    await page.goto(path)
    await expect(page.locator('main')).toContainText('Batalyon B Pelopor')
    await expect(page.locator('main')).toContainText('area yang terjangkau sinyal Wi-Fi BiConnect')
    await expect(page.locator('main')).toContainText('bukan pernyataan afiliasi dengan pengelola lokasi')
  }
  await page.goto('/kontak')
  await expect(page.locator('.contact-details')).toContainText('085121114667')
  await expect(page.getByRole('link', { name: 'Buka WhatsApp' })).toHaveAttribute('href', /^https:\/\/wa\.me\/6285121114667\?text=/)
  await page.goto('/cara-pembelian')
  await expect(page.locator('.purchase-steps')).toContainText('Pelanggan perlu berada dalam area yang terjangkau sinyal Wi-Fi BiConnect')
})


test('paket multi HP resmi aktif tanpa telemetri jaringan internal', async ({ page }) => {
  await page.goto('/paket')
  for (const [code, gb, devices, price] of [
    ['BOT_2AKUN_150GB', '150', '2', 'Rp150.000'],
    ['BOT_3AKUN_200GB', '200', '3', 'Rp200.000'],
  ]) {
    const btn = page.getByRole('button', { name: `Pilih Paket ${gb} GB, 30 hari, ${devices} perangkat`, exact: true })
    const card = page.locator('.package-card').filter({ has: btn })
    await expect(card).toContainText(devices + ' perangkat per voucher')
    await expect(card).toContainText('Kuota bersama')
    await btn.click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toContainText(code)
    await expect(dialog).toContainText(price)
    await expect(dialog.getByRole('link', { name: 'Pesan melalui WhatsApp' })).toHaveAttribute('href', /^https:\/\/wa\.me\/6285121114667\?text=/)
    await page.getByRole('button', { name: 'Tutup ringkasan paket' }).click()
  }
  await expect(page.getByText(/192\.168\.110\./)).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Lihat Perangkat' })).toHaveCount(0)
})

test('production build removes demo simulation button and fails closed on checkout error', async ({ page }) => {
  await page.route('**/api/customer/orders', async (route) => {
    await route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'Penjualan voucher sementara dijeda oleh operator (Stop-Sale Aktif).' }),
    })
  })
  await page.goto('/paket')
  await page.getByRole('button', { name: 'Pilih Paket 80 GB, 30 hari', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: /Bayar Mandiri/ }).click()
  await dialog.locator('#qris-phone-input').fill('081234567890')
  await dialog.getByRole('button', { name: /Lanjut ke Pembayaran QRIS/ }).click()
  await expect(dialog.getByRole('alert')).toContainText('Stop-Sale Aktif')
  await expect(dialog.getByText(/No\. Pesanan:/)).toHaveCount(0)
  await expect(dialog.getByText(/Simulasi Pembayaran Berhasil/)).toHaveCount(0)
})

test('checkout uses server-controlled amount and never renders VC-SUCCESS fallback without voucher code', async ({ page }) => {
  await page.route('**/api/customer/orders', async (route) => {
    const req = route.request().postDataJSON()
    expect(req.price_idr).toBeUndefined()
    expect(req.quota_mb).toBeUndefined()
    await route.fulfill({
      status: 201,
      contentType: 'application/json',
      body: JSON.stringify({
        order_id: 'ORD-SERVER-AUTH-001',
        retrieval_token: 'tok-test-server-auth-001',
        total_amount: 80000,
        amount: 80000,
        qris_string: '000201010212TEST',
      }),
    })
  })
  await page.route('**/api/customer/orders/ORD-SERVER-AUTH-001/status*', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        order_id: 'ORD-SERVER-AUTH-001',
        visual_state: 'COMPLETED',
        voucher: null,
      }),
    })
  })
  await page.goto('/paket')
  await page.getByRole('button', { name: 'Pilih Paket 80 GB, 30 hari', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: /Bayar Mandiri/ }).click()
  await dialog.locator('#qris-phone-input').fill('081234567890')
  await dialog.getByRole('button', { name: /Lanjut ke Pembayaran QRIS/ }).click()
  await expect(dialog).toContainText('ORD-SERVER-AUTH-001')
  await expect(dialog).toContainText('Total: Rp80.000')
  await expect(dialog.getByText('VC-SUCCESS')).toHaveCount(0)
  await expect(dialog.getByText('Pembayaran Berhasil!')).toHaveCount(0)
})
