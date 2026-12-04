import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { loadConfig } from '../src/config.ts';
import { AdapterStore } from '../src/store.ts';
import { AdapterServer } from '../src/server.ts';
import { BaileysTransport } from '../src/transport/baileys_transport.ts';

const TEST_ENC = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const TEST_KEY = 'abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789';
const TEST_HMAC = 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210';
const BOT_NUMBER = '6285121114667';
const TEST_CUSTOMER_NUMBER = '6285899221961';

test('M34.3 Regression: initialize() reconnects linked-device creds.json when registered=false and me.id=6285121114667:1@s.whatsapp.net without faking CONNECTED', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m34-3-init-'));
  const sessionDir = join(dir, 'session_m34_1_6285121114667');
  mkdirSync(sessionDir, { recursive: true });
  writeFileSync(
    join(sessionDir, 'creds.json'),
    JSON.stringify({
      registered: false,
      me: { id: `${BOT_NUMBER}:1@s.whatsapp.net`, lid: '114745050939477:1@lid' },
      platform: 'smba',
    }),
    'utf8'
  );

  const cfg = loadConfig({
    BICONNECT_ENVIRONMENT: 'staging',
    BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
    BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
    WHATSAPP_PROVIDER: 'baileys',
    BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'true',
    BICONNECT_DIRECT_ADAPTER_PORT: '18835',
    BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_HMAC,
    BICONNECT_DIRECT_ADAPTER_DB_PATH: join(dir, 'adapter.sqlite'),
    BICONNECT_DIRECT_ADAPTER_SESSION_PATH: sessionDir,
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
    BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
  });

  try {
    const transport = new BaileysTransport(cfg);
    let connectCalled = 0;
    transport.connectSocket = async () => {
      connectCalled += 1;
      // Must NOT mark CONNECTED purely from files on disk; wait for real connection.update -> open
      return {};
    };
    await transport.initialize();
    assert.equal(connectCalled, 1);
    assert.notEqual(transport.status, 'CONNECTED');

    // Wrong account in creds.json must be rejected without calling connectSocket
    writeFileSync(
      join(sessionDir, 'creds.json'),
      JSON.stringify({
        registered: false,
        me: { id: `${TEST_CUSTOMER_NUMBER}:1@s.whatsapp.net` },
      }),
      'utf8'
    );
    const wrongTransport = new BaileysTransport(cfg);
    let wrongConnectCalled = 0;
    wrongTransport.connectSocket = async () => {
      wrongConnectCalled += 1;
      return {};
    };
    await wrongTransport.initialize();
    assert.equal(wrongConnectCalled, 0);
    assert.equal(wrongTransport.status, 'REJECTED_WRONG_NUMBER');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('M34.3 Regression: POST /v1/connection/reconcile syncs missed open webhook idempotently and refuses to fake open when socket is disconnected', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m34-3-rec-'));
  const dbPath = join(dir, 'adapter.sqlite');
  const stopFile = join(dir, 'pilot.stop');
  writeFileSync(stopFile, 'M30_4_TRIAL_COMPLETED\n', 'utf8');

  // Reserve a free port briefly for mock webhook backend that starts AFTER initial open event
  const webhookReceived: Array<{ url: string | undefined; body: unknown }> = [];
  const mockBackend = createServer(async (req, res) => {
    const chunks: Buffer[] = [];
    for await (const ch of req) chunks.push(Buffer.from(ch));
    const parsed = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    webhookReceived.push({ url: req.url, body: parsed });
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ status: 'ok', catalog_initialized: true, catalog_package_count: 10 }));
  });

  await new Promise<void>((resolve) => mockBackend.listen(0, '127.0.0.1', resolve));
  const backendPort = (mockBackend.address() as { port: number }).port;
  // Close temporarily so initial open event fails delivery cleanly (simulating backend offline)
  await new Promise<void>((resolve) => mockBackend.close(() => resolve()));

  const cfg = loadConfig({
    BICONNECT_ENVIRONMENT: 'staging',
    BICONNECT_DIRECT_ADAPTER_MODE: 'EXPERIMENTAL_BAILEYS',
    BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'true',
    WHATSAPP_PROVIDER: 'baileys',
    BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'true',
    BICONNECT_DIRECT_ADAPTER_PORT: '18836',
    BICONNECT_DIRECT_ADAPTER_API_KEY: TEST_KEY,
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: TEST_HMAC,
    BICONNECT_DIRECT_ADAPTER_DB_PATH: dbPath,
    BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(dir, 'session'),
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: TEST_ENC,
    BICONNECT_DIRECT_ADAPTER_TEST_SENDER: BOT_NUMBER,
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: TEST_CUSTOMER_NUMBER,
    BICONNECT_API_CO_ID_PILOT_STOP_FILE: stopFile,
    BICONNECT_DIRECT_ADAPTER_BACKEND_WEBHOOK_URL: `http://127.0.0.1:${backendPort}/webhooks/direct-adapter/inbound`,
  });

  const store = new AdapterStore(dbPath, TEST_ENC);
  const transport = new BaileysTransport(cfg);
  const server = new AdapterServer(cfg, store, transport);
  await server.start();
  const baseUrl = `http://127.0.0.1:${cfg.port}`;

  try {
    // 1. Disconnected socket must NOT be reconciled as CONNECTED
    const recNotConn = await fetch(`${baseUrl}/v1/connection/reconcile`, {
      method: 'POST',
      headers: { 'X-Service-Auth': `Bearer ${TEST_KEY}` },
    });
    assert.equal(recNotConn.status, 200);
    const recNotConnJson = (await recNotConn.json()) as { reconciled: boolean; reason: string; transport_status: string };
    assert.equal(recNotConnJson.reconciled, false);
    assert.equal(recNotConnJson.reason, 'SOCKET_NOT_CONNECTED');

    // 2. Socket opens while backend is temporarily unreachable -> pendingBackendSync=true
    await transport.handleConnectionUpdate({ connection: 'open' }, `${BOT_NUMBER}:1@s.whatsapp.net`);
    const healthMissed = (await (await fetch(`${baseUrl}/health`)).json()) as {
      socket_connected: boolean;
      pending_backend_sync: boolean;
      last_backend_sync_ok: boolean;
    };
    assert.equal(healthMissed.socket_connected, true);
    assert.equal(healthMissed.pending_backend_sync, true);
    assert.equal(healthMissed.last_backend_sync_ok, false);

    // 3. Backend comes back online -> reconcile pushes verified open event & clears pendingBackendSync
    const mockBackendLive = createServer(async (req, res) => {
      const chunks: Buffer[] = [];
      for await (const ch of req) chunks.push(Buffer.from(ch));
      const parsed = JSON.parse(Buffer.concat(chunks).toString('utf8'));
      webhookReceived.push({ url: req.url, body: parsed });
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ status: 'ok', catalog_initialized: true, catalog_package_count: 10 }));
    });
    await new Promise<void>((resolve) => mockBackendLive.listen(backendPort, '127.0.0.1', resolve));
    try {
      const recOk = await fetch(`${baseUrl}/v1/connection/reconcile`, {
        method: 'POST',
        headers: { 'X-Service-Auth': `Bearer ${TEST_KEY}` },
      });
      assert.equal(recOk.status, 200);
      const recJson = (await recOk.json()) as {
        reconciled: boolean;
        webhook_ok: boolean;
        emergency_stop_active: boolean;
      };
      assert.equal(recJson.reconciled, true);
      assert.equal(recJson.webhook_ok, true);
      assert.equal(recJson.emergency_stop_active, true);
      assert.equal(webhookReceived.length, 1);
      assert.equal(webhookReceived[0].url, '/webhooks/direct-adapter/connection-update');
      assert.equal((webhookReceived[0].body as { authenticated_account: string }).authenticated_account, BOT_NUMBER);
      assert.equal((webhookReceived[0].body as { connection_status: string }).connection_status, 'open');
      assert.equal((webhookReceived[0].body as { session_valid: boolean }).session_valid, true);

      const healthSynced = (await (await fetch(`${baseUrl}/health`)).json()) as {
        pending_backend_sync: boolean;
        last_backend_sync_ok: boolean;
      };
      assert.equal(healthSynced.pending_backend_sync, false);
      assert.equal(healthSynced.last_backend_sync_ok, true);
    } finally {
      await new Promise<void>((resolve) => mockBackendLive.close(() => resolve()));
    }
  } finally {
    await server.stop();
    store.close();
    rmSync(dir, { recursive: true, force: true });
  }
});
