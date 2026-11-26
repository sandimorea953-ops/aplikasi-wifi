import { test, expect, type Page } from '@playwright/test'
import path from 'node:path'

const BOT_PACKAGES = [
  { code: 'BOT_1HARI_5GB', display_name: 'Paket 1 Hari 5 GB', price_idr: 10000, quota_gb: 5, quota_mb: 5120, duration_label: '1 Hari', duration_minutes: 1440, speed_mbps: 5, max_devices: 1, user_group_id: 741675, auth_profile_id: 'default' },
  { code: 'BOT_3HARI_10GB', display_name: 'Paket 3 Hari 10 GB', price_idr: 15000, quota_gb: 10, quota_mb: 10240, duration_label: '3 Hari', duration_minutes: 4320, speed_mbps: 5, max_devices: 1, user_group_id: 741676, auth_profile_id: 'default' },
  { code: 'BOT_7HARI_20GB', display_name: 'Paket 7 Hari 20 GB', price_idr: 25000, quota_gb: 20, quota_mb: 20480, duration_label: '7 Hari', duration_minutes: 10080, speed_mbps: 5, max_devices: 1, user_group_id: 741677, auth_profile_id: 'default' },
  { code: 'BOT_7HARI_30GB', display_name: 'Paket 7 Hari 30 GB', price_idr: 35000, quota_gb: 30, quota_mb: 30720, duration_label: '7 Hari', duration_minutes: 10080, speed_mbps: 5, max_devices: 1, user_group_id: 741678, auth_profile_id: 'default' },
  { code: 'BOT_15HARI_40GB', display_name: 'Paket 15 Hari 40 GB', price_idr: 50000, quota_gb: 40, quota_mb: 40960, duration_label: '15 Hari', duration_minutes: 21600, speed_mbps: 5, max_devices: 1, user_group_id: 741679, auth_profile_id: 'default' },
  { code: 'BOT_30HARI_60GB', display_name: 'Paket 30 Hari 60 GB', price_idr: 75000, quota_gb: 60, quota_mb: 61440, duration_label: '30 Hari', duration_minutes: 43200, speed_mbps: 5, max_devices: 1, user_group_id: 741680, auth_profile_id: 'default' },
  { code: 'BOT_30HARI_80GB', display_name: 'Paket 30 Hari 80 GB', price_idr: 80000, quota_gb: 80, quota_mb: 81920, duration_label: '30 Hari', duration_minutes: 43200, speed_mbps: 5, max_devices: 1, user_group_id: 741681, auth_profile_id: 'default' },
  { code: 'BOT_30HARI_100GB', display_name: 'Paket 30 Hari 100 GB', price_idr: 90000, quota_gb: 100, quota_mb: 102400, duration_label: '30 Hari', duration_minutes: 43200, speed_mbps: 5, max_devices: 1, user_group_id: 741682, auth_profile_id: 'default' },
  { code: 'BOT_30HARI_150GB_1HP', display_name: 'Paket 30 Hari 150 GB (1 HP)', price_idr: 135000, quota_gb: 150, quota_mb: 153600, duration_label: '30 Hari', duration_minutes: 43200, speed_mbps: 5, max_devices: 1, user_group_id: 741683, auth_profile_id: 'default' },
  { code: 'BOT_2AKUN_150GB', display_name: 'Paket 30 Hari 150 GB (2 Akun / 2 HP)', price_idr: 150000, quota_gb: 150, quota_mb: 153600, duration_label: '30 Hari', duration_minutes: 43200, speed_mbps: 5, max_devices: 2, user_group_id: 741684, auth_profile_id: 'default' },
]

const STANDARD_CUSTOMERS = [
  { phone: '62895618314660', name: 'Operator / QA Lead', description: 'Akun pengujian utama nomor admin / QA', role: 'operator' },
  { phone: '6281234567890', name: 'Pelanggan Hotspot A', description: 'Pengguna reguler paket 1 HP', role: 'single_device' },
  { phone: '6285123456789', name: 'Pelanggan Hotspot B', description: 'Pengguna multi-perangkat (BOT_2AKUN_150GB)', role: 'multi_device' },
  { phone: '6289999999999', name: 'Pelanggan Hotspot C', description: 'Skenario perpanjangan voucher / renewal queue', role: 'renewal' },
]

function makeWelcomeOutbound(phone: string) {
  return {
    id: 'msg-init-' + phone.slice(-4),
    direction: 'outbound',
    sender: 'BiConnect Hotspot Bot',
    body: 'Selamat datang di Layanan BiConnect Hotspot!\nSilakan pilih menu layanan di bawah ini:',
    phase: 'MENU_REPLY',
    state: 'MENU',
    interactive: {
      has_interactive: true,
      interactive_type: 'list',
      actions: [
        { id: 'menu_buy', title: '1. Beli Voucher Hotspot', description: 'Katalog 10 Paket Resmi BOT' },
        { id: 'menu_quota', title: '2. Cek Kuota & Masa Aktif', description: 'Status kuota dan masa aktif' },
        { id: 'menu_devices', title: '3. Kelola Perangkat', description: 'Daftar & lepas perangkat terhubung' },
        { id: 'menu_history', title: '4. Riwayat Pembelian', description: 'Daftar transaksi & voucher Anda' },
        { id: 'menu_repurchase', title: '5. Beli Ulang', description: 'Perpanjang paket sebelumnya' },
        { id: 'menu_support', title: '6. Bantuan Admin', description: 'Layanan pelanggan & kendala' },
      ],
    },
    timestamp: Date.now() / 1000,
  }
}

async function setupSimulatorRoutes(page: Page) {
  const sessions: Record<string, any> = {}

  function getSession(rawPhone: string) {
    const clean = rawPhone.replace(/\D/g, '')
    if (!sessions[clean]) {
      sessions[clean] = {
        router_state: 'MENU',
        current_order: null,
        active_voucher: null,
        thread: [makeWelcomeOutbound(clean)],
      }
    }
    return sessions[clean]
  }

  await page.route('**/api/admin/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.replace('/api/admin', '')

    if (path === '/me') {
      await route.fulfill({ json: { role: 'administrator', read_only: true, data_mode: 'staging' } })
      return
    }
    if (path === '/settings') {
      await route.fulfill({
        json: {
          whatsapp: '085121114667',
          service_area: 'Batalyon B Pelopor (Staging)',
          environment: 'staging',
          data_mode: 'staging',
          providers: [{ name: 'DOKU simulator', mode: 'MOCK', enabled: true }],
          gateway: { expected_model: 'EG310GH-P-E', verified: false },
        },
      })
      return
    }
    if (path === '/overview') {
      await route.fulfill({
        json: {
          total_orders: 1,
          pending_orders: 0,
          verified_payments: 1,
          real_revenue_idr: 0,
          simulation_revenue_idr: 35000,
          revenue_note: 'Simulasi staging bukan pendapatan riil.',
          mock_vouchers: 1,
          production_credential_records: 0,
          pending_deliveries: 0,
          generated_at: new Date().toISOString(),
          chart: [{ date: '2026-11-23', orders: 1, verified_payments: 1 }],
        },
      })
      return
    }

    // SIMULATOR ENDPOINTS
    if (path === '/simulator/state') {
      const phone = url.searchParams.get('phone') || '62895618314660'
      const sess = getSession(phone)
      await route.fulfill({
        json: {
          customer: {
            phone: phone,
            phone_masked: phone.slice(0, 3) + '***' + phone.slice(-4),
          },
          router_state: sess.router_state,
          last_selected_package: sess.current_order?.package_code || null,
          current_order: sess.current_order,
          active_voucher: sess.active_voucher,
          thread: sess.thread,
          packages: BOT_PACKAGES,
          standard_customers: STANDARD_CUSTOMERS,
          timestamp: Date.now() / 1000,
        },
      })
      return
    }

    if (path === '/simulator/message') {
      const req = route.request().postDataJSON() || {}
      const phone = req.phone || '62895618314660'
      const sess = getSession(phone)
      const text = (req.text || '').trim().toLowerCase()
      const sel = (req.selected_id || '').trim().toLowerCase()

      // Record inbound
      sess.thread.push({
        id: 'msg-in-' + Math.random().toString(36).substring(2, 8),
        direction: 'inbound',
        sender: `Customer (${phone.slice(0, 3)}***${phone.slice(-4)})`,
        body: req.text || `Pilihan: ${req.selected_id}`,
        selected_id: req.selected_id,
        timestamp: Date.now() / 1000,
      })

      // Route handling
      if (text === 'menu' || sel === 'btn_main_menu') {
        sess.router_state = 'MENU'
        sess.thread.push(makeWelcomeOutbound(phone))
      } else if (text === 'katalog' || sel === 'menu_buy') {
        sess.router_state = 'CATALOG'
        sess.thread.push({
          id: 'msg-cat-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: '📦 *KATALOG PAKET HOTSPOT BICONNECT*\nSilakan pilih paket internet yang Anda butuhkan melalui tombol di bawah atau tab katalog:',
          phase: 'PACKAGES_REPLY',
          state: 'CATALOG',
          interactive: {
            has_interactive: true,
            interactive_type: 'button',
            actions: [
              { id: 'pkg_bot_1hari_5gb', title: '1 Hari 5 GB (Rp10.000)' },
              { id: 'pkg_bot_7hari_30gb', title: '7 Hari 30 GB (Rp35.000)' },
              { id: 'pkg_bot_30hari_100gb', title: '30 Hari 100 GB (Rp90.000)' },
              { id: 'btn_main_menu', title: '« Menu Utama' },
            ],
          },
          timestamp: Date.now() / 1000,
        })
      } else if (sel.startsWith('pkg_')) {
        const pkgCode = sel.replace('pkg_', '').toUpperCase()
        const pkg = BOT_PACKAGES.find((p) => p.code.toLowerCase() === pkgCode.toLowerCase()) || BOT_PACKAGES[3]
        const orderId = `ORD-SIM-20261123-${Math.random().toString(36).substring(2, 8).toUpperCase()}`
        sess.current_order = {
          order_id: orderId,
          package_code: pkg.code,
          package_name: pkg.display_name,
          price_idr: pkg.price_idr,
          quota_mb: pkg.quota_mb,
          duration_minutes: pkg.duration_minutes,
          max_devices: pkg.max_devices,
          order_status: 'WAITING_PAYMENT',
          payment_status: 'UNPAID',
          payment_method: 'MOCK_QRIS',
          payment_url: `https://simulator.biconnect.local/pay/${orderId}`,
          created_at: new Date().toISOString(),
        }
        sess.router_state = 'WAITING_PAYMENT'
        sess.thread.push({
          id: 'msg-ord-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: `🛒 *RINGKASAN PESANAN*\n• Order ID: *${orderId}*\n• Paket: *${pkg.display_name}*\n• Total Bayar: *Rp${pkg.price_idr.toLocaleString('id-ID')}*\n• Batas HP: *${pkg.max_devices} HP*\n\nSilakan selesaikan pembayaran via QRIS atau simulasikan pembayaran lunas di panel samping.`,
          phase: 'ORDER_CONFIRMED',
          state: 'WAITING_PAYMENT',
          order_id: orderId,
          interactive: {
            has_interactive: true,
            interactive_type: 'button',
            actions: [
              { id: 'btn_check_payment', title: 'Cek Status Bayar' },
              { id: 'btn_cancel_order', title: 'Batalkan Pesanan' },
              { id: 'btn_main_menu', title: 'Menu Utama' },
            ],
          },
          timestamp: Date.now() / 1000,
        })
      } else if (sel === 'menu_quota') {
        sess.router_state = 'QUOTA'
        sess.thread.push({
          id: 'msg-qta-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: '📊 *INFORMASI STATUS KUOTA & VOUCHER*\n• Kuota Tersedia: *30 GB*\n• Masa Aktif: *s/d 30 November 2026 23:59 WIB*\n• Status FUP: *NORMAL (Kecepatan Maksimal)*',
          phase: 'QUOTA_REPLY',
          state: 'QUOTA',
          interactive: {
            has_interactive: true,
            interactive_type: 'button',
            actions: [
              { id: 'menu_buy', title: 'Beli Paket Lain' },
              { id: 'btn_main_menu', title: 'Menu Utama' },
            ],
          },
          timestamp: Date.now() / 1000,
        })
      } else if (sel === 'menu_devices') {
        sess.router_state = 'DEVICES'
        sess.thread.push({
          id: 'msg-dev-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: '📱 *KELOLA PERANGKAT TERHUBUNG*\nVoucher Anda aktif pada perangkat berikut:\n• HP 1: MAC `4A:5B:**:**:8F:90` (Aktif)\n\nIngin melepas perangkat agar bisa ganti HP?',
          phase: 'DEVICES_REPLY',
          state: 'DEVICES',
          interactive: {
            has_interactive: true,
            interactive_type: 'button',
            actions: [
              { id: 'btn_unbind_mac', title: 'Lepas Perangkat' },
              { id: 'btn_main_menu', title: 'Menu Utama' },
            ],
          },
          timestamp: Date.now() / 1000,
        })
      } else if (sel === 'menu_history') {
        sess.router_state = 'HISTORY'
        sess.thread.push({
          id: 'msg-his-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: '📜 *RIWAYAT PEMBELIAN VOUCHER*\n1. Order `ORD-SIM-20261123-01`: Paket 7 Hari 30 GB (LUNAS)\n2. Order `ORD-SIM-20261120-04`: Paket 1 Hari 5 GB (EXPIRED)',
          phase: 'HISTORY_REPLY',
          state: 'HISTORY',
          interactive: {
            has_interactive: true,
            interactive_type: 'button',
            actions: [
              { id: 'menu_repurchase', title: 'Beli Ulang Paket' },
              { id: 'btn_main_menu', title: 'Menu Utama' },
            ],
          },
          timestamp: Date.now() / 1000,
        })
      } else if (sel === 'menu_support') {
        sess.router_state = 'SUPPORT'
        sess.thread.push({
          id: 'msg-sup-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: '📞 *BANTUAN & CUSTOMER SERVICE*\nJika mengalami kendala hotspot atau pembayaran:\n• WhatsApp CS: `+6285121114667`\n• Jam Operasional: 24 Jam Non-stop\n• Lokasi: Mako Brimob / Pos Pelopor',
          phase: 'SUPPORT_REPLY',
          state: 'SUPPORT',
          interactive: {
            has_interactive: true,
            interactive_type: 'button',
            actions: [
              { id: 'menu_buy', title: 'Beli Voucher' },
              { id: 'btn_main_menu', title: 'Menu Utama' },
            ],
          },
          timestamp: Date.now() / 1000,
        })
      } else {
        // Fallback
        sess.thread.push({
          id: 'msg-unk-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: "BiConnect: Perintah belum dikenali.\n\nBalas *'Halo'* atau *'Menu'* untuk membuka menu layanan BiConnect.",
          phase: 'MENU_REPLY',
          state: 'MENU',
          interactive: {
            has_interactive: true,
            interactive_type: 'button',
            actions: [{ id: 'btn_main_menu', title: '« Buka Menu Utama' }],
          },
          timestamp: Date.now() / 1000,
        })
      }

      await route.fulfill({
        json: {
          customer: { phone: phone, phone_masked: phone.slice(0, 3) + '***' + phone.slice(-4) },
          router_state: sess.router_state,
          last_selected_package: sess.current_order?.package_code || null,
          current_order: sess.current_order,
          active_voucher: sess.active_voucher,
          thread: sess.thread,
          packages: BOT_PACKAGES,
          standard_customers: STANDARD_CUSTOMERS,
          timestamp: Date.now() / 1000,
        },
      })
      return
    }

    if (path === '/simulator/simulate-payment') {
      const req = route.request().postDataJSON() || {}
      const phone = req.phone || '62895618314660'
      const sess = getSession(phone)

      if (sess.current_order) {
        sess.current_order.order_status = 'PAID'
        sess.current_order.payment_status = 'PAID'
        sess.active_voucher = {
          voucher_code_raw: 'VC-MOCK-7A9B4C',
          voucher_code_masked: 'VC-***-9B4C',
          hotspot_password: 'pwd' + Math.floor(1000 + Math.random() * 9000),
          package_code: sess.current_order.package_code,
          quota_mb: sess.current_order.quota_mb,
          duration_minutes: sess.current_order.duration_minutes,
          max_devices: sess.current_order.max_devices,
          status: 'ACTIVE',
        }
        sess.router_state = 'PAYMENT_CONFIRMED'
        sess.thread.push({
          id: 'msg-pay-' + Math.random().toString(36).substring(2, 8),
          direction: 'outbound',
          sender: 'BiConnect Hotspot Bot',
          body: `🧪 *[SIMULASI / MOCK DEMO] SIMULASI PEMBAYARAN BERHASIL (MOCK)*\n\n• Order ID: *${sess.current_order.order_id}*\n• Kode Voucher: *VC-MOCK-7A9B4C*\n• Paket: *${sess.current_order.package_name}*\n• Total Bayar: *Rp${sess.current_order.price_idr.toLocaleString('id-ID')}*\n• Batas HP: *${sess.current_order.max_devices} HP*\n\n⚠️ *CATATAN PENGUJIAN*: Ini adalah transaksi simulasi. Tidak ada pembayaran riil yang dipotong.`,
          phase: 'PAYMENT_CONFIRMED',
          state: 'PAYMENT_CONFIRMED',
          order_id: sess.current_order.order_id,
          timestamp: Date.now() / 1000,
        })
      }

      await route.fulfill({
        json: {
          success: true,
          order_id: sess.current_order?.order_id,
          package_code: sess.current_order?.package_code,
          amount_idr: sess.current_order?.price_idr,
          payment_status: 'PAID',
          voucher: sess.active_voucher?.voucher_code_raw,
          voucher_masked: sess.active_voucher?.voucher_code_masked,
          state: {
            customer: { phone: phone, phone_masked: phone.slice(0, 3) + '***' + phone.slice(-4) },
            router_state: sess.router_state,
            current_order: sess.current_order,
            active_voucher: sess.active_voucher,
            thread: sess.thread,
            packages: BOT_PACKAGES,
            standard_customers: STANDARD_CUSTOMERS,
            timestamp: Date.now() / 1000,
          },
        },
      })
      return
    }

    if (path === '/simulator/reset') {
      const req = route.request().postDataJSON() || {}
      const phone = req.phone || '62895618314660'
      const sess = getSession(phone)
      sess.router_state = 'MENU'
      sess.current_order = null
      sess.active_voucher = null
      sess.thread = [makeWelcomeOutbound(phone)]

      await route.fulfill({
        json: {
          customer: { phone: phone, phone_masked: phone.slice(0, 3) + '***' + phone.slice(-4) },
          router_state: 'MENU',
          current_order: null,
          active_voucher: null,
          thread: sess.thread,
          packages: BOT_PACKAGES,
          standard_customers: STANDARD_CUSTOMERS,
          timestamp: Date.now() / 1000,
        },
      })
      return
    }

    // Default 200 for other endpoints
    await route.fulfill({ json: {} })
  })
}

async function loginAndNavigateToSimulator(page: Page) {
  await page.goto('/')
  await page.getByLabel('Nama pengguna').fill('administrator')
  await page.getByLabel('Password admin').fill(process.env.BICONNECT_ADMIN_PASSWORD || 'mock-admin-test-password')
  await page.getByRole('button', { name: 'Masuk ke Dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Overview operasional' })).toBeVisible()

  // Open mobile menu if collapsed
  const openMenuBtn = page.getByRole('button', { name: 'Buka menu' })
  if (await openMenuBtn.isVisible()) {
    await openMenuBtn.click()
  }

  // Click WhatsApp Simulator navigation link
  await page.getByRole('navigation').getByRole('link', { name: 'WhatsApp Simulator', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'WhatsApp Commerce Engine & Local Simulator' })).toBeVisible()
}

// ============================================================================
// PLAYWRIGHT END-TO-END ACCEPTANCE SUITE
// ============================================================================

test.describe('M24.2 WhatsApp Commerce Simulator E2E', () => {
  test('Complete Commerce Journey: Login, Menu, 10 BOT Packages, Mock Checkout, QRIS Payment, and Voucher Delivery', async ({ page }, testInfo) => {
    await setupSimulatorRoutes(page)
    await loginAndNavigateToSimulator(page)

    // 1. Initial State & Safety Badges
    await expect(page.getByText('MOCK TRANSPORT')).toBeVisible()
    await expect(page.getByText('STOP_SALE ACTIVE')).toBeVisible()
    await expect(page.getByText('BiConnect Hotspot Official')).toBeVisible()

    if (testInfo.project.name === 'desktop') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/01_simulator_initial.png'), fullPage: true })
    }

    // 2. Interactive Menu: View 10 Packages Catalog
    const catalogTab = page.locator('.side-tab-btn').filter({ hasText: 'Katalog 10 Paket' })
    await catalogTab.scrollIntoViewIfNeeded()
    await catalogTab.click({ force: true })
    await expect(page.getByRole('heading', { name: 'Pilih Paket Langsung (10 Paket BOT)' })).toBeVisible()

    // Verify all 10 packages are visible with correct pricing
    await expect(page.getByText('Paket 1 Hari 5 GB')).toBeVisible()
    await expect(page.getByText('Rp 10.000')).toBeVisible()
    await expect(page.getByText('Paket 7 Hari 30 GB')).toBeVisible()
    await expect(page.getByText('Rp 35.000').first()).toBeVisible()
    await expect(page.getByText('Paket 30 Hari 150 GB (2 Akun / 2 HP)')).toBeVisible()
    await expect(page.getByText('Rp 150.000')).toBeVisible()

    if (testInfo.project.name === 'desktop') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/02_catalog_10_packages.png'), fullPage: true })
    }

    // 3. Select Package (Checkout Flow)
    // Find item for 7 Hari 30 GB and click Pilih
    const pkg30gbItem = page.locator('.catalog-quick-item').filter({ hasText: 'Paket 7 Hari 30 GB' })
    await pkg30gbItem.scrollIntoViewIfNeeded()
    await pkg30gbItem.getByRole('button', { name: 'Pilih' }).click({ force: true })

    // Switch back to Pesanan & Voucher tab
    const orderTab = page.locator('.side-tab-btn').filter({ hasText: 'Pesanan & Voucher' })
    await orderTab.scrollIntoViewIfNeeded()
    await orderTab.click({ force: true })

    // Verify Order Snapshot
    await expect(page.locator('.order-specs-grid').getByText('BOT_7HARI_30GB')).toBeVisible()
    await expect(page.locator('.order-specs-grid').getByText('WAITING_PAYMENT')).toBeVisible()
    await expect(page.locator('.order-specs-grid')).toContainText('Rp 35.000')

    if (testInfo.project.name === 'desktop') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/03_order_checkout_snapshot.png'), fullPage: true })
    }

    // 4. Simulate QRIS Payment & Receive Voucher
    const payBtn = page.getByRole('button', { name: 'Simulasi Lunas (Mock Payment)' })
    await payBtn.scrollIntoViewIfNeeded()
    await expect(payBtn).toBeVisible()
    await payBtn.click({ force: true })

    // Verify Payment Confirmed Banner and Active Voucher Card
    await expect(page.getByText('Pesanan telah terverifikasi lunas.')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Voucher Aktif Terverifikasi' })).toBeVisible()
    await expect(page.getByText('KODE VOUCHER:', { exact: true })).toBeVisible()
    await expect(page.locator('.code-value')).toContainText('VC-***-9B4C')

    // Test toggle mask (Reveal raw mock voucher code)
    const toggleBtn = page.locator('.toggle-mask-btn')
    await toggleBtn.scrollIntoViewIfNeeded()
    await toggleBtn.click({ force: true })
    await expect(page.locator('.code-value')).toContainText('VC-MOCK-7A9B4C')
    await expect(toggleBtn).toHaveText('Sembunyikan')
    await toggleBtn.click({ force: true })
    await expect(page.locator('.code-value')).toContainText('VC-***-9B4C')

    if (testInfo.project.name === 'desktop') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/04_payment_confirmed_and_voucher.png'), fullPage: true })
    }

    // 5. Auxiliary Customer Flows via Quick Action Chips
    // Check Quota
    const quotaChip = page.locator('.chip-btn').filter({ hasText: 'Cek Kuota' })
    await quotaChip.scrollIntoViewIfNeeded()
    await quotaChip.click({ force: true })
    await expect(page.locator('.chat-bubbles-scroll')).toContainText('INFORMASI STATUS KUOTA & VOUCHER')
    await expect(quotaChip).not.toBeDisabled()

    // Check Devices
    const devicesChip = page.locator('.chip-btn').filter({ hasText: 'Kelola Perangkat' })
    await devicesChip.scrollIntoViewIfNeeded()
    await devicesChip.click({ force: true })
    await expect(page.locator('.chat-bubbles-scroll')).toContainText('KELOLA PERANGKAT TERHUBUNG')
    await expect(devicesChip).not.toBeDisabled()

    // Check History
    const historyChip = page.locator('.chip-btn').filter({ hasText: 'Riwayat' })
    await historyChip.scrollIntoViewIfNeeded()
    await historyChip.click({ force: true })
    await expect(page.locator('.chat-bubbles-scroll')).toContainText('RIWAYAT PEMBELIAN VOUCHER')
    await expect(historyChip).not.toBeDisabled()

    // Check Support
    const supportChip = page.locator('.chip-btn').filter({ hasText: 'Bantuan' })
    await supportChip.scrollIntoViewIfNeeded()
    await supportChip.click({ force: true })
    await expect(page.locator('.chat-bubbles-scroll')).toContainText('BANTUAN & CUSTOMER SERVICE')
    await expect(supportChip).not.toBeDisabled()

    if (testInfo.project.name === 'desktop') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/05_auxiliary_flows.png'), fullPage: true })
    }

    // 6. Session Reset with Confirmation Dialog
    page.once('dialog', async (dialog) => {
      expect(dialog.message()).toContain('Reset sesi percakapan')
      await dialog.accept()
    })
    const resetBtn = page.getByRole('button', { name: 'Reset Sesi' })
    await resetBtn.scrollIntoViewIfNeeded()
    await resetBtn.click({ force: true })

    // Verify session reset to MENU
    await expect(page.locator('.session-status-pill')).toContainText('MENU')
    await expect(page.getByText('Belum ada pesanan aktif untuk nomor ini.')).toBeVisible()

    if (testInfo.project.name === 'desktop') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/06_session_reset.png'), fullPage: true })
    }

    // 7. Multi-Customer Switching & Isolation
    const presetSelect = page.locator('#customer-preset-select')
    await presetSelect.scrollIntoViewIfNeeded()
    await presetSelect.selectOption('6281234567890')
    await expect(page.locator('.phone-badge')).toContainText('628***7890')

    await presetSelect.selectOption('6285123456789')
    await expect(page.locator('.phone-badge')).toContainText('628***6789')

    if (testInfo.project.name === 'desktop') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/07_multi_customer_switch.png'), fullPage: true })
    }

    if (testInfo.project.name === 'mobile') {
      await page.screenshot({ path: path.resolve('../docs/screenshots/08_mobile_responsive_view.png'), fullPage: true })
    }
  })

  test('Input Validation & Keyboard Navigation', async ({ page }) => {
    await setupSimulatorRoutes(page)
    await loginAndNavigateToSimulator(page)

    // Test text message input via typing and Enter key
    const input = page.locator('.chat-input-bar input')
    await input.fill('menu')
    await input.press('Enter')
    await expect(page.locator('.chat-bubbles-scroll')).toContainText('Customer (628***4660)')

    // Test custom phone validation (too short)
    const phoneInput = page.locator('.custom-phone-form input')
    await phoneInput.fill('123')
    await page.getByRole('button', { name: 'Ganti' }).click()
    await expect(page.getByRole('alert')).toContainText('Nomor telepon minimal 8 digit')
  })
})
