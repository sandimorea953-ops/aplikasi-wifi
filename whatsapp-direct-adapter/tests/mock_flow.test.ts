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

const TEST_SECRET = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const TEST_KEY = 'test-direct-adapter-key-secret-12345';
const TEST_ENC = 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210';

function setupTestServer(port = 8798) {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-adapter-flow-test-'));
  const dbPath = join(dir, 'test_adapter.sqlite');
  const stopPath = join(dir, 'emergency.stop');

  const config: AdapterConfig = {
    mode: 'MOCK',
    host: '127.0.0.1',
    port,
    internalApiKey: TEST_KEY,
    internalHmacSecret: TEST_SECRET,
    storagePath: dbPath,
    encryptionKey: TEST_ENC,
    experimentalBaileysEnabled: false,
    testSenderE164: AUTHORIZED_TRIAL_SENDER,
    testRecipientE164: '628111222333',
    trialRecipientAllowProduction: false,
    sessionPath: join(dir, 'test_session'),
    trialId: 'TRIAL-M30-4-001',
    biconnectEnv: 'test',
    emergencyStopPath: stopPath,
    maxRetries: 2,
    rateLimitPerMinute: 60,
  };

  const store = new AdapterStore(dbPath, TEST_ENC);
  const transport = new MockTransport();
  const server = new AdapterServer(config, store, transport);

  return {
    dir,
    config,
    store,
    transport,
    server,
    async cleanup() {
      await server.stop();
      rmSync(dir, { recursive: true, force: true });
    },
  };
}

test('Mock Flow - Full End-to-End Voucher Outbound Delivery with Idempotency', async () => {
  const fixture = setupTestServer(8798);
  await fixture.server.start();

  try {
    const baseUrl = `http://127.0.0.1:${fixture.config.port}`;

    // 1. Check health
    const healthRes = await fetch(`${baseUrl}/health`);
    assert.equal(healthRes.status, 200);
    const healthData = await healthRes.json();
    assert.equal(healthData.status, 'ok');
    assert.equal(healthData.mode, 'MOCK');
    assert.equal(healthData.trial_recipient_allow_production, false);

    let forwardedInbound: { selected_id?: string; message_type?: string } | undefined;
    fixture.server.setInboundForwarder(async (event) => {
      forwardedInbound = event;
      return { reply_text: 'Pilih kategori paket.', reply_phase: 'MENU' };
    });

    test('Mock inbound retries an identical failed backend event and rejects conflicting reuse', async () => {
      const fixture = setupTestServer(8799);
      const event = {
        id: 'm46-1-inbound-recovery',
        sender: fixture.config.testRecipientE164,
        text: 'Halo',
        timestamp: new Date().toISOString(),
        source: 'MOCK' as const,
      };
      let forwardCount = 0;
      fixture.server.setInboundForwarder(async () => {
        forwardCount += 1;
        throw new Error('simulated backend response loss');
      });

      const first = await fixture.server.processInboundEvent(event);
      assert.equal(first.status, 'BACKEND_FORWARD_FAILED');
      assert.equal(forwardCount, 1);

      const restartedServer = new AdapterServer(fixture.config, fixture.store, fixture.transport);
      restartedServer.setInboundForwarder(async () => {
        forwardCount += 1;
        return { reply_text: 'Pilih kategori paket.', reply_phase: 'MENU' };
      });
      const replayed = await restartedServer.processInboundEvent({
        ...event,
        timestamp: new Date(Date.now() + 1000).toISOString(),
      });
      assert.equal(replayed.status, 'PROCESSED');
      assert.equal(forwardCount, 2);

      const duplicate = await restartedServer.processInboundEvent(event);
      assert.equal(duplicate.status, 'DUPLICATE_IGNORED');
      assert.equal(duplicate.duplicate, true);
      assert.equal(forwardCount, 2);

      const conflict = await restartedServer.processInboundEvent({
        ...event,
        text: 'Katalog',
      });
      assert.equal(conflict.status, 'INBOUND_IDENTITY_CONFLICT');
      assert.equal(forwardCount, 2);

      await fixture.cleanup();
    });
    const simulatedInbound = await fetch(`${baseUrl}/v1/messages/simulate-inbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': TEST_KEY,
      },
      body: JSON.stringify({
        sender: fixture.config.testRecipientE164,
        text: '',
        id: 'm35-mock-interactive-inbound',
        selected_id: 'menu_view_packages',
      }),
    });
    assert.equal(simulatedInbound.status, 200);
    const simulatedInboundJson = await simulatedInbound.json();
    assert.equal(simulatedInboundJson.bridge_result.status, 'PROCESSED');
    assert.equal(forwardedInbound?.selected_id, 'menu_view_packages');
    assert.equal(forwardedInbound?.message_type, 'interactive_reply');

    // 2. Unauthenticated request rejected
    const unauthRes = await fetch(`${baseUrl}/v1/messages/outbound`, { method: 'POST', body: '{}' });
    assert.equal(unauthRes.status, 401);

    // 2b. Block send to production number when trial flag is false
    const blockedProdBody = JSON.stringify({
      idempotency_key: 'ORD-BLOCKED-PROD-01',
      recipient: '6285121114667',
      content: 'Test blocked send',
    });
    const ts0 = Math.floor(Date.now() / 1000).toString();
    const nonce0 = 'nonce-blocked-prod';
    const sig0 = computeSignature(ts0, nonce0, blockedProdBody, TEST_SECRET);
    const blockedProdRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Signature': sig0,
        'X-Timestamp': ts0,
        'X-Nonce': nonce0,
      },
      body: blockedProdBody,
    });
    assert.equal(blockedProdRes.status, 403);
    const blockedProdJson = await blockedProdRes.json();
    assert.equal(blockedProdJson.error, 'PRODUCTION_NUMBER_BLOCKED');

    // 2c. Block send to unauthorized recipient
    const unauthRecipBody = JSON.stringify({
      idempotency_key: 'ORD-UNAUTH-RECIP-01',
      recipient: '6281234567890',
      content: 'Test unauthorized recipient',
    });
    const tsUnauth = Math.floor(Date.now() / 1000).toString();
    const nonceUnauth = 'nonce-unauth-recip';
    const sigUnauth = computeSignature(tsUnauth, nonceUnauth, unauthRecipBody, TEST_SECRET);
    const unauthRecipRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Signature': sigUnauth,
        'X-Timestamp': tsUnauth,
        'X-Nonce': nonceUnauth,
      },
      body: unauthRecipBody,
    });
    assert.equal(unauthRecipRes.status, 403);
    const unauthRecipJson = await unauthRecipRes.json();
    assert.equal(unauthRecipJson.error, 'UNAUTHORIZED_RECIPIENT_BLOCKED');

    // 3. Authenticated request with valid signature
    const reqBody = {
      idempotency_key: 'ORD-SBX-20261129-FLOW01',
      recipient: fixture.config.testRecipientE164,
      content: 'BiConnect Voucher: Paket BOT 150GB 1HP - Kode: BICON-98721',
      metadata: {
        order_id: 'ORD-SBX-20261129-FLOW01',
        package_code: 'BOT_30HARI_150GB_1HP',
        amount: 35000,
        voucher_code: 'BICON-98721',
      },
    };

    const rawBody = JSON.stringify(reqBody);
    const ts = Math.floor(Date.now() / 1000).toString();
    const nonce = 'nonce-flow-001';
    const sig = computeSignature(ts, nonce, rawBody, TEST_SECRET);

    const postRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Signature': sig,
        'X-Timestamp': ts,
        'X-Nonce': nonce,
      },
      body: rawBody,
    });

    assert.equal(postRes.status, 200);
    const postData = await postRes.json();
    assert.equal(postData.status, 'DISPATCHED');
    assert.equal(postData.idempotency_key, reqBody.idempotency_key);
    assert.ok(postData.provider_message_id.startsWith('mock-wamid-'));
    assert.equal(postData.is_duplicate, false);

    // 4. Repeat request with same idempotency_key returns idempotent replay
    const nonce2 = 'nonce-flow-002';
    const sig2 = computeSignature(ts, nonce2, rawBody, TEST_SECRET);

    const repeatRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Signature': sig2,
        'X-Timestamp': ts,
        'X-Nonce': nonce2,
      },
      body: rawBody,
    });

    assert.equal(repeatRes.status, 200);
    const repeatData = await repeatRes.json();
    assert.equal(repeatData.is_duplicate, true);

    const conflictingBody = JSON.stringify({ ...reqBody, content: 'Different content under the same key' });
    const conflictTs = Math.floor(Date.now() / 1000).toString();
    const conflictNonce = 'nonce-flow-conflict';
    const conflictRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': TEST_KEY,
        'X-Signature': computeSignature(conflictTs, conflictNonce, conflictingBody, TEST_SECRET),
        'X-Timestamp': conflictTs,
        'X-Nonce': conflictNonce,
      },
      body: conflictingBody,
    });
    assert.equal(conflictRes.status, 409);
    assert.equal((await conflictRes.json()).error, 'IDEMPOTENCY_KEY_CONFLICT');

    const concurrentBody = JSON.stringify({
      idempotency_key: 'ORD-SBX-20261203-CONCURRENT01',
      recipient: fixture.config.testRecipientE164,
      content: 'Single mock dispatch under concurrent duplicate requests',
    });
    const concurrentSentBefore = fixture.transport.getSentMessages().length;
    const originalSend = fixture.transport.send.bind(fixture.transport);
    fixture.transport.send = async (request) => {
      await new Promise((resolve) => setTimeout(resolve, 100));
      return originalSend(request);
    };
    const concurrentRequests = await Promise.all(
      ['nonce-flow-concurrent-1', 'nonce-flow-concurrent-2'].map((requestNonce) => {
        const requestTs = Math.floor(Date.now() / 1000).toString();
        return fetch(`${baseUrl}/v1/messages/outbound`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Service-Auth': TEST_KEY,
            'X-Signature': computeSignature(requestTs, requestNonce, concurrentBody, TEST_SECRET),
            'X-Timestamp': requestTs,
            'X-Nonce': requestNonce,
          },
          body: concurrentBody,
        });
      }),
    );
    const concurrentStatuses = concurrentRequests.map((response) => response.status).sort();
    assert.deepEqual(concurrentStatuses, [200, 202]);
    assert.equal(
      fixture.transport.getSentMessages().length,
      concurrentSentBefore + 1,
      'Concurrent requests sharing an idempotency key must send once',
    );

    const failedBody = JSON.stringify({
      idempotency_key: 'ORD-SBX-20261203-UNKNOWN01',
      recipient: fixture.config.testRecipientE164,
      content: 'Mock transport failure has an uncertain delivery outcome',
    });
    const sentBeforeFailure = fixture.transport.getSentMessages().length;
    fixture.transport.setFailNextSend(true);
    const failedTs = Math.floor(Date.now() / 1000).toString();
    const failedNonce = 'nonce-flow-failed-first';
    const failedResponse = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': TEST_KEY,
        'X-Signature': computeSignature(failedTs, failedNonce, failedBody, TEST_SECRET),
        'X-Timestamp': failedTs,
        'X-Nonce': failedNonce,
      },
      body: failedBody,
    });
    assert.equal(failedResponse.status, 502);
    const failedRetryTs = Math.floor(Date.now() / 1000).toString();
    const failedRetryNonce = 'nonce-flow-failed-retry';
    const failedRetry = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': TEST_KEY,
        'X-Signature': computeSignature(failedRetryTs, failedRetryNonce, failedBody, TEST_SECRET),
        'X-Timestamp': failedRetryTs,
        'X-Nonce': failedRetryNonce,
      },
      body: failedBody,
    });
    assert.equal(failedRetry.status, 409);
    assert.equal((await failedRetry.json()).error, 'DELIVERY_OUTCOME_UNKNOWN');
    assert.equal(
      fixture.transport.getSentMessages().length,
      sentBeforeFailure,
      'An uncertain first attempt must not be sent again automatically',
    );

    // 5. Query delivery status
    const getRes = await fetch(`${baseUrl}/v1/messages/${reqBody.idempotency_key}`, {
      headers: {
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
    });
    assert.equal(getRes.status, 200);
    const getData = await getRes.json();
    assert.equal(getData.status, 'ok');
    assert.equal(getData.delivery.idempotency_key, reqBody.idempotency_key);
    assert.equal(getData.delivery.attempts.length, 1);

    // 6. Test Emergency Stop File
    writeFileSync(fixture.config.emergencyStopPath, 'STOP_SALE_PILOT_STOP');
    const nonce3 = 'nonce-flow-003';
    const newReqBody = { ...reqBody, idempotency_key: 'ORD-SBX-20261129-FLOW02' };
    const rawBody3 = JSON.stringify(newReqBody);
    const sig3 = computeSignature(ts, nonce3, rawBody3, TEST_SECRET);

    const stopRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Signature': sig3,
        'X-Timestamp': ts,
        'X-Nonce': nonce3,
      },
      body: rawBody3,
    });

    assert.equal(stopRes.status, 503);
    const stopData = await stopRes.json();
    assert.equal(stopData.error, 'EMERGENCY_STOP_ACTIVE');
  } finally {
    await new Promise((r) => setTimeout(r, 40));
    await fixture.cleanup();
  }
});

test('Mock Flow - Pairing Code Authentication, Distinct Sender Verification & Collision Rejection', async () => {
  const fixture = setupTestServer(8799);
  await fixture.server.start();

  try {
    const baseUrl = `http://127.0.0.1:${fixture.config.port}`;

    // 1. Unauthenticated pairing request rejected with 401
    const unauth = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ phone: fixture.config.testSenderE164, consent_confirmed: true }),
    });
    assert.equal(unauth.status, 401);

    // 2. Reject production phone with 403
    const prodRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
      body: JSON.stringify({ phone: '6285121114667', consent_confirmed: true }),
    });
    assert.equal(prodRes.status, 403);
    const prodData = await prodRes.json();
    assert.equal(prodData.error, 'PRODUCTION_NUMBER_BLOCKED');

    // 2b. Reject revoked sender with 403
    const revokedRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
      body: JSON.stringify({ phone: REVOKED_TEST_SENDERS[0], consent_confirmed: true }),
    });
    assert.equal(revokedRes.status, 403);
    const revokedData = await revokedRes.json();
    assert.equal(revokedData.error, 'REVOKED_SENDER_BLOCKED');

    // 3. Reject identity collision (pairing phone matches test recipient) with 409
    const collRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
      body: JSON.stringify({ phone: fixture.config.testRecipientE164, consent_confirmed: true }),
    });
    assert.equal(collRes.status, 409);
    const collData = await collRes.json();
    assert.equal(collData.error, 'SENDER_RECIPIENT_COLLISION');

    // 4. Reject without explicit operator consent with 400
    const noConsentRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
      body: JSON.stringify({ phone: fixture.config.testSenderE164, consent_confirmed: false }),
    });
    assert.equal(noConsentRes.status, 400);
    const noConsentData = await noConsentRes.json();
    assert.equal(noConsentData.error, 'OPERATOR_CONSENT_REQUIRED');

    // 5. Successful pairing code request with distinct sender and explicit consent
    const okRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
      body: JSON.stringify({ phone: fixture.config.testSenderE164, consent_confirmed: true }),
    });
    assert.equal(okRes.status, 200);
    const okData = await okRes.json();
    assert.equal(okData.status, 'PAIRING_CODE_ISSUED');
    assert.ok(okData.pairing_code);
    assert.equal(okData.sender_masked, '628***1961');
  } finally {
    await new Promise((r) => setTimeout(r, 40));
    await fixture.cleanup();
  }
});
