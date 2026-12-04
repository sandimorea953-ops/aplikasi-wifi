import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { loadConfig } from '../src/config.ts';
import { AdapterServer } from '../src/server.ts';
import { AdapterStore } from '../src/store.ts';
import { BaileysTransport } from '../src/transport/baileys_transport.ts';
import { computeSignature } from '../src/security.ts';

const BOT_NUMBER = '6285121114667';
const TEST_CUSTOMER_NUMBER = '6285899221961';
const TEST_SECRET = 'c1d2e3f405162738495a6b7c8d9e0f11c1d2e3f405162738495a6b7c8d9e0f11';
const TEST_KEY = 'm34-1-service-auth-key-0123456789abcdef0123';
const TEST_ENC = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';

test('M34.1 Config: WHATSAPP_PROVIDER=baileys validates strict safety keys and rejects incomplete setup', () => {
  assert.throws(
    () =>
      loadConfig({
        BICONNECT_ENVIRONMENT: 'staging',
        WHATSAPP_PROVIDER: 'baileys',
        BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
        BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
        BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
      }),
    /WHATSAPP_PROVIDER=baileys/
  );

  const m341ProfilePath = resolve('..', '.private', 'whatsapp-direct-adapter', 'm34_1_adapter.env');
  if (existsSync(m341ProfilePath)) {
    const parsed: Record<string, string> = {};
    for (const line of readFileSync(m341ProfilePath, 'utf8').split('\n')) {
      const t = line.trim();
      if (t && !t.startsWith('#')) {
        const idx = t.indexOf('=');
        if (idx !== -1) parsed[t.slice(0, idx).trim()] = t.slice(idx + 1).trim();
      }
    }
    const cfg = loadConfig(parsed as unknown as NodeJS.ProcessEnv);
    assert.equal(cfg.testSenderE164, BOT_NUMBER);
    assert.equal(cfg.testRecipientE164, TEST_CUSTOMER_NUMBER);
    assert.equal(cfg.baileysBotCatalogAutoInit, true);
    assert.equal(cfg.whatsappProvider, 'baileys');
    assert.equal(cfg.biconnectEnv, 'staging');
  }
});

test('M34.1 Pairing State Machine & Pilot Budget Lock (PILOT-M34-1-CATALOG-001)', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'm34-1-sm-'));
  const stopFile = join(dir, 'pilot.stop');
  writeFileSync(stopFile, 'M30_4_TRIAL_COMPLETED', 'utf8');
  const dbPath = join(dir, 'adapter.sqlite');
  const cfg = loadConfig({
    BICONNECT_ENVIRONMENT: 'staging',
    WHATSAPP_PROVIDER: 'baileys',
    BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
    BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
    BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'true',
    BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
    BICONNECT_DIRECT_ADAPTER_PORT: '18791',
    BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
    BICONNECT_DIRECT_ADAPTER_DB_PATH: dbPath,
    BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(dir, 'session'),
    BICONNECT_API_CO_ID_PILOT_STOP_FILE: stopFile,
    BICONNECT_M32_PILOT_ID: 'PILOT-M34-1-CATALOG-001',
  });

  const store = new AdapterStore(dbPath, TEST_ENC);
  const transport = new BaileysTransport(cfg);

  // Override startPairing in-memory for offline QR state-machine test without network I/O
  transport.startPairing = async () => {
    await transport.handleConnectionUpdate({ qr: 'mock-qr-payload-never-logged' }, undefined);
    return { qr: 'mock-qr-payload-never-logged' };
  };

  const server = new AdapterServer(cfg, store, transport);
  await server.start();
  const addr = (server as unknown as { server: { address: () => { port: number } } }).server.address();
  const baseUrl = `http://127.0.0.1:${addr.port}`;

  try {
    // 1. Emergency stop active -> pairing fails closed with 503
    const stopPairRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
      body: JSON.stringify({ phone: BOT_NUMBER, consent_confirmed: true, use_qr: true }),
    });
    assert.equal(stopPairRes.status, 503);

    // 2. When operator removes temp stop file for QR session -> QR_PAIRING_ISSUED
    rmSync(stopFile);
    const qrRes = await fetch(`${baseUrl}/v1/auth/pairing-code`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Service-Auth': `Bearer ${TEST_KEY}`,
      },
      body: JSON.stringify({ phone: BOT_NUMBER, consent_confirmed: true, use_qr: true }),
    });
    assert.equal(qrRes.status, 200);
    const qrBody = (await qrRes.json()) as { status: string };
    assert.equal(qrBody.status, 'QR_PAIRING_ISSUED');
    assert.equal(transport.status, 'PAIRING_REQUIRED');

    // 3. Atomic PILOT-M34-1-CATALOG-001 2-reply budget enforcement & historical M30.4 rejection
    assert.throws(
      () =>
        store.upsertPilotAuthorization({
          pilot_id: 'TRIAL-M30-4-001',
          approved_sender: BOT_NUMBER,
          approved_recipient: TEST_CUSTOMER_NUMBER,
          sender_ownership_confirmed: true,
          recipient_consent_confirmed: true,
          inbound_replies_authorized: true,
          permitted_actions: ['bot_reply'],
          max_outbound_messages: 2,
          transport_mode: 'EXPERIMENTAL_BAILEYS',
          expires_at: new Date(Date.now() + 600_000).toISOString(),
        }),
      /INVALID_PILOT_ID/
    );

    store.upsertPilotAuthorization({
      pilot_id: 'PILOT-M34-1-CATALOG-001',
      approved_sender: BOT_NUMBER,
      approved_recipient: TEST_CUSTOMER_NUMBER,
      sender_ownership_confirmed: true,
      recipient_consent_confirmed: true,
      inbound_replies_authorized: true,
      permitted_actions: ['bot_reply'],
      max_outbound_messages: 2,
      transport_mode: 'EXPERIMENTAL_BAILEYS',
      expires_at: new Date(Date.now() + 600_000).toISOString(),
    });
    const r1 = store.reservePilotOutboundBudget('PILOT-M34-1-CATALOG-001', BOT_NUMBER, TEST_CUSTOMER_NUMBER, 'bot_reply');
    const r2 = store.reservePilotOutboundBudget('PILOT-M34-1-CATALOG-001', BOT_NUMBER, TEST_CUSTOMER_NUMBER, 'bot_reply');
    const r3 = store.reservePilotOutboundBudget('PILOT-M34-1-CATALOG-001', BOT_NUMBER, TEST_CUSTOMER_NUMBER, 'bot_reply');
    assert.equal(r1.allowed, true);
    assert.equal(r2.allowed, true);
    assert.equal(r3.allowed, false);
    assert.equal(r3.reason, 'PILOT_NOT_ACTIVE_EXHAUSTED');

    // Re-check signed health signature utility still required
    const sig = computeSignature('1', 'nonce-1234', '{}', TEST_SECRET);
    assert.equal(sig.length, 64);
  } finally {
    await server.stop();
    rmSync(dir, { recursive: true, force: true });
  }
});
