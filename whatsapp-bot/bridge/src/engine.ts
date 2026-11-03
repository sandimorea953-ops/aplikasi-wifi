import { randomUUID } from 'node:crypto'
import { Store, SenderLease, type Message } from './store.ts'
import { testApproval, type Config } from './config.ts'
import { Backend } from './backend.ts'

export type Socket = { sendMessage: (jid: string, content: { text: string }) => Promise<{ key?: { id?: string | null } } | undefined>; end: (error: Error | undefined) => void; logout: () => Promise<void> }
export class Engine {
  socket?: Socket
  state = 'DISCONNECTED'
  qr?: string
  pairingCode?: string
  stopped = false
  draining = false
  failedReconnects = 0
  processed = 0
  bucket = { since: Date.now(), count: 0 }
  readonly config: Config
  readonly store: Store
  readonly backend: Backend
  readonly lease?: SenderLease
  constructor(config: Config, store: Store, backend: Backend, lease?: SenderLease) {
    this.config = config; this.store = store; this.backend = backend; this.lease = lease
    if (config.mode === 'TEST') {
      testApproval(config)
      const scope = store.hash('TEST:' + config.sender + ':' + config.recipient), previous = store.get('transport-scope')
      if (previous && previous !== scope) throw new Error('TEST_STORAGE_SCOPE_MISMATCH')
      store.set('transport-scope', scope)
    }
  }
  accept(message: Message) {
    if (this.stopped || !/^[A-Za-z0-9_-]{1,128}$/.test(message.id) || typeof message.text !== 'string' || message.text.length < 1 || message.text.length > 512 || !/^[A-Za-z0-9_-]{1,80}$/.test(message.customer)) throw new Error('INPUT_DENIED')
    if (this.config.mode === 'TEST') { testApproval(this.config); if (!this.lease?.valid() || message.customer !== this.config.recipient) throw new Error('RECIPIENT_DENIED') }
    if (Date.now() - this.bucket.since >= 60000) this.bucket = { since: Date.now(), count: 0 }
    if (++this.bucket.count > 10) throw new Error('RATE_LIMITED')
    return this.store.enqueue(message)
  }
  async drain() {
    if (this.draining || this.stopped) return
    this.draining = true
    try {
      for (const row of this.store.pending()) {
        if (this.stopped) break
        const message = JSON.parse(this.store.open(row.body)) as Message
        if (this.config.mode === 'TEST' && message.customer !== this.config.recipient) {
          this.store.db.prepare("UPDATE queue SET status='FAILED' WHERE id=?").run(row.id); continue
        }
        try {
          const text = await this.backend.reply(message)
          this.store.result(row.id, JSON.stringify({ customer: message.customer, text })); this.processed++
        } catch { this.store.db.prepare("UPDATE queue SET attempts=attempts+1,status=CASE WHEN attempts>=2 THEN 'FAILED' ELSE 'PENDING' END WHERE id=?").run(row.id) }
      }
      const rows = this.store.db.prepare("SELECT id,body FROM delivery WHERE status='QUEUED' ORDER BY created_at,id LIMIT 10").all() as { id: string; body: string }[]
      for (const row of rows) {
        if (this.stopped) break
        const body = JSON.parse(this.store.open(row.body)) as { customer: string; text: string }
        if (this.config.mode === 'TEST' && body.customer !== this.config.recipient) {
          this.store.db.prepare("UPDATE delivery SET status='FAILED' WHERE id=?").run(row.id); continue
        }
        if (this.config.mode === 'TEST') {
          testApproval(this.config)
          if (!this.socket || !this.lease?.valid() || this.state !== 'CONNECTED') break
          // A strict ten-reply lifetime budget, persisted across restarts.
          const sent = Number(this.store.get('send-budget') ?? '0')
          if (sent >= 10) { this.state = 'BUDGET_EXHAUSTED'; break }
          this.store.set('send-budget', String(sent + 1))
        }
        this.store.db.prepare("UPDATE delivery SET status='SENDING' WHERE id=? AND status='QUEUED'").run(row.id)
        try {
          const response = this.config.mode === 'MOCK' ? { key: { id: 'mock-' + randomUUID() } } : await this.socket!.sendMessage(body.customer + '@s.whatsapp.net', { text: body.text })
          if (!response?.key?.id) throw new Error('AMBIGUOUS_SEND')
          this.store.db.prepare('UPDATE delivery SET status=?,provider_id=? WHERE id=?').run(this.config.mode === 'MOCK' ? 'MOCK_DELIVERED' : 'SENT', this.store.seal(response.key.id), row.id)
        } catch { this.store.db.prepare("UPDATE delivery SET status='UNKNOWN' WHERE id=?").run(row.id) }
      }
    } finally { this.draining = false }
  }
  receipt(id: string, status: number) {
    // Only server/device ACK/read reported by Baileys. Never infer receipt from POST success.
    const rows = this.store.db.prepare("SELECT id,provider_id,status FROM delivery WHERE provider_id IS NOT NULL AND status IN ('SENT','FAILED','DELIVERED','READ')").all() as { id: string; provider_id: string; status: string }[]
    for (const row of rows) if (this.store.open(row.provider_id) === id) {
      const next = status === 4 || status === 5 ? 'READ' : status === 3 ? 'DELIVERED' : status === 0 ? 'FAILED' : null
      if (next && row.status !== 'READ' && !(row.status === 'DELIVERED' && next === 'FAILED')) this.store.db.prepare('UPDATE delivery SET status=? WHERE id=?').run(next, row.id)
    }
  }
  disconnect(loggedOut: boolean) {
    this.qr = undefined; this.pairingCode = undefined
    if (this.stopped) { this.state = 'STOPPED'; return null }
    this.state = loggedOut ? 'LOGGED_OUT' : 'DISCONNECTED'
    if (loggedOut || ++this.failedReconnects > 5) return null
    return Math.min(30000, 1000 * 2 ** (this.failedReconnects - 1)) + Math.floor(Math.random() * 500)
  }
  async stop(logout = false) {
    this.stopped = true; this.qr = undefined; this.pairingCode = undefined
    try { if (logout && this.socket) await this.socket.logout() }
    finally {
      try { this.socket?.end(undefined) }
      finally { this.state = 'STOPPED'; this.lease?.release() }
    }
  }
}
