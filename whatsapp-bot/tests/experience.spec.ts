import { test, expect } from '@playwright/test'
import { login, go, paidVoucher, prepare, pay, fulfill } from './navigation'

test('navigasi pelanggan menjaga draft dan memisahkan alat operator', async ({ page }) => {
  await login(page)
  await expect(page.getByRole('navigation', { name: 'Navigasi pelanggan' }).getByRole('button')).toHaveText(['Chat', 'Voucher Saya', 'Riwayat'])
  await expect(page.getByRole('button', { name: 'SUCCESS', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Jalankan scheduler H-1 MOCK' })).toHaveCount(0)
  await page.getByLabel('Pesan pelanggan', { exact: true }).fill('draft belum dikirim')
  await go(page, 'Voucher Saya'); await expect(page.getByRole('heading', { name: 'Belum ada voucher', exact: true })).toBeVisible()
  await go(page, 'Riwayat'); await expect(page.getByText('Belum ada pembelian.', { exact: true })).toBeVisible()
  await go(page, 'Chat'); await expect(page.getByLabel('Pesan pelanggan', { exact: true })).toHaveValue('draft belum dikirim')
  await expect(page.getByRole('log')).not.toContainText('draft belum dikirim')
  await page.getByRole('button', { name: 'Masa Aktif', exact: true }).click()
  await expect(page.getByRole('log').locator('.customer').last()).toContainText('cek masa aktif')
  await expect(page.getByRole('log').locator('.bot').last()).not.toContainText('Pesan belum dikenali')
})

test('penyimpanan consent yang ditolak tidak menampilkan persetujuan palsu', async ({ page }) => {
  await login(page); await go(page, 'Pengaturan Notifikasi')
  const choice = page.getByRole('checkbox', { name: /Pengingat masa berlaku voucher/ })
  await expect(choice).not.toBeChecked()
  await page.route('**/notification-preferences', route => route.request().method() === 'POST' ? route.fulfill({ status: 503, json: { detail: 'private upstream detail' } }) : route.continue())
  await choice.click(); await expect(page.getByText(/Permintaan ditolak atau belum tersedia/)).toBeVisible()
  await expect(choice).not.toBeChecked(); await expect(page.locator('body')).not.toContainText('private upstream detail')
})

test('kirim ulang hanya ditawarkan setelah voucher dialokasikan', async ({ page }) => {
  await login(page); await prepare(page); await pay(page); await go(page, 'Riwayat')
  await expect(page.locator('.purchase-history')).toContainText('Berhasil')
  await expect(page.getByRole('button', { name: 'Kirim ulang voucher MOCK', exact: true })).toHaveCount(0)
  await fulfill(page); await go(page, 'Riwayat')
  await expect(page.getByRole('button', { name: 'Kirim ulang voucher MOCK', exact: true })).toBeVisible()
})

test('balasan kuota terlambat tidak menarik pengguna keluar dari pengaturan', async ({ page }) => {
  await paidVoucher(page)
  const quota = page.waitForResponse(r => r.url().endsWith('/messages') && r.request().method() === 'POST' && r.request().postDataJSON().text === 'cek kuota')
  await page.getByRole('button', { name: 'Cek Kuota melalui chat', exact: true }).click()
  await go(page, 'Pengaturan Notifikasi'); expect((await quota).status()).toBe(200)
  await expect(page.getByRole('checkbox', { name: /Pengingat masa berlaku voucher/ })).toBeVisible()
  await go(page, 'Chat'); await expect(page.getByRole('log').locator('.customer').last()).toContainText('cek kuota')
})

test('UNUSED dan UNKNOWN tampil jujur; consent terpisah tidak berubah saat navigasi', async ({ page }) => {
  await paidVoucher(page)
  const card = page.locator('.voucher-card')
  await expect(card).toContainText('Voucher belum digunakan.'); await expect(card).toContainText('Belum tersedia')
  await expect(card.getByRole('progressbar')).toHaveCount(0)
  await go(page, 'Riwayat'); await expect(page.locator('.order-detail')).not.toHaveAttribute('open', '')
  await page.locator('.order-detail>summary').click(); await expect(page.locator('.order-detail')).toContainText('Order ID')
  await expect(page.locator('.purchase-item')).not.toContainText('Tanggal belum tersedia')
  await go(page, 'Pengaturan Notifikasi')
  const operational = page.getByRole('checkbox', { name: /Pengingat masa berlaku voucher/ }), marketing = page.getByRole('checkbox', { name: /Penawaran pembelian voucher baru/ })
  await expect(operational).not.toBeChecked(); await expect(marketing).not.toBeChecked()
  await operational.check(); await expect(operational).toBeChecked()
  await go(page, 'Voucher Saya'); await go(page, 'Pengaturan Notifikasi')
  await expect(operational).toBeChecked(); await expect(marketing).not.toBeChecked()
})

test('operator harus lolos pemeriksaan server; endpoint tidak dilindungi hide/show saja', async ({ page }) => {
  await login(page)
  const response = await page.request.post('/api/bot/inventory/mock-stock', { data: { package_code: '8JAM_2GB', quantity: 1, request_key: 'unauthorized-ui-test' } })
  expect(response.status()).toBe(401)
  expect((await page.request.post('/api/bot/mock-scheduler/tick', { data: {} })).status()).toBe(401)
  await page.route('**/api/bot/readiness', route => route.fulfill({ status: 401, json: { detail: 'denied' } }))
  await page.locator('.more-menu>summary').click()
  await page.locator('.more-menu').getByRole('button', { name: 'Pengujian Operator (MOCK)', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Kunci operator tidak valid')
  await expect(page.getByRole('heading', { name: 'Pengujian Operator (MOCK)', exact: true })).toHaveCount(0)
})

test('fixture penggunaan menjaga masa berlaku dan hanya tersedia di operator', async ({ page }) => {
  await paidVoucher(page); await go(page, 'Pengujian Operator (MOCK)')
  await page.getByRole('button', { name: 'Aktivasi MOCK sekarang', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Kontrol voucher MOCK' })).toContainText('IN_USE')
  await go(page, 'Voucher Saya')
  const expiry = page.locator('.metric-grid>div').filter({ has: page.getByText('Masa berlaku', { exact: true }) }).locator('dd')
  const before = await expiry.innerText()
  await go(page, 'Pengujian Operator (MOCK)'); await page.getByRole('button', { name: 'Simulasikan kuota terpakai 25%', exact: true }).click()
  await expect(page.getByText('Fixture kuota 25% disimpan; aktivasi dan kedaluwarsa tetap sama.', { exact: true })).toBeVisible()
  await go(page, 'Voucher Saya'); await expect(expiry).toHaveText(before)
  await expect(page.locator('.voucher-card')).toContainText('Sedang digunakan')
  await expect(page.getByRole('progressbar', { name: 'Kuota terpakai', exact: true })).toHaveAttribute('value', '6400')
  await expect(page.getByRole('button', { name: 'Simulasikan kuota terpakai 25%', exact: true })).toHaveCount(0)
})

test('responsive 375 625 768 1440 tanpa clipping atau composer tertutup', async ({ page }) => {
  await paidVoucher(page)
  for (const width of [375, 625, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    for (const name of ['Chat', 'Voucher Saya', 'Riwayat'] as const) {
      await go(page, name)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
      await expect(page.getByRole('navigation', { name: 'Navigasi pelanggan' })).toBeVisible()
      if (name === 'Chat') {
        const input = page.getByLabel('Pesan pelanggan', { exact: true }); await input.scrollIntoViewIfNeeded()
        const rect = await input.boundingBox(); expect(rect!.width).toBeGreaterThan(200)
        expect(await input.evaluate(el => { const r = el.getBoundingClientRect(); const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return top === el })).toBe(true)
      }
      await page.evaluate(() => scrollTo(0, 0))
      await page.screenshot({ path: `test-results/ux-after-${test.info().project.name}-${width}-${name.replaceAll(' ', '-')}.png`, fullPage: true })
    }
    await go(page, 'Pengujian Operator (MOCK)')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  }
})
