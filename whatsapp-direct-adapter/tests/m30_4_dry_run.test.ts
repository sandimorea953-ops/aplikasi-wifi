/**
 * BICONNECT M30.4 - Comprehensive Mock Dry Run Suite
 * Validates all 15 Phase E safety requirements before any live WhatsApp connection.
 * Uses isolated dry-run trial ID: TRIAL-M30-4-DRYRUN
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { AdapterServer } from '../src/server.ts';
import { AdapterStore } from '../src/store.ts';
import { MockTransport } from '../src/transport/mock_transport.ts';
import { computeSignature } from '../src/security.ts';
import type { AdapterConfig } from '../src/config.ts';
import { BLOCKED_PRODUCTION_PHONE, REVOKED_TEST_SENDERS, AUTHORIZED_TRIAL_SENDER } from '../src/config.ts';

const APPROVED_SENDER = AUTHORIZED_TRIAL_SENDER; // 6285899221961
const REVOKED_SENDER = REVOKED_TEST_SENDERS[0]; // 62895618314660
const APPROVED_RECIPIENT = '6285121114667';
const DRY_RUN_TRIAL_ID = 'TRIAL-M30-4-DRYRUN';
const APPROVED_MESSAGE_TEXT = `*BICONNECT — UJI COBA PENGIRIMAN VOUCHER*

Halo, ini adalah pesan pengujian sistem BiConnect.

Paket: 150 GB / 30 Hari / 1 HP
Harga simulasi: Rp35.000

Kode Voucher: TEST-BICONNECT-001

Status: PENGUJIAN — BUKAN VOUCHER AKTIF

Tidak ada pembayaran nyata dan kode ini tidak dapat digunakan untuk mengakses internet.`;
const APPROVED_MESSAGE_HASH = '57fd9ca2b797d8a95a7a061048f05d94e1fa9fef87b42a85827f9237ff841add';

const TEST_SECRET = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const TEST_KEY = 'test-direct-adapter-key-secret-12345';
const TEST_ENC = 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210';

function setupDryRunEnvironment(port = 8796) {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m30-4-dryrun-'));
  const dbPath = join(dir, 'dryrun_adapter.sqlite');
  const stopPath = join(dir, 'api-co-id-pilot.stop');
  const sessionPath = join(dir, 'session');

  const config: AdapterConfig = {
    mode: 'MOCK',
    host: '127.0.0.1',
    port,
    internalApiKey: TEST_KEY,
    internalHmacSecret: TEST_SECRET,
    storagePath: dbPath,
    sessionPath,
    encryptionKey: TEST_ENC,
    experimentalBaileysEnabled: false,
    testSenderE164: APPROVED_SENDER,
    testRecipientE164: APPROVED_RECIPIENT,
    trialRecipientAllowProduction: true,
    trialId: DRY_RUN_TRIAL_ID,
    biconnectEnv: 'test',
    emergencyStopPath: stopPath,
    maxRetries: 1,
    rateLimitPerMinute: 60,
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
  };
}

test('M30.4 Phase E - Comprehensive 15-Point Mock Dry Run', async () => {
  const env = setupDryRunEnvironment(8796);
  let activeServer: AdapterServer | null = env.server;
  await env.server.start();

  try {
    const baseUrl = `http://127.0.0.1:${env.config.port}`;

    // 1. Start adapter with MockTransport & check health
    const healthRes = await fetch(`${baseUrl}/health`);
    assert.equal(healthRes.status, 200);
    const healthData = await healthRes.json();
    assert.equal(healthData.mode, 'MOCK');
    assert.equal(healthData.status, 'ok');

    // 2. Validate sender and recipient
    assert.equal(healthData.sender_configured, true);
    assert.equal(healthData.sender_masked, '628***1961');
    assert.equal(healthData.recipient_configured, true);
    assert.equal(healthData.recipient_masked, '628***4667');
    assert.equal(healthData.sender_recipient_distinct, true);

    // 3. Verify message text and hash
    const computedHash = env.store.computeHash(APPROVED_MESSAGE_TEXT);
    assert.equal(computedHash, APPROVED_MESSAGE_HASH);

    // Helper to sign outbound requests
    function makeAuthHeaders(bodyStr: string, nonceStr = 'nonce-' + Math.random(), tsStr?: string) {
      const ts = tsStr || Math.floor(Date.now() / 1000).toString();
      const sig = computeSignature(ts, nonceStr, bodyStr, TEST_SECRET);
      return {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Signature': sig,
        'X-Timestamp': ts,
        'X-Nonce': nonceStr,
      };
    }

    // 4. Verify HMAC authentication (tampered body rejected)
    const validPayload = JSON.stringify({
      idempotency_key: DRY_RUN_TRIAL_ID,
      recipient: APPROVED_RECIPIENT,
      content: APPROVED_MESSAGE_TEXT,
    });
    const headers4 = makeAuthHeaders(validPayload, 'nonce-hmac-01');
    const tamperedRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: headers4,
      body: validPayload + 'TAMPER',
    });
    assert.equal(tamperedRes.status, 403);
    const tamperedJson = await tamperedRes.json();
    assert.equal(tamperedJson.error, 'SIGNATURE_INVALID');

    // 5. Verify timestamp and replay protection (expired timestamp rejected, duplicate nonce rejected)
    const expiredTs = (Math.floor(Date.now() / 1000) - 120).toString(); // 120s drift
    const headers5a = makeAuthHeaders(validPayload, 'nonce-replay-01', expiredTs);
    const expiredRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: headers5a,
      body: validPayload,
    });
    assert.equal(expiredRes.status, 403);

    // Replay nonce test
    const freshNonce = 'nonce-replay-test-01';
    const headers5b = makeAuthHeaders(validPayload, freshNonce);
    // Send once
    const firstSendRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: headers5b,
      body: validPayload,
    });
    assert.equal(firstSendRes.status, 200);
    const firstSendData = await firstSendRes.json();
    assert.equal(firstSendData.status, 'DISPATCHED');
    assert.equal(firstSendData.is_duplicate, false);

    // Replaying same nonce must fail with 409 REPLAY_ATTACK_DETECTED
    const replayRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: headers5b,
      body: validPayload,
    });
    assert.equal(replayRes.status, 409);
    const replayJson = await replayRes.json();
    assert.equal(replayJson.error, 'REPLAY_ATTACK_DETECTED');

    // 6. Verify recipient allowlist (recipient other than allowlisted rejected with 403)
    const unauthBody = JSON.stringify({
      idempotency_key: 'TRIAL-UNAUTH-01',
      recipient: '6281234567890',
      content: APPROVED_MESSAGE_TEXT,
    });
    const unauthRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeAuthHeaders(unauthBody, 'nonce-unauth-01'),
      body: unauthBody,
    });
    assert.equal(unauthRes.status, 403);
    const unauthJson = await unauthRes.json();
    assert.equal(unauthJson.error, 'UNAUTHORIZED_RECIPIENT_BLOCKED');

    // 7. Verify production sender block (cannot pair or send from production number)
    const prodSenderPairRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: BLOCKED_PRODUCTION_PHONE, consent_confirmed: true }),
    });
    assert.equal(prodSenderPairRes.status, 403);
    const prodSenderPairJson = await prodSenderPairRes.json();
    assert.equal(prodSenderPairJson.error, 'PRODUCTION_NUMBER_BLOCKED');

    // 7b. Verify revoked sender cannot pair
    const revokedPairRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: REVOKED_SENDER, consent_confirmed: true }),
    });
    assert.equal(revokedPairRes.status, 403);
    const revokedPairJson = await revokedPairRes.json();
    assert.equal(revokedPairJson.error, 'REVOKED_SENDER_BLOCKED');

    // 7c. Verify unauthorized arbitrary sender cannot pair
    const unauthSenderPairRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: '6281234567890', consent_confirmed: true }),
    });
    assert.equal(unauthSenderPairRes.status, 403);
    const unauthSenderPairJson = await unauthSenderPairRes.json();
    assert.equal(unauthSenderPairJson.error, 'UNAUTHORIZED_SENDER_BLOCKED');

    // 8. Verify trial-specific recipient exception:
    // DRY_RUN_TRIAL_ID delivered to 6285121114667 was accepted in Step 5 because trialRecipientAllowProduction=true

    // 9. Verify exactly-once budget & 10. Test duplicate request rejection
    // Repeating send with fresh nonce and same idempotency_key returns IDEMPOTENT_DUPLICATE
    const headers10 = makeAuthHeaders(validPayload, 'nonce-dup-check-01');
    const dupRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: headers10,
      body: validPayload,
    });
    assert.equal(dupRes.status, 200);
    const dupJson = await dupRes.json();
    assert.equal(dupJson.status, 'IDEMPOTENT_DUPLICATE');
    assert.equal(dupJson.is_duplicate, true);

    // 11. Test process restart after attempted submission preserves trial budget
    await env.server.stop();
    activeServer = null;

    // Small delay to allow OS socket release
    await new Promise((r) => setTimeout(r, 100));

    // Restart new server with identical database and config
    const restartedStore = new AdapterStore(env.dbPath, TEST_ENC);
    const restartedTransport = new MockTransport();
    const restartedServer = new AdapterServer(env.config, restartedStore, restartedTransport);
    activeServer = restartedServer;
    await restartedServer.start();

    // Check that budget is preserved in SQLite across restart
    const budgetAfterRestart = restartedStore.getTrialBudget(DRY_RUN_TRIAL_ID);
    assert.ok(budgetAfterRestart);
    assert.equal(budgetAfterRestart.consumed_count, 1);
    assert.equal(budgetAfterRestart.status, 'SUBMITTED');

    // Attempting duplicate on restarted server still returns idempotent duplicate
    const restartDupRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeAuthHeaders(validPayload, 'nonce-restart-01'),
      body: validPayload,
    });
    assert.equal(restartDupRes.status, 200);
    const restartDupJson = await restartDupRes.json();
    assert.equal(restartDupJson.is_duplicate, true);

    // 12. Test UNKNOWN delivery state when transport throws (on an isolated fresh trial authorization)
    const failEnv = setupDryRunEnvironment(8795);
    await failEnv.server.start();
    try {
      const unknownTrialId = failEnv.config.trialId;
      const failPayload = JSON.stringify({
        idempotency_key: unknownTrialId,
        recipient: APPROVED_RECIPIENT,
        content: APPROVED_MESSAGE_TEXT,
      });
      failEnv.transport.setFailNextSend(true);
      const failRes = await fetch(`http://127.0.0.1:8795/v1/messages/outbound`, {
        method: 'POST',
        headers: makeAuthHeaders(failPayload, 'nonce-fail-01'),
        body: failPayload,
      });
      assert.equal(failRes.status, 502);

      // Verify budget status recorded as UNKNOWN and consumed
      const failBudget = failEnv.store.getTrialBudget(unknownTrialId);
      assert.ok(failBudget);
      assert.equal(failBudget.consumed_count, 1);
      assert.equal(failBudget.status, 'UNKNOWN');

      // Trying again on failBudget gets rejected with 429 TRIAL_BUDGET_EXHAUSTED
      const retryFailRes = await fetch(`http://127.0.0.1:8795/v1/messages/outbound`, {
        method: 'POST',
        headers: makeAuthHeaders(failPayload, 'nonce-fail-retry-01'),
        body: failPayload,
      });
      assert.equal(retryFailRes.status, 429);
      const retryFailJson = await retryFailRes.json();
      assert.equal(retryFailJson.error, 'TRIAL_BUDGET_EXHAUSTED');
    } finally {
      await failEnv.server.stop();
      rmSync(failEnv.dir, { recursive: true, force: true });
    }

    // 13. Test emergency stop
    writeFileSync(env.config.emergencyStopPath, 'STOP_PILOT');
    const stopPayload = JSON.stringify({
      idempotency_key: 'TRIAL-M30-4-STOPPED',
      recipient: APPROVED_RECIPIENT,
      content: APPROVED_MESSAGE_TEXT,
    });
    const stopRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: makeAuthHeaders(stopPayload, 'nonce-stop-01'),
      body: stopPayload,
    });
    assert.equal(stopRes.status, 503);
    const stopJson = await stopRes.json();
    assert.equal(stopJson.error, 'EMERGENCY_STOP_ACTIVE');

    // 14. Test missing pairing authorization rejection (consent_confirmed: false)
    const noConsentPairRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: APPROVED_SENDER, consent_confirmed: false }),
    });
    assert.equal(noConsentPairRes.status, 400);
    const noConsentJson = await noConsentPairRes.json();
    assert.equal(noConsentJson.error, 'OPERATOR_CONSENT_REQUIRED');

    // 15. Test sender/recipient collision and production number pairing rejection
    // A) Pairing with recipient when it is production number returns 403 PRODUCTION_NUMBER_BLOCKED
    const prodRecipPairRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: APPROVED_RECIPIENT, consent_confirmed: true }),
    });
    assert.equal(prodRecipPairRes.status, 403);
    const prodRecipJson = await prodRecipPairRes.json();
    assert.equal(prodRecipJson.error, 'PRODUCTION_NUMBER_BLOCKED');

    // B) Pairing with non-production phone that matches recipient returns 409 SENDER_RECIPIENT_COLLISION
    const collPort = 8794;
    const collisionConfig: AdapterConfig = {
      ...env.config,
      port: collPort,
      storagePath: join(env.dir, 'coll.sqlite'),
      testRecipientE164: '628111222333',
    };
    const collStore = new AdapterStore(collisionConfig.storagePath, TEST_ENC);
    const collServer = new AdapterServer(collisionConfig, collStore, new MockTransport());
    await collServer.start();
    try {
      const collRes = await fetch(`http://127.0.0.1:${collPort}/v1/auth/pairing-code`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
        body: JSON.stringify({ phone: '628111222333', consent_confirmed: true }),
      });
      assert.equal(collRes.status, 409);
      const collJson = await collRes.json();
      assert.equal(collJson.error, 'SENDER_RECIPIENT_COLLISION');
    } finally {
      await collServer.stop();
    }

    // Shutdown restarted server cleanly
    await restartedServer.stop();
    activeServer = null;

  } finally {
    if (activeServer) {
      await activeServer.stop();
    }
    rmSync(env.dir, { recursive: true, force: true });
  }
});
