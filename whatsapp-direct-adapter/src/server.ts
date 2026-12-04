/**
 * BICONNECT M29 - WhatsApp Direct Adapter HTTP Server
 * Loopback-only authenticated HTTP service for FastAPI <-> WhatsApp transport communication.
 */
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http';
import { createHash, randomUUID } from 'node:crypto';
import type { AdapterConfig } from './config.ts';
import { BLOCKED_PRODUCTION_PHONE, REVOKED_TEST_SENDERS, AUTHORIZED_TRIAL_SENDER, isEmergencyStopActive } from './config.ts';
import { NonceTracker, computeSignature, maskPhone, redactPayload, verifyServiceToken, verifySignature } from './security.ts';
import { AdapterStore } from './store.ts';
import type { BaileysInteractivePayload, DeliveryRecord, DeliveryStatus, InboundBridgeResult, InboundMessageEvent, OutboundDeliveryRequest } from './types.ts';
import type { WhatsAppTransport } from './transport/interface.ts';
import { MockTransport } from './transport/mock_transport.ts';
import { BAILEYS_INTERACTIVE_COMPATIBILITY, BaileysTransport } from './transport/baileys_transport.ts';

export class InboundRateLimiter {
  private windows = new Map<string, number[]>();
  readonly maxPerMinute: number;

  constructor(maxPerMinute = 30) {
    this.maxPerMinute = maxPerMinute;
  }

  allow(sender: string, now = Date.now()): boolean {
    const cutoff = now - 60_000;
    const recent = (this.windows.get(sender) || []).filter((ts) => ts > cutoff);
    if (recent.length >= this.maxPerMinute) {
      this.windows.set(sender, recent);
      return false;
    }
    recent.push(now);
    this.windows.set(sender, recent);
    return true;
  }
}

export class RecipientRateLimiter {
  private lastSend = new Map<string, number>();
  readonly minIntervalMs: number;

  constructor(minIntervalMs = 3000) {
    this.minIntervalMs = minIntervalMs;
  }

  async acquire(recipient: string): Promise<void> {
    if (this.minIntervalMs <= 0) return;
    const now = Date.now();
    const last = this.lastSend.get(recipient) || 0;
    const elapsed = now - last;
    if (elapsed < this.minIntervalMs) {
      const waitTime = this.minIntervalMs - elapsed;
      await new Promise((resolve) => setTimeout(resolve, waitTime));
    }
    this.lastSend.set(recipient, Date.now());
  }

  clear(): void {
    this.lastSend.clear();
  }
}

export class AdapterServer {
  readonly config: AdapterConfig;
  readonly store: AdapterStore;
  readonly transport: WhatsAppTransport;
  readonly nonceTracker: NonceTracker;
  readonly rateLimiter: RecipientRateLimiter;
  readonly inboundRateLimiter: InboundRateLimiter;
  private inboundForwarder?: (event: InboundMessageEvent) => Promise<{
    reply_text?: string;
    reply_phase?: string;
    interactive?: BaileysInteractivePayload | null;
  } | void>;
  private lastInboundResult?: InboundBridgeResult;
  private server?: ReturnType<typeof createServer>;
  private running = false;
  private startTime = Date.now();
  private processedCount = 0;
  private pendingBackendSync = false;
  private lastBackendSyncOk: boolean | null = null;
  private lastBackendSyncAt: string | null = null;
  private lastBackendSyncError: string | null = null;
  private syncTimer?: ReturnType<typeof setInterval>;

  constructor(config: AdapterConfig, store?: AdapterStore, transport?: WhatsAppTransport) {
    this.config = config;
    this.store = store ?? new AdapterStore(config.storagePath, config.encryptionKey);
    this.nonceTracker = new NonceTracker(300_000, this.store);
    const rateLimitInterval = config.mode === 'EXPERIMENTAL_BAILEYS' ? 3000 : 0;
    this.rateLimiter = new RecipientRateLimiter(rateLimitInterval);
    this.inboundRateLimiter = new InboundRateLimiter(config.inboundRateLimitPerMinute ?? 30);

    if (transport) {
      this.transport = transport;
    } else if (config.mode === 'EXPERIMENTAL_BAILEYS') {
      this.transport = new BaileysTransport(config);
    } else {
      this.transport = new MockTransport();
    }

    this.transport.onIncoming(async (event) => {
      this.lastInboundResult = await this.processInboundEvent(event);
    });

    this.transport.onConnectionUpdate?.(async (event) => {
      this.store.audit('TRANSPORT_CONNECTION_UPDATE', 'system', {
        connection: event.connection,
        authenticated_masked: maskPhone(event.authenticatedPhone),
        session_valid: event.sessionValid,
      });
      if (event.connection === 'open' || event.connection === 'rejected_wrong_number' || event.connection === 'rejected_unknown_identity') {
        this.store.closePairingOnlyAuthorization(
          undefined,
          event.connection === 'open' ? 'AUTO_CLOSED_ON_OPEN' : 'AUTO_CLOSED_ON_IDENTITY_REJECTION'
        );
      }
      if (!this.config.baileysBotCatalogAutoInit || !this.config.backendWebhookUrl) {
        return;
      }
      const syncRes = await this.notifyBackendConnectionUpdate(event, 'connection_update');
      if (event.connection === 'open' && !syncRes.ok) {
        this.pendingBackendSync = true;
      } else if (syncRes.ok) {
        this.pendingBackendSync = false;
      }
    });

    // Connect transport receipt events to store
    this.transport.onReceipt(async (receipt) => {
      try {
        // Find delivery by provider_id
        const row = this.store.db.prepare(
          'SELECT idempotency_key FROM deliveries WHERE provider_message_id = ?'
        ).get(receipt.provider_id) as { idempotency_key: string } | undefined;

        if (row) {
          this.store.updateDeliveryStatus(row.idempotency_key, receipt.status);
          this.store.audit('DELIVERY_RECEIPT_UPDATED', row.idempotency_key, {
            provider_message_id: receipt.provider_id,
            status: receipt.status,
            recipient_masked: maskPhone(receipt.recipient),
          });
        }
      } catch {
        // Gracefully ignore async receipt if server/db was closed during shutdown
      }
    });
  }

  async start(): Promise<void> {
    await this.transport.initialize();
    this.server = createServer((req, res) => this.handleRequest(req, res));

    await new Promise<void>((resolve, reject) => {
      this.server!.listen(this.config.port, this.config.host, () => {
        this.running = true;
        resolve();
      });
      this.server!.on('error', reject);
    });

    if (this.config.baileysBotCatalogAutoInit && this.config.backendWebhookUrl) {
      this.syncTimer = setInterval(() => {
        if (this.running && this.pendingBackendSync && this.transport.status === 'CONNECTED') {
          void this.reconcileConnectionWithBackend('auto_retry_sync').catch(() => {});
        }
      }, 5000);
      this.syncTimer.unref?.();
    }
  }

  async stop(): Promise<void> {
    this.running = false;
    if (this.syncTimer) {
      clearInterval(this.syncTimer);
      this.syncTimer = undefined;
    }
    await this.transport.shutdown();
    if (this.server) {
      await new Promise<void>((resolve) => this.server!.close(() => resolve()));
    }
    this.store.close();
  }

  private async readBody(req: IncomingMessage): Promise<string> {
    const chunks: Buffer[] = [];
    let size = 0;
    for await (const chunk of req) {
      const buf = Buffer.from(chunk);
      size += buf.length;
      if (size > 65536) {
        throw new Error('PAYLOAD_TOO_LARGE');
      }
      chunks.push(buf);
    }
    return Buffer.concat(chunks).toString('utf8');
  }

  private sendJson(res: ServerResponse, statusCode: number, data: unknown): void {
    const payload = JSON.stringify(data);
    res.writeHead(statusCode, {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
    });
    res.end(payload);
  }

  private async handleRequest(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const url = req.url || '';
    const method = req.method || 'GET';

    // 1. Host restriction: Must be loopback
    const hostHeader = req.headers.host || '';
    if (!hostHeader.includes('127.0.0.1') && !hostHeader.includes('localhost')) {
      return this.sendJson(res, 403, { error: 'FORBIDDEN_HOST', message: 'Loopback interface only' });
    }

    // 2. Health endpoint (read-only unauthenticated or lightly authenticated)
    if (method === 'GET' && url === '/health') {
      const stats = this.store.getStats();
      return this.sendJson(res, 200, {
        status: 'ok',
        mode: this.transport.mode,
        transport_status: this.transport.status,
        socket_connected: this.transport.status === 'CONNECTED',
        authenticated_phone_masked: maskPhone(this.transport.authenticatedPhone ?? ''),
        pairing_only_auth_active: Boolean(this.store.getActivePairingOnlyAuthorization(BLOCKED_PRODUCTION_PHONE)),
        pending_backend_sync: this.pendingBackendSync,
        last_backend_sync_ok: this.lastBackendSyncOk,
        last_backend_sync_at: this.lastBackendSyncAt,
        last_backend_sync_error: this.lastBackendSyncError,
        emergency_stop_active: isEmergencyStopActive(this.config),
        sender_configured: Boolean(this.config.testSenderE164),
        sender_masked: maskPhone(this.config.testSenderE164),
        recipient_configured: Boolean(this.config.testRecipientE164),
        recipient_masked: maskPhone(this.config.testRecipientE164),
        sender_recipient_distinct: Boolean(this.config.testSenderE164 && this.config.testRecipientE164 && this.config.testSenderE164 !== this.config.testRecipientE164),
        trial_recipient_allow_production: this.config.trialRecipientAllowProduction,
        trial_id: this.config.trialId,
        trial_budget: this.store.getTrialBudget(this.config.trialId),
        production_blocked: true,
        stats,
        processed_count: this.processedCount,
        queue_depth: stats.queued,
        error_count: stats.failed,
        uptime_seconds: Math.floor((Date.now() - this.startTime) / 1000),
      });
    }

    // 3. Service Token Authentication
    const authHeader = (req.headers['x-service-auth'] as string) || req.headers.authorization;
    if (!verifyServiceToken(authHeader, this.config.internalApiKey)) {
      return this.sendJson(res, 401, { error: 'UNAUTHORIZED', message: 'Valid internal service token required' });
    }

    // Route matching
    try {
      if (method === 'POST' && url === '/v1/messages/outbound') {
        await this.handleOutbound(req, res);
      } else if (method === 'GET' && url.startsWith('/v1/messages/')) {
        const key = decodeURIComponent(url.slice('/v1/messages/'.length).trim());
        await this.handleGetDelivery(key, res);
      } else if (method === 'POST' && url === '/v1/auth/pairing-authorization') {
        await this.handleGrantPairingOnlyAuth(req, res);
      } else if (method === 'POST' && url === '/v1/auth/pairing-authorization/close') {
        await this.handleClosePairingOnlyAuth(req, res);
      } else if (method === 'GET' && url === '/v1/auth/pairing-qr') {
        await this.handleGetPairingQr(res);
      } else if (method === 'POST' && url === '/v1/connection/reconcile') {
        await this.handleReconcileConnection(res);
      } else if (method === 'POST' && url === '/v1/auth/pairing-code') {
        await this.handlePairingCode(req, res);
      } else if (method === 'POST' && url === '/v1/messages/simulate-inbound') {
        await this.handleSimulateInbound(req, res);
      } else if (method === 'POST' && url === '/v1/pilot/activate') {
        await this.handleActivateScopedPilot(req, res);
      } else if (method === 'POST' && url === '/v1/pilot/revoke') {
        await this.handleRevokeScopedPilot(req, res);
      } else if (method === 'GET' && url === '/v1/pilot/status') {
        await this.handlePilotStatus(res);
      } else if (method === 'GET' && url === '/v1/capabilities/interactive') {
        this.sendJson(res, 200, {
          status: 'ok',
          transport_mode: this.transport.mode,
          interactive_mode: this.config.interactiveMode ?? 'text_only',
          compatibility: BAILEYS_INTERACTIVE_COMPATIBILITY,
        });
      } else if (method === 'POST' && url === '/v1/control/shutdown') {
        await this.handleShutdown(req, res);
      } else {
        this.sendJson(res, 404, { error: 'NOT_FOUND', path: url });
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'INTERNAL_SERVER_ERROR';
      this.sendJson(res, 500, { error: 'INTERNAL_ERROR', message });
    }
  }

  setInboundForwarder(
    handler: (event: InboundMessageEvent) => Promise<{
      reply_text?: string;
      reply_phase?: string;
      interactive?: BaileysInteractivePayload | null;
    } | void>
  ): void {
    this.inboundForwarder = handler;
  }

  private getActiveScopedPilotForInbound(cleanCustomerPhone: string) {
    const m34BotCatalogAllowed = Boolean(this.config.baileysBotCatalogAutoInit) && this.config.biconnectEnv !== 'production';
    if (!m34BotCatalogAllowed) {
      return null;
    }
    if (this.config.pilotId !== 'PILOT-M34-1-CATALOG-001') {
      return null;
    }
    if (this.config.testSenderE164 !== BLOCKED_PRODUCTION_PHONE || cleanCustomerPhone !== this.config.testRecipientE164) {
      return null;
    }
    return this.store.getActiveScopedPilotAuthorization(
      'PILOT-M34-1-CATALOG-001',
      this.config.testSenderE164,
      cleanCustomerPhone
    );
  }

  async processInboundEvent(event: InboundMessageEvent): Promise<InboundBridgeResult> {
    const cleanSender = String(event.sender || '').replace(/\D/g, '');
    const msgType = event.message_type ?? 'text';
    const eventId = String(event.id || '').trim() || `in-${randomUUID()}`;
    const emergencyStopped = isEmergencyStopActive(this.config);
    if (emergencyStopped) {
      this.store.audit('INBOUND_BLOCKED_EMERGENCY_STOP', eventId, { sender: maskPhone(cleanSender) });
      return { event_id: eventId, accepted: false, duplicate: false, status: 'REJECTED_EMERGENCY_STOP' };
    }
    const activeScopedPilot = this.getActiveScopedPilotForInbound(cleanSender);
    if (event.is_from_me || (this.config.testSenderE164 && cleanSender === this.config.testSenderE164)) {
      this.store.audit('INBOUND_REJECTED_ECHO', eventId, { sender: maskPhone(cleanSender) });
      return { event_id: eventId, accepted: false, duplicate: false, status: 'REJECTED_ECHO' };
    }
    if (REVOKED_TEST_SENDERS.includes(cleanSender)) {
      this.store.audit('INBOUND_REJECTED_REVOKED_SENDER', eventId, { sender: maskPhone(cleanSender) });
      return { event_id: eventId, accepted: false, duplicate: false, status: 'REJECTED_REVOKED_SENDER' };
    }
    if (this.config.testRecipientE164 && cleanSender !== this.config.testRecipientE164) {
      this.store.audit('INBOUND_REJECTED_UNAUTHORIZED_SENDER', eventId, { sender: maskPhone(cleanSender) });
      return { event_id: eventId, accepted: false, duplicate: false, status: 'REJECTED_UNAUTHORIZED_SENDER' };
    }
    if (!this.inboundRateLimiter.allow(cleanSender)) {
      this.store.audit('INBOUND_RATE_LIMITED', eventId, { sender: maskPhone(cleanSender) });
      return { event_id: eventId, accepted: false, duplicate: false, status: 'REJECTED_RATE_LIMITED' };
    }

    const payloadHash = createHash('sha256')
      .update(JSON.stringify({
        sender: cleanSender,
        text: event.text,
        selected_id: event.selected_id ?? null,
        message_type: msgType,
        source: event.source,
      }))
      .digest('hex');
    const dedup = this.store.recordInboundIfNew(
      eventId,
      cleanSender,
      msgType,
      event.source,
      'RECEIVED',
      { media_type: event.media_type ?? null },
      payloadHash
    );
    if (!dedup.isNew) {
      const previous = this.store.getInboundEvent(eventId);
      if (previous?.payload_hash && previous.payload_hash !== payloadHash) {
        this.store.audit('INBOUND_IDENTITY_CONFLICT', eventId, { sender: maskPhone(cleanSender) });
        return { event_id: eventId, accepted: false, duplicate: true, status: 'INBOUND_IDENTITY_CONFLICT' };
      }
      const staleReceived =
        previous?.processed_status === 'RECEIVED' &&
        Date.parse(previous.updated_at) + 5000 < Date.now();
      const staleBackendRetry =
        previous?.processed_status === 'BACKEND_RETRYING' &&
        Date.parse(previous.updated_at) + 5000 < Date.now();
      const backendRetry =
        previous?.payload_hash === payloadHash &&
        (previous.processed_status === 'BACKEND_FORWARD_FAILED' || staleReceived || staleBackendRetry);
      if (!backendRetry) {
        this.store.audit('INBOUND_DUPLICATE_IGNORED', eventId, { sender: maskPhone(cleanSender) });
        return { event_id: eventId, accepted: false, duplicate: true, status: 'DUPLICATE_IGNORED' };
      }
      this.store.audit('INBOUND_BACKEND_RETRY', eventId, { sender: maskPhone(cleanSender) });
    }

    if (msgType === 'unsupported_media') {
      this.store.updateInboundStatus(eventId, 'REJECTED_UNSUPPORTED_MEDIA', { media_type: event.media_type ?? null });
      this.store.audit('INBOUND_UNSUPPORTED_MEDIA_REJECTED', eventId, {
        sender: maskPhone(cleanSender),
        media_type: event.media_type ?? null,
      });
      return { event_id: eventId, accepted: false, duplicate: false, status: 'REJECTED_UNSUPPORTED_MEDIA' };
    }

    if (activeScopedPilot) {
      const cmdNormalized = String(event.selected_id || event.text || '').trim().toLowerCase();
      const allowedMsgType = msgType === 'text' || msgType === 'interactive_reply';
      if (!allowedMsgType || !activeScopedPilot.permitted_commands.includes(cmdNormalized)) {
        this.store.updateInboundStatus(eventId, 'REJECTED_PILOT_COMMAND_OUT_OF_SCOPE', {
          command_len: cmdNormalized.length,
        });
        this.store.audit('INBOUND_BLOCKED_PILOT_COMMAND_OUT_OF_SCOPE', eventId, {
          pilot_id: activeScopedPilot.pilot_id,
          sender: maskPhone(cleanSender),
          message_type: msgType,
        });
        return { event_id: eventId, accepted: false, duplicate: false, status: 'REJECTED_PILOT_COMMAND_OUT_OF_SCOPE' };
      }
    }

    let replyText: string | undefined;
    let replyPhase: string | null = null;
    let replyInteractive: BaileysInteractivePayload | null = null;
    this.store.updateInboundStatus(eventId, 'BACKEND_RETRYING');
    try {
      if (this.inboundForwarder) {
        const resFwd = await this.inboundForwarder({ ...event, id: eventId, sender: cleanSender });
        if (resFwd) {
          replyText = resFwd.reply_text;
          replyPhase = resFwd.reply_phase ?? null;
          replyInteractive = resFwd.interactive ?? null;
        }
      } else if (this.config.backendWebhookUrl) {
        const payloadStr = JSON.stringify({
          message_id: eventId,
          sender: cleanSender,
          text: event.text,
          selected_id: event.selected_id ?? null,
          message_type: msgType,
          timestamp: event.timestamp,
          transport_mode: event.source,
        });
        const ts = Math.floor(Date.now() / 1000).toString();
        const nonce = randomUUID().replace(/-/g, '');
        const sig = computeSignature(ts, nonce, payloadStr, this.config.backendWebhookSecret || this.config.internalHmacSecret);
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 5000);
        try {
          const resp = await fetch(this.config.backendWebhookUrl, {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'X-Service-Auth': `Bearer ${this.config.internalApiKey}`,
              'X-Timestamp': ts,
              'X-Nonce': nonce,
              'X-Signature': sig,
            },
            body: payloadStr,
            signal: controller.signal,
          });
          if (!resp.ok) {
            this.store.updateInboundStatus(eventId, 'BACKEND_FORWARD_FAILED', { http_status: resp.status });
            return { event_id: eventId, accepted: false, duplicate: false, status: 'BACKEND_FORWARD_FAILED' };
          }
          const json = (await resp.json()) as {
            reply_text?: string;
            reply_phase?: string;
            interactive?: BaileysInteractivePayload | null;
          };
          replyText = json.reply_text;
          replyPhase = json.reply_phase ?? null;
          replyInteractive = json.interactive ?? null;
        } finally {
          clearTimeout(timer);
        }
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      this.store.updateInboundStatus(eventId, 'BACKEND_FORWARD_FAILED', { error: msg });
      return { event_id: eventId, accepted: false, duplicate: false, status: 'BACKEND_FORWARD_FAILED' };
    }

    this.store.updateInboundStatus(eventId, 'PROCESSED', {
      reply_phase: replyPhase,
      interactive_kind: replyInteractive?.kind ?? null,
    });

    let outboundStatus: string | null = null;
    let outboundMessageId: string | null = null;
    const shouldReply =
      (this.config.autoReplyInbound || Boolean(activeScopedPilot)) &&
      replyText &&
      replyText.trim() &&
      replyPhase !== 'PILOT_COMMAND_BLOCKED';
    if (shouldReply && typeof replyText === 'string') {
      const hasInteractive = Boolean(replyInteractive && (replyInteractive.kind === 'button' || replyInteractive.kind === 'list'));
      const outRes = await this.dispatchOutboundInternal(
        {
          idempotency_key: `BOT-REPLY-${eventId}`,
          recipient: cleanSender,
          content: replyText,
          message_type: hasInteractive ? 'interactive' : 'text',
          ...(hasInteractive ? { interactive: replyInteractive } : {}),
          metadata: {
            inbound_message_id: eventId,
            reply_phase: replyPhase,
            interactive_kind: replyInteractive?.kind ?? null,
          },
        },
        'bot_reply'
      );
      outboundStatus = String(outRes.payload.status ?? outRes.payload.error ?? outRes.statusCode);
      outboundMessageId = outRes.payload.provider_message_id ? String(outRes.payload.provider_message_id) : null;
    }

    return {
      event_id: eventId,
      accepted: true,
      duplicate: false,
      status: 'PROCESSED',
      reply_phase: replyPhase,
      outbound_status: outboundStatus,
      outbound_message_id: outboundMessageId,
    };
  }

  private async dispatchOutboundInternal(
    body: OutboundDeliveryRequest,
    pilotAction = 'voucher_notification'
  ): Promise<{ statusCode: number; payload: Record<string, unknown> }> {
    const cleanPhone = String(body.recipient || '').replace(/\D/g, '');
    if (isEmergencyStopActive(this.config)) {
      this.store.audit('OUTBOUND_BLOCKED_EMERGENCY_STOP', 'system', { reason: 'stop_file_active' });
      return {
        statusCode: 503,
        payload: { error: 'EMERGENCY_STOP_ACTIVE', message: 'Outbound dispatch blocked by emergency stop file' },
      };
    }
    if (
      typeof body.idempotency_key !== 'string' ||
      body.idempotency_key.length < 5 ||
      body.idempotency_key.length > 200
    ) {
      return { statusCode: 422, payload: { error: 'INVALID_IDEMPOTENCY_KEY' } };
    }

    if (!/^628[0-9]{7,12}$/.test(cleanPhone)) {
      return {
        statusCode: 422,
        payload: { error: 'INVALID_RECIPIENT_PHONE', message: 'Must be Indonesian mobile E.164 without +' },
      };
    }
    body.recipient = cleanPhone;

    if (this.config.testSenderE164 === BLOCKED_PRODUCTION_PHONE) {
      return {
        statusCode: 403,
        payload: {
          error: 'PRODUCTION_NUMBER_BLOCKED',
          message: 'Strict safety invariant: Production number cannot be used as outbound sender.',
        },
      };
    }
    if (REVOKED_TEST_SENDERS.includes(this.config.testSenderE164)) {
      return {
        statusCode: 403,
        payload: {
          error: 'REVOKED_SENDER_BLOCKED',
          message: `Revoked sender (${this.config.testSenderE164}) cannot dispatch messages.`,
        },
      };
    }
    if (this.config.testSenderE164 && cleanPhone === this.config.testSenderE164) {
      return {
        statusCode: 409,
        payload: { error: 'SENDER_RECIPIENT_COLLISION', message: 'Sender and recipient identities must be distinct.' },
      };
    }

    if (cleanPhone === BLOCKED_PRODUCTION_PHONE) {
      const isAllowedTrial =
        this.config.trialRecipientAllowProduction &&
        this.config.biconnectEnv !== 'production' &&
        this.config.testSenderE164 === AUTHORIZED_TRIAL_SENDER &&
        !REVOKED_TEST_SENDERS.includes(this.config.testSenderE164);

      if (!isAllowedTrial) {
        return {
          statusCode: 403,
          payload: {
            error: 'PRODUCTION_NUMBER_BLOCKED',
            message: `Recipient matches production number (+62 851-2111-4667). Exception is strictly bound to authorized trial (${this.config.trialId}) with approved sender (${AUTHORIZED_TRIAL_SENDER}) in non-production mode.`,
          },
        };
      }
    }

    if (this.config.testRecipientE164 && cleanPhone !== this.config.testRecipientE164) {
      return {
        statusCode: 403,
        payload: {
          error: 'UNAUTHORIZED_RECIPIENT_BLOCKED',
          message: `Recipient ${cleanPhone} is not the approved test recipient (${this.config.testRecipientE164}).`,
        },
      };
    }

    if (!body.content || typeof body.content !== 'string' || body.content.length > 4096) {
      return { statusCode: 422, payload: { error: 'INVALID_CONTENT_LENGTH' } };
    }

    const existingDelivery = this.store.getDelivery(body.idempotency_key);
    if (existingDelivery) {
      const requestContentHash = this.store.computeHash(body.content);
      if (existingDelivery.recipient !== cleanPhone || existingDelivery.content_hash !== requestContentHash) {
        this.store.audit('DELIVERY_IDEMPOTENCY_CONFLICT', body.idempotency_key, {
          stored_recipient_masked: maskPhone(existingDelivery.recipient),
          requested_recipient_masked: maskPhone(cleanPhone),
        });
        return {
          statusCode: 409,
          payload: { error: 'IDEMPOTENCY_KEY_CONFLICT', idempotency_key: body.idempotency_key },
        };
      }

      if (
        existingDelivery.status === 'ACCEPTED' ||
        existingDelivery.status === 'SENT' ||
        existingDelivery.status === 'DELIVERED' ||
        existingDelivery.status === 'READ'
      ) {
        return {
          statusCode: 200,
          payload: {
            status: 'IDEMPOTENT_DUPLICATE',
            idempotency_key: existingDelivery.idempotency_key,
            delivery_status: existingDelivery.status,
            provider_message_id: existingDelivery.provider_message_id,
            created_at: existingDelivery.created_at,
            is_duplicate: true,
          },
        };
      }

      if (existingDelivery.status === 'QUEUED' || existingDelivery.status === 'SENDING') {
        return {
          statusCode: 202,
          payload: {
            status: 'DELIVERY_IN_PROGRESS',
            idempotency_key: existingDelivery.idempotency_key,
            delivery_status: existingDelivery.status,
            is_duplicate: true,
          },
        };
      }

    }

    const usePilotLedger = Boolean(this.config.pilotId);
    const isTrialJob =
      !usePilotLedger &&
      (this.config.trialRecipientAllowProduction ||
        this.config.mode === 'EXPERIMENTAL_BAILEYS' ||
        cleanPhone === BLOCKED_PRODUCTION_PHONE ||
        body.idempotency_key.startsWith('TRIAL-') ||
        body.idempotency_key === this.config.trialId);

    if (usePilotLedger && this.config.pilotId) {
      if (body.idempotency_key.toUpperCase().startsWith('TRIAL-M30-4')) {
        return {
          statusCode: 429,
          payload: {
            error: 'HISTORICAL_TRIAL_EXHAUSTED',
            message: 'Historical M30.4 trial IDs remain permanently exhausted and cannot be reused.',
          },
        };
      }
      const actionName =
        body.message_type === 'voucher_notification'
          ? 'voucher_notification'
          : pilotAction;
      const pilotRes = this.store.reservePilotOutboundBudget(
        this.config.pilotId,
        this.config.testSenderE164,
        cleanPhone,
        actionName
      );
      if (!pilotRes.allowed) {
        this.store.audit('PILOT_BUDGET_REJECTED', this.config.pilotId, {
          requested_idempotency_key: body.idempotency_key,
          action: actionName,
          reason: pilotRes.reason,
          status: pilotRes.status,
        });
        return {
          statusCode: 429,
          payload: {
            error: 'PILOT_AUTHORIZATION_REJECTED',
            message: `Pilot outbound blocked for ${this.config.pilotId}: ${pilotRes.reason}`,
            pilot_id: this.config.pilotId,
            status: pilotRes.status,
            reason: pilotRes.reason,
          },
        };
      }
    } else if (isTrialJob) {
      const contentHash = this.store.computeHash(body.content);
      const reservation = this.store.reserveTrialBudget(
        this.config.trialId,
        this.config.testSenderE164,
        cleanPhone,
        contentHash,
        1
      );

      if (!reservation.allowed) {
        this.store.audit('TRIAL_BUDGET_REJECTED', this.config.trialId, {
          requested_idempotency_key: body.idempotency_key,
          reason: reservation.reason,
          status: reservation.status,
        });
        return {
          statusCode: 429,
          payload: {
            error: 'TRIAL_BUDGET_EXHAUSTED',
            message: `Trial send budget exhausted for authorization ${this.config.trialId} (${reservation.reason}). Max 1 outbound submission allowed.`,
            trial_id: this.config.trialId,
            status: reservation.status,
            provider_message_id: reservation.provider_id,
          },
        };
      }
    }

    if (existingDelivery && (existingDelivery.status === 'FAILED' || existingDelivery.status === 'UNKNOWN')) {
      return {
        statusCode: 409,
        payload: {
          error: 'DELIVERY_OUTCOME_UNKNOWN',
          idempotency_key: existingDelivery.idempotency_key,
          delivery_status: existingDelivery.status,
        },
      };
    }

    const { record } = this.store.registerOrGet(body);
    const attemptNumber = record.attempts.length + 1;
    this.store.updateDeliveryStatus(body.idempotency_key, 'SENDING');
    const timeoutMs = this.config.sendTimeoutMs ?? 15000;

    try {
      await this.rateLimiter.acquire(cleanPhone);
      const sendResult = await new Promise<Awaited<ReturnType<WhatsAppTransport['send']>>>((resolveSend, rejectSend) => {
        const timer = setTimeout(() => {
          const timeoutErr = new Error(`TRANSPORT_TIMEOUT: Outbound send exceeded ${timeoutMs}ms`);
          (timeoutErr as unknown as { code: string }).code = 'TRANSPORT_TIMEOUT';
          rejectSend(timeoutErr);
        }, timeoutMs);
        timer.unref?.();

        this.transport.send(body).then(
          (resSend) => {
            clearTimeout(timer);
            resolveSend(resSend);
          },
          (errSend) => {
            clearTimeout(timer);
            rejectSend(errSend);
          }
        );
      });
      this.processedCount++;

      if (usePilotLedger && this.config.pilotId) {
        this.store.recordPilotOutboundOutcome(this.config.pilotId, 'SUBMITTED', sendResult.provider_id);
        if (pilotAction === 'bot_reply') {
          await this.notifyBackendPilotDispatch({
            recipient: cleanPhone,
            message_id: sendResult.provider_id,
            permitted: true,
          });
        }
      } else if (isTrialJob) {
        this.store.updateTrialBudgetResult(this.config.trialId, 'SUBMITTED', sendResult.provider_id);
      }

      this.store.recordAttempt(body.idempotency_key, {
        attempt_number: attemptNumber,
        timestamp: new Date().toISOString(),
        status: sendResult.initial_status,
        provider_message_id: sendResult.provider_id,
        error_code: null,
        error_message: null,
      });
      if (sendResult.fallback_used) {
        this.store.audit('INTERACTIVE_FALLBACK_TO_TEXT', body.idempotency_key, {
          interactive_kind: sendResult.interactive_kind ?? null,
          reason: sendResult.interactive_error ?? 'FALLBACK_USED',
        });
      }

      return {
        statusCode: 200,
        payload: {
          status: 'DISPATCHED',
          idempotency_key: body.idempotency_key,
          delivery_status: sendResult.initial_status,
          provider_message_id: sendResult.provider_id,
          interactive_kind: sendResult.interactive_kind ?? null,
          fallback_used: Boolean(sendResult.fallback_used),
          attempt: attemptNumber,
          is_duplicate: false,
        },
      };
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : String(err);
      const errCode = (err as { code?: string })?.code || 'SEND_FAILED';

      if (usePilotLedger && this.config.pilotId) {
        this.store.recordPilotOutboundOutcome(this.config.pilotId, 'FAILED_UNKNOWN', null, errMsg);
        if (pilotAction === 'bot_reply') {
          await this.notifyBackendPilotDispatch({
            recipient: cleanPhone,
            message_id: body.idempotency_key,
            permitted: false,
            error_message: errMsg,
          });
        }
      } else if (isTrialJob) {
        this.store.updateTrialBudgetResult(this.config.trialId, 'UNKNOWN', null, errMsg);
      }

      this.store.recordAttempt(body.idempotency_key, {
        attempt_number: attemptNumber,
        timestamp: new Date().toISOString(),
        status: 'FAILED',
        provider_message_id: null,
        error_code: errCode,
        error_message: errMsg,
      });

      return {
        statusCode: errCode === 'TRANSPORT_TIMEOUT' ? 504 : 502,
        payload: {
          status: 'FAILED',
          idempotency_key: body.idempotency_key,
          error_code: errCode,
          error_message: errMsg,
          attempt: attemptNumber,
        },
      };
    }
  }

  private async handleOutbound(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const rawBody = await this.readBody(req);

    // 1. Signature & Replay Verification
    const sigHeader = req.headers['x-signature'] as string;
    const tsHeader = req.headers['x-timestamp'] as string;
    const nonceHeader = req.headers['x-nonce'] as string;

    const sigResult = verifySignature(sigHeader, tsHeader, nonceHeader, rawBody, this.config.internalHmacSecret);
    if (!sigResult.valid) {
      return this.sendJson(res, 403, { error: 'SIGNATURE_INVALID', reason: sigResult.reason });
    }

    if (!this.nonceTracker.checkAndRecord(nonceHeader)) {
      return this.sendJson(res, 409, { error: 'REPLAY_ATTACK_DETECTED', message: 'Nonce already processed' });
    }

    // 2. Emergency Stop Check
    if (isEmergencyStopActive(this.config)) {
      this.store.audit('OUTBOUND_BLOCKED_EMERGENCY_STOP', 'system', { reason: 'stop_file_active' });
      return this.sendJson(res, 503, {
        error: 'EMERGENCY_STOP_ACTIVE',
        message: 'Outbound dispatch blocked by emergency stop file',
      });
    }

    // 3. Schema Parsing
    let body: OutboundDeliveryRequest;
    try {
      body = JSON.parse(rawBody);
    } catch {
      return this.sendJson(res, 400, { error: 'MALFORMED_JSON' });
    }

    const outRes = await this.dispatchOutboundInternal(body);
    return this.sendJson(res, outRes.statusCode, outRes.payload);
  }

  private async handlePilotStatus(res: ServerResponse): Promise<void> {
    const stats = this.store.getStats();
    const inboundStats = this.store.getInboundStats();
    const pilotAuth = this.config.pilotId ? this.store.getPilotAuthorization(this.config.pilotId) : null;
    return this.sendJson(res, 200, redactPayload({
      status: 'ok',
      mode: this.transport.mode,
      transport_status: this.transport.status,
      emergency_stop_active: isEmergencyStopActive(this.config),
      sender_masked: maskPhone(this.config.testSenderE164),
      recipient_masked: maskPhone(this.config.testRecipientE164),
      auto_reply_inbound: Boolean(this.config.autoReplyInbound),
      legacy_trial_id: this.config.trialId,
      legacy_trial_budget: this.store.getTrialBudget(this.config.trialId),
      pilot_id: this.config.pilotId ?? null,
      pilot_authorization: pilotAuth,
      inbound_stats: inboundStats,
      delivery_stats: stats,
      recent_deliveries: this.store.getRecentDeliveries(20),
      recent_inbound_events: this.store.getRecentInboundEvents(20),
      recent_audit_events: this.store.getAuditEvents(20),
    }));
  }

  private async handleGetDelivery(key: string, res: ServerResponse): Promise<void> {
    if (!key) {
      return this.sendJson(res, 400, { error: 'MISSING_IDEMPOTENCY_KEY' });
    }

    const record = this.store.getDelivery(key);
    if (!record) {
      return this.sendJson(res, 404, { error: 'DELIVERY_NOT_FOUND', idempotency_key: key });
    }

    return this.sendJson(res, 200, {
      status: 'ok',
      delivery: redactPayload(record),
    });
  }

  private async handleSimulateInbound(req: IncomingMessage, res: ServerResponse): Promise<void> {
    if (this.transport.mode !== 'MOCK') {
      return this.sendJson(res, 403, { error: 'MOCK_MODE_ONLY', message: 'Inbound simulation only permitted in MOCK mode' });
    }

    const rawBody = await this.readBody(req);
    let body: {
      sender?: unknown;
      text?: unknown;
      id?: unknown;
      selected_id?: unknown;
      message_type?: unknown;
      media_type?: unknown;
    };
    try {
      body = JSON.parse(rawBody);
    } catch {
      return this.sendJson(res, 400, { error: 'MALFORMED_JSON' });
    }

    const messageTypes = ['text', 'interactive_reply', 'unsupported_media'] as const;
    const validMessageType =
      body.message_type === undefined ||
      messageTypes.includes(body.message_type as (typeof messageTypes)[number]);
    if (
      typeof body.sender !== 'string' ||
      typeof body.text !== 'string' ||
      (body.id !== undefined && typeof body.id !== 'string') ||
      (body.selected_id !== undefined &&
        (typeof body.selected_id !== 'string' || body.selected_id.length > 256)) ||
      (body.media_type !== undefined && typeof body.media_type !== 'string') ||
      !validMessageType ||
      (body.selected_id !== undefined &&
        body.message_type !== undefined &&
        body.message_type !== 'interactive_reply')
    ) {
      return this.sendJson(res, 422, { error: 'INVALID_INBOUND_SIMULATION' });
    }

    const mockTransport = this.transport as MockTransport;
    this.lastInboundResult = undefined;
    await mockTransport.simulateInbound(body.sender, body.text, body.id, {
      selectedId: body.selected_id as string | undefined,
      messageType: body.message_type as 'text' | 'interactive_reply' | 'unsupported_media' | undefined,
      mediaType: body.media_type as string | undefined,
    });

    return this.sendJson(res, 200, {
      status: 'SIMULATED',
      sender: maskPhone(body.sender),
      bridge_result: this.lastInboundResult ?? null,
    });
  }

  private async handlePairingCode(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const rawBody = await this.readBody(req);
    let body: { phone?: string; consent_confirmed?: boolean; use_qr?: boolean };
    try {
      body = JSON.parse(rawBody);
    } catch {
      return this.sendJson(res, 400, { error: 'MALFORMED_JSON' });
    }

    const rawPhone = String(body.phone || this.config.testSenderE164 || '').replace(/\D/g, '');
    if (!rawPhone || !/^628[0-9]{7,12}$/.test(rawPhone)) {
      return this.sendJson(res, 422, {
        error: 'INVALID_SENDER_PHONE',
        message: 'A valid Indonesian mobile test sender number (628...) must be provided.',
      });
    }

    const m34BotCatalogAllowed = Boolean(this.config.baileysBotCatalogAutoInit) && this.config.biconnectEnv !== 'production';

    // 1. Production number protection (preserved unless explicit M34 bot catalog authorization in non-prod)
    if (rawPhone === BLOCKED_PRODUCTION_PHONE && !m34BotCatalogAllowed) {
      return this.sendJson(res, 403, {
        error: 'PRODUCTION_NUMBER_BLOCKED',
        message: 'Strict safety invariant: Cannot pair or send from production number (+62 851-2111-4667).',
      });
    }

    // 2. Identity Collision Check: Reject if sender matches test recipient
    if (rawPhone === this.config.testRecipientE164) {
      return this.sendJson(res, 409, {
        error: 'SENDER_RECIPIENT_COLLISION',
        message: `Identity collision: Sender phone (${rawPhone}) matches the test recipient handset. Distinct sender and recipient identities are required.`,
      });
    }

    // 3. Revoked Sender Protection: Reject revoked senders
    if (REVOKED_TEST_SENDERS.includes(rawPhone)) {
      return this.sendJson(res, 403, {
        error: 'REVOKED_SENDER_BLOCKED',
        message: `Revoked sender: Phone number ${rawPhone} has been revoked and cannot be paired or used for trial.`,
      });
    }

    // 4. Sender Allowlist Check: Must match configured test sender
    if (this.config.testSenderE164 && rawPhone !== this.config.testSenderE164) {
      return this.sendJson(res, 403, {
        error: 'UNAUTHORIZED_SENDER_BLOCKED',
        message: `Sender ${rawPhone} is not the configured test sender (${this.config.testSenderE164}).`,
      });
    }

    // 3. Operator Consent Check
    if (body.consent_confirmed !== true) {
      return this.sendJson(res, 400, {
        error: 'OPERATOR_CONSENT_REQUIRED',
        message: 'Pairing requires explicit operator authorization (consent_confirmed: true).',
      });
    }

    // 4. Emergency Stop Check (never bypassed for outbound; strictly scoped pairing-only QR window allowed for 6285121114667)
    const emergencyStopActive = isEmergencyStopActive(this.config);
    if (emergencyStopActive) {
      const pairingOnlyAuth =
        m34BotCatalogAllowed && body.use_qr === true && rawPhone === BLOCKED_PRODUCTION_PHONE
          ? this.store.getActivePairingOnlyAuthorization(rawPhone)
          : null;
      if (!pairingOnlyAuth) {
        return this.sendJson(res, 503, {
          error: 'EMERGENCY_STOP_ACTIVE',
          message: 'Pairing blocked by emergency stop file.',
        });
      }
      this.store.audit('PAIRING_ONLY_QR_WINDOW_USED', pairingOnlyAuth.auth_id, {
        target_masked: maskPhone(rawPhone),
        expires_at: pairingOnlyAuth.expires_at,
        outbound_blocked: true,
      });
    }

    if (this.transport.status === 'CONNECTED') {
      return this.sendJson(res, 200, {
        status: 'CONNECTED',
        transport_status: 'CONNECTED',
        mode: this.transport.mode,
        sender_masked: maskPhone(rawPhone),
        authenticated_phone_masked: maskPhone(this.transport.authenticatedPhone ?? ''),
        recipient_masked: maskPhone(this.config.testRecipientE164),
        message: 'WhatsApp sender is already paired and connected.',
      });
    }

    try {
      if (typeof this.transport.startPairing === 'function') {
        const usePairingCode = body.use_qr === true ? false : !m34BotCatalogAllowed;
        const result = await this.transport.startPairing(true, usePairingCode, rawPhone);
        if (result.qr) {
          return this.sendJson(res, 200, {
            status: 'QR_PAIRING_ISSUED',
            mode: this.transport.mode,
            sender_masked: maskPhone(rawPhone),
            recipient_masked: maskPhone(this.config.testRecipientE164),
            qr: result.qr,
            instructions: 'Scan this QR code on the official BiConnect WhatsApp handset (Linked Devices). Catalog initializes automatically after connection opens.',
          });
        }
        if (result.pairingCode) {
          return this.sendJson(res, 200, {
            status: 'PAIRING_CODE_ISSUED',
            mode: this.transport.mode,
            sender_masked: maskPhone(rawPhone),
            recipient_masked: maskPhone(this.config.testRecipientE164),
            pairing_code: result.pairingCode,
            instructions: 'Enter this 8-digit code on the test sender handset (WhatsApp > Linked Devices > Link with phone number).',
          });
        }
        if ((this.transport.status as string) === 'CONNECTED') {
          return this.sendJson(res, 200, {
            status: 'CONNECTED',
            transport_status: this.transport.status,
            mode: this.transport.mode,
            sender_masked: maskPhone(rawPhone),
            authenticated_phone_masked: maskPhone(this.transport.authenticatedPhone ?? ''),
            recipient_masked: maskPhone(this.config.testRecipientE164),
            message: 'WhatsApp sender paired and connected successfully.',
          });
        }
        return this.sendJson(res, 504, {
          error: 'PAIRING_QR_TIMEOUT',
          status: 'NOT_CONNECTED',
          transport_status: this.transport.status,
          mode: this.transport.mode,
          sender_masked: maskPhone(rawPhone),
          message: 'Timed out waiting for QR code or open WhatsApp connection.',
        });
      } else {
        return this.sendJson(res, 501, {
          error: 'PAIRING_NOT_SUPPORTED',
          message: 'Current transport does not support code pairing.',
        });
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      return this.sendJson(res, 500, {
        error: 'PAIRING_FAILED',
        message,
      });
    }
  }

  private async handleGrantPairingOnlyAuth(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const rawBody = await this.readBody(req);
    let body: { phone?: string; consent_confirmed?: boolean; use_qr?: boolean; ttl_seconds?: number; operator_reference?: string };
    try {
      body = JSON.parse(rawBody);
    } catch {
      return this.sendJson(res, 400, { error: 'MALFORMED_JSON' });
    }

    const m34BotCatalogAllowed = Boolean(this.config.baileysBotCatalogAutoInit) && this.config.biconnectEnv !== 'production';
    if (!m34BotCatalogAllowed) {
      return this.sendJson(res, 403, {
        error: 'PAIRING_AUTH_NOT_ALLOWED',
        message: 'Pairing-only authorization requires non-production environment with baileysBotCatalogAutoInit enabled.',
      });
    }
    const cleanPhone = String(body.phone || '').replace(/\D/g, '');
    if (cleanPhone !== BLOCKED_PRODUCTION_PHONE) {
      return this.sendJson(res, 403, {
        error: 'UNAUTHORIZED_PAIRING_TARGET',
        message: 'Pairing-only authorization is restricted exclusively to official BiConnect bot number 6285121114667.',
      });
    }
    if (body.consent_confirmed !== true || body.use_qr !== true) {
      return this.sendJson(res, 400, {
        error: 'PAIRING_ONLY_QR_REQUIREMENTS_NOT_MET',
        message: 'Pairing-only authorization requires consent_confirmed=true and use_qr=true.',
      });
    }

    const grant = this.store.grantPairingOnlyAuthorization({
      target_phone: cleanPhone,
      ttl_seconds: body.ttl_seconds,
      operator_reference: body.operator_reference,
    });
    return this.sendJson(res, 201, {
      auth_id: grant.auth_id,
      mode: grant.mode,
      status: grant.status,
      target_masked: maskPhone(grant.target_phone),
      expires_at: grant.expires_at,
      outbound_blocked: true,
      emergency_stop_active: isEmergencyStopActive(this.config),
    });
  }

  private async handleClosePairingOnlyAuth(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const rawBody = await this.readBody(req);
    let body: { auth_id?: string; reason?: string } = {};
    if (rawBody.trim()) {
      try {
        body = JSON.parse(rawBody);
      } catch {
        return this.sendJson(res, 400, { error: 'MALFORMED_JSON' });
      }
    }
    const closedCount = this.store.closePairingOnlyAuthorization(body.auth_id, body.reason || 'OPERATOR_CLOSED');
    return this.sendJson(res, 200, {
      status: 'CLOSED',
      closed_count: closedCount,
      emergency_stop_active: isEmergencyStopActive(this.config),
    });
  }

  private async handleGetPairingQr(res: ServerResponse): Promise<void> {
    const m34BotCatalogAllowed = Boolean(this.config.baileysBotCatalogAutoInit) && this.config.biconnectEnv !== 'production';
    if (!m34BotCatalogAllowed) {
      return this.sendJson(res, 403, { error: 'PAIRING_QR_NOT_ALLOWED' });
    }
    if (isEmergencyStopActive(this.config) && !this.store.getActivePairingOnlyAuthorization(BLOCKED_PRODUCTION_PHONE)) {
      return this.sendJson(res, 503, { error: 'EMERGENCY_STOP_ACTIVE' });
    }
    const latest = this.transport.getLatestQr?.() ?? null;
    if (!latest) {
      return this.sendJson(res, 404, {
        error: 'NO_ACTIVE_QR',
        transport_status: this.transport.status,
        authenticated_phone_masked: maskPhone(this.transport.authenticatedPhone ?? ''),
      });
    }
    return this.sendJson(res, 200, {
      status: 'QR_AVAILABLE',
      qr: latest.qr,
      updated_at: latest.updated_at,
      transport_status: this.transport.status,
    });
  }

  private async notifyBackendConnectionUpdate(
    event: { connection: string; authenticatedPhone?: string; sessionValid: boolean },
    reason: string
  ): Promise<{ ok: boolean; status_code?: number; error?: string }> {
    if (!this.config.baileysBotCatalogAutoInit || !this.config.backendWebhookUrl) {
      return { ok: false, error: 'BACKEND_WEBHOOK_NOT_CONFIGURED' };
    }
    try {
      const origin = new URL(this.config.backendWebhookUrl).origin;
      const targetUrl = `${origin}/webhooks/direct-adapter/connection-update`;
      const body = JSON.stringify({
        connection_status: event.connection,
        authenticated_account: event.authenticatedPhone || '',
        session_valid: event.sessionValid,
        session_id: this.config.sessionPath,
      });
      const ts = Math.floor(Date.now() / 1000).toString();
      const nonce = randomUUID();
      const sig = computeSignature(ts, nonce, body, this.config.backendWebhookSecret || this.config.internalHmacSecret);
      const res = await fetch(targetUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Service-Auth': `Bearer ${this.config.internalApiKey}`,
          'X-Timestamp': ts,
          'X-Nonce': nonce,
          'X-Signature': sig,
        },
        body,
      });
      const ok = res.ok;
      this.lastBackendSyncOk = ok;
      this.lastBackendSyncAt = new Date().toISOString();
      this.lastBackendSyncError = ok ? null : `HTTP_${res.status}`;
      this.store.audit('BACKEND_CONNECTION_SYNC', event.connection, {
        reason,
        ok,
        status_code: res.status,
        authenticated_masked: maskPhone(event.authenticatedPhone),
      });
      return { ok, status_code: res.status, error: ok ? undefined : `HTTP_${res.status}` };
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : String(err);
      this.lastBackendSyncOk = false;
      this.lastBackendSyncAt = new Date().toISOString();
      this.lastBackendSyncError = errMsg;
      this.store.audit('BACKEND_CONNECTION_SYNC', event.connection, {
        reason,
        ok: false,
        error: errMsg,
      });
      return { ok: false, error: errMsg };
    }
  }

  async reconcileConnectionWithBackend(reason = 'manual_reconcile'): Promise<{
    reconciled: boolean;
    transport_status: string;
    authenticated_phone_masked: string;
    webhook_ok: boolean;
    status_code?: number;
    reason?: string;
  }> {
    if (this.transport.status !== 'CONNECTED') {
      return {
        reconciled: false,
        transport_status: this.transport.status,
        authenticated_phone_masked: '[NONE]',
        webhook_ok: false,
        reason: 'SOCKET_NOT_CONNECTED',
      };
    }
    const cleanPhone = String(this.transport.authenticatedPhone || '').replace(/\D/g, '');
    if (!cleanPhone || (this.config.testSenderE164 && cleanPhone !== this.config.testSenderE164)) {
      return {
        reconciled: false,
        transport_status: this.transport.status,
        authenticated_phone_masked: maskPhone(cleanPhone),
        webhook_ok: false,
        reason: 'AUTHENTICATED_IDENTITY_MISMATCH',
      };
    }
    const syncRes = await this.notifyBackendConnectionUpdate(
      {
        connection: 'open',
        authenticatedPhone: cleanPhone,
        sessionValid: true,
      },
      reason
    );
    this.pendingBackendSync = !syncRes.ok;
    return {
      reconciled: syncRes.ok,
      transport_status: this.transport.status,
      authenticated_phone_masked: maskPhone(cleanPhone),
      webhook_ok: syncRes.ok,
      status_code: syncRes.status_code,
      reason: syncRes.ok ? 'RECONCILED_OPEN' : (syncRes.error || 'WEBHOOK_FAILED'),
    };
  }

  private async notifyBackendPilotDispatch(payload: {
    recipient: string;
    message_id: string;
    permitted: boolean;
    error_message?: string | null;
  }): Promise<void> {
    if (!this.config.baileysBotCatalogAutoInit || !this.config.backendWebhookUrl) {
      return;
    }
    try {
      const origin = new URL(this.config.backendWebhookUrl).origin;
      const targetUrl = `${origin}/webhooks/direct-adapter/pilot/record-dispatch`;
      const body = JSON.stringify(payload);
      const ts = Math.floor(Date.now() / 1000).toString();
      const nonce = randomUUID();
      const sig = computeSignature(ts, nonce, body, this.config.backendWebhookSecret || this.config.internalHmacSecret);
      await fetch(targetUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Service-Auth': `Bearer ${this.config.internalApiKey}`,
          'X-Timestamp': ts,
          'X-Nonce': nonce,
          'X-Signature': sig,
        },
        body,
      });
    } catch {
      // Non-fatal mirror sync; adapter SQLite holds authoritative atomic ledger
    }
  }

  private async handleActivateScopedPilot(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const rawBody = await this.readBody(req);
    let body: {
      pilot_id?: string;
      approval_reference?: string;
      max_outbound_messages?: number;
      duration_minutes?: number;
      permitted_commands?: string[];
      starts_at?: string;
    };
    try {
      body = JSON.parse(rawBody);
    } catch {
      return this.sendJson(res, 400, { error: 'MALFORMED_JSON' });
    }

    const m34BotCatalogAllowed = Boolean(this.config.baileysBotCatalogAutoInit) && this.config.biconnectEnv !== 'production';
    if (!m34BotCatalogAllowed) {
      return this.sendJson(res, 403, { error: 'PILOT_ACTIVATION_FORBIDDEN' });
    }
    const pilotId = String(body.pilot_id || '').trim();
    const approvalRef = String(body.approval_reference || '').trim();
    if (pilotId !== 'PILOT-M34-1-CATALOG-001' || this.config.pilotId !== 'PILOT-M34-1-CATALOG-001') {
      return this.sendJson(res, 403, { error: 'INVALID_PILOT_ID', message: 'Only PILOT-M34-1-CATALOG-001 is permitted.' });
    }
    if (!approvalRef || /^(TRIAL-M30-4|PILOT-M32)/i.test(approvalRef)) {
      return this.sendJson(res, 400, { error: 'FRESH_APPROVAL_REFERENCE_REQUIRED' });
    }
    if (this.transport.status !== 'CONNECTED' || this.transport.authenticatedPhone !== BLOCKED_PRODUCTION_PHONE) {
      return this.sendJson(res, 409, {
        error: 'BOT_NOT_CONNECTED_AS_6285121114667',
        transport_status: this.transport.status,
      });
    }
    const maxOutbound = Number(body.max_outbound_messages ?? 2);
    const durationMin = Number(body.duration_minutes ?? 10);
    if (!Number.isInteger(maxOutbound) || maxOutbound < 1 || maxOutbound > 2) {
      return this.sendJson(res, 400, { error: 'INVALID_MAX_OUTBOUND_MESSAGES' });
    }
    if (!Number.isInteger(durationMin) || durationMin < 1 || durationMin > 10) {
      return this.sendJson(res, 400, { error: 'INVALID_DURATION_MINUTES' });
    }
    const startsAt = body.starts_at ?? new Date().toISOString();
    const startEpoch = Date.parse(startsAt);
    if (
      !Number.isFinite(startEpoch) ||
      !/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/i.test(startsAt) ||
      startEpoch < Date.now() ||
      startEpoch + durationMin * 60_000 > Date.now() + 24 * 60 * 60 * 1000
    ) {
      return this.sendJson(res, 400, { error: 'INVALID_PILOT_START_TIME' });
    }
    const allowedSet = new Set(['halo', 'katalog']);
    const cmds = Array.isArray(body.permitted_commands) && body.permitted_commands.length > 0
      ? body.permitted_commands.map((c) => String(c).trim().toLowerCase())
      : ['halo', 'katalog'];
    if (!cmds.every((c) => allowedSet.has(c))) {
      return this.sendJson(res, 400, { error: 'INVALID_PERMITTED_COMMANDS', message: 'Only Halo and Katalog are allowed.' });
    }

    const expiresAt = new Date(startEpoch + durationMin * 60_000).toISOString();
    const record = this.store.upsertPilotAuthorization({
      pilot_id: pilotId,
      approved_sender: BLOCKED_PRODUCTION_PHONE,
      approved_recipient: this.config.testRecipientE164,
      sender_ownership_confirmed: true,
      recipient_consent_confirmed: true,
      inbound_replies_authorized: true,
      permitted_actions: ['bot_reply'],
      permitted_commands: cmds,
      max_outbound_messages: maxOutbound,
      status: 'APPROVED',
      transport_mode: this.transport.mode,
      operator_reference: approvalRef,
      starts_at: startsAt,
      expires_at: expiresAt,
    });
    this.store.audit('PILOT_ACTIVATED_SCOPED', pilotId, {
      approval_reference: approvalRef,
      max_outbound_messages: maxOutbound,
      expires_at: expiresAt,
      permitted_commands: cmds,
      emergency_stop_preserved: isEmergencyStopActive(this.config),
    });
    return this.sendJson(res, 200, {
      status: 'ACTIVATED',
      pilot_authorization: redactPayload(record),
      emergency_stop_active: isEmergencyStopActive(this.config),
    });
  }

  private async handleRevokeScopedPilot(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const rawBody = await this.readBody(req);
    let body: { pilot_id?: string; reason?: string } = {};
    if (rawBody.trim()) {
      try {
        body = JSON.parse(rawBody);
      } catch {
        return this.sendJson(res, 400, { error: 'MALFORMED_JSON' });
      }
    }
    const pilotId = String(body.pilot_id || this.config.pilotId || 'PILOT-M34-1-CATALOG-001').trim();
    const reason = String(body.reason || 'OPERATOR_REVOKED').trim();
    this.store.lockPilotAuthorization(pilotId, reason);
    this.store.audit('PILOT_MANUALLY_REVOKED', pilotId, { reason });
    return this.sendJson(res, 200, {
      status: 'LOCKED',
      pilot_id: pilotId,
      reason,
      emergency_stop_active: isEmergencyStopActive(this.config),
    });
  }

  private async handleReconcileConnection(res: ServerResponse): Promise<void> {
    const result = await this.reconcileConnectionWithBackend('operator_reconcile');
    return this.sendJson(res, 200, {
      ...result,
      emergency_stop_active: isEmergencyStopActive(this.config),
    });
  }

  private async handleShutdown(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const rawBody = await this.readBody(req);
    const body = JSON.parse(rawBody) as { confirmed: boolean };
    if (!body.confirmed) {
      return this.sendJson(res, 400, { error: 'CONFIRMATION_REQUIRED' });
    }

    this.sendJson(res, 200, { status: 'SHUTTING_DOWN' });
    setTimeout(() => {
      void this.stop();
    }, 100);
  }
}
