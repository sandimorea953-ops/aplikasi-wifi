import { DatabaseSync } from 'node:sqlite'
import { createCipheriv, createDecipheriv, createHmac, randomBytes, randomUUID, createHash } from 'node:crypto'
import { mkdirSync, chmodSync } from 'node:fs'
import { dirname } from 'node:path'

export type Message = { id: string; customer: string; text: string }
export type QueueRow = { id: string; body: string; status: string; attempts: number; fingerprint: string }
export class Store {
  db: DatabaseSync
  key: Buffer
  constructor(path: string, key: string) {
    if (!/^[a-f0-9]{64}$/.test(key)) throw new Error('INVALID_ENCRYPTION_KEY')
    this.key = Buffer.from(key, 'hex')
    mkdirSync(dirname(path), { recursive: true, mode: 0o700 })
    this.db = new DatabaseSync(path)
    chmodSync(path, 0o600)
    this.db.exec('PRAGMA journal_mode=WAL; PRAGMA busy_timeout=3000; PRAGMA secure_delete=ON;')
    this.db.exec(`CREATE TABLE IF NOT EXISTS private_values (id TEXT PRIMARY KEY, body TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS queue (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, body TEXT NOT NULL,
      status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS delivery (id TEXT PRIMARY KEY, body TEXT NOT NULL, status TEXT NOT NULL, provider_id TEXT, created_at TEXT NOT NULL);`)
    const probe = this.get('key-check')
    if (probe && probe !== 'biconnect-bridge-v1') throw new Error('KEY_MISMATCH')
    this.set('key-check', 'biconnect-bridge-v1')
    // Never automatically resend ambiguous outbound requests after restart.
    this.db.exec("UPDATE delivery SET status='UNKNOWN' WHERE status='SENDING'")
  }
  seal(value: string) {
    const nonce = randomBytes(12), cipher = createCipheriv('aes-256-gcm', this.key, nonce)
    return Buffer.concat([nonce, cipher.update(value, 'utf8'), cipher.final(), cipher.getAuthTag()]).toString('base64')
  }
  open(value: string) {
    try { const raw = Buffer.from(value, 'base64'), cipher = createDecipheriv('aes-256-gcm', this.key, raw.subarray(0, 12)); cipher.setAuthTag(raw.subarray(-16)); return Buffer.concat([cipher.update(raw.subarray(12, -16)), cipher.final()]).toString('utf8') }
    catch { throw new Error('PRIVATE_STORAGE_UNAVAILABLE') }
  }
  hash(value: string) { return createHmac('sha256', this.key).update(value).digest('hex') }
  get(id: string): string | null { const row = this.db.prepare('SELECT body FROM private_values WHERE id=?').get(id) as { body: string } | undefined; return row ? this.open(row.body) : null }
  set(id: string, value: string | null) { if (value === null) this.db.prepare('DELETE FROM private_values WHERE id=?').run(id); else this.db.prepare('INSERT INTO private_values(id,body) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body').run(id, this.seal(value)) }
  enqueue(message: Message) {
    const id = this.hash(message.customer + ':' + message.id), fingerprint = this.hash(JSON.stringify(message))
    const previous = this.db.prepare('SELECT fingerprint FROM queue WHERE id=?').get(id) as { fingerprint: string } | undefined
    if (previous) { if (previous.fingerprint !== fingerprint) throw new Error('MESSAGE_ID_CONFLICT'); return false }
    this.db.prepare("INSERT INTO queue(id,fingerprint,body,status,created_at) VALUES(?,?,?,'PENDING',?)").run(id, fingerprint, this.seal(JSON.stringify(message)), new Date().toISOString())
    return true
  }
  pending() { return this.db.prepare("SELECT * FROM queue WHERE status='PENDING' AND attempts<3 ORDER BY created_at,id LIMIT 10").all() as QueueRow[] }
  result(id: string, payload: string) {
    this.db.exec('BEGIN IMMEDIATE')
    try {
      this.db.prepare("INSERT INTO delivery(id,body,status,created_at) VALUES(?,?,'QUEUED',?) ON CONFLICT(id) DO NOTHING").run(id, this.seal(payload), new Date().toISOString())
      this.db.prepare("UPDATE queue SET status='PROCESSED' WHERE id=?").run(id)
      this.db.exec('COMMIT')
    } catch { this.db.exec('ROLLBACK'); throw new Error('QUEUE_PERSISTENCE_FAILED') }
  }
  stats() { return { inbox: this.db.prepare('SELECT status,count(*) AS count FROM queue GROUP BY status').all(), outbox: this.db.prepare('SELECT status,count(*) AS count FROM delivery GROUP BY status').all() } }
  close() { this.db.close() }
}

/** Shared with the official Meta adapter. One sender, one holder, no takeover until TTL. */
export class SenderLease {
  db: DatabaseSync
  sender: string
  owner = randomUUID()
  constructor(path: string, sender: string) {
    mkdirSync(dirname(path), { recursive: true, mode: 0o700 })
    this.db = new DatabaseSync(path); chmodSync(path, 0o600)
    this.db.exec('PRAGMA busy_timeout=3000; CREATE TABLE IF NOT EXISTS sender_leases(sender TEXT PRIMARY KEY,provider TEXT NOT NULL,owner TEXT NOT NULL,expires REAL NOT NULL)')
    this.sender = createHash('sha256').update(sender).digest('hex')
  }
  claim(now = Date.now() / 1000) {
    this.db.prepare(`INSERT INTO sender_leases(sender,provider,owner,expires) VALUES(?,'BAILEYS_BRIDGE',?,?)
      ON CONFLICT(sender) DO UPDATE SET provider=excluded.provider,owner=excluded.owner,expires=excluded.expires
      WHERE sender_leases.expires<=? OR sender_leases.owner=excluded.owner`).run(this.sender, this.owner, now + 30, now)
    return this.valid(now)
  }
  valid(now = Date.now() / 1000) { return !!this.db.prepare('SELECT 1 FROM sender_leases WHERE sender=? AND owner=? AND expires>?').get(this.sender, this.owner, now) }
  release() { this.db.prepare('DELETE FROM sender_leases WHERE sender=? AND owner=?').run(this.sender, this.owner) }
  close() { this.release(); this.db.close() }
}
