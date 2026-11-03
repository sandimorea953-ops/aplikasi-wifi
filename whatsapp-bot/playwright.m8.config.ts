import { defineConfig, devices } from '@playwright/test'
import { existsSync } from 'node:fs'
const edge = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
export default defineConfig({ testDir: './uat', workers: 1, reporter: 'list', outputDir: 'test-results/m8', use: { baseURL: process.env.BICONNECT_M8_BOT_URL ?? 'http://127.0.0.1:5176', launchOptions: existsSync(edge) ? { executablePath: edge } : {}, trace: 'off' }, projects: [{ name: 'desktop', use: { viewport: { width: 1440, height: 1000 } } }, { name: 'mobile', use: { ...devices['iPhone 13'], defaultBrowserType: 'chromium' } }] })
