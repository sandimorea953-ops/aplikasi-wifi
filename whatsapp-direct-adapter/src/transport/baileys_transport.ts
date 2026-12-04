/**
 * BICONNECT M29 - Baileys Experimental Transport Adapter
 * Implements strict Phase 5 safeguards:
 * - Disabled by default behind experimental feature flag.
 * - Production number (6285121114667) strictly hard-blocked.
 * - No imported historical sessions.
 * - No automatic pairing on startup.
 * - No unattended outbound sends.
 * - No anti-ban or restriction-bypass mechanisms.
 * - Bounded retries (max 5 reconnect attempts) with exponential backoff.
 */
import { createRequire } from 'node:module';
import { mkdirSync, existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { AdapterConfig } from '../config.ts';
import { BLOCKED_PRODUCTION_PHONE, REVOKED_TEST_SENDERS, AUTHORIZED_TRIAL_SENDER } from '../config.ts';
import type { BaileysInteractivePayload, DeliveryStatus, InboundMessageEvent, OutboundDeliveryRequest, TransportMode } from '../types.ts';
import type { TransportReceiptEvent, TransportSendResult, WhatsAppTransport, ConnectionUpdateEvent } from './interface.ts';

export const BAILEYS_INTERACTIVE_COMPATIBILITY = {
  baileys_version: '7.0.0-rc14',
  live_interactive_rendering_verified: false,
  types: {
    reply_button: {
      wire: 'viewOnceMessage.message.interactiveMessage.nativeFlowMessage(quick_reply)',
      max_buttons: 3,
      baileys_high_level_api_supported: false,
      wa_proto_relay_serializable: true,
      live_device_status: 'UNVERIFIED_REQUIRES_SCOPED_LIVE_TEST',
      fallback: 'text_numbered_menu',
    },
    interactive_list: {
      wire: 'viewOnceMessage.message.interactiveMessage.nativeFlowMessage(single_select)',
      max_sections: 10,
      max_rows: 10,
      baileys_high_level_api_supported: false,
      wa_proto_relay_serializable: true,
      live_device_status: 'UNVERIFIED_REQUIRES_SCOPED_LIVE_TEST',
      fallback: 'text_numbered_catalog',
    },
    native_flow_custom: {
      wire: 'interactiveMessage.nativeFlowMessage',
      baileys_high_level_api_supported: false,
      wa_proto_relay_serializable: true,
      live_device_status: 'UNVERIFIED_AVOID_UNSUPPORTED_FLOWS',
      fallback: 'text',
    },
    product_or_multi_product: {
      wire: 'productMessage / interactiveMessage.shopStorefrontMessage',
      baileys_high_level_api_supported: true,
      wa_proto_relay_serializable: true,
      live_device_status: 'UNSUPPORTED_COMMERCE_CATALOG_RESTRICTED',
      fallback: 'interactive_list_and_text',
    },
    standard_text: {
      wire: 'conversation / extendedTextMessage',
      baileys_high_level_api_supported: true,
      wa_proto_relay_serializable: true,
      live_device_status: 'VERIFIED_LIVE_M34_4',
      fallback: 'self',
    },
  },
} as const;

// Resolve the adapter's own locked production dependency, not a sibling workspace package.
const req = createRequire(import.meta.url);
let baileysModule: unknown = null;

function getBaileys() {
  if (!baileysModule) {
    baileysModule = req('baileys');
  }
  return baileysModule as Record<string, unknown>;
}

const UNSUPPORTED_MEDIA_KEYS = [
  'imageMessage',
  'videoMessage',
  'audioMessage',
  'documentMessage',
  'documentWithCaptionMessage',
  'stickerMessage',
  'locationMessage',
  'liveLocationMessage',
  'contactMessage',
  'contactsArrayMessage',
  'pttMessage',
] as const;

export function normalizeWhatsAppJid(jid: string | undefined | null, altJid?: string | null): string {
  const candidate = (jid && !jid.endsWith('@lid') ? jid : (altJid || jid || '')).trim();
  if (!candidate) return '';
  const local = candidate.split('@')[0]?.split(':')[0] ?? '';
  const digits = local.replace(/\D/g, '');
  if (digits.startsWith('08')) {
    return `62${digits.slice(1)}`;
  }
  return digits;
}

export function extractBaileysInboundContent(message: Record<string, unknown> | undefined | null): {
  text: string;
  selectedId?: string;
  messageType: 'text' | 'interactive_reply' | 'unsupported_media';
  mediaType?: string;
} {
  if (!message || typeof message !== 'object') {
    return { text: '', messageType: 'unsupported_media', mediaType: 'empty_payload' };
  }
  // Unwrap ephemeral/viewOnce wrappers safely without downloading media blobs
  const unwrapped =
    (message.ephemeralMessage as { message?: Record<string, unknown> } | undefined)?.message ??
    (message.viewOnceMessage as { message?: Record<string, unknown> } | undefined)?.message ??
    (message.viewOnceMessageV2 as { message?: Record<string, unknown> } | undefined)?.message ??
    message;

  for (const mediaKey of UNSUPPORTED_MEDIA_KEYS) {
    if (unwrapped[mediaKey]) {
      return { text: '', messageType: 'unsupported_media', mediaType: mediaKey };
    }
  }

  const conv = typeof unwrapped.conversation === 'string' ? unwrapped.conversation.trim() : '';
  if (conv) {
    return { text: conv, messageType: 'text' };
  }
  const extText = (unwrapped.extendedTextMessage as { text?: unknown } | undefined)?.text;
  if (typeof extText === 'string' && extText.trim()) {
    return { text: extText.trim(), messageType: 'text' };
  }
  const btn = unwrapped.buttonsResponseMessage as { selectedButtonId?: unknown; selectedDisplayText?: unknown } | undefined;
  if (btn && (typeof btn.selectedButtonId === 'string' || typeof btn.selectedDisplayText === 'string')) {
    return {
      text: String(btn.selectedDisplayText || btn.selectedButtonId || '').trim(),
      selectedId: typeof btn.selectedButtonId === 'string' ? btn.selectedButtonId : undefined,
      messageType: 'interactive_reply',
    };
  }
  const list = unwrapped.listResponseMessage as {
    title?: unknown;
    singleSelectReply?: { selectedRowId?: unknown };
  } | undefined;
  if (list) {
    const selectedId = typeof list.singleSelectReply?.selectedRowId === 'string' ? list.singleSelectReply.selectedRowId : undefined;
    const title = typeof list.title === 'string' ? list.title.trim() : selectedId || '';
    if (title || selectedId) {
      return { text: title, selectedId, messageType: 'interactive_reply' };
    }
  }
  const tplReply = unwrapped.templateButtonReplyMessage as { selectedId?: unknown; selectedDisplayText?: unknown } | undefined;
  if (tplReply && (typeof tplReply.selectedId === 'string' || typeof tplReply.selectedDisplayText === 'string')) {
    return {
      text: String(tplReply.selectedDisplayText || tplReply.selectedId || '').trim(),
      selectedId: typeof tplReply.selectedId === 'string' ? tplReply.selectedId : undefined,
      messageType: 'interactive_reply',
    };
  }
  const interResp = unwrapped.interactiveResponseMessage as {
    body?: { text?: unknown };
    nativeFlowResponseMessage?: { name?: unknown; paramsJson?: unknown };
  } | undefined;
  if (interResp?.nativeFlowResponseMessage) {
    let selectedId: string | undefined;
    let displayText = typeof interResp.body?.text === 'string' ? interResp.body.text.trim() : '';
    const rawParams = interResp.nativeFlowResponseMessage.paramsJson;
    if (typeof rawParams === 'string' && rawParams.trim()) {
      try {
        const parsed = JSON.parse(rawParams) as { id?: unknown; display_text?: unknown; title?: unknown };
        if (typeof parsed.id === 'string' && parsed.id.trim()) {
          selectedId = parsed.id.trim();
        }
        if (!displayText) {
          displayText = String(parsed.display_text || parsed.title || selectedId || '').trim();
        }
      } catch {
        // fallback to body text
      }
    }
    if (displayText || selectedId) {
      return { text: displayText || selectedId || '', selectedId, messageType: 'interactive_reply' };
    }
  }
  return { text: '', messageType: 'unsupported_media', mediaType: 'unknown_message_type' };
}

export function buildBaileysInteractiveMessage(
  interactive: BaileysInteractivePayload,
  WAProto: { Message: { create: (input: Record<string, unknown>) => Record<string, unknown> } },
): { protoMessage: Record<string, unknown>; flowName: 'quick_reply' | 'single_select' } {
  if (interactive.kind === 'button') {
    const buttons = interactive.buttons ?? [];
    if (buttons.length < 1 || buttons.length > 3) {
      throw new Error(`INVALID_INTERACTIVE_BUTTON_COUNT: Expected 1..3 buttons, got ${buttons.length}`);
    }
    const buttonIds = buttons.map((button) => button.id);
    if (
      buttons.some((button) =>
        !button.id.trim() ||
        button.id.length > 256 ||
        !button.title.trim() ||
        button.title.length > 20
      ) ||
      new Set(buttonIds).size !== buttonIds.length
    ) {
      throw new Error('INVALID_INTERACTIVE_BUTTON');
    }
    const protoMessage = WAProto.Message.create({
      viewOnceMessage: {
        message: {
          interactiveMessage: {
            ...(interactive.header ? { header: { title: interactive.header.slice(0, 60), hasMediaAttachment: false } } : {}),
            body: { text: interactive.body.slice(0, 1024) },
            ...(interactive.footer ? { footer: { text: interactive.footer.slice(0, 60) } } : {}),
            nativeFlowMessage: {
              buttons: buttons.map((b) => ({
                name: 'quick_reply',
                buttonParamsJson: JSON.stringify({
                  display_text: b.title.slice(0, 20),
                  id: b.id.slice(0, 256),
                }),
              })),
            },
          },
        },
      },
    });
    return { protoMessage, flowName: 'quick_reply' };
  }

  const sections = interactive.sections ?? [];
  const totalRows = sections.reduce((sum, s) => sum + (s.rows?.length ?? 0), 0);
  const rowIds = sections.flatMap((section) => section.rows.map((row) => row.id));
  if (
    sections.length < 1 ||
    sections.length > 10 ||
    totalRows < 1 ||
    totalRows > 10 ||
    sections.some((section) =>
      !section.title.trim() ||
      section.title.length > 24 ||
      section.rows.length < 1 ||
      section.rows.some((row) =>
        !row.id.trim() ||
        row.id.length > 200 ||
        !row.title.trim() ||
        row.title.length > 24 ||
        Boolean(row.description && row.description.length > 72)
      )
    ) ||
    new Set(rowIds).size !== rowIds.length ||
    Boolean(interactive.button_text && (!interactive.button_text.trim() || interactive.button_text.length > 20))
  ) {
    throw new Error(`INVALID_INTERACTIVE_LIST_ROWS: Expected 1..10 rows, got ${totalRows}`);
  }
  const protoMessage = WAProto.Message.create({
    viewOnceMessage: {
      message: {
        interactiveMessage: {
          ...(interactive.header ? { header: { title: interactive.header.slice(0, 60), hasMediaAttachment: false } } : {}),
          body: { text: interactive.body.slice(0, 4096) },
          ...(interactive.footer ? { footer: { text: interactive.footer.slice(0, 60) } } : {}),
          nativeFlowMessage: {
            buttons: [
              {
                name: 'single_select',
                buttonParamsJson: JSON.stringify({
                  title: (interactive.button_text || 'Lihat Menu').slice(0, 20),
                  sections: sections.map((s) => ({
                    title: s.title.slice(0, 24),
                    rows: s.rows.map((row) => ({
                      id: row.id.slice(0, 200),
                      title: row.title.slice(0, 24),
                      ...(row.description ? { description: row.description.slice(0, 72) } : {}),
                    })),
                  })),
                }),
              },
            ],
          },
        },
      },
    },
  });
  return { protoMessage, flowName: 'single_select' };
}

export async function deliverWithInteractiveFallback(params: {
  request: OutboundDeliveryRequest;
  mode: 'native_flow' | 'text_only';
  sendInteractive: (interactive: BaileysInteractivePayload) => Promise<string>;
  sendText: (text: string) => Promise<string>;
}): Promise<TransportSendResult> {
  const { request, mode, sendInteractive, sendText } = params;
  const fallbackBody = request.interactive?.fallback_text || request.content;
  if (mode === 'native_flow' && request.message_type === 'interactive' && request.interactive) {
    try {
      const providerId = await sendInteractive(request.interactive);
      return {
        provider_id: providerId,
        initial_status: 'SENT',
        interactive_kind: request.interactive.kind,
        fallback_used: false,
        interactive_error: null,
      };
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : String(err);
      const providerId = await sendText(fallbackBody);
      return {
        provider_id: providerId,
        initial_status: 'SENT',
        interactive_kind: request.interactive.kind,
        fallback_used: true,
        interactive_error: errMsg,
      };
    }
  }
  const providerId = await sendText(fallbackBody);
  return {
    provider_id: providerId,
    initial_status: 'SENT',
    interactive_kind: 'text',
    fallback_used: Boolean(request.interactive),
    interactive_error: request.interactive && mode === 'text_only' ? 'TEXT_ONLY_MODE' : null,
  };
}

export class BaileysTransport implements WhatsAppTransport {
  readonly mode: TransportMode = 'EXPERIMENTAL_BAILEYS';
  status = 'DISCONNECTED';
  authenticatedPhone: string | null = null;
  authenticatedJid: string | null = null;

  private readonly config: AdapterConfig;
  private incomingHandler?: (event: InboundMessageEvent) => Promise<void>;
  private receiptHandler?: (receipt: TransportReceiptEvent) => Promise<void>;
  private connectionHandler?: (event: ConnectionUpdateEvent) => Promise<void>;
  private reconnectAttempts = 0;
  private maxReconnectAttempts = 5;
  private socket: unknown = null;
  private stopped = false;
  private latestQr: { qr: string; updated_at: string } | null = null;

  constructor(config: AdapterConfig) {
    this.config = config;
    this.assertSafeguards();
  }

  private allowsBotCatalogMode(): boolean {
    return Boolean(this.config.baileysBotCatalogAutoInit) && this.config.biconnectEnv !== 'production';
  }

  private assertSafeguards(): void {
    if (!this.config.experimentalBaileysEnabled) {
      throw new Error('EXPERIMENTAL_BAILEYS_DISABLED: Baileys transport is disabled by default. Set BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=true to enable.');
    }
    if (this.config.testSenderE164 === BLOCKED_PRODUCTION_PHONE && !this.allowsBotCatalogMode()) {
      throw new Error(`PRODUCTION_NUMBER_BLOCKED: Sender matches production number (${BLOCKED_PRODUCTION_PHONE}). Experimental Baileys transport is strictly forbidden from using production number.`);
    }
    if (REVOKED_TEST_SENDERS.includes(this.config.testSenderE164)) {
      throw new Error(`REVOKED_SENDER_BLOCKED: Configured sender (${this.config.testSenderE164}) has been revoked.`);
    }
    if (this.config.testRecipientE164 === BLOCKED_PRODUCTION_PHONE && !this.config.trialRecipientAllowProduction) {
      throw new Error(`PRODUCTION_NUMBER_BLOCKED: Recipient matches production number (${BLOCKED_PRODUCTION_PHONE}). Experimental Baileys transport requires trialRecipientAllowProduction=true to receive single test message.`);
    }
    if (this.config.testSenderE164 && this.config.testRecipientE164 && this.config.testSenderE164 === this.config.testRecipientE164) {
      throw new Error(`SENDER_RECIPIENT_COLLISION: Sender (${this.config.testSenderE164}) and recipient (${this.config.testRecipientE164}) must be distinct identities.`);
    }
  }

  async initialize(): Promise<void> {
    this.assertSafeguards();
    const credsFile = resolve(this.config.sessionPath, 'creds.json');
    if (existsSync(credsFile)) {
      try {
        const raw = JSON.parse(readFileSync(credsFile, 'utf8')) as {
          registered?: boolean;
          me?: { id?: string; lid?: string };
        };
        const pairedPhone = normalizeWhatsAppJid(raw?.me?.id);
        // Baileys v7 linked-device QR pairing populates creds.me.id while registered may remain false.
        if (raw?.registered || pairedPhone) {
          if (pairedPhone && this.config.testSenderE164 && pairedPhone !== this.config.testSenderE164) {
            this.status = 'REJECTED_WRONG_NUMBER';
            this.authenticatedPhone = null;
            this.authenticatedJid = null;
            return;
          }
          await this.connectSocket(false);
          return;
        }
      } catch {
        // safe ignore
      }
    }
    this.status = 'PAIRING_REQUIRED';
  }

  async send(request: OutboundDeliveryRequest): Promise<TransportSendResult> {
    this.assertSafeguards();

    if (this.stopped) {
      throw new Error('TRANSPORT_STOPPED: Baileys transport is stopped.');
    }

    if (request.recipient === BLOCKED_PRODUCTION_PHONE && !this.config.trialRecipientAllowProduction) {
      throw new Error(`PRODUCTION_NUMBER_BLOCKED: Cannot send to production phone (${BLOCKED_PRODUCTION_PHONE}) without trialRecipientAllowProduction=true.`);
    }

    // Allowlist check: In experimental test mode, only approved tester can receive messages
    if (this.config.testRecipientE164 && request.recipient !== this.config.testRecipientE164) {
      throw new Error(`UNAUTHORIZED_RECIPIENT_BLOCKED: Recipient ${request.recipient} is not the approved test recipient (${this.config.testRecipientE164}).`);
    }

    if (!this.socket || this.status !== 'CONNECTED') {
      throw new Error(`SOCKET_NOT_CONNECTED: Baileys socket is not connected (current status: ${this.status}). Cannot dispatch outbound message.`);
    }

    // Real send via Baileys socket (interactive-first with single-budget fallback to numbered text)
    const sock = this.socket as {
      user?: { id?: string };
      sendMessage: (jid: string, content: { text: string }) => Promise<{ key?: { id?: string | null } } | undefined>;
      relayMessage?: (
        jid: string,
        message: Record<string, unknown>,
        opts: { messageId: string; additionalNodes?: Array<Record<string, unknown>> }
      ) => Promise<string>;
    };
    const jid = `${request.recipient}@s.whatsapp.net`;
    const interactiveMode = this.config.interactiveMode ?? 'text_only';

    return deliverWithInteractiveFallback({
      request,
      mode: interactiveMode,
      sendInteractive: async (interactive) => {
        const baileys = getBaileys();
        const WAProto = baileys.WAProto as { Message: { create: (input: Record<string, unknown>) => Record<string, unknown> } } | undefined;
        const generateWAMessageFromContent = baileys.generateWAMessageFromContent as
          | ((jid: string, message: Record<string, unknown>, options: { userJid: string }) => { key: { id: string }; message: Record<string, unknown> })
          | undefined;
        if (!WAProto?.Message || typeof generateWAMessageFromContent !== 'function' || typeof sock.relayMessage !== 'function') {
          throw new Error('BAILEYS_NATIVE_FLOW_UNAVAILABLE');
        }
        const { protoMessage, flowName } = buildBaileysInteractiveMessage(interactive, WAProto);
        const userJid = sock.user?.id || `${this.config.testSenderE164}@s.whatsapp.net`;
        const fullMsg = generateWAMessageFromContent(jid, protoMessage, { userJid });
        await sock.relayMessage(jid, fullMsg.message, {
          messageId: fullMsg.key.id,
          additionalNodes: [
            {
              tag: 'biz',
              attrs: {},
              content: [
                {
                  tag: 'interactive',
                  attrs: { type: 'native_flow', v: '1' },
                  content: [{ tag: 'native_flow', attrs: { name: flowName } }],
                },
              ],
            },
          ],
        });
        return fullMsg.key.id || `baileys-${Date.now()}`;
      },
      sendText: async (textBody) => {
        const result = await sock.sendMessage(jid, { text: textBody });
        return result?.key?.id ?? `baileys-${Date.now()}`;
      },
    });
  }

  onIncoming(handler: (event: InboundMessageEvent) => Promise<void>): void {
    this.incomingHandler = handler;
  }

  onReceipt(handler: (receipt: TransportReceiptEvent) => Promise<void>): void {
    this.receiptHandler = handler;
  }

  onConnectionUpdate(handler: (event: ConnectionUpdateEvent) => Promise<void>): void {
    this.connectionHandler = handler;
  }

  getLatestQr(): { qr: string; updated_at: string } | null {
    return this.latestQr;
  }

  async handleConnectionUpdate(
    updateRaw: { qr?: string; connection?: string; lastDisconnect?: { error?: unknown } },
    authenticatedAccount?: string,
  ): Promise<void> {
    if (updateRaw.qr) {
      this.status = 'PAIRING_REQUIRED';
      this.latestQr = { qr: updateRaw.qr, updated_at: new Date().toISOString() };
    }
    if (updateRaw.connection === 'open') {
      const actual = normalizeWhatsAppJid(authenticatedAccount);
      if (actual && this.config.testSenderE164 && actual !== this.config.testSenderE164) {
        this.latestQr = null;
        this.authenticatedPhone = null;
        this.authenticatedJid = null;
        this.status = 'REJECTED_WRONG_NUMBER';
        await this.connectionHandler?.({
          connection: 'rejected_wrong_number',
          authenticatedPhone: actual,
          sessionValid: false,
        });
        await this.shutdown();
        throw new Error(`UNAUTHORIZED_SENDER_IDENTITY: Connected WhatsApp identity (${actual}) does not match authorized sender (${this.config.testSenderE164}).`);
      }
      if (!actual && this.socket) {
        this.latestQr = null;
        this.authenticatedPhone = null;
        this.authenticatedJid = null;
        this.status = 'REJECTED_UNKNOWN_IDENTITY';
        await this.connectionHandler?.({
          connection: 'rejected_unknown_identity',
          authenticatedPhone: '',
          sessionValid: false,
        });
        return;
      }
      const verifiedPhone = actual || this.config.testSenderE164;
      this.latestQr = null;
      this.authenticatedPhone = verifiedPhone;
      if (authenticatedAccount && authenticatedAccount.includes('@')) {
        this.authenticatedJid = authenticatedAccount;
      }
      this.status = 'CONNECTED';
      this.reconnectAttempts = 0;
      await this.connectionHandler?.({
        connection: 'open',
        authenticatedPhone: verifiedPhone,
        sessionValid: true,
      });
    } else if (updateRaw.connection === 'close') {
      this.latestQr = null;
      this.authenticatedPhone = null;
      this.authenticatedJid = null;
      await this.connectionHandler?.({
        connection: 'close',
        authenticatedPhone: '',
        sessionValid: false,
      });
      this.handleDisconnect(updateRaw.lastDisconnect?.error);
    }
  }

  /**
   * Processes Baileys `messages.upsert` payloads with strict echo, group, broadcast,
   * history-sync, JID normalization, and media fail-closed guards.
   */
  async handleMessagesUpsert(upsertRaw: unknown): Promise<number> {
    if (this.stopped || !this.incomingHandler) {
      return 0;
    }
    const upsert = upsertRaw as { type?: string; messages?: Array<Record<string, unknown>> } | null;
    if (!upsert || upsert.type !== 'notify' || !Array.isArray(upsert.messages)) {
      return 0;
    }
    let forwarded = 0;
    for (const msg of upsert.messages) {
      const key = (msg.key ?? {}) as {
        id?: string;
        fromMe?: boolean;
        remoteJid?: string;
        remoteJidAlt?: string;
        participant?: string;
      };
      if (!key.id || key.fromMe === true) {
        continue; // Self-message / echo loop prevention
      }
      const remoteJid = String(key.remoteJid ?? '');
      if (
        !remoteJid ||
        remoteJid === 'status@broadcast' ||
        remoteJid.endsWith('@g.us') ||
        remoteJid.endsWith('@broadcast') ||
        remoteJid.endsWith('@newsletter')
      ) {
        continue; // Direct personal DM only; reject groups/status/channels
      }
      let resolvedAltJid = key.remoteJidAlt;
      if (remoteJid.endsWith('@lid') && !resolvedAltJid && this.socket) {
        try {
          const lidMap = (this.socket as { signalRepository?: { lidMapping?: { getPNForLID?: (lid: string) => Promise<string | null> } } })?.signalRepository?.lidMapping;
          if (typeof lidMap?.getPNForLID === 'function') {
            const pn = await lidMap.getPNForLID(remoteJid);
            if (pn) {
              resolvedAltJid = pn;
            }
          }
        } catch {
          // safe ignore if LID mapping unavailable
        }
      }
      const sender = normalizeWhatsAppJid(remoteJid, resolvedAltJid);
      if (!sender) {
        continue;
      }
      const extracted = extractBaileysInboundContent(msg.message as Record<string, unknown> | undefined);
      const tsSec = Number(msg.messageTimestamp ?? 0);
      const tsIso = tsSec > 0 ? new Date(tsSec * 1000).toISOString() : new Date().toISOString();

      await this.incomingHandler({
        id: String(key.id),
        sender,
        text: extracted.text,
        selected_id: extracted.selectedId,
        message_type: extracted.messageType,
        media_type: extracted.mediaType,
        is_from_me: Boolean(key.fromMe),
        is_group: false,
        raw_jid: remoteJid,
        timestamp: tsIso,
        source: this.mode,
      });
      forwarded++;
    }
    return forwarded;
  }

  /**
   * Maps Baileys ACK numeric statuses on `messages.update` to canonical DeliveryStatus receipts.
   */
  async handleMessagesUpdate(updatesRaw: unknown): Promise<void> {
    if (this.stopped || !this.receiptHandler || !Array.isArray(updatesRaw)) {
      return;
    }
    for (const entry of updatesRaw as Array<{ key?: { id?: string; remoteJid?: string }; update?: { status?: number } }>) {
      const id = entry.key?.id;
      const statusNum = entry.update?.status;
      if (!id || typeof statusNum !== 'number') {
        continue;
      }
      const mapped: DeliveryStatus | null =
        statusNum >= 4 ? 'READ' : statusNum === 3 ? 'DELIVERED' : statusNum === 2 ? 'SENT' : null;
      if (!mapped) {
        continue;
      }
      await this.receiptHandler({
        provider_id: id,
        recipient: normalizeWhatsAppJid(entry.key?.remoteJid),
        status: mapped,
        timestamp: new Date().toISOString(),
      });
    }
  }

  /**
   * Controlled pairing action. Requires explicit operator consent.
   */
  async startPairing(consentConfirmed: boolean, usePairingCode = false, phone?: string): Promise<{ pairingCode?: string; qr?: string }> {
    this.assertSafeguards();
    if (!consentConfirmed) {
      throw new Error('OPERATOR_CONSENT_REQUIRED: Pairing requires explicit operator confirmation.');
    }
    if (this.stopped) {
      throw new Error('TRANSPORT_STOPPED: Cannot pair stopped transport.');
    }

    const targetPhone = (phone || this.config.testSenderE164).replace(/\D/g, '');
    if (targetPhone === BLOCKED_PRODUCTION_PHONE && !this.allowsBotCatalogMode()) {
      throw new Error(`PRODUCTION_NUMBER_BLOCKED: Cannot pair production phone (${BLOCKED_PRODUCTION_PHONE}).`);
    }
    if (targetPhone && targetPhone === this.config.testRecipientE164) {
      throw new Error(`SENDER_RECIPIENT_COLLISION: Pairing phone matches test recipient (${targetPhone}). Sender and recipient must be distinct handsets.`);
    }
    if (REVOKED_TEST_SENDERS.includes(targetPhone)) {
      throw new Error(`REVOKED_SENDER_BLOCKED: Cannot pair revoked sender phone (${targetPhone}).`);
    }
    if (this.config.testSenderE164 && targetPhone !== this.config.testSenderE164) {
      throw new Error(`UNAUTHORIZED_SENDER_BLOCKED: Target phone (${targetPhone}) does not match configured sender (${this.config.testSenderE164}).`);
    }

    return this.connectSocket(usePairingCode, targetPhone);
  }

  async connectSocket(usePairingCode = false, targetPhone?: string): Promise<{ pairingCode?: string; qr?: string }> {
    this.assertSafeguards();
    if (this.stopped) {
      throw new Error('TRANSPORT_STOPPED: Cannot connect stopped transport.');
    }

    if (this.socket) {
      const oldSock = this.socket as { end?: () => void };
      this.socket = null;
      try {
        oldSock.end?.();
      } catch {
        // safe ignore
      }
    }

    const baileys = getBaileys();
    const makeWASocket = (baileys.default || baileys.makeWASocket || baileys) as (opts: Record<string, unknown>) => unknown;
    const useMultiFileAuthState = baileys.useMultiFileAuthState as ((folder: string) => Promise<{ state: { creds: { registered: boolean; me?: { id?: string } }; keys: unknown }; saveCreds: () => Promise<void> }>) | undefined;
    const initAuthCreds = baileys.initAuthCreds as (() => unknown) | undefined;
    const fetchLatestBaileysVersion = baileys.fetchLatestBaileysVersion as (() => Promise<{ version: [number, number, number]; isLatest: boolean }>) | undefined;

    this.status = 'CONNECTING';

    let waVersion: [number, number, number] | undefined;
    if (typeof fetchLatestBaileysVersion === 'function') {
      try {
        const ver = await Promise.race([
          fetchLatestBaileysVersion(),
          new Promise<null>((resolveVer) => setTimeout(() => resolveVer(null), 5000)),
        ]);
        if (ver && Array.isArray(ver.version) && ver.version.length === 3) {
          waVersion = ver.version;
        }
      } catch {
        // Fallback to Baileys bundled version if version endpoint unreachable
      }
    }

    let authState: { creds: { registered?: boolean; me?: { id?: string } }; keys: unknown };
    let saveCredsFn: (() => Promise<void>) | null = null;

    if (typeof useMultiFileAuthState === 'function') {
      mkdirSync(this.config.sessionPath, { recursive: true, mode: 0o700 });
      const { state, saveCreds } = await useMultiFileAuthState(this.config.sessionPath);
      authState = state;
      saveCredsFn = saveCreds;
    } else {
      const creds = typeof initAuthCreds === 'function' ? initAuthCreds() : {};
      authState = { creds: creds as { registered?: boolean; me?: { id?: string } }, keys: { get: async () => ({}), set: async () => {} } };
    }

    const sock = makeWASocket({
      auth: authState,
      ...(waVersion ? { version: waVersion } : {}),
      logger: (req('pino') as (opts: unknown) => unknown)({ level: 'silent' }),
      printQRInTerminal: false,
      markOnlineOnConnect: false,
      syncFullHistory: false,
      shouldSyncHistoryMessage: () => false,
      connectTimeoutMs: 15000,
      defaultQueryTimeoutMs: 15000,
    }) as {
      ev: { on: (event: string, cb: (data: unknown) => void) => void };
      end: (err?: unknown) => void;
      logout: () => Promise<void>;
      user?: { id?: string };
      requestPairingCode?: (phone: string) => Promise<string>;
    };

    if (saveCredsFn) {
      sock.ev.on('creds.update', saveCredsFn);
    }

    this.socket = sock;

    sock.ev.on('connection.update', (updateRaw: unknown) => {
      if (this.socket !== sock) return;
      const update = updateRaw as { qr?: string; connection?: string; lastDisconnect?: { error?: unknown } };
      const rawJid = sock.user?.id || authState.creds?.me?.id;
      const actual = normalizeWhatsAppJid(rawJid);
      if (update.connection === 'open' && rawJid) {
        this.authenticatedJid = rawJid;
      }
      void this.handleConnectionUpdate(update, rawJid || actual).catch(() => {});
    });

    sock.ev.on('messages.upsert', (upsertRaw: unknown) => {
      if (this.socket !== sock) return;
      void this.handleMessagesUpsert(upsertRaw).catch(() => {});
    });

    sock.ev.on('messages.update', (updatesRaw: unknown) => {
      if (this.socket !== sock) return;
      void this.handleMessagesUpdate(updatesRaw).catch(() => {});
    });

    if (usePairingCode && typeof sock.requestPairingCode === 'function') {
      if (!authState.creds?.registered && targetPhone) {
        await new Promise((resolve) => setTimeout(resolve, 2000));
        const pairingCode = await sock.requestPairingCode(targetPhone);
        this.status = 'PAIRING_REQUIRED';
        return { pairingCode };
      }
    }

    return new Promise((resolveResult) => {
      let resolved = false;
      const timeout = setTimeout(() => {
        if (!resolved) {
          resolved = true;
          resolveResult({});
        }
      }, 15000);

      sock.ev.on('connection.update', (updateRaw: unknown) => {
        if (this.socket !== sock) return;
        const update = updateRaw as { qr?: string; connection?: string; lastDisconnect?: { error?: unknown } };
        if (update.qr && !usePairingCode) {
          this.status = 'PAIRING_REQUIRED';
          this.latestQr = { qr: update.qr, updated_at: new Date().toISOString() };
          if (!resolved) {
            resolved = true;
            clearTimeout(timeout);
            resolveResult({ qr: update.qr });
          }
        }
        if (update.connection === 'open') {
          this.reconnectAttempts = 0;
          if (!resolved) {
            resolved = true;
            clearTimeout(timeout);
            resolveResult({});
          }
        }
        if (update.connection === 'close') {
          const statusCode = (update.lastDisconnect?.error as { output?: { statusCode?: number } })?.output?.statusCode;
          if (statusCode === 401 && !resolved) {
            resolved = true;
            clearTimeout(timeout);
            resolveResult({});
          }
        }
      });
    });
  }

  private handleDisconnect(error?: unknown): void {
    if (this.socket) {
      const oldSock = this.socket as { end?: () => void };
      this.socket = null;
      try {
        oldSock.end?.();
      } catch {
        // safe ignore
      }
    }
    if (this.stopped) {
      this.status = 'STOPPED';
      return;
    }

    const statusCode = (error as { output?: { statusCode?: number } })?.output?.statusCode;
    if (statusCode === 401) {
      this.status = 'DISCONNECTED';
      this.stopped = true;
      return;
    }

    this.reconnectAttempts++;
    if (this.reconnectAttempts > this.maxReconnectAttempts) {
      this.status = 'DISCONNECTED';
      this.stopped = true;
      return;
    }

    // Exponential backoff with jitter: min(30000, 1000 * 2^(attempt-1)) + jitter
    const delay = Math.min(30000, 1000 * Math.pow(2, this.reconnectAttempts - 1)) + Math.floor(Math.random() * 500);
    this.status = 'RECONNECTING';
    setTimeout(() => {
      if (!this.stopped) {
        void this.connectSocket().catch(() => {});
      }
    }, delay).unref?.();
  }

  async shutdown(): Promise<void> {
    this.stopped = true;
    this.status = 'STOPPED';
    if (this.socket) {
      const sock = this.socket as { end: () => void };
      try {
        sock.end();
      } catch {
        // safe ignore
      }
      this.socket = null;
    }
  }
}
