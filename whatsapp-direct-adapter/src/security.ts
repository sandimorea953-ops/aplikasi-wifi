/**
 * BICONNECT M29 - Security & Cryptographic Verifications
 * Provides timing-safe HMAC validation, replay protection, timestamp verification, and secret redaction.
 */
import { createHmac, timingSafeEqual } from 'node:crypto';

export interface NonceStore {
  checkAndRecordNonce(nonce: string, ttlMs?: number, now?: number): boolean;
}

export class NonceTracker {
  private nonces = new Map<string, number>();
  private readonly ttlMs: number;
  private readonly store?: NonceStore;

  constructor(ttlMs = 300_000, store?: NonceStore) {
    this.ttlMs = ttlMs;
    this.store = store;
  }

  /**
   * Records a nonce. Returns true if nonce is fresh, false if replayed.
   */
  checkAndRecord(nonce: string, now = Date.now()): boolean {
    if (this.store) {
      return this.store.checkAndRecordNonce(nonce, this.ttlMs, now);
    }
    this.cleanup(now);
    if (!nonce || nonce.length < 8 || nonce.length > 128) {
      return false;
    }
    if (this.nonces.has(nonce)) {
      return false; // Replay attack detected!
    }
    this.nonces.set(nonce, now);
    return true;
  }

  private cleanup(now: number): void {
    if (this.nonces.size > 10_000) {
      for (const [n, ts] of this.nonces.entries()) {
        if (now - ts > this.ttlMs) {
          this.nonces.delete(n);
        }
      }
    }
  }

  clear(): void {
    this.nonces.clear();
  }
}

export function computeSignature(timestamp: string, nonce: string, body: string, secret: string): string {
  const canonical = `${timestamp}.${nonce}.${body}`;
  return createHmac('sha256', secret).update(canonical, 'utf8').digest('hex');
}

export function verifySignature(
  signatureHeader: string | null | undefined,
  timestampHeader: string | null | undefined,
  nonceHeader: string | null | undefined,
  rawBody: string,
  secret: string,
  maxDriftSeconds = 60,
  nowSeconds = Math.floor(Date.now() / 1000)
): { valid: boolean; reason?: string } {
  if (!signatureHeader || !timestampHeader || !nonceHeader) {
    return { valid: false, reason: 'MISSING_SIGNATURE_HEADERS' };
  }

  const ts = Number(timestampHeader);
  if (!Number.isFinite(ts) || Math.abs(nowSeconds - ts) > maxDriftSeconds) {
    return { valid: false, reason: 'TIMESTAMP_OUT_OF_BOUNDS' };
  }

  if (!/^[a-fA-F0-9]{64}$/.test(signatureHeader)) {
    return { valid: false, reason: 'INVALID_SIGNATURE_FORMAT' };
  }

  const expectedSig = computeSignature(timestampHeader, nonceHeader, rawBody, secret);
  const actualBuf = Buffer.from(signatureHeader.toLowerCase(), 'hex');
  const expectedBuf = Buffer.from(expectedSig.toLowerCase(), 'hex');

  if (actualBuf.length !== expectedBuf.length || !timingSafeEqual(actualBuf, expectedBuf)) {
    return { valid: false, reason: 'SIGNATURE_MISMATCH' };
  }

  return { valid: true };
}

export function verifyServiceToken(
  authHeader: string | null | undefined,
  expectedToken: string
): boolean {
  if (!authHeader) return false;
  const token = authHeader.startsWith('Bearer ') ? authHeader.slice(7).trim() : authHeader.trim();
  const actualBuf = Buffer.from(token);
  const expectedBuf = Buffer.from(expectedToken);
  if (actualBuf.length !== expectedBuf.length) return false;
  return timingSafeEqual(actualBuf, expectedBuf);
}

export function maskPhone(phone: string | null | undefined): string {
  if (!phone) return '[NONE]';
  const clean = String(phone).replace(/\D/g, '');
  if (clean.length >= 8) {
    return `${clean.slice(0, 3)}***${clean.slice(-4)}`;
  }
  return '***';
}

export function maskSecret(val: string | null | undefined): string {
  if (!val) return '[NONE]';
  const s = String(val);
  if (s.length >= 10) {
    return `${s.slice(0, 3)}***${s.slice(-3)}`;
  }
  return '***';
}

export function redactPayload<T>(obj: T): T {
  if (!obj || typeof obj !== 'object') return obj;
  if (Array.isArray(obj)) {
    return obj.map(item => redactPayload(item)) as unknown as T;
  }
  const copy: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(obj as Record<string, unknown>)) {
    const lk = k.toLowerCase();
    if (
      lk.includes('secret') ||
      lk.includes('token') ||
      (lk.includes('key') && !lk.includes('idempotency')) ||
      lk.includes('password') ||
      lk.includes('passcode')
    ) {
      copy[k] = '***REDACTED***';
    } else if (lk.includes('phone') || lk.includes('recipient') || lk.includes('sender')) {
      copy[k] = typeof v === 'string' ? maskPhone(v) : v;
    } else if (typeof v === 'object' && v !== null) {
      copy[k] = redactPayload(v);
    } else {
      copy[k] = v;
    }
  }
  return copy as T;
}
