import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { AdapterStore } from '../src/store.ts';
import type { OutboundDeliveryRequest } from '../src/types.ts';

const TEST_KEY = 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210';

function createTempStore() {
  const dir = mkdtempSync(join(tmpdir(), 'biconnect-adapter-store-test-'));
  const dbPath = join(dir, 'test_adapter.sqlite');
  const store = new AdapterStore(dbPath, TEST_KEY);
  return {
    store,
    cleanup() {
      try {
        store.close();
      } catch {
        // ignore
      }
      rmSync(dir, { recursive: true, force: true });
    },
  };
}

test('Store - AES-256-GCM encryption and decryption at rest', () => {
  const { store, cleanup } = createTempStore();
  try {
    const plaintext = 'Secret Voucher Code: BICONNECT-XYZ-789';
    const sealed = store.seal(plaintext);
    assert.notEqual(sealed, plaintext);

    const opened = store.open(sealed);
    assert.equal(opened, plaintext);
  } finally {
    cleanup();
  }
});

test('Store - Idempotent delivery registration and status updates', () => {
  const { store, cleanup } = createTempStore();
  try {
    const req: OutboundDeliveryRequest = {
      idempotency_key: 'ORD-SBX-20261129-TEST01',
      recipient: '62895618314660',
      content: 'Voucher BiConnect: AKTIF 150GB',
      metadata: { order_id: 'ORD-SBX-01', amount: 135000 },
    };

    const first = store.registerOrGet(req);
    assert.equal(first.isNew, true);
    assert.equal(first.record.status, 'QUEUED');
    assert.equal(first.record.recipient, '62895618314660');

    // Duplicate registration returns existing record
    const second = store.registerOrGet(req);
    assert.equal(second.isNew, false);
    assert.equal(second.record.idempotency_key, req.idempotency_key);

    // Record delivery attempt
    store.recordAttempt(req.idempotency_key, {
      attempt_number: 1,
      timestamp: new Date().toISOString(),
      status: 'SENT',
      provider_message_id: 'wamid.TEST_001',
      error_code: null,
      error_message: null,
    });

    const updated = store.getDelivery(req.idempotency_key);
    assert.equal(updated?.status, 'SENT');
    assert.equal(updated?.provider_message_id, 'wamid.TEST_001');
    assert.equal(updated?.attempts.length, 1);
    assert.equal(updated?.attempts[0].attempt_number, 1);
    assert.equal(updated?.attempts[0].status, 'SENT');

    // Asynchronous delivery receipt update
    store.updateDeliveryStatus(req.idempotency_key, 'DELIVERED');
    const delivered = store.getDelivery(req.idempotency_key);
    assert.equal(delivered?.status, 'DELIVERED');

    // Audit trail was recorded
    const audits = store.getAuditEvents();
    assert.ok(audits.length >= 3);
  } finally {
    cleanup();
  }
});

test('Store - Persistent trial send budget reservation and exhaustion', () => {
  const { store, cleanup } = createTempStore();
  try {
    const trialId = 'TRIAL-M30-4-001';
    const sender = '6285899221961';
    const recipient = '6285121114667';
    const hash = '419e379b0ce694e96760adbdcd85c3b38082d992f01893d9fffad01b745fdf42';

    // 1. Initial reservation succeeds
    const res1 = store.reserveTrialBudget(trialId, sender, recipient, hash, 1);
    assert.equal(res1.allowed, true);
    assert.equal(res1.status, 'RESERVED');

    const budget1 = store.getTrialBudget(trialId);
    assert.equal(budget1?.consumed_count, 1);
    assert.equal(budget1?.status, 'RESERVED');

    // 2. Second reservation fails with TRIAL_BUDGET_EXHAUSTED
    const res2 = store.reserveTrialBudget(trialId, sender, recipient, hash, 1);
    assert.equal(res2.allowed, false);
    assert.equal(res2.reason, 'TRIAL_BUDGET_EXHAUSTED');

    // 3. Update result to SUBMITTED
    store.updateTrialBudgetResult(trialId, 'SUBMITTED', 'baileys-msg-123');
    const budget2 = store.getTrialBudget(trialId);
    assert.equal(budget2?.status, 'SUBMITTED');
    assert.equal(budget2?.provider_message_id, 'baileys-msg-123');

    // 4. Third reservation still fails
    const res3 = store.reserveTrialBudget(trialId, sender, recipient, hash, 1);
    assert.equal(res3.allowed, false);
    assert.equal(res3.reason, 'TRIAL_BUDGET_EXHAUSTED');
  } finally {
    cleanup();
  }
});
