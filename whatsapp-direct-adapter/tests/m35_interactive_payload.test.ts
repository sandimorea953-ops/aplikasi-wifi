import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { loadConfig } from '../src/config.ts';
import {
  buildBaileysInteractiveMessage,
  deliverWithInteractiveFallback,
  extractBaileysInboundContent,
} from '../src/transport/baileys_transport.ts';
import type { BaileysInteractivePayload, OutboundDeliveryRequest } from '../src/types.ts';

type ProtoMessage = Record<string, unknown>;

interface BaileysProtoApi {
  WAProto: {
    Message: {
      create(input: Record<string, unknown>): ProtoMessage;
      encode(message: ProtoMessage): { finish(): Uint8Array };
      decode(bytes: Uint8Array): ProtoMessage;
      toObject(message: ProtoMessage, options?: Record<string, unknown>): Record<string, unknown>;
    };
  };
}

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const bridgePackage = resolve(repoRoot, 'whatsapp-bot/bridge/package.json');
const baileys: BaileysProtoApi = createRequire(bridgePackage)('baileys');

function interactiveFromProto(message: ProtoMessage): {
  name: string | undefined;
  params: Record<string, unknown>;
} {
  const encoded = baileys.WAProto.Message.encode(message).finish();
  const decoded = baileys.WAProto.Message.decode(encoded);
  const root = baileys.WAProto.Message.toObject(decoded, { defaults: false }) as {
    viewOnceMessage?: { message?: Record<string, unknown> };
  };
  const inner = root.viewOnceMessage?.message;
  assert.ok(inner);
  const interactiveMessage = inner.interactiveMessage as {
    nativeFlowMessage?: { buttons?: Array<{ name?: string; buttonParamsJson?: string }> };
  };
  const flow = interactiveMessage.nativeFlowMessage?.buttons?.[0];
  assert.ok(flow?.buttonParamsJson);
  return { name: flow.name, params: JSON.parse(flow.buttonParamsJson) as Record<string, unknown> };
}

const menuPayload: BaileysInteractivePayload = {
  kind: 'list',
  header: 'BiConnect WiFi Resmi',
  body: 'Pilih layanan:',
  button_text: 'Lihat Menu',
  sections: [{
    title: 'Menu Utama',
    rows: [
      { id: 'menu_view_packages', title: 'Lihat Paket WiFi' },
      { id: 'menu_buy_voucher', title: 'Beli Voucher' },
      { id: 'menu_check_order', title: 'Cek Pesanan' },
      { id: 'menu_check_voucher', title: 'Cek Voucher' },
      { id: 'menu_help', title: 'Bantuan' },
    ],
  }],
  fallback_text: '1. Lihat Paket WiFi\n2. Beli Voucher\n3. Cek Pesanan\n4. Cek Voucher\n5. Bantuan',
};

const detailPayload: BaileysInteractivePayload = {
  kind: 'button',
  header: 'Paket 150 GB',
  body: 'Harga Rp35.000',
  buttons: [
    { id: 'buy:BOT_30HARI_150GB_1HP', title: 'Beli Sekarang' },
    { id: 'nav:catalog', title: 'Pilih Paket Lain' },
    { id: 'nav:menu', title: 'Menu Utama' },
  ],
  fallback_text: 'Paket 150 GB - Rp35.000. Balas Beli untuk memesan.',
};

const catalogPayload: BaileysInteractivePayload = {
  kind: 'list',
  body: 'Pilih salah satu dari 10 paket resmi.',
  button_text: 'Pilih Paket',
  sections: [
    { title: 'Paket Harian', rows: [
      { id: 'sku:BOT_8JAM_2GB', title: '2 GB / 8 Jam' },
      { id: 'sku:BOT_1HARI_5GB', title: '5 GB / 1 Hari' },
    ] },
    { title: 'Paket Mingguan', rows: [
      { id: 'sku:BOT_3HARI_15GB', title: '15 GB / 3 Hari' },
      { id: 'sku:BOT_7HARI_30GB', title: '30 GB / 7 Hari' },
      { id: 'sku:BOT_14HARI_50GB', title: '50 GB / 14 Hari' },
    ] },
    { title: 'Paket Bulanan', rows: [
      { id: 'sku:BOT_30HARI_80GB', title: '80 GB / 30 Hari' },
      { id: 'sku:BOT_30HARI_100GB', title: '100 GB / 30 Hari' },
      { id: 'sku:BOT_30HARI_150GB_1HP', title: '150 GB / 30 Hari' },
    ] },
    { title: 'Paket Multi-Perangkat', rows: [
      { id: 'sku:BOT_2AKUN_150GB', title: '150 GB / 2 Akun' },
      { id: 'sku:BOT_3AKUN_200GB', title: '200 GB / 3 Akun' },
    ] },
  ],
  fallback_text: 'Katalog 10 paket BiConnect.',
};

test('M35 native-flow payloads serialize with the installed Baileys WAProto', () => {
  const listBuilt = buildBaileysInteractiveMessage(menuPayload, baileys.WAProto);
  assert.equal(listBuilt.flowName, 'single_select');
  const list = interactiveFromProto(listBuilt.protoMessage);
  assert.equal(list.name, 'single_select');
  assert.equal((list.params.sections as Array<{ rows: unknown[] }>)[0].rows.length, 5);

  const catalogBuilt = buildBaileysInteractiveMessage(catalogPayload, baileys.WAProto);
  const catalog = interactiveFromProto(catalogBuilt.protoMessage);
  const catalogSections = catalog.params.sections as Array<{ rows: Array<{ id: string }> }>;
  assert.equal(catalogSections.length, 4);
  assert.equal(catalogSections.reduce((total, section) => total + section.rows.length, 0), 10);
  assert.ok(catalogSections.flatMap((section) => section.rows).some((row) => row.id === 'sku:BOT_30HARI_150GB_1HP'));

  const buttonBuilt = buildBaileysInteractiveMessage(detailPayload, baileys.WAProto);
  assert.equal(buttonBuilt.flowName, 'quick_reply');
  const button = interactiveFromProto(buttonBuilt.protoMessage);
  assert.equal(button.name, 'quick_reply');
  const parsedButton = button.params as { id: string; display_text: string };
  assert.equal(parsedButton.id, 'buy:BOT_30HARI_150GB_1HP');
  assert.equal(parsedButton.display_text, 'Beli Sekarang');
});

test('M35 rejects invalid or duplicate interactive identifiers before proto encoding', () => {
  assert.throws(
    () => buildBaileysInteractiveMessage({ ...detailPayload, buttons: [] }, baileys.WAProto),
    /INVALID_INTERACTIVE_BUTTON_COUNT/,
  );
  assert.throws(
    () => buildBaileysInteractiveMessage({
      ...detailPayload,
      buttons: [
        { id: 'nav:menu', title: 'Menu' },
        { id: 'nav:menu', title: 'Beranda' },
      ],
    }, baileys.WAProto),
    /INVALID_INTERACTIVE_BUTTON/,
  );
  assert.throws(
    () => buildBaileysInteractiveMessage({
      ...menuPayload,
      sections: [{
        title: 'Menu Utama',
        rows: [
          { id: 'menu_help', title: 'Bantuan' },
          { id: 'menu_help', title: 'Bantuan Lagi' },
        ],
      }],
    }, baileys.WAProto),
    /INVALID_INTERACTIVE_LIST_ROWS/,
  );
});

test('M35 parses native-flow, list, and legacy quick-reply IDs into backend action IDs', () => {
  assert.deepEqual(
    extractBaileysInboundContent({
      viewOnceMessage: {
        message: {
          interactiveResponseMessage: {
            body: { text: 'Lihat Paket WiFi' },
            nativeFlowResponseMessage: {
              name: 'quick_reply',
              paramsJson: JSON.stringify({ id: 'menu_view_packages', display_text: 'Lihat Paket WiFi' }),
            },
          },
        },
      },
    }),
    { text: 'Lihat Paket WiFi', selectedId: 'menu_view_packages', messageType: 'interactive_reply' },
  );
  assert.deepEqual(
    extractBaileysInboundContent({
      listResponseMessage: {
        title: 'Paket 150 GB',
        singleSelectReply: { selectedRowId: 'sku:BOT_30HARI_150GB_1HP' },
      },
    }),
    { text: 'Paket 150 GB', selectedId: 'sku:BOT_30HARI_150GB_1HP', messageType: 'interactive_reply' },
  );
  assert.deepEqual(
    extractBaileysInboundContent({
      buttonsResponseMessage: {
        selectedButtonId: 'nav:catalog',
        selectedDisplayText: 'Pilih Paket Lain',
      },
    }),
    { text: 'Pilih Paket Lain', selectedId: 'nav:catalog', messageType: 'interactive_reply' },
  );
});

test('M35 uses text fallback after native-flow failure and by default remains text-only', async () => {
  const request: OutboundDeliveryRequest = {
    idempotency_key: 'm35-fallback-001',
    recipient: '6285899221961',
    content: menuPayload.fallback_text,
    message_type: 'interactive',
    interactive: menuPayload,
  };
  const sends: string[] = [];
  const result = await deliverWithInteractiveFallback({
    request,
    mode: 'native_flow',
    sendInteractive: async () => {
      sends.push('interactive');
      throw new Error('NATIVE_FLOW_UNAVAILABLE');
    },
    sendText: async (text) => {
      sends.push(text);
      return 'mock-text-id';
    },
  });
  assert.deepEqual(sends, ['interactive', menuPayload.fallback_text]);
  assert.equal(result.fallback_used, true);
  assert.equal(result.provider_id, 'mock-text-id');

  const testEnv = {
    BICONNECT_ENVIRONMENT: 'test',
    BICONNECT_DIRECT_ADAPTER_API_KEY: 'm35-test-adapter-key-0123456789abcdef',
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: 'a1b2c3d4e5f60718a1b2c3d4e5f60718a1b2c3d4e5f60718a1b2c3d4e5f60718',
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: '0011223344556677001122334455667700112233445566770011223344556677',
    BICONNECT_DIRECT_ADAPTER_TEST_SENDER: '6281112223334',
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: '6285899221961',
    BICONNECT_DIRECT_ADAPTER_SESSION_PATH: resolve('m35-session'),
    BICONNECT_DIRECT_ADAPTER_DB_PATH: resolve('m35-adapter.sqlite'),
  };
  assert.equal(loadConfig(testEnv).interactiveMode, 'text_only');
  assert.equal(loadConfig({ ...testEnv, BICONNECT_BAILEYS_INTERACTIVE_MODE: 'native_flow' }).interactiveMode, 'native_flow');
  assert.throws(
    () => loadConfig({ ...testEnv, BICONNECT_BAILEYS_INTERACTIVE_MODE: 'typo' }),
    /BICONNECT_BAILEYS_INTERACTIVE_MODE must be native_flow or text_only/,
  );
});
