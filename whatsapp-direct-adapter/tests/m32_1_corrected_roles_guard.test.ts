import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { BLOCKED_PRODUCTION_PHONE, loadConfig, type AdapterConfig } from '../src/config.ts';
import { BaileysTransport } from '../src/transport/baileys_transport.ts';
import { MockTransport } from '../src/transport/mock_transport.ts';
import { AdapterStore } from '../src/store.ts';
import { AdapterServer } from '../src/server.ts';

const BOT_NUMBER = '6285121114667';
const TEST_CUSTOMER_NUMBER = '6285899221961';
const TEST_SECRET = 'c1d2e3f405162738495a6b7c8d9e0f11c1d2e3f405162738495a6b7c8d9e0f11';
const TEST_KEY = 'm32-1-guard-service-auth-key-0123456789abc';
const TEST_ENC = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';

function makeBaseConfig(dir: string, overrides: Partial<AdapterConfig> = {}): AdapterConfig {
  return {
    mode: 'MOCK',
    host: '127.0.0.1',
    port: 0,
    internalApiKey: TEST_KEY,
    internalHmacSecret: TEST_SECRET,
    storagePath: join(dir, 'adapter.sqlite'),
    sessionPath: join(dir, 'session'),
    encryptionKey: TEST_ENC,
    experimentalBaileysEnabled: false,
    testSenderE164: BOT_NUMBER,
    testRecipientE164: TEST_CUSTOMER_NUMBER,
    trialRecipientAllowProduction: false,
    trialId: 'PILOT-M32-STAGE-001',
    pilotId: 'PILOT-M32-STAGE-001',
    autoReplyInbound: true,
    inboundRateLimitPerMinute: 10,
    biconnectEnv: 'test',
    emergencyStopPath: join(dir, 'pilot.stop'),
    maxRetries: 1,
    rateLimitPerMinute: 60,
    sendTimeoutMs: 5000,
    ...overrides,
  };
}

test('M32.1 guard: official BOT_NUMBER 6285121114667 is hard-blocked from Baileys pairing and live transport', () => {
  const dir = mkdtempSync(join(tmpdir(), 'm32-1-baileys-block-'));
  try {
    assert.equal(BLOCKED_PRODUCTION_PHONE, BOT_NUMBER);
    const cfg = makeBaseConfig(dir, {
      mode: 'EXPERIMENTAL_BAILEYS',
      experimentalBaileysEnabled: true,
      testSenderE164: BOT_NUMBER,
      testRecipientE164: TEST_CUSTOMER_NUMBER,
    });
    assert.throws(
      () => new BaileysTransport(cfg),
      /CRITICAL_SECURITY_BLOCK|BLOCKED/i
    );
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('M32.1 guard: loadConfig preserves BOT_NUMBER Baileys block even when TEST_CUSTOMER_NUMBER 6285899221961 is recipient', () => {
  const dir = mkdtempSync(join(tmpdir(), 'm32-1-config-'));
  try {
    assert.throws(
      () =>
        loadConfig({
          BICONNECT_ENVIRONMENT: 'test',
          BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
          BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
          BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
          BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
          BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
          BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_SECRET,
          BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
          BICONNECT_DIRECT_ADAPTER_DB_PATH: join(dir, 'adapter.sqlite'),
          BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(dir, 'session'),
        }),
      /PRODUCTION_SENDER_BLOCKED|6285121114667/i
    );
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('M32.1 MockTransport: corrected direction customer 6285899221961 -> bot 6285121114667 dispatches offline mock reply', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'm32-1-mock-'));
  const store = new AdapterStore(join(dir, 'adapter.sqlite'), TEST_ENC);
  try {
    const cfg = makeBaseConfig(dir);
    const transport = new MockTransport();
    await transport.initialize();
    const res = await transport.send({
      recipient: TEST_CUSTOMER_NUMBER,
      content: 'Halo dari bot BiConnect (simulasi MockTransport)',
      idempotency_key: 'm32-1-mock-msg-001',
    });
    assert.equal(res.initial_status, 'ACCEPTED');
    assert.ok(res.provider_id.startsWith('mock-wamid-'));
    const server = new AdapterServer(cfg, store, transport);
    assert.ok(server);
  } finally {
    store.close();
    rmSync(dir, { recursive: true, force: true });
  }
});
