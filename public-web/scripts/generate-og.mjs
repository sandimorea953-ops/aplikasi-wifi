import { chromium } from '@playwright/test'
import { existsSync, readFileSync } from 'node:fs'

const edge = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
const browser = await chromium.launch(existsSync(edge) ? { executablePath: edge } : {})
try {
  const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 })
  await page.setContent(`<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0">${readFileSync('public/og-cover.svg', 'utf8')}</body></html>`)
  await page.locator('svg').screenshot({ path: 'public/og-cover.png' })
  console.log('Rendered local vector artwork to 1200 × 630 Open Graph PNG; no external requests.')
} finally {
  await browser.close()
}
