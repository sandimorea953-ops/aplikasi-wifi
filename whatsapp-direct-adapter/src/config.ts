/**
 * BICONNECT M29 - WhatsApp Direct Adapter Configuration
 * Fail-closed configuration parser with strict safety invariants.
 */
import { existsSync, readFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import type { TransportMode } from './types.ts';

export interface AdapterConfig {
  mode: TransportMode;
  host: string;
  port: number;
  internalApiKey: string;
  internalHmacSecret: string;
  storagePath: string;
  sessionPath: string;
  encryptionKey: string;
  experimentalBaileysEnabled: boolean;
  baileysBotCatalogAutoInit?: boolean;
  whatsappProvider?: string;
  interactiveMode?: 'native_flow' | 'text_only';
  testSenderE164: string;
  testRecipientE164: string;
  trialRecipientAllowProduction: boolean;
  trialId: string;
  pilotId?: string;
  backendWebhookUrl?: string;
  backendWebhookSecret?: string;
  autoReplyInbound?: boolean;
  inboundRateLimitPerMinute?: number;
  biconnectEnv: string;
  emergencyStopPath: string;
  maxRetries: number;
  rateLimitPerMinute: number;
  sendTimeoutMs?: number;
}

// M32.1 Authoritative Role Clarification:
// - BOT_NUMBER = 6285121114667 (official Meta WABA / API.CO.ID bot only; MUST NEVER pair/send via Baileys).
// - TEST_CUSTOMER_NUMBER = 6285899221961 (customer handset; MUST NEVER act as BiConnect bot).
// AUTHORIZED_TRIAL_SENDER below is retained strictly for legacy M30.4 Baileys forensic unit tests.
export const BLOCKED_PRODUCTION_PHONE = '6285121114667';
export const REVOKED_TEST_SENDERS: readonly string[] = ['62895618314660'];
export const AUTHORIZED_TRIAL_SENDER = '6285899221961';

export const DEFAULT_DEV_API_KEY = 'dev-direct-adapter-key-change-in-prod-0123456789';
export const DEFAULT_DEV_HMAC_SECRET = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
export const DEFAULT_DEV_ENCRYPTION_KEY = 'fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210';

export function loadConfig(env: NodeJS.ProcessEnv = process.env): AdapterConfig {
  const initialEnv = (env.BICONNECT_ENVIRONMENT ?? 'development').toLowerCase();
  const workingEnv: NodeJS.ProcessEnv = { ...env };

  // Only auto-load local .private env file in explicit/default development mode.
  // Non-development environments (staging/production/test) must provide explicit environment variables.
  if (initialEnv === 'development') {
    const localEnvFile = resolve('.private', 'whatsapp-direct-adapter', 'adapter.local.env');
    if (existsSync(localEnvFile)) {
      try {
        const content = readFileSync(localEnvFile, 'utf8');
        for (const line of content.split('\n')) {
          const trimmed = line.trim();
          if (trimmed && !trimmed.startsWith('#')) {
            const idx = trimmed.indexOf('=');
            if (idx !== -1) {
              const k = trimmed.slice(0, idx).trim();
              const v = trimmed.slice(idx + 1).trim();
              if (workingEnv[k] === undefined) {
                workingEnv[k] = v;
              }
            }
          }
        }
      } catch {
        // safe fallback
      }
    }
  }

  const biconnectEnv = (workingEnv.BICONNECT_ENVIRONMENT ?? 'development').toLowerCase();
  const isDevelopment = biconnectEnv === 'development';

  const modeRaw = (workingEnv.BICONNECT_DIRECT_ADAPTER_MODE ?? 'MOCK').toUpperCase();
  const mode: TransportMode = modeRaw === 'EXPERIMENTAL_BAILEYS' ? 'EXPERIMENTAL_BAILEYS' : 'MOCK';

  const host = workingEnv.BICONNECT_DIRECT_ADAPTER_HOST ?? '127.0.0.1';
  if (host !== '127.0.0.1' && host !== 'localhost') {
    throw new Error('CONFIG_ERROR: Host must be loopback (127.0.0.1). Public exposure is strictly forbidden.');
  }

  const port = Number(workingEnv.BICONNECT_DIRECT_ADAPTER_PORT ?? '8788');
  if (!Number.isInteger(port) || port < 1024 || port > 65535) {
    throw new Error('CONFIG_ERROR: Invalid adapter port (must be between 1024 and 65535).');
  }

  const rawApiKey = workingEnv.BICONNECT_DIRECT_ADAPTER_API_KEY;
  const rawHmacSecret = workingEnv.BICONNECT_DIRECT_ADAPTER_HMAC_SECRET;
  const rawEncryptionKey = workingEnv.BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY;

  if (!isDevelopment) {
    if (!rawApiKey || rawApiKey === DEFAULT_DEV_API_KEY || rawApiKey.length < 32) {
      throw new Error('CONFIG_ERROR: STRONG_API_KEY_REQUIRED: Non-development environments require an explicit BICONNECT_DIRECT_ADAPTER_API_KEY (>= 32 chars, non-default).');
    }
    if (!rawHmacSecret || rawHmacSecret === DEFAULT_DEV_HMAC_SECRET || !/^[a-fA-F0-9]{64}$/.test(rawHmacSecret)) {
      throw new Error('CONFIG_ERROR: STRONG_HMAC_SECRET_REQUIRED: Non-development environments require an explicit 64-char hex non-default BICONNECT_DIRECT_ADAPTER_HMAC_SECRET.');
    }
    if (!rawEncryptionKey || rawEncryptionKey === DEFAULT_DEV_ENCRYPTION_KEY || !/^[a-fA-F0-9]{64}$/.test(rawEncryptionKey)) {
      throw new Error('CONFIG_ERROR: STRONG_ENCRYPTION_KEY_REQUIRED: Non-development environments require an explicit 64-char hex non-default BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY.');
    }
  }

  const internalApiKey = rawApiKey ?? DEFAULT_DEV_API_KEY;
  const internalHmacSecret = rawHmacSecret ?? DEFAULT_DEV_HMAC_SECRET;

  if (internalApiKey.length < 16) {
    throw new Error('CONFIG_ERROR: internalApiKey must be at least 16 characters.');
  }
  if (!/^[a-fA-F0-9]{64}$/.test(internalHmacSecret)) {
    throw new Error('CONFIG_ERROR: internalHmacSecret must be a 64-character hex string.');
  }

  const encryptionKey = rawEncryptionKey ?? DEFAULT_DEV_ENCRYPTION_KEY;
  if (!/^[a-fA-F0-9]{64}$/.test(encryptionKey)) {
    throw new Error('CONFIG_ERROR: encryptionKey must be a 64-character hex string.');
  }

  const storagePath = workingEnv.BICONNECT_DIRECT_ADAPTER_DB_PATH
    ? resolve(workingEnv.BICONNECT_DIRECT_ADAPTER_DB_PATH)
    : resolve('.private', 'whatsapp-direct-adapter', 'adapter.sqlite');

  const emergencyStopPath = workingEnv.BICONNECT_API_CO_ID_PILOT_STOP_FILE
    ? resolve(workingEnv.BICONNECT_API_CO_ID_PILOT_STOP_FILE)
    : resolve('.private', 'api-co-id-pilot.stop');

  const experimentalBaileysEnabled = workingEnv.BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED === 'true';
  const baileysBotCatalogAutoInit = workingEnv.BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT === 'true';
  const whatsappProviderRaw = (workingEnv.WHATSAPP_PROVIDER ?? workingEnv.BICONNECT_WHATSAPP_PROVIDER ?? '').trim().toLowerCase();
  const whatsappProvider = whatsappProviderRaw || undefined;

  if (whatsappProvider === 'baileys' && !baileysBotCatalogAutoInit && !experimentalBaileysEnabled) {
    throw new Error('CONFIG_ERROR: WHATSAPP_PROVIDER=baileys requires BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=true and BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=true.');
  }

  if (biconnectEnv === 'production' && (mode === 'EXPERIMENTAL_BAILEYS' || experimentalBaileysEnabled || baileysBotCatalogAutoInit)) {
    throw new Error('CONFIG_ERROR: EXPERIMENTAL_BAILEYS_FORBIDDEN_IN_PRODUCTION: Live experimental Baileys transport is strictly forbidden in production.');
  }

  const rawSender = workingEnv.BICONNECT_DIRECT_ADAPTER_TEST_SENDER ?? (baileysBotCatalogAutoInit ? BLOCKED_PRODUCTION_PHONE : AUTHORIZED_TRIAL_SENDER);
  const rawRecipient = workingEnv.BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT ?? (baileysBotCatalogAutoInit ? AUTHORIZED_TRIAL_SENDER : BLOCKED_PRODUCTION_PHONE);
  const testSenderE164 = rawSender ? rawSender.replace(/\D/g, '') : '';
  const testRecipientE164 = rawRecipient ? rawRecipient.replace(/\D/g, '') : '';
  const trialRecipientAllowProduction = workingEnv.BICONNECT_TRIAL_RECIPIENT_ALLOW_PRODUCTION === 'true';
  const trialId = workingEnv.BICONNECT_TRIAL_ID ?? 'TRIAL-M30-4-001';

  const defaultSessionDir = testSenderE164
    ? (baileysBotCatalogAutoInit ? `session_m34_${testSenderE164}` : `session_m30_4_${testSenderE164}`)
    : 'session_m30_4_unassigned';
  const sessionPath = workingEnv.BICONNECT_DIRECT_ADAPTER_SESSION_PATH
    ? resolve(workingEnv.BICONNECT_DIRECT_ADAPTER_SESSION_PATH)
    : resolve('.private', 'whatsapp-direct-adapter', defaultSessionDir);

  // Strict invariant: Production phone number must NEVER be the sender unless M34 explicit bot catalog mode is authorized outside production
  if (testSenderE164 === BLOCKED_PRODUCTION_PHONE && !(baileysBotCatalogAutoInit && biconnectEnv !== 'production')) {
    throw new Error(`CONFIG_ERROR: PRODUCTION_SENDER_BLOCKED: Sender phone matches production number (${BLOCKED_PRODUCTION_PHONE}). Direct adapter is strictly forbidden from using production number as sender.`);
  }

  // Strict invariant: Revoked senders cannot be configured as test sender
  if (REVOKED_TEST_SENDERS.includes(testSenderE164)) {
    throw new Error(`CONFIG_ERROR: REVOKED_SENDER_BLOCKED: Sender phone (${testSenderE164}) has been revoked and cannot be used.`);
  }

  // Strict invariant: Production phone number cannot be recipient unless explicitly allowlisted in non-production trial mode
  if (testRecipientE164 === BLOCKED_PRODUCTION_PHONE) {
    if (!trialRecipientAllowProduction) {
      throw new Error(`CONFIG_ERROR: PRODUCTION_RECIPIENT_BLOCKED: Recipient phone matches production number (${BLOCKED_PRODUCTION_PHONE}). Must set BICONNECT_TRIAL_RECIPIENT_ALLOW_PRODUCTION=true for controlled trial reception.`);
    }
    if (biconnectEnv === 'production') {
      throw new Error('CONFIG_ERROR: PRODUCTION_ENV_OVERRIDE_FORBIDDEN: Controlled trial recipient override is strictly forbidden in production environment.');
    }
  }

  // Strict invariant: Sender and Recipient must be distinct identities (no loopback pairing collision)
  if (testSenderE164 && testRecipientE164 && testSenderE164 === testRecipientE164) {
    throw new Error(`CONFIG_ERROR: SENDER_RECIPIENT_COLLISION: testSenderE164 (${testSenderE164}) and testRecipientE164 (${testRecipientE164}) cannot be identical. A separate non-restricted test sender handset must be used.`);
  }

  // If Baileys mode is selected, explicit enablement flag is required
  if (mode === 'EXPERIMENTAL_BAILEYS') {
    if (!experimentalBaileysEnabled) {
      throw new Error('CONFIG_ERROR: Mode EXPERIMENTAL_BAILEYS requested but BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED is false.');
    }
    if (!testSenderE164) {
      throw new Error('CONFIG_ERROR: TEST_SENDER_REQUIRED: Mode EXPERIMENTAL_BAILEYS requires an explicit non-restricted test sender phone number in BICONNECT_DIRECT_ADAPTER_TEST_SENDER.');
    }
    const allowedBotSender = baileysBotCatalogAutoInit ? BLOCKED_PRODUCTION_PHONE : AUTHORIZED_TRIAL_SENDER;
    if (testSenderE164 !== allowedBotSender && testSenderE164 !== AUTHORIZED_TRIAL_SENDER) {
      throw new Error(`CONFIG_ERROR: UNAUTHORIZED_SENDER_BLOCKED: Test sender (${testSenderE164}) does not match authorized sender (${allowedBotSender}).`);
    }
    if (!testRecipientE164) {
      throw new Error('CONFIG_ERROR: TEST_RECIPIENT_REQUIRED: Mode EXPERIMENTAL_BAILEYS requires an explicit consenting recipient phone number in BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT.');
    }
    if (!/^628[0-9]{7,12}$/.test(testSenderE164)) {
      throw new Error('CONFIG_ERROR: INVALID_TEST_SENDER: testSenderE164 must be a valid Indonesian mobile number (628...).');
    }
    if (!/^628[0-9]{7,12}$/.test(testRecipientE164)) {
      throw new Error('CONFIG_ERROR: INVALID_TEST_RECIPIENT: testRecipientE164 must be a valid Indonesian mobile number (628...).');
    }
  }

  const maxRetries = Math.min(3, Math.max(1, Number(workingEnv.BICONNECT_DIRECT_ADAPTER_MAX_RETRIES ?? '2')));
  const rateLimitPerMinute = Number(workingEnv.BICONNECT_DIRECT_ADAPTER_RATE_LIMIT ?? '60');
  const sendTimeoutMs = Math.max(50, Math.min(60000, Number(workingEnv.BICONNECT_DIRECT_ADAPTER_SEND_TIMEOUT_MS ?? '15000')));

  const rawPilotId = (workingEnv.BICONNECT_M32_PILOT_ID ?? '').trim();
  if (rawPilotId && rawPilotId.toUpperCase().startsWith('TRIAL-M30-4')) {
    throw new Error('CONFIG_ERROR: HISTORICAL_TRIAL_EXHAUSTED: Cannot reuse historical M30.4 trial ID for M32 pilot authorization.');
  }
  const pilotId = rawPilotId || undefined;
  const rawBackendWebhookUrl = (workingEnv.BICONNECT_DIRECT_ADAPTER_BACKEND_WEBHOOK_URL ?? '').trim();
  if (rawBackendWebhookUrl) {
    let parsedUrl: URL;
    try {
      parsedUrl = new URL(rawBackendWebhookUrl);
    } catch {
      throw new Error('CONFIG_ERROR: INVALID_BACKEND_WEBHOOK_URL: Must be a valid loopback HTTP URL.');
    }
    if (!['127.0.0.1', 'localhost'].includes(parsedUrl.hostname)) {
      throw new Error('CONFIG_ERROR: BACKEND_WEBHOOK_LOOPBACK_ONLY: Backend webhook target must bind to 127.0.0.1 or localhost.');
    }
  }
  const backendWebhookUrl = rawBackendWebhookUrl || undefined;
  const backendWebhookSecret = workingEnv.BICONNECT_DIRECT_ADAPTER_BACKEND_WEBHOOK_SECRET || internalHmacSecret;
  const autoReplyInbound = workingEnv.BICONNECT_DIRECT_ADAPTER_AUTO_REPLY_INBOUND === 'true';
  const rawInteractiveMode = (workingEnv.BICONNECT_BAILEYS_INTERACTIVE_MODE || 'text_only').trim().toLowerCase();
  if (rawInteractiveMode !== 'native_flow' && rawInteractiveMode !== 'text_only') {
    throw new Error('CONFIG_ERROR: BICONNECT_BAILEYS_INTERACTIVE_MODE must be native_flow or text_only.');
  }
  const interactiveMode: 'native_flow' | 'text_only' = rawInteractiveMode;
  const inboundRateLimitPerMinute = Math.max(1, Math.min(120, Number(workingEnv.BICONNECT_DIRECT_ADAPTER_INBOUND_RATE_LIMIT ?? '30')));

  return {
    mode,
    host,
    port,
    internalApiKey,
    internalHmacSecret,
    storagePath,
    sessionPath,
    encryptionKey,
    experimentalBaileysEnabled,
    baileysBotCatalogAutoInit,
    whatsappProvider,
    interactiveMode,
    testSenderE164,
    testRecipientE164,
    trialRecipientAllowProduction,
    trialId,
    pilotId,
    backendWebhookUrl,
    backendWebhookSecret,
    autoReplyInbound,
    inboundRateLimitPerMinute,
    biconnectEnv,
    emergencyStopPath,
    maxRetries,
    rateLimitPerMinute,
    sendTimeoutMs,
  };
}

export function isEmergencyStopActive(config: AdapterConfig): boolean {
  try {
    return existsSync(config.emergencyStopPath);
  } catch {
    return true;
  }
}
