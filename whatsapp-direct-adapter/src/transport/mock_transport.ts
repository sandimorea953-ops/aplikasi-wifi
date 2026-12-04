/**
 * BICONNECT M29 - Mock WhatsApp Transport
 * Hermetic, socket-free transport for testing complete payment & voucher fulfillment flows.
 */
import { randomUUID } from 'node:crypto';
import type { DeliveryStatus, InboundMessageEvent, OutboundDeliveryRequest, TransportMode } from '../types.ts';
import type { TransportReceiptEvent, TransportSendResult, WhatsAppTransport } from './interface.ts';

export interface MockSentMessage {
  provider_id: string;
  recipient: string;
  content: string;
  metadata?: Record<string, unknown>;
  timestamp: string;
  terminal_status: DeliveryStatus;
}

export interface MockInboundOptions {
  messageType?: InboundMessageEvent['message_type'];
  selectedId?: string;
  mediaType?: string;
}

export class MockTransport implements WhatsAppTransport {
  readonly mode: TransportMode = 'MOCK';
  status = 'READY';
  authenticatedPhone: string | null = null;

  private incomingHandler?: (event: InboundMessageEvent) => Promise<void>;
  private receiptHandler?: (receipt: TransportReceiptEvent) => Promise<void>;
  private sentMessages: MockSentMessage[] = [];
  private failNextSend = false;
  private failNextSendError = { code: 'MOCK_SEND_ERROR', message: 'Simulated send failure' };
  private simulateDeliveryDelayMs = 20;

  async initialize(): Promise<void> {
    this.status = 'READY';
  }

  setFailNextSend(fail: boolean, code = 'MOCK_SEND_ERROR', message = 'Simulated send failure'): void {
    this.failNextSend = fail;
    this.failNextSendError = { code, message };
  }

  setDeliveryDelay(ms: number): void {
    this.simulateDeliveryDelayMs = ms;
  }

  async send(request: OutboundDeliveryRequest): Promise<TransportSendResult> {
    if (this.status === 'STOPPED') {
      throw new Error('TRANSPORT_STOPPED: Mock transport is stopped');
    }

    if (this.failNextSend) {
      this.failNextSend = false;
      const err = new Error(this.failNextSendError.message);
      (err as unknown as { code: string }).code = this.failNextSendError.code;
      throw err;
    }

    const providerId = `mock-wamid-${randomUUID().slice(0, 12)}`;
    const now = new Date().toISOString();

    const record: MockSentMessage = {
      provider_id: providerId,
      recipient: request.recipient,
      content: request.content,
      metadata: request.metadata,
      timestamp: now,
      terminal_status: 'ACCEPTED',
    };
    this.sentMessages.push(record);

    // Asynchronously simulate Meta handset delivery receipt
    if (this.simulateDeliveryDelayMs >= 0) {
      setTimeout(() => {
        if (this.status === 'STOPPED') return;
        record.terminal_status = 'DELIVERED';
        if (this.receiptHandler) {
          void this.receiptHandler({
            provider_id: providerId,
            recipient: request.recipient,
            status: 'DELIVERED',
            timestamp: new Date().toISOString(),
          }).catch(() => {});
        }
      }, this.simulateDeliveryDelayMs).unref?.();
    }

    return {
      provider_id: providerId,
      initial_status: 'ACCEPTED',
      raw_response: { success: true, mock: true },
    };
  }

  onIncoming(handler: (event: InboundMessageEvent) => Promise<void>): void {
    this.incomingHandler = handler;
  }

  onReceipt(handler: (receipt: TransportReceiptEvent) => Promise<void>): void {
    this.receiptHandler = handler;
  }

  async simulateInbound(
    sender: string,
    text: string,
    id: string = randomUUID(),
    options: MockInboundOptions = {}
  ): Promise<void> {
    if (!this.incomingHandler) {
      throw new Error('NO_INCOMING_HANDLER_REGISTERED');
    }
    const event: InboundMessageEvent = {
      id,
      sender,
      text,
      timestamp: new Date().toISOString(),
      source: 'MOCK',
      message_type: options.messageType ?? (options.selectedId ? 'interactive_reply' : 'text'),
      selected_id: options.selectedId,
      media_type: options.mediaType,
    };
    await this.incomingHandler(event);
  }

  async simulateReceipt(providerId: string, recipient: string, status: DeliveryStatus, error?: { code: string; message: string }): Promise<void> {
    if (!this.receiptHandler) return;
    await this.receiptHandler({
      provider_id: providerId,
      recipient,
      status,
      timestamp: new Date().toISOString(),
      error_code: error?.code,
      error_message: error?.message,
    });
  }

  getSentMessages(): MockSentMessage[] {
    return [...this.sentMessages];
  }

  clearSentMessages(): void {
    this.sentMessages = [];
  }

  async startPairing(consentConfirmed: boolean, usePairingCode = false, phone?: string): Promise<{ pairingCode?: string; qr?: string }> {
    if (!consentConfirmed) {
      throw new Error('OPERATOR_CONSENT_REQUIRED: Pairing requires explicit operator confirmation.');
    }
    return {
      pairingCode: usePairingCode ? 'MOCK-1234' : undefined,
      qr: usePairingCode ? undefined : 'data:image/png;base64,mockqr',
    };
  }

  async shutdown(): Promise<void> {
    this.status = 'STOPPED';
  }
}
