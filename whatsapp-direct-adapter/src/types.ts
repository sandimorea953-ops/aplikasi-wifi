/**
 * BICONNECT M29 - WhatsApp Direct Adapter Types & Contracts
 * Strict type definitions for message models, transport interfaces, and delivery audit.
 */

export type TransportMode = 'MOCK' | 'EXPERIMENTAL_BAILEYS';

export type DeliveryStatus =
  | 'QUEUED'
  | 'SENDING'
  | 'ACCEPTED'
  | 'SENT'
  | 'DELIVERED'
  | 'READ'
  | 'FAILED'
  | 'UNKNOWN';

export interface BaileysInteractiveButton {
  id: string;
  title: string;
}

export interface BaileysInteractiveRow {
  id: string;
  title: string;
  description?: string;
}

export interface BaileysInteractiveSection {
  title: string;
  rows: BaileysInteractiveRow[];
}

export interface BaileysInteractivePayload {
  kind: 'button' | 'list';
  header?: string;
  body: string;
  footer?: string;
  button_text?: string;
  buttons?: BaileysInteractiveButton[];
  sections?: BaileysInteractiveSection[];
  fallback_text: string;
}

export interface OutboundDeliveryRequest {
  idempotency_key: string;
  recipient: string; // E.164 digits without +, e.g. "62895618314660"
  content: string;
  message_type?: 'text' | 'voucher_notification' | 'interactive';
  interactive?: BaileysInteractivePayload | null;
  metadata?: {
    order_id?: string;
    package_code?: string;
    voucher_code?: string;
    hotspot_username?: string;
    payment_status?: string;
    amount?: number;
    [key: string]: unknown;
  };
}

export interface DeliveryAttempt {
  attempt_number: number;
  timestamp: string;
  status: DeliveryStatus;
  provider_message_id: string | null;
  error_code: string | null;
  error_message: string | null;
}

export interface DeliveryRecord {
  idempotency_key: string;
  recipient: string;
  content_hash: string;
  status: DeliveryStatus;
  provider_message_id: string | null;
  created_at: string;
  updated_at: string;
  attempts: DeliveryAttempt[];
  metadata?: Record<string, unknown>;
}

export interface InboundMessageEvent {
  id: string;
  sender: string;
  text: string;
  timestamp: string;
  source: TransportMode;
  message_type?: 'text' | 'interactive_reply' | 'unsupported_media';
  selected_id?: string;
  media_type?: string;
  is_from_me?: boolean;
  is_group?: boolean;
  raw_jid?: string;
  raw?: unknown;
}

export interface InboundBridgeResult {
  event_id: string;
  accepted: boolean;
  duplicate: boolean;
  status:
    | 'PROCESSED'
    | 'DUPLICATE_IGNORED'
    | 'REJECTED_EMERGENCY_STOP'
    | 'REJECTED_ECHO'
    | 'REJECTED_REVOKED_SENDER'
    | 'REJECTED_UNAUTHORIZED_SENDER'
    | 'REJECTED_UNSUPPORTED_MEDIA'
    | 'REJECTED_PILOT_COMMAND_OUT_OF_SCOPE'
    | 'REJECTED_RATE_LIMITED'
    | 'INBOUND_IDENTITY_CONFLICT'
    | 'BACKEND_FORWARD_FAILED';
  reply_phase?: string | null;
  outbound_status?: string | null;
  outbound_message_id?: string | null;
}

export interface PilotAuthorizationRecord {
  pilot_id: string;
  approved_sender: string;
  approved_recipient: string;
  sender_ownership_confirmed: boolean;
  recipient_consent_confirmed: boolean;
  inbound_replies_authorized: boolean;
  permitted_actions: string[];
  max_outbound_messages: number;
  consumed_outbound_messages: number;
  status: 'PENDING_APPROVAL' | 'APPROVED' | 'ACTIVE' | 'EXHAUSTED' | 'LOCKED' | 'FAILED_UNKNOWN';
  transport_mode: TransportMode;
  operator_reference: string | null;
  starts_at: string;
  expires_at: string;
  last_provider_message_id: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdapterHealth {
  mode: TransportMode;
  status: 'READY' | 'CONNECTED' | 'DISCONNECTED' | 'PAIRING_REQUIRED' | 'STOPPED';
  queue_size: number;
  processed_count: number;
  experimental_baileys_enabled: boolean;
  emergency_stop_active: boolean;
  uptime_seconds: number;
}

export interface TrialBudgetRecord {
  trial_id: string;
  allowed_sender: string;
  allowed_recipient: string;
  max_submissions: number;
  consumed_count: number;
  status: 'INITIALIZED' | 'RESERVED' | 'SUBMITTED' | 'EXHAUSTED' | 'FAILED' | 'UNKNOWN';
  provider_message_id: string | null;
  content_hash: string | null;
  error_message: string | null;
  reserved_at: string | null;
  submitted_at: string | null;
  created_at: string;
  updated_at: string;
}
