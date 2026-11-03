import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { existsSync } from 'node:fs'
function projectRoot() {
  let candidate = fileURLToPath(new URL('.', import.meta.url))
  for (let n=0;n<7;n++) { if (existsSync(resolve(candidate,'backend/app/main.py')) && existsSync(resolve(candidate,'whatsapp-bot/package.json'))) return resolve(candidate); candidate=resolve(candidate,'..') }
  throw new Error('WORKSPACE_REQUIRED')
}
export const root = projectRoot()
export type Config = { mode: 'MOCK' | 'TEST'; encryptionKey: string; uiKey: string; operatorKey: string; internalKey: string; sender: string; recipient: string; expiry: number; approval: string; consent: string; port: number; backendUrl: string; storageSuffix: string }
export function config(env: NodeJS.ProcessEnv = process.env): Config {
  const mode = env.BICONNECT_BRIDGE_MODE ?? 'MOCK'
  if (mode !== 'MOCK' && mode !== 'TEST') throw new Error('MODE_BLOCKED')
  const c: Config = { mode, encryptionKey: env.BICONNECT_BRIDGE_ENCRYPTION_KEY ?? '', uiKey: env.BICONNECT_BRIDGE_UI_KEY ?? '', operatorKey: env.BICONNECT_BRIDGE_OPERATOR_KEY ?? '', internalKey: env.BICONNECT_BRIDGE_INTERNAL_KEY ?? '', sender: env.BICONNECT_BRIDGE_TEST_SENDER ?? '', recipient: env.BICONNECT_BRIDGE_TEST_RECIPIENT ?? '', expiry: Date.parse(env.BICONNECT_BRIDGE_EXPIRES_AT ?? ''), approval: env.BICONNECT_BRIDGE_APPROVAL_REFERENCE ?? '', consent: env.BICONNECT_BRIDGE_CONSENT_REFERENCE ?? '', port: Number(env.BICONNECT_BRIDGE_PORT ?? '8787'), backendUrl: env.BICONNECT_BRIDGE_BACKEND ?? 'http://127.0.0.1:8000', storageSuffix: env.BICONNECT_BRIDGE_STORAGE_SUFFIX ?? '' }
  if (!Number.isInteger(c.port) || c.port < 1024 || c.port > 65535 || !/^http:\/\/127\.0\.0\.1:[0-9]{2,5}$/.test(c.backendUrl) || Number(new URL(c.backendUrl).port) < 1024 || Number(new URL(c.backendUrl).port) > 65535 || c.storageSuffix && (mode !== 'MOCK' || !/^uat-[a-f0-9]{32}$/.test(c.storageSuffix))) throw new Error('LOCAL_BOUNDARY_REQUIRED')
  if (!/^[a-f0-9]{64}$/.test(c.encryptionKey) || !/^[A-Za-z0-9_-]{32,128}$/.test(c.uiKey) || !/^[A-Za-z0-9_-]{32,128}$/.test(c.operatorKey) || new Set([c.encryptionKey, c.uiKey, c.operatorKey]).size !== 3) throw new Error('PRIVATE_CONFIGURATION_REQUIRED')
  if (mode === 'TEST') testApproval(c)
  return c
}
export function testApproval(c: Config, now = Date.now()) {
  if (c.mode !== 'TEST' || !/^[1-9][0-9]{7,14}$/.test(c.sender) || !/^[1-9][0-9]{7,14}$/.test(c.recipient) || c.sender === c.recipient || [c.sender, c.recipient].includes('6285121114667') || !/^[A-Za-z0-9_.:/-]{3,128}$/.test(c.approval) || !/^[A-Za-z0-9_.:/-]{3,128}$/.test(c.consent) || !Number.isFinite(c.expiry) || c.expiry <= now || c.expiry - now > 3600000 || c.internalKey.length < 32 || [c.encryptionKey, c.uiKey, c.operatorKey].includes(c.internalKey)) throw new Error('TEST_APPROVAL_REQUIRED')
}
