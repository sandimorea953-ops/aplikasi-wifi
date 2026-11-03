import { defineConfig, devices } from '@playwright/test'
import { existsSync } from 'node:fs'
const edge = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
export default defineConfig({ testDir: './tests', fullyParallel: false, workers: 1, reporter: 'list', use: { baseURL: 'http://127.0.0.1:4176', launchOptions: existsSync(edge) ? { executablePath: edge } : {}, trace: 'off' }, webServer: { command: 'node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 4176 --strictPort', url: 'http://127.0.0.1:4176', reuseExistingServer: false }, projects: [{ name: 'desktop', use: { viewport: { width: 1440, height: 1000 } } }, { name: 'mobile', use: { ...devices['iPhone 13'], defaultBrowserType: 'chromium' } }] })
