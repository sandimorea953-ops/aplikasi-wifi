import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  computeSignature,
  verifySignature,
  verifyServiceToken,
  NonceTracker,
  maskPhone,
  maskSecret,
  redactPayload,
} from '../src/security.ts';

const TEST_SECRET = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const TEST_API_KEY = 'test-direct-adapter-key-secret-12345';

test('Security - HMAC Signature Verification valid case', () => {
  const ts = Math.floor(Date.now() / 1000).toString();
  const nonce = 'unique-nonce-001';
  const body = JSON.stringify({ recipient: '62895618314660', content: 'Halo' });

  const sig = computeSignature(ts, nonce, body, TEST_SECRET);
  const result = verifySignature(sig, ts, nonce, body, TEST_SECRET);

  assert.equal(result.valid, true);
  assert.equal(result.reason, undefined);
});

test('Security - HMAC Signature rejects tampered body', () => {
  const ts = Math.floor(Date.now() / 1000).toString();
  const nonce = 'unique-nonce-002';
  const body = JSON.stringify({ recipient: '62895618314660', content: 'Halo' });
  const tamperedBody = JSON.stringify({ recipient: '62895618314660', content: 'Hack' });

  const sig = computeSignature(ts, nonce, body, TEST_SECRET);
  const result = verifySignature(sig, ts, nonce, tamperedBody, TEST_SECRET);

  assert.equal(result.valid, false);
  assert.equal(result.reason, 'SIGNATURE_MISMATCH');
});

test('Security - HMAC Signature rejects expired timestamp drift (>60s)', () => {
  const oldTs = (Math.floor(Date.now() / 1000) - 120).toString();
  const nonce = 'unique-nonce-003';
  const body = JSON.stringify({ test: 1 });

  const sig = computeSignature(oldTs, nonce, body, TEST_SECRET);
  const result = verifySignature(sig, oldTs, nonce, body, TEST_SECRET, 60);

  assert.equal(result.valid, false);
  assert.equal(result.reason, 'TIMESTAMP_OUT_OF_BOUNDS');
});

test('Security - NonceTracker rejects replay attack', () => {
  const tracker = new NonceTracker();
  assert.equal(tracker.checkAndRecord('nonce-abc-123'), true);
  assert.equal(tracker.checkAndRecord('nonce-abc-123'), false); // REPLAY!
  assert.equal(tracker.checkAndRecord('nonce-def-456'), true);
});

test('Security - Service token timing-safe verification', () => {
  assert.equal(verifyServiceToken(`Bearer ${TEST_API_KEY}`, TEST_API_KEY), true);
  assert.equal(verifyServiceToken(TEST_API_KEY, TEST_API_KEY), true);
  assert.equal(verifyServiceToken('Bearer wrong-token', TEST_API_KEY), false);
  assert.equal(verifyServiceToken(null, TEST_API_KEY), false);
});

test('Security - Masking and redaction', () => {
  assert.equal(maskPhone('62895618314660'), '628***4660');
  assert.equal(maskSecret('secret123456789'), 'sec***789');

  const payload = {
    apiKey: 'super_secret_token_12345',
    customer_phone: '62895618314660',
    voucher_code: 'VOUCHER-123',
    nested: {
      password: 'mypassword',
      package_name: 'BOT 150GB',
    },
  };

  const redacted = redactPayload(payload);
  assert.equal(redacted.apiKey, '***REDACTED***');
  assert.equal(redacted.customer_phone, '628***4660');
  assert.equal(redacted.nested.password, '***REDACTED***');
  assert.equal(redacted.nested.package_name, 'BOT 150GB');
});
