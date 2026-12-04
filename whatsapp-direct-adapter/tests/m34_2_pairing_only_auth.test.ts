import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, rmSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { loadConfig } from '../src/config.ts';
import { AdapterStore } from '../src/store.ts';
import { AdapterServer } from '../src/server.ts';
import { BaileysTransport } from '../src/transport/baileys_transport.ts';
import { computeSignature } from '../src/security.ts';

const TEST_ENC = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const TEST_KEY = 'abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789';
const TEST_HMAC = 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210';
const BOT_NUMBER = '6285121114667';
const TEST_CUSTOMER_NUMBER = '6285899221961';

test('M34.2: Scoped PAIRING_ONLY_QR authorization permits QR session for 6285121114667 while preserving emergency stop outbound block & auto-closing on open', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m34-2-pairing-'));
  const dbPath = join(dir, 'adapter.sqlite');
  const stopFile = join(dir, 'pilot.stop');
  writeFileSync(stopFile, 'M30_4_TRIAL_COMPLETED\n', 'utf8');

  const cfg = loadConfig({
    BICONNECT_ENVIRONMENT: 'staging',
    BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
    BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
    WHATSAPP_PROVIDER: 'baileys',
    BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'true',
    BICONNECT_DIRECT_ADAPTER_PORT: '18834',
    BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_HMAC,
    BICONNECT_DIRECT_ADAPTER_DB_PATH: dbPath,
    BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(dir, 'session'),
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
    BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
    BICONNECT_API_CO_ID_PILOT_STOP_FILE: stopFile,
  });

  const store = new AdapterStore(dbPath, TEST_ENC);
  const transport = new BaileysTransport(cfg);

  let pairingAttempt = 0;
  transport.startPairing = async () => {
    pairingAttempt += 1;
    await transport.handleConnectionUpdate({ qr: `mock-qr-${pairingAttempt}` }, undefined);
    return { qr: `mock-qr-${pairingAttempt}` };
  };

  const server = new AdapterServer(cfg, store, transport);
  await server.start();
  const addr = (server as unknown as { server: { address: () => { port: number } } }).server.address();
  const baseUrl = `http://127.0.0.1:${addr.port}`;

  try {
    // 1. Emergency stop file active & no PAIRING_ONLY_QR grant -> blocked with 503
    const deniedPair = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: BOT_NUMBER, consent_confirmed: true, use_qr: true }),
    });
    assert.equal(deniedPair.status, 503);

    // 2. Non-bot target cannot receive PAIRING_ONLY_QR grant
    const badGrant = await fetch(`${baseUrl}/v1/auth/pairing-authorization`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: TEST_CUSTOMER_NUMBER, consent_confirmed: true, use_qr: true, ttl_seconds: 120 }),
    });
    assert.equal(badGrant.status, 403);

    // 3. Grant scoped PAIRING_ONLY_QR for 6285121114667
    const okGrant = await fetch(`${baseUrl}/v1/auth/pairing-authorization`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: BOT_NUMBER, consent_confirmed: true, use_qr: true, ttl_seconds: 120, operator_reference: 'M34.2_UNIT' }),
    });
    assert.equal(okGrant.status, 201);
    const grantBody = (await okGrant.json()) as { mode: string; outbound_blocked: boolean; emergency_stop_active: boolean };
    assert.equal(grantBody.mode, 'PAIRING_ONLY_QR');
    assert.equal(grantBody.outbound_blocked, true);
    assert.equal(grantBody.emergency_stop_active, true);

    // 4. Pairing with use_qr=true succeeds while stop file remains untouched on disk
    const okPair = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: BOT_NUMBER, consent_confirmed: true, use_qr: true }),
    });
    assert.equal(okPair.status, 200);
    const pairJson = (await okPair.json()) as { status: string; qr: string };
    assert.equal(pairJson.status, 'QR_PAIRING_ISSUED');
    assert.equal(pairJson.qr, 'mock-qr-1');
    assert.equal(readFileSync(stopFile, 'utf8'), 'M30_4_TRIAL_COMPLETED\n');

    // 5. Outbound dispatch MUST STILL BE BLOCKED by emergency stop (503) even while pairing auth is active
    const outboundBody = JSON.stringify({
      idempotency_key: 'm34-2-blocked-outbound-001',
      recipient: TEST_CUSTOMER_NUMBER,
      content: 'Should remain blocked',
    });
    const ts = Math.floor(Date.now() / 1000).toString();
    const nonce = 'nonce-m34-2-001';
    const sig = computeSignature(ts, nonce, outboundBody, TEST_HMAC);
    const outRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Timestamp': ts,
        'X-Nonce': nonce,
        'X-Signature': sig,
      },
      body: outboundBody,
    });
    assert.equal(outRes.status, 503);
    const outJson = (await outRes.json()) as { error: string };
    assert.equal(outJson.error, 'EMERGENCY_STOP_ACTIVE');

    // 6. Auto-closes PAIRING_ONLY_QR authorization immediately when connection opens for 6285121114667
    await transport.handleConnectionUpdate({ connection: 'open' }, `${BOT_NUMBER}:5@s.whatsapp.net`);
    assert.equal(store.getActivePairingOnlyAuthorization(BOT_NUMBER), null);

    // 7. Health reflects authenticated_phone_masked & pairing_only_auth_active=false while emergency_stop_active=true
    const healthRes = await fetch(`${baseUrl}/health`);
    const healthJson = (await healthRes.json()) as {
      transport_status: string;
      pairing_only_auth_active: boolean;
      emergency_stop_active: boolean;
    };
    assert.equal(healthJson.transport_status, 'CONNECTED');
    assert.equal(healthJson.pairing_only_auth_active, false);
    assert.equal(healthJson.emergency_stop_active, true);

    // 8. Expired pairing authorization automatically reverts pairing-code to 503
    store.db.prepare(`
      INSERT INTO pairing_authorizations (auth_id, target_phone, mode, status, expires_at, operator_reference, created_at, closed_at)
      VALUES ('PAIR-ONLY-EXPIRED', ?, 'PAIRING_ONLY_QR', 'ACTIVE', '2020-01-01T00:00:00.000Z', 'expired', '2020-01-01T00:00:00.000Z', NULL)
    `).run(BOT_NUMBER);
    const expPair = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ phone: BOT_NUMBER, consent_confirmed: true, use_qr: true }),
    });
    assert.equal(expPair.status, 503);
  } finally {
    await server.stop();
    store.close();
    rmSync(dir, { recursive: true, force: true });
  }
});
