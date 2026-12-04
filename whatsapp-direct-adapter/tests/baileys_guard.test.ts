import { test } from 'node:test';
import assert from 'node:assert/strict';
import { BaileysTransport } from '../src/transport/baileys_transport.ts';
import type { AdapterConfig } from '../src/config.ts';
import { loadConfig, BLOCKED_PRODUCTION_PHONE, REVOKED_TEST_SENDERS, AUTHORIZED_TRIAL_SENDER } from '../src/config.ts';

const BASE_CONFIG: AdapterConfig = {
  mode: 'EXPERIMENTAL_BAILEYS',
  host: '127.0.0.1',
  port: 8788,
  internalApiKey: 'test-direct-adapter-key-secret-12345',
  internalHmacSecret: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
  storagePath: ':memory:',
  encryptionKey: 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210',
  experimentalBaileysEnabled: false,
  testSenderE164: AUTHORIZED_TRIAL_SENDER,
  testRecipientE164: '628111222333',
  trialRecipientAllowProduction: false,
  sessionPath: '.private/test_session',
  trialId: 'TRIAL-M30-4-001',
  biconnectEnv: 'test',
  emergencyStopPath: 'stop.file',
  maxRetries: 2,
  rateLimitPerMinute: 60,
};

test('Baileys Guard - Fails closed when experimental flag is false', () => {
  assert.throws(
    () => new BaileysTransport(BASE_CONFIG),
    /EXPERIMENTAL_BAILEYS_DISABLED/
  );
});

test('Baileys Guard - Strictly forbids production number as sender or recipient', () => {
  assert.throws(
    () =>
      new BaileysTransport({
        ...BASE_CONFIG,
        experimentalBaileysEnabled: true,
        testSenderE164: BLOCKED_PRODUCTION_PHONE,
      }),
    /PRODUCTION_NUMBER_BLOCKED/
  );

  assert.throws(
    () =>
      new BaileysTransport({
        ...BASE_CONFIG,
        experimentalBaileysEnabled: true,
        testRecipientE164: BLOCKED_PRODUCTION_PHONE,
      }),
    /PRODUCTION_NUMBER_BLOCKED/
  );
});

test('Baileys Guard - Enforces single allowlisted test recipient', async () => {
  const transport = new BaileysTransport({
    ...BASE_CONFIG,
    experimentalBaileysEnabled: true,
  });

  await assert.rejects(
    async () =>
      transport.send({
        idempotency_key: 'KEY-001',
        recipient: '628999000111', // Not the approved test recipient
        content: 'Halo',
      }),
    /UNAUTHORIZED_RECIPIENT_BLOCKED/
  );
});

test('Baileys Guard - Blocks sends when socket is not connected', async () => {
  const transport = new BaileysTransport({
    ...BASE_CONFIG,
    experimentalBaileysEnabled: true,
  });

  await assert.rejects(
    async () =>
      transport.send({
        idempotency_key: 'KEY-002',
        recipient: BASE_CONFIG.testRecipientE164,
        content: 'Halo',
      }),
    /SOCKET_NOT_CONNECTED/
  );
});

test('Baileys Guard - Rejects identical sender and recipient identities', () => {
  assert.throws(
    () =>
      new BaileysTransport({
        ...BASE_CONFIG,
        experimentalBaileysEnabled: true,
        testSenderE164: AUTHORIZED_TRIAL_SENDER,
        testRecipientE164: AUTHORIZED_TRIAL_SENDER,
      }),
    /SENDER_RECIPIENT_COLLISION/
  );
});

test('Baileys Guard - Rejects pairing phone matching recipient or production number', async () => {
  const transport = new BaileysTransport({
    ...BASE_CONFIG,
    experimentalBaileysEnabled: true,
  });

  // Cannot pair with recipient number
  await assert.rejects(
    async () => transport.startPairing(true, true, BASE_CONFIG.testRecipientE164),
    /SENDER_RECIPIENT_COLLISION/
  );

  // Cannot pair with production number
  await assert.rejects(
    async () => transport.startPairing(true, true, BLOCKED_PRODUCTION_PHONE),
    /PRODUCTION_NUMBER_BLOCKED/
  );
});

test('Baileys Guard - Rejects revoked sender (62895618314660) on creation and pairing', async () => {
  const revokedPhone = REVOKED_TEST_SENDERS[0];

  // Rejects on transport creation
  assert.throws(
    () =>
      new BaileysTransport({
        ...BASE_CONFIG,
        experimentalBaileysEnabled: true,
        testSenderE164: revokedPhone,
      }),
    /REVOKED_SENDER_BLOCKED/
  );

  // Rejects on pairing attempt
  const transport = new BaileysTransport({
    ...BASE_CONFIG,
    experimentalBaileysEnabled: true,
    testSenderE164: AUTHORIZED_TRIAL_SENDER,
  });
  await assert.rejects(
    async () => transport.startPairing(true, true, revokedPhone),
    /REVOKED_SENDER_BLOCKED/
  );

  // Rejects arbitrary unauthorized sender on pairing
  await assert.rejects(
    async () => transport.startPairing(true, true, '6281234567890'),
    /UNAUTHORIZED_SENDER_BLOCKED/
  );
});

test('Baileys Guard - loadConfig rejects revoked sender in environment', () => {
  assert.throws(
    () =>
      loadConfig({
        BICONNECT_DIRECT_ADAPTER_TEST_SENDER: '62895618314660',
      } as NodeJS.ProcessEnv),
    /CONFIG_ERROR: REVOKED_SENDER_BLOCKED/
  );
});

test('Baileys Guard - Allows production number as recipient ONLY with trialRecipientAllowProduction=true', () => {
  // Disallowed without trial flag
  assert.throws(
    () =>
      new BaileysTransport({
        ...BASE_CONFIG,
        experimentalBaileysEnabled: true,
        testSenderE164: AUTHORIZED_TRIAL_SENDER,
        testRecipientE164: BLOCKED_PRODUCTION_PHONE,
        trialRecipientAllowProduction: false,
      }),
    /PRODUCTION_NUMBER_BLOCKED/
  );

  // Allowed with trial flag
  const transport = new BaileysTransport({
    ...BASE_CONFIG,
    experimentalBaileysEnabled: true,
    testSenderE164: AUTHORIZED_TRIAL_SENDER,
    testRecipientE164: BLOCKED_PRODUCTION_PHONE,
    trialRecipientAllowProduction: true,
  });
  assert.ok(transport);

  // Even with trial flag, sender matches production number MUST STILL FAIL
  assert.throws(
    () =>
      new BaileysTransport({
        ...BASE_CONFIG,
        experimentalBaileysEnabled: true,
        testSenderE164: BLOCKED_PRODUCTION_PHONE,
        testRecipientE164: AUTHORIZED_TRIAL_SENDER,
        trialRecipientAllowProduction: true,
      }),
    /PRODUCTION_NUMBER_BLOCKED/
  );
});

test('Baileys Guard - Pairing requires explicit operator consent', async () => {
  const transport = new BaileysTransport({
    ...BASE_CONFIG,
    experimentalBaileysEnabled: true,
  });

  await assert.rejects(
    async () => transport.startPairing(false), // consentConfirmed = false
    /OPERATOR_CONSENT_REQUIRED/
  );
});
