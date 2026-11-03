import { test } from 'node:test'
import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { Store, SenderLease } from '../src/store.ts'
import { config, testApproval, type Config } from '../src/config.ts'
import { Backend } from '../src/backend.ts'
import { Engine } from '../src/engine.ts'

test('installed Baileys crypto/auth codec works offline without a socket', async () => {
  const { initAuthCreds, BufferJSON } = await import('baileys')
  const f = fixture()
  try {
    const auth = initAuthCreds()
    f.store.set('auth:creds', JSON.stringify(auth, BufferJSON.replacer))
    const restored = JSON.parse(f.store.get('auth:creds')!, BufferJSON.reviver)
    assert.equal(restored.registered, false)
    assert.deepEqual(restored.noiseKey.public, auth.noiseKey.public)
  } finally { f.cleanup() }
})

function fixture() {
  const directory = mkdtempSync(join(tmpdir(), 'biconnect-bridge-test-'))
  const key = randomBytes(32).toString('hex'), path = join(directory, 'store.sqlite')
  const c = config({ BICONNECT_BRIDGE_MODE: 'MOCK', BICONNECT_BRIDGE_ENCRYPTION_KEY: key, BICONNECT_BRIDGE_UI_KEY: 'ui-test-' + 'a'.repeat(40), BICONNECT_BRIDGE_OPERATOR_KEY: 'op-test-' + 'b'.repeat(40) })
  const store = new Store(path, key)
  const fetcher: typeof fetch = async () => new Response(JSON.stringify({ reply: 'SIMULASI reply', id: 'mock-session', token: 'mock-capability' }), { status: 200 })
  const backend = new Backend(c, store, fetcher), engine = new Engine(c, store, backend)
  return { directory, key, path, c, store, backend, engine, cleanup() { try { store.close() } catch { /* already closed by restart test */ } if (!resolve(directory).startsWith(resolve(tmpdir()) + '\\') && !resolve(directory).startsWith(resolve(tmpdir()) + '/')) throw Error('UNSAFE_TEST_PATH'); rmSync(directory, { recursive: true, force: true }) } }
}
test('MOCK default rejects missing configuration and no TEST authorization', () => {
  assert.throws(() => config({}), /CONFIGURATION/)
  const f = fixture(); try { assert.equal(f.c.mode, 'MOCK'); assert.throws(() => testApproval(f.c)); assert.equal(f.engine.socket, undefined) } finally { f.cleanup() }
})
test('encrypted session and queue never persist raw message or credential', () => {
  const f = fixture(); try {
    f.store.set('auth:creds', 'private-auth-test-canary'); f.store.enqueue({ id: 'one', customer: 'c1', text: 'private-message-canary' })
    for (const name of [f.path, f.path + '-wal']) {
      const bytes = readFileSync(name); assert.equal(bytes.includes(Buffer.from('private-auth-test-canary')), false); assert.equal(bytes.includes(Buffer.from('private-message-canary')), false)
    }
    assert.equal(f.store.get('auth:creds'), 'private-auth-test-canary')
    assert.throws(() => f.store.open(f.store.seal('text').slice(5)))
  } finally { f.cleanup() }
})
test('dedup rejects conflicting content and processes one backend reply', async () => {
  const f = fixture(); try {
    const m = { id: 'same', customer: 'customer01', text: 'halo' }
    assert.equal(f.engine.accept(m), true); assert.equal(f.engine.accept(m), false)
    assert.throws(() => f.engine.accept({ ...m, text: 'batal' }), /CONFLICT/)
    await Promise.all([f.engine.drain(), f.engine.drain(), f.engine.drain()])
    assert.equal(f.engine.processed, 1)
    assert.equal((f.store.stats().outbox[0] as { count: number }).count, 1)
    assert.equal((f.store.stats().outbox[0] as { status: string }).status, 'MOCK_DELIVERED')
  } finally { f.cleanup() }
})
test('restart preserves pending work and ambiguous outbound becomes UNKNOWN', async () => {
  const f = fixture(); try {
    f.engine.accept({ id: 'persist', customer: 'customer01', text: 'paket' })
    f.store.db.prepare("INSERT INTO delivery VALUES('ambiguous',?,'SENDING',NULL,?)").run(f.store.seal('private'), new Date().toISOString())
    f.store.close()
    const reopened = new Store(f.path, f.key)
    assert.equal(reopened.pending().length, 1)
    assert.equal((reopened.db.prepare("SELECT status FROM delivery WHERE id='ambiguous'").get() as { status: string }).status, 'UNKNOWN')
    reopened.close()
  } finally { f.cleanup() }
})
test('backend errors have bounded retry without losing durable message', async () => {
  const f = fixture(); try {
    const backend = new Backend(f.c, f.store, async () => { throw new Error('private-token-do-not-log') })
    const engine = new Engine(f.c, f.store, backend)
    engine.accept({ id: 'failure', customer: 'customer01', text: 'halo' })
    for (let n = 0; n < 5; n++) await engine.drain()
    const row = f.store.db.prepare('SELECT attempts,status FROM queue').get() as { attempts: number; status: string }
    assert.equal(row.attempts, 3); assert.equal(row.status, 'FAILED')
    assert.equal(f.store.stats().outbox.length, 0)
  } finally { f.cleanup() }
})
test('input validation, rate limit and stopped engine fail closed', async () => {
  const f = fixture(); try {
    assert.throws(() => f.engine.accept({ id: '../id', customer: 'c1', text: 'x' }))
    assert.throws(() => f.engine.accept({ id: 'id', customer: 'real@group', text: 'x' }))
    assert.throws(() => f.engine.accept({ id: 'id', customer: 'c1', text: 'x'.repeat(513) }))
    for (let n = 0; n < 10; n++) f.engine.accept({ id: 'message' + n, customer: 'c1', text: 'halo' })
    assert.throws(() => f.engine.accept({ id: 'eleven', customer: 'c1', text: 'halo' }), /RATE_LIMIT/)
    await f.engine.stop(); assert.throws(() => f.engine.accept({ id: 'after', customer: 'c1', text: 'halo' }))
  } finally { f.cleanup() }
})
test('sender lease excludes second provider holder and fences expired owner', () => {
  const f = fixture(); const path = join(f.directory, 'registry.sqlite')
  const one = new SenderLease(path, 'test-sender'), two = new SenderLease(path, 'test-sender')
  try {
    assert.equal(one.claim(100), true); assert.equal(two.claim(101), false)
    assert.equal(two.claim(131), true); assert.equal(one.valid(131), false)
    one.release(); assert.equal(two.valid(132), true)
  } finally { one.close(); two.close(); f.cleanup() }
})
test('reconnect uses bounded backoff and never retries logged-out state', () => {
  const f = fixture(); try {
    const delays = Array.from({ length: 6 }, () => f.engine.disconnect(false))
    assert.ok(delays[0]! >= 1000 && delays[0]! < 1500); assert.equal(delays[5], null)
    assert.equal(f.engine.disconnect(true), null); assert.equal(f.engine.state, 'LOGGED_OUT')
  } finally { f.cleanup() }
})
test('logout failure still closes socket, releases sender and forbids reconnect', async () => {
  const f = fixture(), lease = new SenderLease(join(f.directory, 'lease.sqlite'), 'test-fixture')
  try {
    assert.equal(lease.claim(), true)
    const engine = new Engine(f.c, f.store, f.backend, lease)
    let closed = false
    engine.socket = { sendMessage: async () => undefined, end: () => { closed = true }, logout: async () => { throw Error('fixture logout failure') } }
    await assert.rejects(() => engine.stop(true))
    assert.equal(closed, true); assert.equal(lease.valid(), false); assert.equal(engine.state, 'STOPPED')
    assert.equal(engine.disconnect(false), null); assert.equal(engine.state, 'STOPPED')
  } finally { lease.close(); f.cleanup() }
})
test('real TEST rejects business number, absent consent, expired authorization', () => {
  const f = fixture(); try {
    const c: Config = { ...f.c, mode: 'TEST', sender: '12025550111', recipient: '12025550112', expiry: Date.now() + 30000, approval: 'fixture-only', consent: 'fixture-only', internalKey: 'test-internal-' + 'c'.repeat(40) }
    assert.doesNotThrow(() => testApproval(c))
    assert.throws(() => testApproval({ ...c, sender: '6285121114667' }))
    assert.throws(() => testApproval({ ...c, consent: '' }))
    assert.throws(() => testApproval({ ...c, expiry: Date.now() - 1 }))
    const engine = new Engine(c, f.store, f.backend)
    assert.throws(() => engine.accept({ id: 'one', customer: c.recipient, text: 'hello' }), /RECIPIENT_DENIED/)
    assert.throws(() => new Engine({ ...c, recipient: '12025550113' }, f.store, f.backend), /SCOPE_MISMATCH/)
  } finally { f.cleanup() }
})
test('delivery ACK is monotonic, unknown receipt does not claim delivery', () => {
  const f = fixture(); try {
    f.store.db.prepare('INSERT INTO delivery VALUES(?,?,?,?,?)').run('one', f.store.seal('text'), 'SENT', f.store.seal('provider-one'), new Date().toISOString())
    f.engine.receipt('unknown-provider', 4)
    assert.equal((f.store.db.prepare('SELECT status FROM delivery').get() as { status: string }).status, 'SENT')
    f.engine.receipt('provider-one', 3); f.engine.receipt('provider-one', 0)
    assert.equal((f.store.db.prepare('SELECT status FROM delivery').get() as { status: string }).status, 'DELIVERED')
    f.engine.receipt('provider-one', 4); f.engine.receipt('provider-one', 3); f.engine.receipt('provider-one', 0)
    assert.equal((f.store.db.prepare('SELECT status FROM delivery').get() as { status: string }).status, 'READ')
    f.store.db.prepare('INSERT INTO delivery VALUES(?,?,?,?,?)').run('two', f.store.seal('text'), 'SENT', f.store.seal('provider-two'), new Date().toISOString())
    f.engine.receipt('provider-two', 0)
    assert.equal((f.store.db.prepare("SELECT status FROM delivery WHERE id='two'").get() as { status: string }).status, 'FAILED')
    f.engine.receipt('provider-two', 4)
    assert.equal((f.store.db.prepare("SELECT status FROM delivery WHERE id='two'").get() as { status: string }).status, 'READ')
  } finally { f.cleanup() }
})
test('real information adapter uses signed fixed local endpoint, never customer APIs', async () => {
  const f = fixture(); try {
    const calls: string[] = []
    const backend = new Backend({ ...f.c, mode: 'TEST', internalKey: 'fake-internal-only' }, f.store, async (url, options) => {
      calls.push(String(url)); assert.equal(options?.redirect, 'error'); assert.equal(options?.body, 'PACKAGES')
      assert.ok((options?.headers as Record<string, string>)['X-Bridge-Signature'])
      return new Response(JSON.stringify({ mode: 'INFORMATION_TEST', commerce_enabled: false, reply: 'catalogue' }))
    })
    assert.equal(await backend.reply({ id: 'id', customer: 'not-forwarded', text: 'paket' }), 'catalogue')
    assert.deepEqual(calls, ['http://127.0.0.1:8000/bot/bridge/information'])
  } finally { f.cleanup() }
})
test('ambiguous TEST send is not replayed and never claims delivered', async () => {
  const f = fixture(), lease = new SenderLease(join(fixturePath(), 'lease.sqlite'), 'test-fixture')
  function fixturePath() { return f.directory }
  try {
    const c: Config = { ...f.c, mode: 'TEST', sender: '12025550111', recipient: '12025550112', expiry: Date.now() + 30000, approval: 'fixture-only', consent: 'fixture-only', internalKey: 'fake-internal-' + 'c'.repeat(40) }
    const backend = new Backend(c, f.store, async () => new Response(JSON.stringify({ mode: 'INFORMATION_TEST', commerce_enabled: false, reply: 'fixture response' })))
    assert.equal(lease.claim(), true)
    const engine = new Engine(c, f.store, backend, lease); engine.state = 'CONNECTED'
    let calls = 0
    engine.socket = { sendMessage: async () => { calls++; throw Error('lost response') }, end: () => {}, logout: async () => {} }
    f.store.db.prepare('INSERT INTO delivery VALUES(?,?,?,?,?)').run('old-recipient', f.store.seal(JSON.stringify({ customer: '12025550113', text: 'must not send' })), 'QUEUED', null, new Date().toISOString())
    engine.accept({ id: 'ambiguous', customer: c.recipient, text: 'halo' })
    await engine.drain(); await engine.drain()
    assert.equal(calls, 1)
    assert.ok(f.store.stats().outbox.some(r => r.status === 'UNKNOWN' && r.count === 1))
    assert.ok(f.store.stats().outbox.some(r => r.status === 'FAILED' && r.count === 1))
    assert.equal(f.store.get('send-budget'), '1')
    await engine.stop()
  } finally { lease.close(); f.cleanup() }
})
