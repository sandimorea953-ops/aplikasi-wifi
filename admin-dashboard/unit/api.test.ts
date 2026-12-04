import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  ApiError,
  clearCredentials,
  get,
  postInteractiveMenu,
  postM7,
  postMacDecision,
  postMockAction,
  postNetworkAiEmergency,
  postNetworkAiRollback,
  postNetworkAiSimulate,
  setCredentials,
} from '../src/lib/api.ts'

interface RecordedCall {
  url: string
  init: RequestInit | undefined
}

async function withMockFetch(
  handler: (url: string, init?: RequestInit) => Response | Promise<Response>,
  fn: (calls: RecordedCall[]) => Promise<void>,
) {
  const originalFetch = globalThis.fetch
  const calls: RecordedCall[] = []
  globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
    calls.push({ url, init })
    return handler(url, init)
  }) as typeof fetch
  try {
    await fn(calls)
  } finally {
    clearCredentials()
    globalThis.fetch = originalFetch
  }
}

test('all admin API calls stay same-origin with credentials same-origin and manual redirect guard', async () => {
  await withMockFetch(async (url) => {
    if (url === '/api/admin/me') {
      return new Response(JSON.stringify({ role: 'administrator', read_only: true, data_mode: 'operational' }), { status: 200 })
    }
    if (url.startsWith('/api/admin/mac-requests/')) {
      return new Response(
        JSON.stringify({
          mode: 'MOCK',
          source: 'DATABASE',
          verification_status: 'UNVERIFIED',
          evidence: null,
          observed_at: null,
          fetched_at: '2026-11-10T00:00:00Z',
          freshness_status: 'UNKNOWN',
          tenant_id: null,
          network_id: null,
          id: '11111111-1111-4111-8111-111111111111',
          voucher_id: '22222222-2222-4222-8222-222222222222',
          customer_id: '33333333-3333-4333-8333-333333333333',
          created_at: '2026-11-10T00:00:00Z',
          status: 'APPROVED',
          reason: 'CHANGE_DEVICE',
          result: null,
          accounting_preserved: null,
          snapshot: null,
          current_snapshot: null,
          decision: null,
        }),
        { status: 200 },
      )
    }
    if (url.startsWith('/api/admin/m7/')) {
      return new Response(JSON.stringify({ mode: 'MOCK', message: 'ok' }), { status: 200 })
    }
    if (url.startsWith('/api/admin/operations/')) {
      return new Response(JSON.stringify({ mode: 'MOCK', status: 'MOCK_DELIVERED' }), { status: 200 })
    }
    if (url.startsWith('/api/admin/interactive/')) {
      return new Response(JSON.stringify({ mode: 'MOCK', read_only: true }), { status: 200 })
    }
    if (url.startsWith('/api/admin/network-ai/simulate')) {
      return new Response(JSON.stringify({ mode: 'MOCK', result: {} }), { status: 200 })
    }
    if (url.startsWith('/api/admin/network-ai/emergency-switch')) {
      return new Response(JSON.stringify({ mode: 'MOCK', emergency_disabled: true, message: 'paused' }), { status: 200 })
    }
    return new Response(JSON.stringify({ mode: 'MOCK', success: true, message: 'ok', active_policies: {} }), { status: 200 })
  }, async (calls) => {
    setCredentials('biconnect_ops', 'TestPassphrase!2026')
    await get('/me')
    await postMacDecision('req-1', 'APPROVED', 'verified', 'operator-mock-key-32-characters-long')
    await postM7('/commands', { command: 'SUMMARY', confirmed: true })
    await postMockAction('ord-1', 'RETRY_MOCK', 'operator-mock-key-32-characters-long')
    await postInteractiveMenu('/interactive/menu', {})
    await postNetworkAiSimulate('baseline')
    await postNetworkAiEmergency(true)
    await postNetworkAiRollback()

    assert.equal(calls.length, 8)
    for (const call of calls) {
      assert.ok(call.url.startsWith('/api/admin/'), `Expected same-origin relative /api/admin/ path, got ${call.url}`)
      assert.equal(call.init?.credentials, 'same-origin')
      assert.equal(call.init?.cache, 'no-store')
      assert.equal(call.init?.redirect, 'manual')
      const headers = (call.init?.headers ?? {}) as Record<string, string>
      assert.equal(headers.Authorization, 'Basic ' + btoa('biconnect_ops:TestPassphrase!2026'))
    }
  })
})

test('302 / opaqueredirect is classified cleanly as Cloudflare Access redirect without following', async () => {
  await withMockFetch(
    () => ({ type: 'opaqueredirect', status: 0, ok: false }) as unknown as Response,
    async (calls) => {
      setCredentials('biconnect_ops', 'TestPassphrase!2026')
      await assert.rejects(
        () => get('/me'),
        (err: unknown) => err instanceof ApiError && err.status === 302 && /Cloudflare Access/i.test(err.message),
      )
      assert.equal(calls.length, 1)
      assert.equal(calls[0].init?.redirect, 'manual')
      assert.equal(calls[0].init?.credentials, 'same-origin')
    },
  )
})

test('401 Invalid admin credentials stays distinct from 302 and clearCredentials removes Authorization', async () => {
  await withMockFetch(
    () => new Response(JSON.stringify({ detail: 'Invalid admin credentials' }), { status: 401 }),
    async (calls) => {
      clearCredentials()
      await assert.rejects(
        () => get('/me'),
        (err: unknown) => err instanceof ApiError && err.status === 401 && /Sesi tidak valid/i.test(err.message),
      )
      assert.equal(calls.length, 1)
      assert.equal(calls[0].init?.credentials, 'same-origin')
      const headers = (calls[0].init?.headers ?? {}) as Record<string, string>
      assert.equal(headers.Authorization, undefined)
    },
  )
})

test('source code does not revert to credentials omit or include cross-origin cookies', () => {
  const apiSource = readFileSync(resolve(import.meta.dirname, '../src/lib/api.ts'), 'utf8')
  assert.doesNotMatch(apiSource, /credentials\s*:\s*['"](?:omit|include)['"]/)
  assert.match(apiSource, /credentials\s*:\s*['"]same-origin['"]/)
  assert.match(apiSource, /redirect\s*:\s*['"]manual['"]/)
})
