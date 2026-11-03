import { test, expect } from '@playwright/test'
import { login, go, pay, fulfill, say } from './navigation'

for (const [quota, devices] of [[140, 2], [190, 3]]) {
  test(`M10 native list ${quota} GB sampai voucher MOCK`, async ({ page }) => {
    await login(page)
    const panel = page.getByRole('region', { name: 'Menu WhatsApp interaktif' })
    await panel.locator('summary').click()
    await expect(panel.locator('details button')).toHaveCount(8)
    await panel.getByRole('button', { name: 'Interaktif: Paket Internet', exact: true }).click()
    await expect(panel.locator('summary')).toHaveText('Pilih Paket')
    await panel.locator('summary').click()
    await expect(panel.locator('details button')).toHaveCount(8)
    await panel.getByRole('button', { name: `Interaktif: ${quota} GB / 30 hari`, exact: true }).click()
    await expect(panel.locator('.native-body')).toContainText(`${devices} perangkat`)
    await expect(panel.locator('.native-body')).toContainText('LIVE BLOCKED')
    await panel.getByRole('button', { name: 'Interaktif: Beli Paket', exact: true }).click()
    await panel.getByRole('button', { name: 'Interaktif: Konfirmasi', exact: true }).click()
    await expect(page.getByRole('log')).toContainText('Order voucher')
    await pay(page); await fulfill(page); await go(page, 'Chat')
    await panel.getByRole('button', { name: 'Interaktif: Cek Status', exact: true }).click()
    await expect(panel.locator('.native-body')).toContainText('MOCK_DELIVERED')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  })
}

test('M10 cancel native dan fallback Paket 2 tetap kompatibel', async ({ page }) => {
  await login(page)
  const panel = page.getByRole('region', { name: 'Menu WhatsApp interaktif' })
  await say(page, 'Paket'); await say(page, '2')
  await expect(panel.locator('.native-body')).toContainText('14HARI_50GB')
  await panel.getByRole('button', { name: 'Interaktif: Beli Paket', exact: true }).click()
  await panel.getByRole('button', { name: 'Interaktif: Batal', exact: true }).click()
  await expect(page.getByRole('log')).toContainText('Belum ada order baru')
  await expect(panel.locator('summary')).toHaveText('Daftar Menu')
})
