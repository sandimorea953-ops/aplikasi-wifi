/**
 * BICONNECT M31.2 - Trial Budget & Adapter Environment Security Regression Suite
 *
 * Covers:
 * 1. Different idempotency keys cannot bypass single-message trial budget.
 * 2. Different trial IDs sharing the same DB cannot mint fresh trial budget after exhaustion.
 * 3. Concurrent submissions allow strictly one outbound dispatch.
 * 4. Process restart recovery preserves consumed/exhausted budget across keys.
 * 5. Duplicate request with completed idempotency key returns IDEMPOTENT_DUPLICATE without resending.
 * 6. Transport timeout marks budget UNKNOWN, returns 504, and blocks retries.
 * 7. Exhausted budget status blocks all subsequent submissions.
 * 8. Forbidden sender (production or revoked) blocked at outbound boundary.
 * 9. Forbidden recipient (production without override, or non-allowlisted) blocked.
 * 10. Non-development loadConfig rejects missing/default secrets and EXPERIMENTAL_BAILEYS in production.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { AdapterServer } from '../src/server.ts';
import { AdapterStore } from '../src/store.ts';
import { MockTransport } from '../src/transport/mock_transport.ts';
import { computeSignature } from '../src/security.ts';
import {
  AUTHORIZED_TRIAL_SENDER,
  BLOCKED_PRODUCTION_PHONE,
  DEFAULT_DEV_API_KEY,
  DEFAULT_DEV_ENCRYPTION_KEY,
  DEFAULT_DEV_HMAC_SECRET,
  REVOKED_TEST_SENDERS,
  loadConfig,
  type AdapterConfig,
} from '../src/config.ts';
import type { OutboundDeliveryRequest } from '../src/types.ts';
import type { TransportSendResult } from '../src/transport/interface.ts';

const TEST_SECRET = 'a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90';
const TEST_KEY = 'm31-2-strong-test-service-auth-key-0123456789';
const TEST_ENC = '1029384756abcdef1029384756abcdef1029384756abcdef1029384756abcdef';
const APPROVED_RECIPIENT = '6285121114667';

function makeHeaders(bodyStr: string, nonce: string) {
  const ts = Math.floor(Date.now() / 1000).toString();
  const sig = computeSignature(ts, nonce, bodyStr, TEST_SECRET);
  return {
    'Content-Type': 'application/json',
    'X-Service-Auth': `Bearer ${TEST_KEY}`,
    'X-Signature': sig,
    'X-Timestamp': ts,
    'X-Nonce': nonce,
  };
}

function makeFixture(port: number, overrides: Partial<AdapterConfig> = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m31-2-trial-'));
  const dbPath = join(dir, 'adapter.sqlite');
  const stopPath = join(dir, 'pilot.stop');
  const config: AdapterConfig = {
    mode: 'MOCK',
    host: '127.0.0.1',
    port,
    internalApiKey: TEST_KEY,
    internalHmacSecret: TEST_SECRET,
    storagePath: dbPath,
    sessionPath: join(dir, 'session'),
    encryptionKey: TEST_ENC,
    experimentalBaileysEnabled: false,
    testSenderE164: AUTHORIZED_TRIAL_SENDER,
    testRecipientE164: APPROVED_RECIPIENT,
    trialRecipientAllowProduction: true,
    trialId: 'TRIAL-M31-2-AUTH-001',
    biconnectEnv: 'test',
    emergencyStopPath: stopPath,
    maxRetries: 1,
    rateLimitPerMinute: 120,
    sendTimeoutMs: 5000,
    ...overrides,
  };
  const store = new AdapterStore(dbPath, TEST_ENC);
  const transport = new MockTransport();
  const server = new AdapterServer(config, store, transport);
  return {
    dir,
    dbPath,
    config,
    store,
    transport,
    server,
    baseUrl: `http://127.0.0.1:${port}`,
    cleanup() {
      rmSync(dir, { recursive: true, force: true });
    },
  };
}

test('M31.2 Trial Budget - Different idempotency keys (TRIAL-* and ORD-*) cannot bypass single-send limit', async () => {
  const fx = makeFixture(8811);
  await fx.server.start();
  try {
    const p1 = JSON.stringify({
      idempotency_key: 'TRIAL-M30-4-001',
      recipient: APPROVED_RECIPIENT,
      content: 'First authorized trial message',
    });
    const r1 = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p1, 'nonce-diff-key-1'),
      body: p1,
    });
    assert.equal(r1.status, 200);
    assert.equal(fx.transport.getSentMessages().length, 1);

    // Attempt bypass via second TRIAL-* key
    const p2 = JSON.stringify({
      idempotency_key: 'TRIAL-M30-4-002',
      recipient: APPROVED_RECIPIENT,
      content: 'Unauthorized second trial message',
    });
    const r2 = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p2, 'nonce-diff-key-2'),
      body: p2,
    });
    assert.equal(r2.status, 429);
    const j2 = await r2.json();
    assert.equal(j2.error, 'TRIAL_BUDGET_EXHAUSTED');

    // Attempt bypass via ORD-* key
    const p3 = JSON.stringify({
      idempotency_key: 'ORD-BYPASS-003',
      recipient: APPROVED_RECIPIENT,
      content: 'Unauthorized ORD-key bypass attempt',
    });
    const r3 = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p3, 'nonce-diff-key-3'),
      body: p3,
    });
    assert.equal(r3.status, 429);
    assert.equal(fx.transport.getSentMessages().length, 1);
  } finally {
    await fx.server.stop();
    fx.cleanup();
  }
});

test('M31.2 Trial Budget - Different trial IDs and restart recovery keep budget sealed', async () => {
  const fx = makeFixture(8812, { trialId: 'TRIAL-M31-2-FIRST' });
  await fx.server.start();
  try {
    const p1 = JSON.stringify({
      idempotency_key: 'TRIAL-M31-2-FIRST',
      recipient: APPROVED_RECIPIENT,
      content: 'Initial trial message',
    });
    const r1 = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p1, 'nonce-restart-first'),
      body: p1,
    });
    assert.equal(r1.status, 200);

    // Duplicate request returns IDEMPOTENT_DUPLICATE without calling transport
    const dup = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p1, 'nonce-restart-dup'),
      body: p1,
    });
    assert.equal(dup.status, 200);
    const dupJson = await dup.json();
    assert.equal(dupJson.status, 'IDEMPOTENT_DUPLICATE');
    assert.equal(fx.transport.getSentMessages().length, 1);

    await fx.server.stop();
    await new Promise((r) => setTimeout(r, 80));

    // Restart with a DIFFERENT trialId against the same SQLite DB
    const restartedStore = new AdapterStore(fx.dbPath, TEST_ENC);
    const restartedTransport = new MockTransport();
    const restartedServer = new AdapterServer(
      { ...fx.config, port: 8813, trialId: 'TRIAL-M31-2-SECOND' },
      restartedStore,
      restartedTransport
    );
    await restartedServer.start();
    try {
      const p2 = JSON.stringify({
        idempotency_key: 'TRIAL-M31-2-SECOND',
        recipient: APPROVED_RECIPIENT,
        content: 'Attempted send under new trial ID',
      });
      const r2 = await fetch(`http://127.0.0.1:8813/v1/messages/outbound`, {
        method: 'POST',
        headers: makeHeaders(p2, 'nonce-restart-second'),
        body: p2,
      });
      assert.equal(r2.status, 429);
      const j2 = await r2.json();
      assert.equal(j2.error, 'TRIAL_BUDGET_EXHAUSTED');
      assert.equal(restartedTransport.getSentMessages().length, 0);
    } finally {
      await restartedServer.stop();
    }
  } finally {
    fx.cleanup();
  }
});

test('M31.2 Trial Budget - Concurrent submissions permit strictly one dispatch', async () => {
  const fx = makeFixture(8814);
  await fx.server.start();
  try {
    const requests = Array.from({ length: 5 }, (_, idx) => {
      const body = JSON.stringify({
        idempotency_key: `TRIAL-CONCURRENT-${idx}`,
        recipient: APPROVED_RECIPIENT,
        content: `Concurrent trial message #${idx}`,
      });
      return fetch(`${fx.baseUrl}/v1/messages/outbound`, {
        method: 'POST',
        headers: makeHeaders(body, `nonce-conc-${idx}`),
        body,
      });
    });

    const responses = await Promise.all(requests);
    const statuses = responses.map((r) => r.status).sort();
    assert.deepEqual(statuses, [200, 429, 429, 429, 429]);
    assert.equal(fx.transport.getSentMessages().length, 1);
  } finally {
    await fx.server.stop();
    fx.cleanup();
  }
});

test('M31.2 Trial Budget - Transport timeout marks UNKNOWN, returns 504, and blocks retries', async () => {
  const fx = makeFixture(8815, { sendTimeoutMs: 60 });
  // Simulate hanging transport beyond 60ms timeout
  fx.transport.send = (_req: OutboundDeliveryRequest): Promise<TransportSendResult> =>
    new Promise(() => {
      // intentionally never resolves
    });

  await fx.server.start();
  try {
    const p1 = JSON.stringify({
      idempotency_key: 'TRIAL-TIMEOUT-01',
      recipient: APPROVED_RECIPIENT,
      content: 'Timeout test message',
    });
    const r1 = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p1, 'nonce-timeout-1'),
      body: p1,
    });
    assert.equal(r1.status, 504);
    const j1 = await r1.json();
    assert.equal(j1.error_code, 'TRANSPORT_TIMEOUT');

    const budget = fx.store.getTrialBudget(fx.config.trialId);
    assert.equal(budget?.status, 'UNKNOWN');
    assert.equal(budget?.consumed_count, 1);

    // Retry with different key must be blocked with 429
    const p2 = JSON.stringify({
      idempotency_key: 'TRIAL-TIMEOUT-02',
      recipient: APPROVED_RECIPIENT,
      content: 'Retry after timeout',
    });
    const r2 = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p2, 'nonce-timeout-2'),
      body: p2,
    });
    assert.equal(r2.status, 429);
  } finally {
    await fx.server.stop();
    fx.cleanup();
  }
});

test('M31.2 Trial Budget - Pre-exhausted budget row blocks all outbound attempts', async () => {
  const fx = makeFixture(8816);
  // Seed EXHAUSTED row directly (simulating historical exhausted DB)
  fx.store.db.exec(`
    INSERT INTO trial_budget (
      trial_id, allowed_sender, allowed_recipient, max_submissions,
      consumed_count, status, provider_message_id, content_hash,
      error_message, reserved_at, submitted_at, created_at, updated_at
    ) VALUES (
      'TRIAL-M30-4-001', '${AUTHORIZED_TRIAL_SENDER}', '${APPROVED_RECIPIENT}', 1,
      1, 'EXHAUSTED', '3EB0DBB3F91AB0108E1FAD', 'abc',
      NULL, '2026-11-30T09:43:23.298Z', '2026-11-30T09:43:24.208Z',
      '2026-11-30T09:43:23.298Z', '2026-11-30 09:44:40'
    )
  `);

  await fx.server.start();
  try {
    const p = JSON.stringify({
      idempotency_key: 'TRIAL-AFTER-EXHAUSTION',
      recipient: APPROVED_RECIPIENT,
      content: 'Should be blocked by historical exhaustion',
    });
    const r = await fetch(`${fx.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p, 'nonce-exhausted-1'),
      body: p,
    });
    assert.equal(r.status, 429);
    assert.equal(fx.transport.getSentMessages().length, 0);
  } finally {
    await fx.server.stop();
    fx.cleanup();
  }
});

test('M31.2 Guards - Forbidden sender and forbidden recipient rejected at outbound boundary', async () => {
  // Forbidden production sender
  const fxProdSender = makeFixture(8817, { testSenderE164: BLOCKED_PRODUCTION_PHONE });
  await fxProdSender.server.start();
  try {
    const p = JSON.stringify({
      idempotency_key: 'TRIAL-BAD-SENDER-1',
      recipient: APPROVED_RECIPIENT,
      content: 'Forbidden sender test',
    });
    const r = await fetch(`${fxProdSender.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p, 'nonce-bad-sender-1'),
      body: p,
    });
    assert.equal(r.status, 403);
    const j = await r.json();
    assert.equal(j.error, 'PRODUCTION_NUMBER_BLOCKED');
  } finally {
    await fxProdSender.server.stop();
    fxProdSender.cleanup();
  }

  // Forbidden revoked sender
  const fxRevokedSender = makeFixture(8818, { testSenderE164: REVOKED_TEST_SENDERS[0] });
  await fxRevokedSender.server.start();
  try {
    const p = JSON.stringify({
      idempotency_key: 'TRIAL-BAD-SENDER-2',
      recipient: APPROVED_RECIPIENT,
      content: 'Revoked sender test',
    });
    const r = await fetch(`${fxRevokedSender.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(p, 'nonce-bad-sender-2'),
      body: p,
    });
    assert.equal(r.status, 403);
    const j = await r.json();
    assert.equal(j.error, 'REVOKED_SENDER_BLOCKED');
  } finally {
    await fxRevokedSender.server.stop();
    fxRevokedSender.cleanup();
  }

  // Forbidden recipient (production number without override, and non-allowlisted recipient)
  const fxForbiddenRecip = makeFixture(8819, {
    trialRecipientAllowProduction: false,
    testRecipientE164: '628111222333',
  });
  await fxForbiddenRecip.server.start();
  try {
    const pProd = JSON.stringify({
      idempotency_key: 'ORD-RECIP-PROD-01',
      recipient: BLOCKED_PRODUCTION_PHONE,
      content: 'Production recipient without override',
    });
    const rProd = await fetch(`${fxForbiddenRecip.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(pProd, 'nonce-bad-recip-1'),
      body: pProd,
    });
    assert.equal(rProd.status, 403);
    assert.equal((await rProd.json()).error, 'PRODUCTION_NUMBER_BLOCKED');

    const pUnauth = JSON.stringify({
      idempotency_key: 'ORD-RECIP-UNAUTH-01',
      recipient: '628999888777',
      content: 'Non-allowlisted recipient',
    });
    const rUnauth = await fetch(`${fxForbiddenRecip.baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeHeaders(pUnauth, 'nonce-bad-recip-2'),
      body: pUnauth,
    });
    assert.equal(rUnauth.status, 403);
    assert.equal((await rUnauth.json()).error, 'UNAUTHORIZED_RECIPIENT_BLOCKED');
  } finally {
    await fxForbiddenRecip.server.stop();
    fxForbiddenRecip.cleanup();
  }
});

test('M31.2 Config Hardening - Non-development environments fail closed on missing/default secrets and live Baileys in production', () => {
  // Missing secrets in staging/production
  assert.throws(
    () => loadConfig({ BICONNECT_ENVIRONMENT: 'staging' } as NodeJS.ProcessEnv),
    /STRONG_API_KEY_REQUIRED/
  );
  assert.throws(
    () => loadConfig({ BICONNECT_ENVIRONMENT: 'production' } as NodeJS.ProcessEnv),
    /STRONG_API_KEY_REQUIRED/
  );

  // Reject default dev credentials in non-development
  assert.throws(
    () =>
      loadConfig({
        BICONNECT_ENVIRONMENT: 'production',
        BICONNECT_DIRECT_ADAPTER_API_KEY: DEFAULT_DEV_API_KEY,
        BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
        BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
      } as NodeJS.ProcessEnv),
    /STRONG_API_KEY_REQUIRED/
  );
  assert.throws(
    () =>
      loadConfig({
        BICONNECT_ENVIRONMENT: 'staging',
        BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
        BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: DEFAULT_DEV_HMAC_SECRET,
        BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
      } as NodeJS.ProcessEnv),
    /STRONG_HMAC_SECRET_REQUIRED/
  );
  assert.throws(
    () =>
      loadConfig({
        BICONNECT_ENVIRONMENT: 'staging',
        BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
        BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
        BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: DEFAULT_DEV_ENCRYPTION_KEY,
      } as NodeJS.ProcessEnv),
    /STRONG_ENCRYPTION_KEY_REQUIRED/
  );

  // Reject EXPERIMENTAL_BAILEYS in production even with strong keys
  assert.throws(
    () =>
      loadConfig({
        BICONNECT_ENVIRONMENT: 'production',
        BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
        BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
        BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
        BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
        BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
      } as NodeJS.ProcessEnv),
    /EXPERIMENTAL_BAILEYS_FORBIDDEN_IN_PRODUCTION/
  );

  // Valid staging config with strong non-default secrets passes
  const validStaging = loadConfig({
    BICONNECT_ENVIRONMENT: 'staging',
    BICONNECT_DIRECT_ADAPTER_MODE: 'MOCK',
    BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: '628111222333',
  } as NodeJS.ProcessEnv);
  assert.equal(validStaging.mode, 'MOCK');
  assert.equal(validStaging.biconnectEnv, 'staging');
});
