import { test, expect, type Page } from '@playwright/test'
import { spawn, type ChildProcess } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const repoRoot = path.resolve(__dirname, '../..')
const screenshotsDir = path.resolve(repoRoot, 'docs/screenshots')

let backendProcess: ChildProcess | null = null
let backendAvailable = false

// Helper to check if backend is listening
async function isBackendUp(port: number = 8795): Promise<boolean> {
  try {
    const res = await fetch(`http://127.0.0.1:${port}/health`, { method: 'GET' })
    return res.status === 200
  } catch {
    return false
  }
}

// Ensure screenshots directory exists
if (!fs.existsSync(screenshotsDir)) {
  fs.mkdirSync(screenshotsDir, { recursive: true })
}

test.beforeAll(async () => {
  if (await isBackendUp(8795)) {
    console.log('[Test Setup] Backend is already running on port 8795.')
    backendAvailable = true
    return
  }

  const lockFile = path.resolve(repoRoot, '.private/test_backend.lock')
  let isSpawner = false
  try {
    fs.writeFileSync(lockFile, String(process.pid), { flag: 'wx' })
    isSpawner = true
  } catch {
    // Another worker is spawning, wait for backend to be up
    const waitStart = Date.now()
    while (Date.now() - waitStart < 15000) {
      if (await isBackendUp(8795)) {
        backendAvailable = true
        return
      }
      await new Promise((r) => setTimeout(r, 500))
    }
    if (await isBackendUp(8795)) {
      backendAvailable = true
      return
    }
  }

  if (isSpawner) {
    console.log('[Test Setup] Checking local Python runtime for backend...')
    const pythonCandidates = [
      process.env.PYTHON_EXE,
      'C:\\Program Files\\Blender Foundation\\Blender 4.5\\4.5\\python\\bin\\python.exe',
      'C:\\Users\\CYBORG\\AppData\\Local\\antigravity\\python\\5a1c45aafcb841ee\\python.exe',
      path.resolve(repoRoot, 'backend/.venv/Scripts/python.exe'),
    ].filter(Boolean) as string[]

    let pythonExe = pythonCandidates.find((cand) => fs.existsSync(cand))
    if (!pythonExe) {
      console.warn('[Test Setup] No local Python runtime found. Integrated backend suite will be skipped.')
      backendAvailable = false
      try {
        if (fs.existsSync(lockFile)) fs.unlinkSync(lockFile)
      } catch {}
      return
    }

    const runnerScript = path.resolve(repoRoot, 'backend/scripts/run_simulator.py')
    const env = {
      ...process.env,
      PYTHONUNBUFFERED: '1',
      PYTHONPATH: `${path.resolve(repoRoot, 'backend')};${path.resolve(repoRoot, 'backend/app')};${path.resolve(repoRoot, 'backend/.venv/Lib/site-packages')}`,
      BICONNECT_ENVIRONMENT: 'development',
      BICONNECT_ADMIN_ENABLED: 'true',
      BICONNECT_ADMIN_SIMULATOR_ENABLED: 'true',
      BICONNECT_ADMIN_BACKEND: 'http://127.0.0.1:8795',
      BICONNECT_SIMULATOR_DB_PATH: path.resolve(repoRoot, '.private/staging_vault.sqlite'),
      BICONNECT_STOP_SALE_ENABLED: 'true',
      BICONNECT_AUTO_REPLENISHMENT_ENABLED: 'false',
      BICONNECT_LIVE_WRITES_DISABLED: 'true',
      BICONNECT_API_CO_ID_MODE: 'MOCK',
      BICONNECT_RUIJIE_MODE: 'mock',
      BICONNECT_DOKU_MODE: 'sandbox',
    }

    try {
      backendProcess = spawn(
        pythonExe,
        [
          '-u',
          runnerScript,
          '--backend-port', '8795',
          '--backend-only',
        ],
        {
          cwd: repoRoot,
          env,
          stdio: ['ignore', 'pipe', 'pipe'],
        }
      )

      process.on('exit', () => {
        if (backendProcess && !backendProcess.killed) {
          try {
            backendProcess.kill('SIGTERM')
          } catch {}
        }
        try {
          if (fs.existsSync(lockFile)) fs.unlinkSync(lockFile)
        } catch {}
      })

      backendProcess.on('error', (err) => {
        console.warn('[Test Setup] Failed to spawn backend process:', err.message)
        backendAvailable = false
      })

      backendProcess.stdout?.on('data', (d) => {
        const text = d.toString()
        if (text.includes('Uvicorn running') || text.includes('Application startup complete')) {
          console.log('[Backend Log]', text.trim())
        }
      })

      // Poll until up (max 15s)
      const start = Date.now()
      while (Date.now() - start < 15000) {
        if (await isBackendUp(8795)) {
          console.log('[Test Setup] Backend successfully healthy on port 8795.')
          backendAvailable = true
          return
        }
        await new Promise((r) => setTimeout(r, 500))
      }
    } catch (err: any) {
      console.warn('[Test Setup] Backend start exception:', err.message)
    }

    backendAvailable = false
    try {
      if (fs.existsSync(lockFile)) fs.unlinkSync(lockFile)
    } catch {}
  }
})

test.afterAll(async () => {
  // Process exit handler cleanly terminates backend process across all workers
})

// Helper: retrieve staging credentials from secure store outside git
function getStagingCredentials(): { username: string; password: string } {
  const credPath = path.resolve(__dirname, '../../.private/staging_admin_credentials.json')
  if (fs.existsSync(credPath)) {
    try {
      const raw = fs.readFileSync(credPath, 'utf8')
      const creds = JSON.parse(raw)
      return {
        username: creds.username || 'administrator',
        password: creds.password || '',
      }
    } catch {}
  }
  return {
    username: process.env.BICONNECT_ADMIN_USERNAME || 'administrator',
    password: process.env.BICONNECT_ADMIN_PASSWORD || '',
  }
}

// Helper: login as administrator
async function loginAsAdmin(page: Page) {
  await page.goto('/')
  // If already logged in, main-shell will be present
  if (await page.locator('.main-shell').isVisible()) {
    return
  }

  const creds = getStagingCredentials()
  await expect(page.locator('.login-card')).toBeVisible({ timeout: 10000 })
  await page.locator('input[autocomplete="username"]').fill(creds.username)
  await page.locator('input[autocomplete="current-password"]').fill(creds.password)
  await page.locator('button.button.primary:has-text("Masuk ke Dashboard")').click()
  await expect(page.locator('.main-shell')).toBeVisible({ timeout: 10000 })
}

// Helper: navigate to simulator across desktop, tablet, and mobile
async function navigateToSimulator(page: Page) {
  // Use hash navigation which is reliable across all screen sizes
  await page.evaluate(() => {
    window.location.hash = 'whatsapp_simulator'
  })
  const simPanel = page.locator('.panel.whatsapp-simulator')
  if (!await simPanel.isVisible()) {
    const menu = page.getByRole('button', { name: 'Buka menu' })
    if (await menu.isVisible()) {
      await menu.click()
      await page.waitForTimeout(200)
    }
    const simNavBtn = page.locator('a[href="#whatsapp_simulator"]')
    if (await simNavBtn.isVisible()) {
      await simNavBtn.click({ force: true })
    }
  }
  await expect(simPanel).toBeVisible({ timeout: 10000 })
}

test.describe('BiConnect WhatsApp Simulator — Real Integrated Browser E2E', () => {
  test('Complete Customer Commerce Flow: Catalog -> Order -> Payment -> Voucher Delivery', async ({ page }, testInfo) => {
    test.skip(!backendAvailable, 'Integrated backend on port 8795 is not running')

    // Handle session reset confirm dialogs automatically
    page.on('dialog', (dialog) => dialog.accept())

    // 1. Authenticate via real login
    await loginAsAdmin(page)

    // 2. Navigate to WhatsApp Simulator
    await navigateToSimulator(page)

    // Verify initial layout & customer selector
    await expect(page.locator('.chat-window-container')).toBeVisible()
    await expect(page.locator('.simulator-side-panel')).toBeAttached()
    await expect(page.locator('.session-status-pill')).toBeVisible()

    // 3. Reset Session to start with fresh MENU state
    const resetBtn = page.locator('button.reset-btn')
    await resetBtn.click()
    await page.waitForTimeout(1000)

    // Capture Screenshot 1: Initial Simulator Overview
    if (testInfo.project.name === 'desktop') {
      await page.screenshot({
        path: path.join(screenshotsDir, 'integrated_01_simulator_overview.png'),
        fullPage: true,
      })
    }

    // 4. In MENU state, click "Beli Voucher WiFi" or send "menu_buy"
    const buyActionBtn = page.locator('.interactive-action-btn:has-text("Beli Voucher")').first()
    await buyActionBtn.scrollIntoViewIfNeeded()
    if (await buyActionBtn.isVisible()) {
      await buyActionBtn.click()
    } else {
      const chipKatalog = page.locator('.chip-btn:has-text("Katalog")')
      if (await chipKatalog.isVisible()) {
        await chipKatalog.click()
      } else {
        const input = page.locator('.chat-input-bar input')
        await input.fill('menu_buy')
        await input.press('Enter')
      }
    }

    // Wait for catalog reply to render in thread
    await page.waitForTimeout(1500)
    await expect(page.locator('.session-status-pill')).toContainText('CATALOG', { timeout: 10000 })

    // 5. Select Package: BOT_1HARI_5GB (5 GB · 24 Jam)
    const pkgActionBtn = page.locator('.interactive-action-btn:has-text("5 GB")').first()
    await pkgActionBtn.scrollIntoViewIfNeeded()
    if (await pkgActionBtn.isVisible()) {
      await pkgActionBtn.click()
    } else {
      const input = page.locator('.chat-input-bar input')
      await input.fill('BOT_1HARI_5GB')
      await input.press('Enter')
    }

    await page.waitForTimeout(1500)
    await expect(page.locator('.session-status-pill')).toContainText('PACKAGE_DETAIL', { timeout: 10000 })

    // Capture Screenshot 2: Catalog & Package Detail
    if (testInfo.project.name === 'desktop') {
      await page.screenshot({
        path: path.join(screenshotsDir, 'integrated_02_catalog_selection.png'),
        fullPage: true,
      })
    }

    // 6. Confirm Purchase: Click "Beli Sekarang"
    const buyNowBtn = page.locator('.interactive-action-btn:has-text("Beli Sekarang")').first()
    await buyNowBtn.scrollIntoViewIfNeeded()
    if (await buyNowBtn.isVisible()) {
      await buyNowBtn.click()
    } else {
      const input = page.locator('.chat-input-bar input')
      await input.fill('1')
      await input.press('Enter')
    }

    await page.waitForTimeout(2000)

    // Verify Order Staging in Right Side Panel
    const orderCard = page.locator('.side-card.order-card')
    await orderCard.scrollIntoViewIfNeeded()
    await expect(orderCard).toBeVisible({ timeout: 10000 })
    await expect(orderCard).toContainText('BOT_1HARI_5GB', { timeout: 15000 })
    await expect(orderCard).toContainText('10.000', { timeout: 15000 })

    // Capture Screenshot 3: Order Snapshot Staged
    if (testInfo.project.name === 'desktop') {
      await page.screenshot({
        path: path.join(screenshotsDir, 'integrated_03_order_staged.png'),
        fullPage: true,
      })
    }

    // 7. Simulate Payment: Click "Simulasi Lunas (Mock Payment)"
    const payBtn = page.locator('.pay-sim-btn')
    await payBtn.scrollIntoViewIfNeeded()
    await expect(payBtn).toBeVisible()
    await payBtn.click()

    await page.waitForTimeout(1500)

    // Verify Payment Fulfilled & Synthetic Voucher Delivered
    const voucherCard = page.locator('.side-card.voucher-card')
    await voucherCard.scrollIntoViewIfNeeded()
    await expect(voucherCard).toBeVisible()
    await expect(voucherCard.locator('.code-value')).toBeVisible()

    // Verify voucher message in thread
    const latestBubble = page.locator('.chat-bubble.outbound').last()
    await expect(latestBubble).toContainText('PEMBAYARAN BERHASIL')

    // Capture Screenshot 4: Payment Fulfilled & Voucher Delivered
    if (testInfo.project.name === 'desktop') {
      await page.screenshot({
        path: path.join(screenshotsDir, 'integrated_04_payment_fulfilled.png'),
        fullPage: true,
      })
    }

    // 8. Test Toggle Voucher Code Raw vs Masked
    const toggleMaskBtn = page.locator('.toggle-mask-btn')
    await toggleMaskBtn.scrollIntoViewIfNeeded()
    await expect(toggleMaskBtn).toBeVisible()
    await toggleMaskBtn.click()
    // Should now show raw voucher code starting with VC-
    await expect(voucherCard.locator('.code-value')).toContainText('VC-')

    // 9. Check Purchase History via quick chip
    const historyChip = page.locator('.chip-btn:has-text("Riwayat")')
    await historyChip.scrollIntoViewIfNeeded()
    await historyChip.click()
    await page.waitForTimeout(1200)

    const historyBubble = page.locator('.chat-bubble.outbound').last()
    await expect(historyBubble).toContainText(/riwayat/i)

    // Capture Screenshot 5: Purchase History
    if (testInfo.project.name === 'desktop') {
      await page.screenshot({
        path: path.join(screenshotsDir, 'integrated_05_purchase_history.png'),
        fullPage: true,
      })
    }

    // 10. Check Devices Status via quick chip
    const devicesChip = page.locator('.chip-btn:has-text("Kelola Perangkat")')
    await devicesChip.scrollIntoViewIfNeeded()
    await devicesChip.click()
    await page.waitForTimeout(1200)

    const devicesBubble = page.locator('.chat-bubble.outbound').last()
    await expect(devicesBubble).toContainText(/perangkat/i)

    // Capture Screenshot 6: Devices Status
    if (testInfo.project.name === 'desktop') {
      await page.screenshot({
        path: path.join(screenshotsDir, 'integrated_06_devices_status.png'),
        fullPage: true,
      })
    }
  })

  test('Customer Switching & Session Isolation', async ({ page }) => {
    test.skip(!backendAvailable, 'Integrated backend on port 8795 is not running')
    page.on('dialog', (dialog) => dialog.accept())

    await loginAsAdmin(page)
    await navigateToSimulator(page)

    // Select Pelanggan Hotspot A
    const select = page.locator('#customer-preset-select')
    await select.scrollIntoViewIfNeeded()
    await select.selectOption('6281234567890')
    await page.waitForTimeout(1000)

    // Verify phone badge updated
    const phoneBadge = page.locator('.phone-badge')
    await expect(phoneBadge).toContainText('628***7890')

    // Switch back to Operator / QA Lead
    await select.selectOption('62895618314660')
    await page.waitForTimeout(1000)
    await expect(phoneBadge).toContainText('628***4660')
  })

  test('Mobile Responsive Viewport and Navigation', async ({ page }, testInfo) => {
    test.skip(!backendAvailable, 'Integrated backend on port 8795 is not running')

    await loginAsAdmin(page)
    await navigateToSimulator(page)

    // Chat window should be visible
    await expect(page.locator('.chat-window-container')).toBeVisible()

    if (testInfo.project.name === 'mobile') {
      await page.screenshot({
        path: path.join(screenshotsDir, 'integrated_07_mobile_responsive_view.png'),
        fullPage: true,
      })
    }
  })
})
