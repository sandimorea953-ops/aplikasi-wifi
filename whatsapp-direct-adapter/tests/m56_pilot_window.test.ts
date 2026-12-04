import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';

import { AdapterStore } from '../src/store.ts';

const TEST_ENCRYPTION_KEY = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const SENDER = '6285121114667';
const RECIPIENT = '6285899221961';

test('pilot window persists across restart and fails closed before start and after expiry', () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m56-window-'));
  const dbPath = join(dir, 'adapter.sqlite');
  const startsAt = '2030-01-01T10:00:00.000Z';
  const expiresAt = '2030-01-02T10:00:00.000Z';
  let store = new AdapterStore(dbPath, TEST_ENCRYPTION_KEY);

  try {
    store.upsertPilotAuthorization({
      pilot_id: 'PILOT-M56-WINDOW-001',
      approved_sender: SENDER,
      approved_recipient: RECIPIENT,
      sender_ownership_confirmed: true,
      recipient_consent_confirmed: true,
      inbound_replies_authorized: true,
      permitted_actions: ['bot_reply'],
      permitted_commands: ['halo', 'katalog'],
      max_outbound_messages: 2,
      transport_mode: 'MOCK',
      operator_reference: 'SYNTHETIC-TEST-ONLY',
      starts_at: startsAt,
      expires_at: expiresAt,
    });

    const beforeStart = store.reservePilotOutboundBudget(
      'PILOT-M56-WINDOW-001',
      SENDER,
      RECIPIENT,
      'bot_reply',
      '2030-01-01T09:59:59.999Z',
    );
    assert.deepEqual(beforeStart, { allowed: false, reason: 'PILOT_NOT_STARTED', status: 'APPROVED' });
    assert.equal(store.getPilotAuthorization('PILOT-M56-WINDOW-001')?.consumed_outbound_messages, 0);

    store.close();
    store = new AdapterStore(dbPath, TEST_ENCRYPTION_KEY);
    const persisted = store.getPilotAuthorization('PILOT-M56-WINDOW-001');
    assert.equal(persisted?.starts_at, startsAt);
    assert.equal(persisted?.expires_at, expiresAt);

    const duringWindow = store.reservePilotOutboundBudget(
      'PILOT-M56-WINDOW-001',
      SENDER,
      RECIPIENT,
      'bot_reply',
      startsAt,
    );
    assert.equal(duringWindow.allowed, true);

    const afterExpiry = store.reservePilotOutboundBudget(
      'PILOT-M56-WINDOW-001',
      SENDER,
      RECIPIENT,
      'bot_reply',
      expiresAt,
    );
    assert.deepEqual(afterExpiry, { allowed: false, reason: 'PILOT_EXPIRED', status: 'LOCKED' });
    assert.equal(store.getPilotAuthorization('PILOT-M56-WINDOW-001')?.status, 'LOCKED');
    assert.equal(store.getPilotAuthorization('PILOT-M56-WINDOW-001')?.consumed_outbound_messages, 1);
  } finally {
    store.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

test('pilot authorization rejects malformed and overlong time windows', () => {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-m56-invalid-window-'));
  const store = new AdapterStore(join(dir, 'adapter.sqlite'), TEST_ENCRYPTION_KEY);
  const base = {
    pilot_id: 'PILOT-M56-INVALID-001',
    approved_sender: SENDER,
    approved_recipient: RECIPIENT,
    sender_ownership_confirmed: true,
    recipient_consent_confirmed: true,
    inbound_replies_authorized: true,
    permitted_actions: ['bot_reply'],
    max_outbound_messages: 2,
    transport_mode: 'MOCK' as const,
  };

  try {
    assert.throws(
      () => store.upsertPilotAuthorization({
        ...base,
        starts_at: 'not-a-timestamp',
        expires_at: '2030-01-01T10:00:00.000Z',
      }),
      /INVALID_PILOT_WINDOW/,
    );
    assert.throws(
      () => store.upsertPilotAuthorization({
        ...base,
        starts_at: '2030-01-01T00:00:00.000Z',
        expires_at: '2030-01-02T00:00:00.001Z',
      }),
      /INVALID_PILOT_WINDOW/,
    );
  } finally {
    store.close();
    rmSync(dir, { recursive: true, force: true });
  }
});
