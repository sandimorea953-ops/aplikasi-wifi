import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { AdapterServer } from '../src/server.ts';
import { AdapterStore } from '../src/store.ts';
import { MockTransport } from '../src/transport/mock_transport.ts';
import {
  BaileysTransport,
  extractBaileysInboundContent,
  normalizeWhatsAppJid,
} from '../src/transport/baileys_transport.ts';
import { computeSignature, verifySignature } from '../src/security.ts';
import { AUTHORIZED_TRIAL_SENDER, REVOKED_TEST_SENDERS, type AdapterConfig } from '../src/config.ts';
import type { TransportSendResult } from '../src/transport/interface.ts';

const TEST_SECRET = 'b1c2d3e4f5061728394a5b6c7d8e9f00b1c2d3e4f5061728394a5b6c7d8e9f00';
const TEST_KEY = 'm32-strong-test-service-auth-key-0123456789';
const TEST_ENC = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const TEST_CUSTOMER = '6281234567890';

function makeConfig(dir: string, port: number, overrides: Partial<AdapterConfig> = {}): AdapterConfig {
  return {
    mode: 'MOCK',
    host: '127.0.0.1',
    port,
    internalApiKey: TEST_KEY,
    internalHmacSecret: TEST_SECRET,
    storagePath: join(dir, 'adapter.sqlite'),
    sessionPath: join(dir, 'session'),
    encryptionKey: TEST_ENC,
    experimentalBaileysEnabled: false,
    testSenderE164: AUTHORIZED_TRIAL_SENDER,
    testRecipientE164: TEST_CUSTOMER,
    trialRecipientAllowProduction: false,
    trialId: 'TRIAL-M30-4-001',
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

function authHeaders(bodyStr: string, nonce: string) {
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

test('M32 Phase D - JID normalization and Baileys inbound payload extractor', () => {
  assert.equal(normalizeWhatsAppJid('6281234567890@s.whatsapp.net'), '6281234567890');
  assert.equal(normalizeWhatsAppJid('6281234567890:12@s.whatsapp.net'), '6281234567890');
  assert.equal(normalizeWhatsAppJid('1122334455@lid', '6281234567890@s.whatsapp.net'), '6281234567890');
  assert.equal(normalizeWhatsAppJid('081234567890@s.whatsapp.net'), '6281234567890');

  assert.deepEqual(extractBaileysInboundContent({ conversation: 'Halo' }), {
    text: 'Halo',
    messageType: 'text',
  });
  assert.deepEqual(
    extractBaileysInboundContent({ extendedTextMessage: { text: 'BOT_1HARI_5GB' } }),
    { text: 'BOT_1HARI_5GB', messageType: 'text' }
  );
  assert.deepEqual(
    extractBaileysInboundContent({
      ephemeralMessage: {
        message: {
          listResponseMessage: {
            title: '5 GB / 1 Hari',
            singleSelectReply: { selectedRowId: 'pkg_bot_1hari_5gb' },
          },
        },
      },
    }),
    { text: '5 GB / 1 Hari', selectedId: 'pkg_bot_1hari_5gb', messageType: 'interactive_reply' }
  );
  const img = extractBaileysInboundContent({ imageMessage: { mimetype: 'image/jpeg' } });
  assert.equal(img.messageType, 'unsupported_media');
  assert.equal(img.mediaType, 'imageMessage');
});

test('M32 Phase D - BaileysTransport.handleMessagesUpsert rejects echo, group, broadcast, history sync & passes DM', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m32-baileys-upsert-'));
  try {
    const cfg = makeConfig(dir, 8821, { mode: 'EXPERIMENTAL_BAILEYS', experimentalBaileysEnabled: true });
    const transport = new BaileysTransport(cfg);
    const captured: unknown[] = [];
    transport.onIncoming(async (ev) => {
      captured.push(ev);
    });

    // History sync ('append') must be ignored
    assert.equal(
      await transport.handleMessagesUpsert({
        type: 'append',
        messages: [{ key: { id: 'hist-1', fromMe: false, remoteJid: `${TEST_CUSTOMER}@s.whatsapp.net` }, message: { conversation: 'Old' } }],
      }),
      0
    );

    // Notify batch with echo, group, broadcast, valid DM, and image
    const forwarded = await transport.handleMessagesUpsert({
      type: 'notify',
      messages: [
        { key: { id: 'echo-1', fromMe: true, remoteJid: `${TEST_CUSTOMER}@s.whatsapp.net` }, message: { conversation: 'Echo' } },
        { key: { id: 'grp-1', fromMe: false, remoteJid: '120363000@g.us' }, message: { conversation: 'Group' } },
        { key: { id: 'stat-1', fromMe: false, remoteJid: 'status@broadcast' }, message: { conversation: 'Status' } },
        { key: { id: 'dm-text-1', fromMe: false, remoteJid: `${TEST_CUSTOMER}:4@s.whatsapp.net` }, message: { conversation: 'Paket' }, messageTimestamp: 1733100000 },
        { key: { id: 'dm-img-1', fromMe: false, remoteJid: `${TEST_CUSTOMER}@s.whatsapp.net` }, message: { imageMessage: { url: 'https://example.invalid' } } },
      ],
    });
    assert.equal(forwarded, 2);
    assert.equal(captured.length, 2);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('M32 Phase D+G - Inbound bridge dedup, allowlist, media fail-closed, shared pilot budget & timeout lock', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m32-bridge-'));
  const webhookPort = 8822;
  const adapterPort = 8823;
  const forwardedToBackend: Array<Record<string, unknown>> = [];

  // Mock loopback FastAPI webhook server
  const backendMock = createServer(async (req: IncomingMessage, res: ServerResponse) => {
    const chunks: Buffer[] = [];
    for await (const c of req) chunks.push(Buffer.from(c));
    const raw = Buffer.concat(chunks).toString('utf8');
    const sigCheck = verifySignature(
      req.headers['x-signature'] as string,
      req.headers['x-timestamp'] as string,
      req.headers['x-nonce'] as string,
      raw,
      TEST_SECRET
    );
    assert.equal(sigCheck.valid, true);
    const body = JSON.parse(raw) as { message_id: string; text: string };
    forwardedToBackend.push(body);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(
      JSON.stringify({
        reply_phase: 'PACKAGES_REPLY',
        reply_text: `Balasan simulasi untuk: ${body.text}`,
      })
    );
  });

  await new Promise<void>((r) => backendMock.listen(webhookPort, '127.0.0.1', () => r()));

  const cfg = makeConfig(dir, adapterPort, {
    backendWebhookUrl: `http://127.0.0.1:${webhookPort}/webhooks/direct-adapter/inbound`,
    backendWebhookSecret: TEST_SECRET,
  });
  const store = new AdapterStore(cfg.storagePath, cfg.encryptionKey);
  store.upsertPilotAuthorization({
    pilot_id: cfg.pilotId!,
    approved_sender: AUTHORIZED_TRIAL_SENDER,
    approved_recipient: TEST_CUSTOMER,
    sender_ownership_confirmed: true,
    recipient_consent_confirmed: true,
    inbound_replies_authorized: true,
    permitted_actions: ['bot_reply', 'voucher_notification'],
    max_outbound_messages: 3, // total shared across bot replies + voucher delivery
    transport_mode: 'MOCK',
    operator_reference: 'M32-TEST-AUTH',
    expires_at: new Date(Date.now() + 3600_000).toISOString(),
  });

  const transport = new MockTransport();
  transport.setDeliveryDelay(5);
  const server = new AdapterServer(cfg, store, transport);
  await server.start();

  try {
    // 1. Unauthorized sender, echo sender, revoked sender, and unsupported media must NEVER hit backend
    const echoRes = await server.processInboundEvent({
      id: 'ev-echo',
      sender: AUTHORIZED_TRIAL_SENDER,
      text: 'Halo',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(echoRes.status, 'REJECTED_ECHO');

    const revokedRes = await server.processInboundEvent({
      id: 'ev-revoked',
      sender: REVOKED_TEST_SENDERS[0],
      text: 'Halo',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(revokedRes.status, 'REJECTED_REVOKED_SENDER');

    const unauthRes = await server.processInboundEvent({
      id: 'ev-unauth',
      sender: '628999888777',
      text: 'Halo',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(unauthRes.status, 'REJECTED_UNAUTHORIZED_SENDER');

    const mediaRes = await server.processInboundEvent({
      id: 'ev-img',
      sender: TEST_CUSTOMER,
      text: '',
      message_type: 'unsupported_media',
      media_type: 'imageMessage',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(mediaRes.status, 'REJECTED_UNSUPPORTED_MEDIA');
    assert.equal(forwardedToBackend.length, 0);

    // 2. Valid inbound message forwards to backend & dispatches bounded bot reply (1 of 3 consumed)
    const ok1 = await server.processInboundEvent({
      id: 'wamid-m32-1',
      sender: TEST_CUSTOMER,
      text: 'Paket',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(ok1.status, 'PROCESSED');
    assert.equal(ok1.outbound_status, 'DISPATCHED');
    assert.equal(forwardedToBackend.length, 1);

    // 3. Duplicate inbound event ID must be dropped durably with zero second reply
    const dup1 = await server.processInboundEvent({
      id: 'wamid-m32-1',
      sender: TEST_CUSTOMER,
      text: 'Paket',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(dup1.duplicate, true);
    assert.equal(dup1.status, 'DUPLICATE_IGNORED');
    assert.equal(forwardedToBackend.length, 1);

    // 4. Outbound voucher notification consumes budget slot 2 of 3; bot reply #2 consumes slot 3 of 3
    const voucherBody = JSON.stringify({
      idempotency_key: 'ORD-M32-SBX-01',
      recipient: TEST_CUSTOMER,
      content: 'Voucher mock Anda: VC-M32-TEST',
      message_type: 'voucher_notification',
    });
    const outVoucher = await fetch(`http://127.0.0.1:${adapterPort}/v1/messages/outbound`, {
      method: 'POST',
      headers: authHeaders(voucherBody, 'nonce-m32-v1'),
      body: voucherBody,
    });
    assert.equal(outVoucher.status, 200);

    const ok2 = await server.processInboundEvent({
      id: 'wamid-m32-2',
      sender: TEST_CUSTOMER,
      text: 'Cek Voucher',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(ok2.status, 'PROCESSED');
    assert.equal(ok2.outbound_status, 'DISPATCHED');

    // 5. Budget exhausted (3/3): next outbound blocked 429, M30.4 ID reuse also blocked
    const extraBody = JSON.stringify({
      idempotency_key: 'ORD-M32-SBX-02',
      recipient: TEST_CUSTOMER,
      content: 'Melebihi batas',
      message_type: 'voucher_notification',
    });
    const outExtra = await fetch(`http://127.0.0.1:${adapterPort}/v1/messages/outbound`, {
      method: 'POST',
      headers: authHeaders(extraBody, 'nonce-m32-v2'),
      body: extraBody,
    });
    assert.equal(outExtra.status, 429);

    const m30ReuseBody = JSON.stringify({
      idempotency_key: 'TRIAL-M30-4-001',
      recipient: TEST_CUSTOMER,
      content: 'Attempt historical reuse',
    });
    const outReuse = await fetch(`http://127.0.0.1:${adapterPort}/v1/messages/outbound`, {
      method: 'POST',
      headers: authHeaders(m30ReuseBody, 'nonce-m32-v3'),
      body: m30ReuseBody,
    });
    assert.equal(outReuse.status, 429);

    // 6. Operator Pilot Status endpoint returns redacted data without leaking keys/secrets
    const statusRes = await fetch(`http://127.0.0.1:${adapterPort}/v1/pilot/status`, {
      headers: { 'X-Service-Auth': `Bearer ${TEST_KEY}` },
    });
    assert.equal(statusRes.status, 200);
    const statusText = await statusRes.text();
    assert.equal(statusText.includes(TEST_SECRET), false);
    assert.equal(statusText.includes(TEST_KEY), false);
    const statusJson = JSON.parse(statusText) as {
      pilot_authorization: { consumed_outbound_messages: number; max_outbound_messages: number; status: string };
      inbound_stats: { total: number };
    };
    assert.equal(statusJson.pilot_authorization.consumed_outbound_messages, 3);
    assert.equal(statusJson.pilot_authorization.status, 'EXHAUSTED');
    assert.ok(statusJson.inbound_stats.total >= 2);

    // 7. Emergency stop blocks further inbound processing immediately
    writeFileSync(cfg.emergencyStopPath, 'STOP');
    const stoppedInbound = await server.processInboundEvent({
      id: 'wamid-m32-stopped',
      sender: TEST_CUSTOMER,
      text: 'Menu',
      timestamp: new Date().toISOString(),
      source: 'MOCK',
    });
    assert.equal(stoppedInbound.status, 'REJECTED_EMERGENCY_STOP');
  } finally {
    await server.stop();
    await new Promise<void>((r) => backendMock.close(() => r()));
    rmSync(dir, { recursive: true, force: true });
  }
});

test('M32 Phase G - Transport failure locks pilot authorization fail-closed (FAILED_UNKNOWN, zero retry)', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m32-failclosed-'));
  const cfg = makeConfig(dir, 8824, { pilotId: 'PILOT-M32-FAIL-001' });
  const store = new AdapterStore(cfg.storagePath, cfg.encryptionKey);
  store.upsertPilotAuthorization({
    pilot_id: cfg.pilotId!,
    approved_sender: AUTHORIZED_TRIAL_SENDER,
    approved_recipient: TEST_CUSTOMER,
    sender_ownership_confirmed: true,
    recipient_consent_confirmed: true,
    inbound_replies_authorized: true,
    permitted_actions: ['voucher_notification'],
    max_outbound_messages: 5,
    transport_mode: 'MOCK',
    expires_at: new Date(Date.now() + 3600_000).toISOString(),
  });
  const failingTransport = new MockTransport();
  failingTransport.setFailNextSend(true, 'NETWORK_AMBIGUOUS', 'Ambiguous connection drop');
  const server = new AdapterServer(cfg, store, failingTransport);
  await server.start();

  try {
    const body1 = JSON.stringify({
      idempotency_key: 'ORD-M32-FAIL-01',
      recipient: TEST_CUSTOMER,
      content: 'Voucher fail-closed check',
      message_type: 'voucher_notification',
    });
    const r1 = await fetch(`http://127.0.0.1:8824/v1/messages/outbound`, {
      method: 'POST',
      headers: authHeaders(body1, 'nonce-fail-1'),
      body: body1,
    });
    assert.equal(r1.status, 502);
    assert.equal(store.getPilotAuthorization(cfg.pilotId!)?.status, 'FAILED_UNKNOWN');

    // Second submission must fail closed (429) even with unused quota (1 of 5)!
    const body2 = JSON.stringify({
      idempotency_key: 'ORD-M32-FAIL-02',
      recipient: TEST_CUSTOMER,
      content: 'Retry must be blocked',
      message_type: 'voucher_notification',
    });
    const r2 = await fetch(`http://127.0.0.1:8824/v1/messages/outbound`, {
      method: 'POST',
      headers: authHeaders(body2, 'nonce-fail-2'),
      body: body2,
    });
    assert.equal(r2.status, 429);
    const j2 = (await r2.json()) as { reason: string };
    assert.match(j2.reason, /PILOT_NOT_ACTIVE_FAILED_UNKNOWN/);
  } finally {
    await server.stop();
    rmSync(dir, { recursive: true, force: true });
  }
});

test('M32 Phase D - DirectAdapterClient transport.send errors propagate cleanly without retry', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m32-client-'));
  const cfg = makeConfig(dir, 8825, { pilotId: 'PILOT-M32-NORM-001' });
  const store = new AdapterStore(cfg.storagePath, cfg.encryptionKey);
  store.upsertPilotAuthorization({
    pilot_id: cfg.pilotId!,
    approved_sender: AUTHORIZED_TRIAL_SENDER,
    approved_recipient: TEST_CUSTOMER,
    sender_ownership_confirmed: true,
    recipient_consent_confirmed: true,
    inbound_replies_authorized: true,
    permitted_actions: ['voucher_notification'],
    max_outbound_messages: 2,
    transport_mode: 'MOCK',
    expires_at: new Date(Date.now() + 3600_000).toISOString(),
  });
  const server = new AdapterServer(cfg, store, {
    mode: 'MOCK',
    status: 'READY',
    async initialize() {},
    async send(): Promise<TransportSendResult> {
      return { provider_id: 'mock-m32-explicit', initial_status: 'ACCEPTED' };
    },
    onIncoming() {},
    onReceipt() {},
    async shutdown() {},
  });
  await server.start();
  try {
    const body = JSON.stringify({
      idempotency_key: 'ORD-M32-NORM-01',
      recipient: TEST_CUSTOMER,
      content: 'Approved pilot notification',
      message_type: 'voucher_notification',
    });
    const r = await fetch(`http://127.0.0.1:8825/v1/messages/outbound`, {
      method: 'POST',
      headers: authHeaders(body, 'nonce-norm-1'),
      body: body,
    });
    assert.equal(r.status, 200);
    const j = (await r.json()) as { provider_message_id: string };
    assert.equal(j.provider_message_id, 'mock-m32-explicit');
  } finally {
    await server.stop();
    rmSync(dir, { recursive: true, force: true });
  }
});
