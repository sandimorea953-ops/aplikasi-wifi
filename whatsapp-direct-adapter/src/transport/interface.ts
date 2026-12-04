/**
 * BICONNECT M29 - WhatsApp Transport Adapter Interface
 * Common contract implemented by both MockTransport and BaileysTransport.
 */
import type { DeliveryStatus, InboundMessageEvent, OutboundDeliveryRequest, TransportMode } from '../types.ts';

export interface TransportSendResult {
  provider_id: string;
  initial_status: DeliveryStatus;
  interactive_kind?: string;
  fallback_used?: boolean;
  interactive_error?: string | null;
  raw_response?: unknown;
}

export interface TransportReceiptEvent {
  provider_id: string;
  recipient: string;
  status: DeliveryStatus;
  timestamp: string;
  error_code?: string;
  error_message?: string;
}

export interface PairingResult {
  pairingCode?: string;
  qr?: string;
}

export interface ConnectionUpdateEvent {
  connection: string;
  authenticatedPhone?: string;
  sessionValid: boolean;
}

export interface WhatsAppTransport {
  readonly mode: TransportMode;
  status: string;
  authenticatedPhone?: string | null;
  authenticatedJid?: string | null;

  initialize(): Promise<void>;

  send(request: OutboundDeliveryRequest): Promise<TransportSendResult>;

  onIncoming(handler: (event: InboundMessageEvent) => Promise<void>): void;

  onReceipt(handler: (receipt: TransportReceiptEvent) => Promise<void>): void;

  onConnectionUpdate?(handler: (event: ConnectionUpdateEvent) => Promise<void>): void;

  startPairing?(consentConfirmed: boolean, usePairingCode?: boolean, phone?: string): Promise<PairingResult>;

  getLatestQr?(): { qr: string; updated_at: string } | null;

  shutdown(): Promise<void>;
}
