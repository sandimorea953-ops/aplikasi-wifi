import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { BLOCKED_PRODUCTION_PHONE, loadConfig, type AdapterConfig } from '../src/config.ts';
import { BaileysTransport } from '../src/transport/baileys_transport.ts';

const BOT_NUMBER = '6285121114667';
const TEST_CUSTOMER_NUMBER = '6285899221961';
const TEST_SECRET = 'c1d2e3f405162738495a6b7c8d9e0f11c1d2e3f405162738495a6b7c8d9e0f11';
const TEST_KEY = 'm34-node-service-auth-key-0123456789abcdef';
const TEST_ENC = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';

function makeM34Config(dir: string, overrides: Partial<AdapterConfig> = {}): AdapterConfig {
  return {
    mode: 'EXPERIMENTAL_BAILEYS',
    host: '127.0.0.1',
    port: 0,
    internalApiKey: TEST_KEY,
    internalHmacSecret: TEST_SECRET,
    storagePath: join(dir, 'adapter.sqlite'),
    sessionPath: join(dir, 'session'),
    encryptionKey: TEST_ENC,
    experimentalBaileysEnabled: true,
    baileysBotCatalogAutoInit: true,
    testSenderE164: BOT_NUMBER,
    testRecipientE164: TEST_CUSTOMER_NUMBER,
    trialRecipientAllowProduction: false,
    trialId: 'M34-BOT-CATALOG-001',
    biconnectEnv: 'test',
    emergencyStopPath: join(dir, 'pilot.stop'),
    maxRetries: 1,
    rateLimitPerMinute: 60,
    ...overrides,
  };
}

test('M34 Extension: Opt-in baileysBotCatalogAutoInit authorizes BOT_NUMBER in non-prod while keeping production blocked', () => {
  const dir = mkdtempSync(join(tmpdir(), 'm34-cfg-'));
  try {
    const cfg = loadConfig({
      BICONNECT_ENVIRONMENT: 'staging',
      BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
      BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
      BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'true',
      BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
      BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
      BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
      BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
      BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
      BICONNECT_DIRECT_ADAPTER_DB_PATH: join(dir, 'adapter.sqlite'),
      BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(dir, 'session'),
    });
    assert.equal(cfg.testSenderE164, BLOCKED_PRODUCTION_PHONE);
    assert.equal(cfg.baileysBotCatalogAutoInit, true);

    // Production environment must STILL reject Baileys regardless of M34 flag
    assert.throws(
      () =>
        loadConfig({
          BICONNECT_ENVIRONMENT: 'production',
          BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
          BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
          BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'true',
          BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
          BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
          BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
          BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
          BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
          BICONNECT_DIRECT_ADAPTER_DB_PATH: join(dir, 'adapter.sqlite'),
          BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(dir, 'session'),
        }),
      /EXPERIMENTAL_BAILEYS_FORBIDDEN_IN_PRODUCTION/
    );
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('M34 Extension: Baileys connection.update verifies exact 6285121114667 and stops immediately on wrong number', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'm34-baileys-'));
  try {
    const events: Array<{ connection: string; authenticatedPhone?: string; sessionValid: boolean }> = [];
    const transport = new BaileysTransport(makeM34Config(dir));
    transport.onConnectionUpdate(async (ev) => {
      events.push(ev);
    });

    // 1. Correct bot number -> CONNECTED & triggers post-pairing callback
    await transport.handleConnectionUpdate({ connection: 'open' }, '6285121114667:12@s.whatsapp.net');
    assert.equal(transport.status, 'CONNECTED');
    assert.equal(events.length, 1);
    assert.equal(events[0].connection, 'open');
    assert.equal(events[0].authenticatedPhone, '6285121114667');
    assert.equal(events[0].sessionValid, true);

    // 2. Wrong paired number -> rejects immediately, shuts down transport, emits invalid session
    const wrongEvents: Array<{ connection: string; authenticatedPhone?: string; sessionValid: boolean }> = [];
    const tWrong = new BaileysTransport(makeM34Config(dir));
    tWrong.onConnectionUpdate(async (ev) => {
      wrongEvents.push(ev);
    });
    await assert.rejects(
      async () => tWrong.handleConnectionUpdate({ connection: 'open' }, '6285899221961:1@s.whatsapp.net'),
      /UNAUTHORIZED_SENDER_IDENTITY/
    );
    assert.equal(wrongEvents.length, 1);
    assert.equal(wrongEvents[0].connection, 'rejected_wrong_number');
    assert.equal(wrongEvents[0].sessionValid, false);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
