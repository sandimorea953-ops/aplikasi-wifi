/**
 * BICONNECT M29 - SQLite Durable Delivery Store & Encryption Engine
 * Uses Node.js native DatabaseSync with AES-256-GCM encryption at rest.
 */
import { DatabaseSync } from 'node:sqlite';
import { createCipheriv, createDecipheriv, createHash, randomBytes } from 'node:crypto';
import { mkdirSync, chmodSync } from 'node:fs';
import { dirname } from 'node:path';
import type {
  DeliveryAttempt,
  DeliveryRecord,
  DeliveryStatus,
  OutboundDeliveryRequest,
  PilotAuthorizationRecord,
  TrialBudgetRecord,
} from './types.ts';

export class AdapterStore {
  readonly db: DatabaseSync;
  private readonly encKey: Buffer;

  constructor(dbPath: string, encryptionKeyHex: string) {
    if (!/^[a-fA-F0-9]{64}$/.test(encryptionKeyHex)) {
      throw new Error('INVALID_ENCRYPTION_KEY: Must be 64-character hex');
    }
    this.encKey = Buffer.from(encryptionKeyHex, 'hex');

    mkdirSync(dirname(dbPath), { recursive: true, mode: 0o700 });
    this.db = new DatabaseSync(dbPath);
    try {
      chmodSync(dbPath, 0o600);
    } catch {
      // Windows file mode fallback
    }

    this.db.exec('PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;');
    this.initSchema();
  }

  private initSchema(): void {
    this.db.exec(`
      CREATE TABLE IF NOT EXISTS deliveries (
        idempotency_key TEXT PRIMARY KEY,
        recipient TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        payload_encrypted TEXT NOT NULL,
        metadata_json TEXT,
        status TEXT NOT NULL,
        provider_message_id TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS delivery_attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        idempotency_key TEXT NOT NULL,
        attempt_number INTEGER NOT NULL,
        timestamp TEXT NOT NULL,
        status TEXT NOT NULL,
        provider_message_id TEXT,
        error_code TEXT,
        error_message TEXT,
        FOREIGN KEY (idempotency_key) REFERENCES deliveries(idempotency_key)
      );

      CREATE TABLE IF NOT EXISTS audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        action TEXT NOT NULL,
        entity_id TEXT,
        details_json TEXT
      );

      CREATE TABLE IF NOT EXISTS nonces (
        nonce TEXT PRIMARY KEY,
        created_at INTEGER NOT NULL
      );

      CREATE TABLE IF NOT EXISTS trial_budget (
        trial_id TEXT PRIMARY KEY,
        allowed_sender TEXT NOT NULL,
        allowed_recipient TEXT NOT NULL,
        max_submissions INTEGER NOT NULL DEFAULT 1,
        consumed_count INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL,
        provider_message_id TEXT,
        content_hash TEXT,
        error_message TEXT,
        reserved_at TEXT,
        submitted_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS inbound_events (
        event_id TEXT PRIMARY KEY,
        sender TEXT NOT NULL,
        message_type TEXT NOT NULL,
        source TEXT NOT NULL,
        processed_status TEXT NOT NULL,
        details_json TEXT,
        payload_hash TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS pilot_authorizations (
        pilot_id TEXT PRIMARY KEY,
        approved_sender TEXT NOT NULL,
        approved_recipient TEXT NOT NULL,
        sender_ownership_confirmed INTEGER NOT NULL DEFAULT 0,
        recipient_consent_confirmed INTEGER NOT NULL DEFAULT 0,
        inbound_replies_authorized INTEGER NOT NULL DEFAULT 0,
        permitted_actions_json TEXT NOT NULL,
        max_outbound_messages INTEGER NOT NULL,
        consumed_outbound_messages INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL,
        transport_mode TEXT NOT NULL,
        operator_reference TEXT,
        starts_at TEXT NOT NULL DEFAULT '',
        expires_at TEXT NOT NULL,
        last_provider_message_id TEXT,
        last_error TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS idx_deliveries_status ON deliveries(status);
      CREATE INDEX IF NOT EXISTS idx_attempts_key ON delivery_attempts(idempotency_key);
      CREATE INDEX IF NOT EXISTS idx_nonces_created ON nonces(created_at);
      CREATE INDEX IF NOT EXISTS idx_inbound_created ON inbound_events(created_at);

      CREATE TABLE IF NOT EXISTS pairing_authorizations (
        auth_id TEXT PRIMARY KEY,
        target_phone TEXT NOT NULL,
        mode TEXT NOT NULL,
        status TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        operator_reference TEXT,
        created_at TEXT NOT NULL,
        closed_at TEXT
      );
      CREATE INDEX IF NOT EXISTS idx_pairing_auth_status ON pairing_authorizations(status, expires_at);
    `);

    try {
      this.db.exec(`ALTER TABLE pilot_authorizations ADD COLUMN permitted_commands_json TEXT NOT NULL DEFAULT '["halo","katalog"]'`);
    } catch {
      // column already exists
    }
    const pilotColumns = this.db.prepare('PRAGMA table_info(pilot_authorizations)').all() as { name: string }[];
    if (!pilotColumns.some((column) => column.name === 'starts_at')) {
      this.db.exec("ALTER TABLE pilot_authorizations ADD COLUMN starts_at TEXT NOT NULL DEFAULT ''");
    }
    this.db.exec("UPDATE pilot_authorizations SET starts_at = created_at WHERE starts_at = ''");
    const inboundColumns = this.db.prepare('PRAGMA table_info(inbound_events)').all() as { name: string }[];
    if (!inboundColumns.some((column) => column.name === 'payload_hash')) {
      this.db.exec('ALTER TABLE inbound_events ADD COLUMN payload_hash TEXT');
    }
    if (!inboundColumns.some((column) => column.name === 'updated_at')) {
      this.db.exec("ALTER TABLE inbound_events ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''");
      this.db.exec("UPDATE inbound_events SET updated_at = created_at WHERE updated_at = ''");
    }
  }

  seal(text: string): string {
    const iv = randomBytes(12);
    const cipher = createCipheriv('aes-256-gcm', this.encKey, iv);
    const encrypted = Buffer.concat([cipher.update(text, 'utf8'), cipher.final()]);
    const tag = cipher.getAuthTag();
    return Buffer.concat([iv, encrypted, tag]).toString('base64');
  }

  open(ciphertextB64: string): string {
    const raw = Buffer.from(ciphertextB64, 'base64');
    if (raw.length < 28) throw new Error('CIPHERTEXT_MALFORMED');
    const iv = raw.subarray(0, 12);
    const tag = raw.subarray(raw.length - 16);
    const encrypted = raw.subarray(12, raw.length - 16);
    const decipher = createDecipheriv('aes-256-gcm', this.encKey, iv);
    decipher.setAuthTag(tag);
    return Buffer.concat([decipher.update(encrypted), decipher.final()]).toString('utf8');
  }

  computeHash(content: string): string {
    return createHash('sha256').update(content, 'utf8').digest('hex');
  }

  registerOrGet(req: OutboundDeliveryRequest): { record: DeliveryRecord; isNew: boolean } {
    const existing = this.getDelivery(req.idempotency_key);
    if (existing) {
      return { record: existing, isNew: false };
    }

    const now = new Date().toISOString();
    const contentHash = this.computeHash(req.content);
    const encryptedPayload = this.seal(req.content);
    const metadataJson = req.metadata ? JSON.stringify(req.metadata) : null;

    this.db.prepare(`
      INSERT INTO deliveries (
        idempotency_key, recipient, content_hash, payload_encrypted, metadata_json,
        status, provider_message_id, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, 'QUEUED', NULL, ?, ?)
    `).run(
      req.idempotency_key,
      req.recipient,
      contentHash,
      encryptedPayload,
      metadataJson,
      now,
      now
    );

    this.audit('DELIVERY_QUEUED', req.idempotency_key, {
      recipient: req.recipient,
      content_hash: contentHash,
      metadata: req.metadata,
    });

    const created = this.getDelivery(req.idempotency_key)!;
    return { record: created, isNew: true };
  }

  recordAttempt(idempotencyKey: string, attempt: DeliveryAttempt): void {
    const now = new Date().toISOString();
    this.db.prepare(`
      INSERT INTO delivery_attempts (
        idempotency_key, attempt_number, timestamp, status, provider_message_id, error_code, error_message
      ) VALUES (?, ?, ?, ?, ?, ?, ?)
    `).run(
      idempotencyKey,
      attempt.attempt_number,
      attempt.timestamp,
      attempt.status,
      attempt.provider_message_id,
      attempt.error_code,
      attempt.error_message
    );

    this.db.prepare(`
      UPDATE deliveries
      SET status = ?, provider_message_id = COALESCE(?, provider_message_id), updated_at = ?
      WHERE idempotency_key = ?
    `).run(
      attempt.status,
      attempt.provider_message_id,
      now,
      idempotencyKey
    );

    this.audit('DELIVERY_ATTEMPT', idempotencyKey, {
      attempt_number: attempt.attempt_number,
      status: attempt.status,
      provider_message_id: attempt.provider_message_id,
      error_code: attempt.error_code,
    });
  }

  updateDeliveryStatus(idempotencyKey: string, status: DeliveryStatus, providerMessageId?: string | null): void {
    const now = new Date().toISOString();
    this.db.prepare(`
      UPDATE deliveries
      SET status = ?, provider_message_id = COALESCE(?, provider_message_id), updated_at = ?
      WHERE idempotency_key = ?
    `).run(
      status,
      providerMessageId ?? null,
      now,
      idempotencyKey
    );

    this.audit('DELIVERY_STATUS_UPDATED', idempotencyKey, {
      status,
      provider_message_id: providerMessageId,
    });
  }

  getDelivery(idempotencyKey: string): DeliveryRecord | null {
    const row = this.db.prepare(`
      SELECT idempotency_key, recipient, content_hash, metadata_json, status, provider_message_id, created_at, updated_at
      FROM deliveries WHERE idempotency_key = ?
    `).get(idempotencyKey) as Record<string, unknown> | undefined;

    if (!row) return null;

    const attemptsRows = this.db.prepare(`
      SELECT attempt_number, timestamp, status, provider_message_id, error_code, error_message
      FROM delivery_attempts WHERE idempotency_key = ? ORDER BY attempt_number ASC
    `).all(idempotencyKey) as Record<string, unknown>[];

    const attempts: DeliveryAttempt[] = attemptsRows.map(a => ({
      attempt_number: Number(a.attempt_number),
      timestamp: String(a.timestamp),
      status: a.status as DeliveryStatus,
      provider_message_id: a.provider_message_id ? String(a.provider_message_id) : null,
      error_code: a.error_code ? String(a.error_code) : null,
      error_message: a.error_message ? String(a.error_message) : null,
    }));

    return {
      idempotency_key: String(row.idempotency_key),
      recipient: String(row.recipient),
      content_hash: String(row.content_hash),
      status: row.status as DeliveryStatus,
      provider_message_id: row.provider_message_id ? String(row.provider_message_id) : null,
      created_at: String(row.created_at),
      updated_at: String(row.updated_at),
      attempts,
      metadata: row.metadata_json ? (JSON.parse(String(row.metadata_json)) as Record<string, unknown>) : undefined,
    };
  }

  getPendingDeliveries(limit = 10): DeliveryRecord[] {
    const rows = this.db.prepare(`
      SELECT idempotency_key FROM deliveries
      WHERE status IN ('QUEUED', 'SENDING')
      ORDER BY created_at ASC LIMIT ?
    `).all(limit) as { idempotency_key: string }[];

    return rows.map(r => this.getDelivery(r.idempotency_key)!).filter(Boolean);
  }

  audit(action: string, entityId: string, details?: Record<string, unknown>): void {
    const now = new Date().toISOString();
    this.db.prepare(`
      INSERT INTO audit_events (timestamp, action, entity_id, details_json)
      VALUES (?, ?, ?, ?)
    `).run(
      now,
      action,
      entityId,
      details ? JSON.stringify(details) : null
    );
  }

  getAuditEvents(limit = 50): Array<{ id: number; timestamp: string; action: string; entity_id: string; details: unknown }> {
    const rows = this.db.prepare(`
      SELECT id, timestamp, action, entity_id, details_json
      FROM audit_events ORDER BY id DESC LIMIT ?
    `).all(limit) as Record<string, unknown>[];

    return rows.map(r => ({
      id: Number(r.id),
      timestamp: String(r.timestamp),
      action: String(r.action),
      entity_id: String(r.entity_id),
      details: r.details_json ? JSON.parse(String(r.details_json)) : null,
    }));
  }

  getStats(): { queued: number; sent: number; delivered: number; failed: number } {
    const rows = this.db.prepare(`
      SELECT status, COUNT(*) as cnt FROM deliveries GROUP BY status
    `).all() as { status: string; cnt: number }[];

    const stats = { queued: 0, sent: 0, delivered: 0, failed: 0 };
    for (const r of rows) {
      if (r.status === 'QUEUED' || r.status === 'SENDING') stats.queued += r.cnt;
      else if (r.status === 'SENT' || r.status === 'ACCEPTED') stats.sent += r.cnt;
      else if (r.status === 'DELIVERED' || r.status === 'READ') stats.delivered += r.cnt;
      else if (r.status === 'FAILED') stats.failed += r.cnt;
    }
    return stats;
  }

  checkAndRecordNonce(nonce: string, ttlMs = 300_000, now = Date.now()): boolean {
    this.pruneNonces(ttlMs, now);
    if (!nonce || nonce.length < 8 || nonce.length > 128) {
      return false;
    }
    const cutoff = now - ttlMs;
    const existing = this.db.prepare('SELECT created_at FROM nonces WHERE nonce = ?').get(nonce) as { created_at: number } | undefined;
    if (existing) {
      if (existing.created_at >= cutoff) {
        return false; // Replay detected!
      }
      this.db.prepare('UPDATE nonces SET created_at = ? WHERE nonce = ?').run(now, nonce);
      return true;
    }
    try {
      this.db.prepare('INSERT INTO nonces (nonce, created_at) VALUES (?, ?)').run(nonce, now);
      return true;
    } catch {
      return false;
    }
  }

  pruneNonces(ttlMs = 300_000, now = Date.now()): void {
    const cutoff = now - ttlMs;
    this.db.prepare('DELETE FROM nonces WHERE created_at < ?').run(cutoff);
  }

  getTrialBudget(trialId: string): TrialBudgetRecord | null {
    const row = this.db.prepare(`
      SELECT trial_id, allowed_sender, allowed_recipient, max_submissions, consumed_count,
             status, provider_message_id, content_hash, error_message, reserved_at,
             submitted_at, created_at, updated_at
      FROM trial_budget WHERE trial_id = ?
    `).get(trialId) as Record<string, unknown> | undefined;

    if (!row) return null;

    return {
      trial_id: String(row.trial_id),
      allowed_sender: String(row.allowed_sender),
      allowed_recipient: String(row.allowed_recipient),
      max_submissions: Number(row.max_submissions),
      consumed_count: Number(row.consumed_count),
      status: row.status as TrialBudgetRecord['status'],
      provider_message_id: row.provider_message_id ? String(row.provider_message_id) : null,
      content_hash: row.content_hash ? String(row.content_hash) : null,
      error_message: row.error_message ? String(row.error_message) : null,
      reserved_at: row.reserved_at ? String(row.reserved_at) : null,
      submitted_at: row.submitted_at ? String(row.submitted_at) : null,
      created_at: String(row.created_at),
      updated_at: String(row.updated_at),
    };
  }

  reserveTrialBudget(
    trialId: string,
    sender: string,
    recipient: string,
    contentHash: string,
    maxSubmissions = 1
  ): { allowed: boolean; reason?: string; status?: string; provider_id?: string | null } {
    const normalizedTrialId = (trialId || '').trim();
    if (!normalizedTrialId) {
      return { allowed: false, reason: 'TRIAL_ID_REQUIRED' };
    }

    const now = new Date().toISOString();
    this.db.exec('BEGIN IMMEDIATE');
    try {
      // Cross-trial-ID guard: if any other trial budget in this store has already been
      // consumed or exhausted, changing BICONNECT_TRIAL_ID must not mint fresh send budget.
      const priorConsumed = this.db.prepare(`
        SELECT trial_id, status, provider_message_id, consumed_count, max_submissions
        FROM trial_budget
        WHERE trial_id != ?
          AND (consumed_count >= max_submissions OR status IN ('RESERVED', 'SUBMITTED', 'UNKNOWN', 'EXHAUSTED'))
        LIMIT 1
      `).get(normalizedTrialId) as Record<string, unknown> | undefined;

      if (priorConsumed) {
        this.db.exec('ROLLBACK');
        return {
          allowed: false,
          reason: 'TRIAL_AUTHORIZATION_ALREADY_CONSUMED',
          status: String(priorConsumed.status),
          provider_id: priorConsumed.provider_message_id ? String(priorConsumed.provider_message_id) : null,
        };
      }

      const existing = this.getTrialBudget(normalizedTrialId);

      if (existing) {
        if (existing.allowed_sender !== sender) {
          this.db.exec('ROLLBACK');
          return { allowed: false, reason: 'TRIAL_SENDER_MISMATCH' };
        }
        if (existing.allowed_recipient !== recipient) {
          this.db.exec('ROLLBACK');
          return { allowed: false, reason: 'TRIAL_RECIPIENT_MISMATCH' };
        }
        if (
          existing.consumed_count >= existing.max_submissions ||
          existing.status === 'EXHAUSTED' ||
          existing.status === 'SUBMITTED' ||
          existing.status === 'UNKNOWN' ||
          existing.status === 'RESERVED'
        ) {
          this.db.exec('ROLLBACK');
          return {
            allowed: false,
            reason: 'TRIAL_BUDGET_EXHAUSTED',
            status: existing.status,
            provider_id: existing.provider_message_id,
          };
        }
        this.db.prepare(`
          UPDATE trial_budget
          SET consumed_count = consumed_count + 1,
              status = 'RESERVED',
              content_hash = ?,
              reserved_at = ?,
              updated_at = ?
          WHERE trial_id = ?
        `).run(contentHash, now, now, normalizedTrialId);
        this.db.exec('COMMIT');
        this.audit('TRIAL_BUDGET_RESERVED', normalizedTrialId, { sender, recipient, content_hash: contentHash });
        return { allowed: true, status: 'RESERVED' };
      }

      this.db.prepare(`
        INSERT INTO trial_budget (
          trial_id, allowed_sender, allowed_recipient, max_submissions,
          consumed_count, status, provider_message_id, content_hash,
          error_message, reserved_at, submitted_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, 1, 'RESERVED', NULL, ?, NULL, ?, NULL, ?, ?)
      `).run(
        normalizedTrialId,
        sender,
        recipient,
        maxSubmissions,
        contentHash,
        now,
        now,
        now
      );
      this.db.exec('COMMIT');
      this.audit('TRIAL_BUDGET_RESERVED', normalizedTrialId, { sender, recipient, content_hash: contentHash });
      return { allowed: true, status: 'RESERVED' };
    } catch (err) {
      try {
        this.db.exec('ROLLBACK');
      } catch {
        // ignore rollback error
      }
      throw err;
    }
  }

  updateTrialBudgetResult(
    trialId: string,
    status: 'SUBMITTED' | 'FAILED' | 'UNKNOWN',
    providerMessageId?: string | null,
    errorMessage?: string | null
  ): void {
    const now = new Date().toISOString();
    this.db.prepare(`
      UPDATE trial_budget
      SET status = ?,
          provider_message_id = COALESCE(?, provider_message_id),
          error_message = COALESCE(?, error_message),
          submitted_at = COALESCE(submitted_at, ?),
          updated_at = ?
      WHERE trial_id = ?
    `).run(
      status,
      providerMessageId ?? null,
      errorMessage ?? null,
      now,
      now,
      trialId
    );
    this.audit('TRIAL_BUDGET_RESULT', trialId, { status, provider_message_id: providerMessageId, error_message: errorMessage });
  }

  recordInboundIfNew(
    eventId: string,
    sender: string,
    messageType: string,
    source: string,
    processedStatus: string,
    details?: Record<string, unknown>,
    payloadHash?: string
  ): { isNew: boolean } {
    const cleanId = (eventId || '').trim();
    if (!cleanId) {
      throw new Error('INBOUND_EVENT_ID_REQUIRED');
    }
    const now = new Date().toISOString();
    const res = this.db.prepare(`
      INSERT OR IGNORE INTO inbound_events (
        event_id, sender, message_type, source, processed_status, details_json,
        payload_hash, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      cleanId,
      sender,
      messageType,
      source,
      processedStatus,
      details ? JSON.stringify(details) : null,
      payloadHash ?? null,
      now,
      now
    );
    return { isNew: Number(res.changes ?? 0) > 0 };
  }

  getInboundEvent(eventId: string): {
    event_id: string;
    sender: string;
    message_type: string;
    source: string;
    processed_status: string;
    payload_hash: string | null;
    updated_at: string;
  } | null {
    const row = this.db.prepare(`
      SELECT event_id, sender, message_type, source, processed_status, payload_hash, updated_at
      FROM inbound_events WHERE event_id = ?
    `).get(eventId) as {
      event_id: string;
      sender: string;
      message_type: string;
      source: string;
      processed_status: string;
      payload_hash: string | null;
      updated_at: string;
    } | undefined;
    return row ?? null;
  }

  updateInboundStatus(eventId: string, processedStatus: string, details?: Record<string, unknown>): void {
    this.db.prepare(`
      UPDATE inbound_events
      SET processed_status = ?, details_json = COALESCE(?, details_json), updated_at = ?
      WHERE event_id = ?
    `).run(processedStatus, details ? JSON.stringify(details) : null, new Date().toISOString(), eventId);
  }

  getInboundStats(): { total: number; by_status: Record<string, number> } {
    const rows = this.db.prepare(`
      SELECT processed_status, COUNT(*) as cnt FROM inbound_events GROUP BY processed_status
    `).all() as { processed_status: string; cnt: number }[];
    let total = 0;
    const by_status: Record<string, number> = {};
    for (const r of rows) {
      const count = Number(r.cnt || 0);
      by_status[String(r.processed_status)] = count;
      total += count;
    }
    return { total, by_status };
  }

  private mapPilotAuthorizationRow(row: Record<string, unknown>): PilotAuthorizationRecord {
    return {
      pilot_id: String(row.pilot_id),
      approved_sender: String(row.approved_sender),
      approved_recipient: String(row.approved_recipient),
      sender_ownership_confirmed: Number(row.sender_ownership_confirmed) === 1,
      recipient_consent_confirmed: Number(row.recipient_consent_confirmed) === 1,
      inbound_replies_authorized: Number(row.inbound_replies_authorized) === 1,
      permitted_actions: JSON.parse(String(row.permitted_actions_json || '[]')) as string[],
      max_outbound_messages: Number(row.max_outbound_messages),
      consumed_outbound_messages: Number(row.consumed_outbound_messages),
      status: row.status as PilotAuthorizationRecord['status'],
      transport_mode: row.transport_mode as PilotAuthorizationRecord['transport_mode'],
      operator_reference: row.operator_reference ? String(row.operator_reference) : null,
      starts_at: String(row.starts_at),
      expires_at: String(row.expires_at),
      last_provider_message_id: row.last_provider_message_id ? String(row.last_provider_message_id) : null,
      last_error: row.last_error ? String(row.last_error) : null,
      permitted_commands: (() => {
        try {
          const parsed = JSON.parse(String(row.permitted_commands_json || '["halo","katalog"]'));
          return Array.isArray(parsed) ? parsed.map((v) => String(v).trim().toLowerCase()).filter(Boolean) : ['halo', 'katalog'];
        } catch {
          return ['halo', 'katalog'];
        }
      })(),
      created_at: String(row.created_at),
      updated_at: String(row.updated_at),
    } as PilotAuthorizationRecord & { permitted_commands: string[] };
  }

  getPilotAuthorization(pilotId: string): (PilotAuthorizationRecord & { permitted_commands?: string[] }) | null {
    const row = this.db.prepare(`SELECT * FROM pilot_authorizations WHERE pilot_id = ?`).get(pilotId) as
      | Record<string, unknown>
      | undefined;
    return row ? this.mapPilotAuthorizationRow(row) : null;
  }

  upsertPilotAuthorization(input: {
    pilot_id: string;
    approved_sender: string;
    approved_recipient: string;
    sender_ownership_confirmed: boolean;
    recipient_consent_confirmed: boolean;
    inbound_replies_authorized: boolean;
    permitted_actions: string[];
    max_outbound_messages: number;
    status?: PilotAuthorizationRecord['status'];
    transport_mode: PilotAuthorizationRecord['transport_mode'];
    operator_reference?: string | null;
    permitted_commands?: string[];
    starts_at?: string;
    expires_at: string;
  }): PilotAuthorizationRecord {
    const cleanPilotId = (input.pilot_id || '').trim();
    if (!cleanPilotId || cleanPilotId.toUpperCase().startsWith('TRIAL-M30-4')) {
      throw new Error('INVALID_PILOT_ID: Must provide a distinct non-M30.4 pilot identifier.');
    }
    if (!Number.isInteger(input.max_outbound_messages) || input.max_outbound_messages < 1 || input.max_outbound_messages > 25) {
      throw new Error('INVALID_MAX_OUTBOUND: Bounded pilot max_outbound_messages must be between 1 and 25.');
    }
    const startsAt = input.starts_at ?? new Date().toISOString();
    const startEpoch = Date.parse(startsAt);
    const expiryEpoch = Date.parse(input.expires_at);
    if (
      !Number.isFinite(startEpoch) ||
      !Number.isFinite(expiryEpoch) ||
      !/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(startsAt) ||
      !/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(input.expires_at) ||
      startEpoch >= expiryEpoch ||
      expiryEpoch - startEpoch > 24 * 60 * 60 * 1000
    ) {
      throw new Error('INVALID_PILOT_WINDOW: Start and expiry must be offset-aware timestamps within a 24-hour window.');
    }
    const existing = this.getPilotAuthorization(cleanPilotId);
    if (existing && (existing.consumed_outbound_messages > 0 || existing.status === 'EXHAUSTED' || existing.status === 'FAILED_UNKNOWN')) {
      throw new Error('PILOT_BUDGET_IMMUTABLE: Cannot reset or mutate a pilot authorization that has consumed budget or locked.');
    }
    const now = new Date().toISOString();
    const initialStatus = input.status ?? 'APPROVED';
    this.db.prepare(`
      INSERT INTO pilot_authorizations (
        pilot_id, approved_sender, approved_recipient, sender_ownership_confirmed,
        recipient_consent_confirmed, inbound_replies_authorized, permitted_actions_json,
        permitted_commands_json,
        max_outbound_messages, consumed_outbound_messages, status, transport_mode,
        operator_reference, starts_at, expires_at, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(pilot_id) DO UPDATE SET
        approved_sender = excluded.approved_sender,
        approved_recipient = excluded.approved_recipient,
        sender_ownership_confirmed = excluded.sender_ownership_confirmed,
        recipient_consent_confirmed = excluded.recipient_consent_confirmed,
        inbound_replies_authorized = excluded.inbound_replies_authorized,
        permitted_actions_json = excluded.permitted_actions_json,
        permitted_commands_json = excluded.permitted_commands_json,
        max_outbound_messages = excluded.max_outbound_messages,
        status = excluded.status,
        transport_mode = excluded.transport_mode,
        operator_reference = excluded.operator_reference,
        starts_at = excluded.starts_at,
        expires_at = excluded.expires_at,
        updated_at = excluded.updated_at
    `).run(
      cleanPilotId,
      input.approved_sender.replace(/\D/g, ''),
      input.approved_recipient.replace(/\D/g, ''),
      input.sender_ownership_confirmed ? 1 : 0,
      input.recipient_consent_confirmed ? 1 : 0,
      input.inbound_replies_authorized ? 1 : 0,
      JSON.stringify(input.permitted_actions),
      JSON.stringify((input.permitted_commands ?? ['halo', 'katalog']).map((c) => String(c).trim().toLowerCase()).filter(Boolean)),
      input.max_outbound_messages,
      initialStatus,
      input.transport_mode,
      input.operator_reference ?? null,
      startsAt,
      input.expires_at,
      now,
      now
    );
    this.audit('PILOT_AUTHORIZATION_RECORDED', cleanPilotId, {
      status: initialStatus,
      max_outbound_messages: input.max_outbound_messages,
      inbound_replies_authorized: input.inbound_replies_authorized,
    });
    return this.getPilotAuthorization(cleanPilotId)!;
  }

  lockPilotAuthorization(pilotId: string, reason: string): void {
    const now = new Date().toISOString();
    this.db.prepare(`
      UPDATE pilot_authorizations
      SET status = 'LOCKED', last_error = ?, updated_at = ?
      WHERE pilot_id = ?
    `).run(reason, now, pilotId);
    this.audit('PILOT_AUTHORIZATION_LOCKED', pilotId, { reason });
  }

  reservePilotOutboundBudget(
    pilotId: string,
    sender: string,
    recipient: string,
    action: string,
    nowIso = new Date().toISOString()
  ): { allowed: boolean; reason?: string; status?: string; remaining?: number } {
    const cleanPilotId = (pilotId || '').trim();
    if (!cleanPilotId || cleanPilotId.toUpperCase().startsWith('TRIAL-M30-4')) {
      return { allowed: false, reason: 'HISTORICAL_TRIAL_EXHAUSTED' };
    }
    this.db.exec('BEGIN IMMEDIATE');
    try {
      const auth = this.getPilotAuthorization(cleanPilotId);
      if (!auth) {
        this.db.exec('ROLLBACK');
        return { allowed: false, reason: 'PILOT_AUTHORIZATION_NOT_FOUND' };
      }
      if (!auth.sender_ownership_confirmed || !auth.recipient_consent_confirmed) {
        this.db.exec('ROLLBACK');
        return { allowed: false, reason: 'PILOT_CONSENT_OR_OWNERSHIP_UNCONFIRMED', status: auth.status };
      }
      if (!['APPROVED', 'ACTIVE'].includes(auth.status)) {
        this.db.exec('ROLLBACK');
        return { allowed: false, reason: `PILOT_NOT_ACTIVE_${auth.status}`, status: auth.status };
      }
      const startEpoch = Date.parse(auth.starts_at);
      const expiryEpoch = Date.parse(auth.expires_at);
      const nowEpoch = Date.parse(nowIso);
      if (!Number.isFinite(startEpoch) || !Number.isFinite(expiryEpoch) || !Number.isFinite(nowEpoch) || startEpoch >= expiryEpoch) {
        this.db.prepare(`UPDATE pilot_authorizations SET status = 'LOCKED', last_error = 'PILOT_WINDOW_INVALID', updated_at = ? WHERE pilot_id = ?`).run(nowIso, cleanPilotId);
        this.db.exec('COMMIT');
        this.audit('PILOT_WINDOW_REJECTED', cleanPilotId, { reason: 'PILOT_WINDOW_INVALID' });
        return { allowed: false, reason: 'PILOT_WINDOW_INVALID', status: 'LOCKED' };
      }
      if (nowEpoch < startEpoch) {
        this.db.exec('ROLLBACK');
        this.audit('PILOT_OUTBOUND_BLOCKED', cleanPilotId, { reason: 'PILOT_NOT_STARTED', starts_at: auth.starts_at });
        return { allowed: false, reason: 'PILOT_NOT_STARTED', status: auth.status };
      }
      if (nowEpoch >= expiryEpoch) {
        this.db.prepare(`UPDATE pilot_authorizations SET status = 'LOCKED', last_error = 'PILOT_EXPIRED', updated_at = ? WHERE pilot_id = ?`).run(nowIso, cleanPilotId);
        this.db.exec('COMMIT');
        this.audit('PILOT_WINDOW_REJECTED', cleanPilotId, { reason: 'PILOT_EXPIRED', expires_at: auth.expires_at });
        return { allowed: false, reason: 'PILOT_EXPIRED', status: 'LOCKED' };
      }
      if (auth.approved_sender !== sender) {
        this.db.exec('ROLLBACK');
        return { allowed: false, reason: 'PILOT_SENDER_MISMATCH', status: auth.status };
      }
      if (auth.approved_recipient !== recipient) {
        this.db.exec('ROLLBACK');
        return { allowed: false, reason: 'PILOT_RECIPIENT_MISMATCH', status: auth.status };
      }
      if (Date.parse(auth.expires_at) <= Date.parse(nowIso)) {
        this.db.prepare(`UPDATE pilot_authorizations SET status = 'LOCKED', last_error = 'PILOT_EXPIRED', updated_at = ? WHERE pilot_id = ?`).run(nowIso, cleanPilotId);
        this.db.exec('COMMIT');
        return { allowed: false, reason: 'PILOT_EXPIRED', status: 'LOCKED' };
      }
      if (!auth.permitted_actions.includes(action)) {
        this.db.exec('ROLLBACK');
        return { allowed: false, reason: 'PILOT_ACTION_NOT_PERMITTED', status: auth.status };
      }
      if (action === 'bot_reply' && !auth.inbound_replies_authorized) {
        this.db.exec('ROLLBACK');
        return { allowed: false, reason: 'PILOT_INBOUND_REPLIES_NOT_AUTHORIZED', status: auth.status };
      }
      if (auth.consumed_outbound_messages >= auth.max_outbound_messages) {
        this.db.prepare(`UPDATE pilot_authorizations SET status = 'EXHAUSTED', updated_at = ? WHERE pilot_id = ?`).run(nowIso, cleanPilotId);
        this.db.exec('COMMIT');
        return { allowed: false, reason: 'PILOT_BUDGET_EXHAUSTED', status: 'EXHAUSTED', remaining: 0 };
      }

      const nextCount = auth.consumed_outbound_messages + 1;
      const nextStatus = nextCount >= auth.max_outbound_messages ? 'EXHAUSTED' : 'ACTIVE';
      this.db.prepare(`
        UPDATE pilot_authorizations
        SET consumed_outbound_messages = ?, status = ?, updated_at = ?
        WHERE pilot_id = ?
      `).run(nextCount, nextStatus, nowIso, cleanPilotId);
      this.db.exec('COMMIT');
      this.audit('PILOT_OUTBOUND_RESERVED', cleanPilotId, {
        action,
        consumed: nextCount,
        max: auth.max_outbound_messages,
        status: nextStatus,
      });
      if (nextStatus === 'EXHAUSTED') {
        this.audit('PILOT_AUTO_EXHAUSTED_SHUTDOWN', cleanPilotId, {
          consumed: nextCount,
          max: auth.max_outbound_messages,
        });
      }
      return { allowed: true, status: nextStatus, remaining: auth.max_outbound_messages - nextCount };
    } catch (err) {
      try {
        this.db.exec('ROLLBACK');
      } catch {
        // ignore
      }
      throw err;
    }
  }

  recordPilotOutboundOutcome(
    pilotId: string,
    outcome: 'SUBMITTED' | 'FAILED_UNKNOWN',
    providerMessageId?: string | null,
    errorMessage?: string | null
  ): void {
    const now = new Date().toISOString();
    if (outcome === 'FAILED_UNKNOWN') {
      // Fail-closed: ambiguous/failed live send locks authorization against automatic retries.
      this.db.prepare(`
        UPDATE pilot_authorizations
        SET status = 'FAILED_UNKNOWN', last_error = COALESCE(?, last_error), updated_at = ?
        WHERE pilot_id = ?
      `).run(errorMessage ?? 'UNKNOWN_TRANSPORT_OUTCOME', now, pilotId);
    } else if (providerMessageId) {
      this.db.prepare(`
        UPDATE pilot_authorizations
        SET last_provider_message_id = ?, updated_at = ?
        WHERE pilot_id = ?
      `).run(providerMessageId, now, pilotId);
    }
    this.audit('PILOT_OUTBOUND_OUTCOME', pilotId, { outcome, provider_message_id: providerMessageId, error_message: errorMessage });
  }

  grantPairingOnlyAuthorization(params: {
    target_phone: string;
    ttl_seconds?: number;
    operator_reference?: string;
  }): {
    auth_id: string;
    target_phone: string;
    mode: 'PAIRING_ONLY_QR';
    status: 'ACTIVE';
    expires_at: string;
    operator_reference: string | null;
    created_at: string;
    closed_at: string | null;
  } {
    const cleanPhone = String(params.target_phone || '').replace(/\D/g, '');
    if (cleanPhone !== '6285121114667') {
      throw new Error(`UNAUTHORIZED_PAIRING_TARGET: Pairing-only authorization restricted strictly to 6285121114667, got ${cleanPhone}.`);
    }
    const rawTtl = Number(params.ttl_seconds ?? 180);
    const boundedTtl = Number.isFinite(rawTtl) ? Math.max(30, Math.min(600, Math.floor(rawTtl))) : 180;
    const now = new Date();
    const nowIso = now.toISOString();
    const expiresIso = new Date(now.getTime() + boundedTtl * 1000).toISOString();
    const authId = `PAIR-ONLY-${Date.now()}-${randomBytes(4).toString('hex')}`;
    const opRef = params.operator_reference ? String(params.operator_reference).slice(0, 120) : null;

    this.db.exec('BEGIN IMMEDIATE');
    try {
      this.db
        .prepare(`UPDATE pairing_authorizations SET status = 'CLOSED', closed_at = ? WHERE status = 'ACTIVE'`)
        .run(nowIso);
      this.db
        .prepare(`
          INSERT INTO pairing_authorizations (
            auth_id, target_phone, mode, status, expires_at, operator_reference, created_at, closed_at
          ) VALUES (?, ?, 'PAIRING_ONLY_QR', 'ACTIVE', ?, ?, ?, NULL)
        `)
        .run(authId, cleanPhone, expiresIso, opRef, nowIso);
      this.db.exec('COMMIT');
    } catch (err) {
      try {
        this.db.exec('ROLLBACK');
      } catch {
        // safe ignore
      }
      throw err;
    }

    this.audit('PAIRING_ONLY_AUTHORIZATION_GRANTED', authId, {
      target_masked: `${cleanPhone.slice(0, 4)}***${cleanPhone.slice(-4)}`,
      ttl_seconds: boundedTtl,
      expires_at: expiresIso,
      outbound_blocked: true,
    });

    return {
      auth_id: authId,
      target_phone: cleanPhone,
      mode: 'PAIRING_ONLY_QR',
      status: 'ACTIVE',
      expires_at: expiresIso,
      operator_reference: opRef,
      created_at: nowIso,
      closed_at: null,
    };
  }

  getActivePairingOnlyAuthorization(
    targetPhone: string,
    nowIso: string = new Date().toISOString()
  ): {
    auth_id: string;
    target_phone: string;
    mode: string;
    status: string;
    expires_at: string;
    operator_reference: string | null;
    created_at: string;
    closed_at: string | null;
  } | null {
    const cleanPhone = String(targetPhone || '').replace(/\D/g, '');
    if (cleanPhone !== '6285121114667') {
      return null;
    }
    const row = this.db
      .prepare(`
        SELECT auth_id, target_phone, mode, status, expires_at, operator_reference, created_at, closed_at
        FROM pairing_authorizations
        WHERE target_phone = ? AND mode = 'PAIRING_ONLY_QR' AND status = 'ACTIVE'
        ORDER BY created_at DESC
        LIMIT 1
      `)
      .get(cleanPhone) as
      | {
          auth_id: string;
          target_phone: string;
          mode: string;
          status: string;
          expires_at: string;
          operator_reference: string | null;
          created_at: string;
          closed_at: string | null;
        }
      | undefined;

    if (!row) {
      return null;
    }
    if (Date.parse(row.expires_at) <= Date.parse(nowIso)) {
      this.db
        .prepare(`UPDATE pairing_authorizations SET status = 'EXPIRED', closed_at = ? WHERE auth_id = ?`)
        .run(nowIso, row.auth_id);
      this.audit('PAIRING_ONLY_AUTHORIZATION_EXPIRED', row.auth_id, {
        expired_at: row.expires_at,
      });
      return null;
    }
    return row;
  }

  closePairingOnlyAuthorization(authId?: string, reason: string = 'OPERATOR_COMPLETED'): number {
    const nowIso = new Date().toISOString();
    const res = authId
      ? this.db
          .prepare(`UPDATE pairing_authorizations SET status = 'CLOSED', closed_at = ? WHERE auth_id = ? AND status = 'ACTIVE'`)
          .run(nowIso, authId)
      : this.db
          .prepare(`UPDATE pairing_authorizations SET status = 'CLOSED', closed_at = ? WHERE status = 'ACTIVE'`)
          .run(nowIso);
    const changes = Number((res as { changes?: number }).changes ?? 0);
    if (changes > 0) {
      this.audit('PAIRING_ONLY_AUTHORIZATION_CLOSED', authId ?? 'all', {
        closed_count: changes,
        reason,
      });
    }
    return changes;
  }

  getActiveScopedPilotAuthorization(
    pilotId: string,
    approvedSender: string,
    approvedRecipient: string,
    nowIso: string = new Date().toISOString()
  ): (PilotAuthorizationRecord & { permitted_commands: string[] }) | null {
    const cleanPilotId = String(pilotId || '').trim();
    if (cleanPilotId !== 'PILOT-M34-1-CATALOG-001') {
      return null;
    }
    const auth = this.getPilotAuthorization(cleanPilotId);
    if (!auth) {
      return null;
    }
    if (!auth.sender_ownership_confirmed || !auth.recipient_consent_confirmed || !auth.inbound_replies_authorized) {
      return null;
    }
    if (auth.approved_sender !== approvedSender.replace(/\D/g, '') || auth.approved_recipient !== approvedRecipient.replace(/\D/g, '')) {
      return null;
    }
    if (auth.max_outbound_messages < 1 || auth.max_outbound_messages > 2) {
      return null;
    }
    if (!['APPROVED', 'ACTIVE'].includes(auth.status)) {
      return null;
    }
    if (auth.permitted_actions.length !== 1 || auth.permitted_actions[0] !== 'bot_reply') {
      return null;
    }
    const startEpoch = Date.parse(auth.starts_at);
    const expiryEpoch = Date.parse(auth.expires_at);
    const nowEpoch = Date.parse(nowIso);
    if (!Number.isFinite(startEpoch) || !Number.isFinite(expiryEpoch) || !Number.isFinite(nowEpoch) || startEpoch >= expiryEpoch) {
      this.lockPilotAuthorization(cleanPilotId, 'PILOT_WINDOW_INVALID');
      return null;
    }
    if (nowEpoch < startEpoch) {
      return null;
    }
    if (expiryEpoch <= nowEpoch) {
      this.lockPilotAuthorization(cleanPilotId, 'PILOT_EXPIRED');
      return null;
    }
    if (auth.consumed_outbound_messages >= auth.max_outbound_messages) {
      this.db
        .prepare(`UPDATE pilot_authorizations SET status = 'EXHAUSTED', updated_at = ? WHERE pilot_id = ?`)
        .run(nowIso, cleanPilotId);
      this.audit('PILOT_AUTO_EXHAUSTED_SHUTDOWN', cleanPilotId, {
        consumed: auth.consumed_outbound_messages,
        max: auth.max_outbound_messages,
      });
      return null;
    }
    const cmds = Array.isArray(auth.permitted_commands) && auth.permitted_commands.length > 0
      ? auth.permitted_commands
      : ['halo', 'katalog'];
    return { ...auth, permitted_commands: cmds };
  }

  getRecentDeliveries(limit: number = 20): Array<{
    idempotency_key: string;
    recipient_masked: string;
    status: string;
    provider_message_id: string | null;
    metadata_json: string | null;
    created_at: string;
    updated_at: string;
  }> {
    const rows = this.db
      .prepare(`
        SELECT idempotency_key, recipient, status, provider_message_id, metadata_json, created_at, updated_at
        FROM deliveries
        ORDER BY created_at DESC
        LIMIT ?
      `)
      .all(limit) as Array<Record<string, unknown>>;
    return rows.map((r) => {
      const recip = String(r.recipient || '');
      const masked = recip.length >= 7 ? `${recip.slice(0, 3)}***${recip.slice(-4)}` : '***';
      return {
        idempotency_key: String(r.idempotency_key),
        recipient_masked: masked,
        status: String(r.status),
        provider_message_id: r.provider_message_id ? String(r.provider_message_id) : null,
        metadata_json: r.metadata_json ? String(r.metadata_json) : null,
        created_at: String(r.created_at),
        updated_at: String(r.updated_at),
      };
    });
  }

  getRecentInboundEvents(limit: number = 20): Array<{
    event_id: string;
    sender_masked: string;
    message_type: string;
    source: string;
    processed_status: string;
    details_json: string | null;
    created_at: string;
  }> {
    const rows = this.db
      .prepare(`
        SELECT event_id, sender, message_type, source, processed_status, details_json, created_at
        FROM inbound_events
        ORDER BY created_at DESC
        LIMIT ?
      `)
      .all(limit) as Array<Record<string, unknown>>;
    return rows.map((r) => {
      const sender = String(r.sender || '');
      const masked = sender.length >= 7 ? `${sender.slice(0, 3)}***${sender.slice(-4)}` : '***';
      return {
        event_id: String(r.event_id),
        sender_masked: masked,
        message_type: String(r.message_type),
        source: String(r.source),
        processed_status: String(r.processed_status),
        details_json: r.details_json ? String(r.details_json) : null,
        created_at: String(r.created_at),
      };
    });
  }

  close(): void {
    try {
      this.db.close();
    } catch {
      // safe ignore if already closed
    }
  }
}
