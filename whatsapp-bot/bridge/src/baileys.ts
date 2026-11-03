import makeWASocket, { BufferJSON, DisconnectReason, initAuthCreds, proto, type AuthenticationCreds, type SignalDataSet, type SignalDataTypeMap } from 'baileys'
import pino from 'pino'
import { Engine } from './engine.ts'
import { testApproval } from './config.ts'

/** Called only after explicit pairing action. Never reads legacy auth/session files. */
export async function connect(engine: Engine, pairingCode = false) {
  testApproval(engine.config)
  if (!engine.lease?.claim() || engine.stopped || engine.socket) throw new Error('PAIRING_DENIED')
  const { store } = engine
  const encode = (value: unknown) => JSON.stringify(value, BufferJSON.replacer)
  const decode = (value: string) => JSON.parse(value, BufferJSON.reviver) as AuthenticationCreds
  const saved = store.get('auth:creds'), creds = saved ? decode(saved) : initAuthCreds()
  engine.state = 'CONNECTING'
  const socket = makeWASocket({
    auth: { creds, keys: {
      get: async <T extends keyof SignalDataTypeMap>(type: T, ids: string[]) => {
        const result: Record<string, SignalDataTypeMap[T]> = {}
        for (const id of ids) {
          const value = store.get('auth:' + type + ':' + id)
          if (value) { const decoded = JSON.parse(value, BufferJSON.reviver); result[id] = type === 'app-state-sync-key' ? proto.Message.AppStateSyncKeyData.fromObject(decoded) : decoded }
        }
        return result
      },
      set: async (data: SignalDataSet) => {
        store.db.exec('BEGIN IMMEDIATE')
        try { for (const [category, items] of Object.entries(data)) for (const [id, value] of Object.entries(items ?? {})) store.set('auth:' + category + ':' + id, value ? encode(value) : null); store.db.exec('COMMIT') }
        catch { store.db.exec('ROLLBACK'); throw new Error('AUTH_STORAGE_FAILED') }
      }
    } },
    logger: pino({ level: 'silent' }), markOnlineOnConnect: false, syncFullHistory: false,
    shouldSyncHistoryMessage: () => false, shouldIgnoreJid: jid => jid !== engine.config.recipient + '@s.whatsapp.net',
    connectTimeoutMs: 10000, defaultQueryTimeoutMs: 10000, generateHighQualityLinkPreview: false,
    getMessage: async () => undefined
  })
  engine.socket = socket
  socket.ev.on('creds.update', () => { try { store.set('auth:creds', encode(creds)) } catch { void engine.stop() } })
  let requestedCode = false
  socket.ev.on('connection.update', update => {
    if (update.qr) {
      engine.qr = update.qr; engine.state = 'PAIRING_REQUIRED'
      if (pairingCode && !creds.registered && !requestedCode) {
        requestedCode = true
        void socket.requestPairingCode(engine.config.sender).then(code => { engine.pairingCode = code }).catch(() => { engine.state = 'PAIRING_CODE_UNAVAILABLE' })
      }
    }
    if (update.connection === 'open') {
      // Never continue under a different account than the explicitly approved test sender.
      const actual = socket.user?.id?.split(':')[0]?.split('@')[0]
      if (actual !== engine.config.sender) { void engine.stop(); return }
      engine.state = 'CONNECTED'; engine.qr = undefined; engine.pairingCode = undefined
    }
    if (update.connection === 'close') {
      engine.socket = undefined
      const error = update.lastDisconnect?.error as { output?: { statusCode?: number } } | undefined
      const delay = engine.disconnect(error?.output?.statusCode === DisconnectReason.loggedOut)
      if (delay !== null) setTimeout(() => { if (!engine.stopped) void connect(engine).catch(() => { void engine.stop() }) }, delay).unref()
    }
  })
  socket.ev.on('messages.upsert', event => {
    if (event.type !== 'notify') return
    for (const message of event.messages) {
      if (message.key.fromMe || message.key.remoteJid !== engine.config.recipient + '@s.whatsapp.net') continue
      const text = message.message?.conversation ?? message.message?.extendedTextMessage?.text
      if (typeof text !== 'string' || !message.key.id) continue
      try { engine.accept({ id: message.key.id, customer: engine.config.recipient, text }) } catch { /* fixed safe status only; no event dumps */ }
    }
  })
  socket.ev.on('messages.update', updates => { for (const update of updates) if (update.key.id && typeof update.update.status === 'number') engine.receipt(update.key.id, update.update.status) })
}
