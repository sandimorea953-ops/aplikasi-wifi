import { expect, type Page } from '@playwright/test'
export async function go(page: Page, name: 'Chat' | 'Voucher Saya' | 'Riwayat' | 'Pengujian Operator (MOCK)' | 'Pengaturan Notifikasi' | 'Bantuan WiFi') {
  if (!['Chat', 'Voucher Saya', 'Riwayat'].includes(name)) {
    const menu = page.locator('.more-menu')
    if (await menu.getAttribute('open') === null) await menu.getByText('Menu lainnya', { exact: true }).click()
    await menu.getByRole('button', { name, exact: true }).click()
  } else await page.getByRole('navigation', { name: 'Navigasi pelanggan' }).getByRole('button', { name, exact: true }).click()
  if (name === 'Pengujian Operator (MOCK)') await expect(page.getByRole('heading', { name, exact: true })).toBeVisible()
}
export async function login(page: Page, key = process.env.BICONNECT_BOT_TEST_KEY) {
  if (!key) throw new Error('Use isolated runner')
  await page.goto('/'); await page.getByLabel('Kunci operator', { exact: true }).fill(key)
  await page.getByRole('button', { name: 'Buka simulator' }).click()
  await expect(page.getByRole('heading', { name: 'Perjalanan pelanggan, dalam simulasi.' })).toBeVisible()
  await page.getByRole('button', { name: 'Mulai percakapan baru' }).click()
  await expect(page.getByRole('button', { name: 'Mulai percakapan baru' })).toBeEnabled()
  await expect(page.getByText('SESI SIMULASI', { exact: false })).toBeVisible()
}
export async function say(page: Page, value: string) {
  await go(page, 'Chat'); await page.getByLabel('Pesan pelanggan', { exact: true }).fill(value)
  await page.getByRole('button', { name: 'Kirim pesan', exact: true }).click()
  await expect(page.getByLabel('Pesan pelanggan', { exact: true })).toBeEnabled()
  await expect(page.getByLabel('Pesan pelanggan', { exact: true })).toHaveValue('')
}
export async function prepare(page: Page, code = '7HARI_25GB') {
  await say(page, 'paket'); await say(page, code)
  await page.getByRole('button', { name: 'Konfirmasi pesanan', exact: true }).click()
  await expect(page.getByLabel('Pesan pelanggan', { exact: true })).toBeEnabled()
  await go(page, 'Pengujian Operator (MOCK)')
  await expect(page.locator('.status-card dl>div').filter({ has: page.getByText('Status order', { exact: true }) }).locator('dd')).toHaveText('PENDING_PAYMENT')
}
export async function pay(page: Page) {
  await go(page, 'Pengujian Operator (MOCK)'); await page.getByRole('button', { name: 'SUCCESS', exact: true }).click()
  await expect(page.locator('.status-card').getByText('PAID', { exact: true })).toBeVisible()
}
export async function fulfill(page: Page) {
  await go(page, 'Pengujian Operator (MOCK)'); await page.getByRole('button', { name: 'Alokasi / retry voucher & pengiriman MOCK', exact: true }).click()
  await expect(page.locator('.status-card').getByText('MOCK_DELIVERED', { exact: true })).toBeVisible()
}
export async function paidVoucher(page: Page) { await login(page); await prepare(page); await pay(page); await fulfill(page); await go(page, 'Voucher Saya'); await expect(page.getByRole('combobox', { name: 'Pilih voucher Anda', exact: true }).locator('option')).toHaveCount(1) }
export async function preferences(page: Page) {
  await go(page, 'Pengaturan Notifikasi')
  await page.getByRole('checkbox', { name: /Pengingat masa berlaku voucher/ }).check()
  await page.getByRole('checkbox', { name: /Penawaran pembelian voucher baru/ }).check()
}
export async function ownership(page: Page) {
  await go(page, 'Voucher Saya'); const details = page.locator('.disclosure')
  if (await details.getAttribute('open') === null) await details.getByText('Kode dan kepemilikan voucher', { exact: true }).click()
}
