import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, rmSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { loadConfig } from '../src/config.ts';
import { AdapterStore } from '../src/store.ts';
import { AdapterServer } from '../src/server.ts';
import { MockTransport } from '../src/transport/mock_transport.ts';
import { computeSignature } from '../src/security.ts';

const TEST_ENC = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const TEST_KEY = 'abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789';
const TEST_HMAC = 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210';
const BOT_NUMBER = '6285121114667';
const TEST_CUSTOMER_NUMBER = '6285899221961';

test('M34.4 safety regression: emergency stop blocks all inbound-triggered replies despite scoped pilot authorization', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m34-4-pilot-'));
  const dbPath = join(dir, 'adapter.sqlite');
  const stopFile = join(dir, 'pilot.stop');
  writeFileSync(stopFile, 'M30_4_TRIAL_COMPLETED\n', 'utf8');

  const cfg = loadConfig({
    BICONNECT_ENVIRONMENT: 'staging',
    BICONNECT_DIRECT_ADAPTER_MODE: 'MOCK',
    BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'true',
    BICONNECT_DIRECT_ADAPTER_PORT: '18837',
    BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_HMAC,
    BICONNECT_DIRECT_ADAPTER_DB_PATH: dbPath,
    BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(dir, 'session'),
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
    BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
    BICONNECT_API_CO_ID_PILOT_STOP_FILE: stopFile,
    BICONNECT_M32_PILOT_ID: 'PILOT-M34-1-CATALOG-001',
    BICONNECT_DIRECT_ADAPTER_AUTO_REPLY_INBOUND: 'false',
  });

  const store = new AdapterStore(dbPath, TEST_ENC);
  const transport = new MockTransport();
  transport.status = 'CONNECTED';
  transport.authenticatedPhone = BOT_NUMBER;
  const server = new AdapterServer(cfg, store, transport);

  server.setInboundForwarder(async (ev) => {
    const txt = String(ev.text || '').trim().toLowerCase();
    if (txt === 'halo') return { reply_phase: 'BAILEYS_CATALOG_REPLY', reply_text: 'Welcome to BiConnect.\n\nMenu:\n1. Lihat Paket WiFi' };
    if (txt === 'katalog') return { reply_phase: 'BAILEYS_CATALOG_REPLY', reply_text: '*Katalog Resmi 10 Paket WiFi BiConnect* BOT_30HARI_150GB_1HP Rp35.000' };
    return { reply_phase: 'PILOT_COMMAND_BLOCKED' };
  });

  await server.start();
  transport.status = 'CONNECTED';
  transport.authenticatedPhone = BOT_NUMBER;
  const baseUrl = `http://127.0.0.1:${cfg.port}`;

  try {
    // 1. Before activation: inbound blocked by emergency stop
    await transport.simulateInbound(TEST_CUSTOMER_NUMBER, 'Halo', 'wamid-pre-1');
    assert.equal(transport.getSentMessages().length, 0);

    // 2. Reject invalid pilot ID, historical reference, >2 replies, >10 min, invalid commands
    assert.equal((await fetch(`${baseUrl}/v1/pilot/activate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ pilot_id: 'TRIAL-M30-4-001', approval_reference: 'OP-1', max_outbound_messages: 2, duration_minutes: 10 }),
    })).status, 403);
    assert.equal((await fetch(`${baseUrl}/v1/pilot/activate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ pilot_id: 'PILOT-M34-1-CATALOG-001', approval_reference: 'OP-1', max_outbound_messages: 3, duration_minutes: 10 }),
    })).status, 400);
    assert.equal((await fetch(`${baseUrl}/v1/pilot/activate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({ pilot_id: 'PILOT-M34-1-CATALOG-001', approval_reference: 'OP-1', max_outbound_messages: 2, duration_minutes: 10, permitted_commands: ['halo', 'beli'] }),
    })).status, 400);

    // 3. Activate PILOT-M34-1-CATALOG-001 cleanly while stop file remains untouched
    const actRes = await fetch(`${baseUrl}/v1/pilot/activate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      body: JSON.stringify({
        pilot_id: 'PILOT-M34-1-CATALOG-001',
        approval_reference: 'M34-4-OPERATOR-APPROVED',
        max_outbound_messages: 2,
        duration_minutes: 10,
        permitted_commands: ['Halo', 'Katalog'],
      }),
    });
    assert.equal(actRes.status, 200);
    assert.equal(readFileSync(stopFile, 'utf8'), 'M30_4_TRIAL_COMPLETED\n');

    // 4. Standalone POST /v1/messages/outbound MUST STILL FAIL with 503 EMERGENCY_STOP_ACTIVE
    const outBody = JSON.stringify({ idempotency_key: 'unsolicited-001', recipient: TEST_CUSTOMER_NUMBER, content: 'Unsolicited' });
    const ts = Math.floor(Date.now() / 1000).toString();
    const sig = computeSignature(ts, 'n-unsol-1', outBody, TEST_HMAC);
    const outRes = await fetch(`${baseUrl}/v1/messages/outbound`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
        'X-Timestamp': ts,
        'X-Nonce': 'n-unsol-1',
        'X-Signature': sig,
      },
      body: outBody,
    });
    assert.equal(outRes.status, 503);

    // 5. Out-of-scope command (Beli) and wrong customer are blocked with 0 outbound sends
    await transport.simulateInbound('6281234567890', 'Halo', 'wamid-wrong-cust');
    await transport.simulateInbound(TEST_CUSTOMER_NUMBER, 'Beli', 'wamid-beli');
    assert.equal(transport.getSentMessages().length, 0);

    // 6. Emergency stop remains authoritative after pilot activation.
    await transport.simulateInbound(TEST_CUSTOMER_NUMBER, 'Halo', 'wamid-halo');
    await transport.simulateInbound(TEST_CUSTOMER_NUMBER, 'Katalog', 'wamid-kat');
    assert.equal(transport.getSentMessages().length, 0);

    const authAfterTwo = store.getPilotAuthorization('PILOT-M34-1-CATALOG-001');
    assert.equal(authAfterTwo?.status, 'APPROVED');
    assert.equal(authAfterTwo?.consumed_outbound_messages, 0);

    // 7. Further inbound events remain blocked without consuming the pilot budget.
    await transport.simulateInbound(TEST_CUSTOMER_NUMBER, 'Halo', 'wamid-halo-3');
    assert.equal(transport.getSentMessages().length, 0);

    // 8. Immediate revocation works on a fresh pilot ID check in separate store
    const dir2 = mkdtempSync(join(tmpdir(), 'biconnect-m34-4-rev-'));
    try {
      const store2 = new AdapterStore(join(dir2, 'adapter.sqlite'), TEST_ENC);
      const t2 = new MockTransport();
      const s2 = new AdapterServer({ ...cfg, port: 18838, storagePath: join(dir2, 'adapter.sqlite'), emergencyStopPath: stopFile }, store2, t2);
      s2.setInboundForwarder(async () => ({ reply_phase: 'BAILEYS_CATALOG_REPLY', reply_text: 'Welcome to BiConnect.' }));
      await s2.start();
      t2.status = 'CONNECTED';
      t2.authenticatedPhone = BOT_NUMBER;
      const revAct = await fetch('http://127.0.0.1:18838/v1/pilot/activate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
        body: JSON.stringify({ pilot_id: 'PILOT-M34-1-CATALOG-001', approval_reference: 'M34-4-REV', max_outbound_messages: 2, duration_minutes: 10 }),
      });
      assert.equal(revAct.status, 200);
      const revRes = await fetch('http://127.0.0.1:18838/v1/pilot/revoke', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Service-Auth': `Bearer ${TEST_KEY}` },
        body: JSON.stringify({ pilot_id: 'PILOT-M34-1-CATALOG-001', reason: 'EMERGENCY_TEST_REVOKE' }),
      });
      assert.equal(revRes.status, 200);
      await t2.simulateInbound(TEST_CUSTOMER_NUMBER, 'Halo', 'wamid-after-revoke');
      assert.equal(t2.getSentMessages().length, 0);
      await s2.stop();
      store2.close();
    } finally {
      rmSync(dir2, { recursive: true, force: true });
    }
  } finally {
    await server.stop();
    store.close();
    rmSync(dir, { recursive: true, force: true });
  }
});
