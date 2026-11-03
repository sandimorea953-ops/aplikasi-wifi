import { createHmac } from 'node:crypto'
import type { Config } from './config.ts'
import { Store, type Message } from './store.ts'

/** Backend is authoritative. Fixed loopback origin, no redirects or secret-bearing errors. */
export class Backend {
  readonly config: Config
  readonly store: Store
  readonly fetcher: typeof fetch
  constructor(config: Config, store: Store, fetcher: typeof fetch = fetch) { this.config = config; this.store = store; this.fetcher = fetcher }
  async call(path: string, body?: unknown, token?: string): Promise<Record<string, unknown>> {
    const result = await this.fetcher(this.config.backendUrl + '/bot' + path, { method: body === undefined ? 'GET' : 'POST', headers: { Authorization: 'Bearer ' + this.config.operatorKey, 'Content-Type': 'application/json', ...(token ? { 'X-Bot-Session': token } : {}) }, body: body === undefined ? undefined : JSON.stringify(body), redirect: 'error', signal: AbortSignal.timeout(5000) })
    if (!result.ok) throw new Error('BACKEND_REQUEST_DENIED')
    return await result.json() as Record<string, unknown>
  }
  async reply(message: Message): Promise<string> {
    if (this.config.mode === 'TEST') {
      const command = /^(1|paket|daftar paket)$/i.test(message.text.trim()) ? 'PACKAGES' : /^(2|bantuan|help)$/i.test(message.text.trim()) ? 'HELP' : 'MENU'
      const stamp = String(Math.floor(Date.now() / 1000)), signature = createHmac('sha256', this.config.internalKey).update(stamp + '.' + command).digest('hex')
      const response = await this.fetcher(this.config.backendUrl + '/bot/bridge/information', { method: 'POST', body: command, headers: { 'X-Bridge-Time': stamp, 'X-Bridge-Signature': signature }, redirect: 'error', signal: AbortSignal.timeout(5000) })
      if (!response.ok) throw new Error('INFORMATION_TEST_DENIED')
      const value = await response.json() as { mode: string; reply: string; commerce_enabled: boolean }
      if (value.mode !== 'INFORMATION_TEST' || value.commerce_enabled || typeof value.reply !== 'string') throw new Error('BACKEND_CONTRACT_INVALID')
      return value.reply
    }
    const key = 'customer:' + this.store.hash(message.customer)
    let raw = this.store.get(key)
    if (!raw) {
      const created = await this.call('/voucher-sessions', { label: 'Bridge simulator' })
      if (typeof created.id !== 'string' || typeof created.token !== 'string') throw new Error('BACKEND_CONTRACT_INVALID')
      raw = JSON.stringify(created); this.store.set(key, raw)
    }
    const session = JSON.parse(raw) as { id: string; token: string }
    const response = await this.call('/sessions/' + session.id + '/messages', { message_id: this.store.hash(message.id), text: message.text }, session.token)
    if (typeof response.reply !== 'string') throw new Error('BACKEND_CONTRACT_INVALID')
    return response.reply
  }
}
