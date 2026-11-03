import { createServer, type IncomingMessage } from 'node:http'
import { timingSafeEqual } from 'node:crypto'
import { join } from 'node:path'
import { config, root, testApproval } from './config.ts'
import { Store, SenderLease } from './store.ts'
import { Backend } from './backend.ts'
import { Engine } from './engine.ts'

const page = `<!doctype html><html lang="id"><meta name="viewport" content="width=device-width, initial-scale=1"><title>BiConnect Bridge Lokal</title><style>body{font:16px system-ui;max-width:720px;margin:2rem auto;padding:1rem;background:#edf5ff;color:#102749}input,textarea,button{font:inherit;padding:.8rem;margin:.4rem 0;max-width:100%;box-sizing:border-box}input,textarea{width:100%}button{cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%}</style><h1>BiConnect Bridge Lokal</h1><p>MOCK adalah default. TEST hanya nomor khusus operator, 1 penerima berizin, informasi saja, maksimum 10 balasan. Bukan konektor resmi WhatsApp.</p><label>Kunci bridge lokal<input id="key" type="password" autocomplete="off"></label><button id="status">Periksa status</button><pre id="result" role="status"></pre><section id="mock"><label>Pesan simulasi<textarea id="text" maxlength="512">halo</textarea></label><button id="send">Kirim MOCK</button><button id="pay">Pembayaran SUCCESS SIMULASI</button><button id="process">Proses voucher MOCK</button><button id="history">Baca balasan MOCK</button><pre id="chat"></pre></section><details><summary>Pairing nomor uji: tindakan operator</summary><p>QR/kode adalah credential sensitif; jangan bagikan atau screenshot. Profil TEST wajib lengkap. Tidak ada pairing otomatis.</p><label><input id="confirm" type="checkbox">Saya menyetujui pairing nomor uji khusus saya dan memahami risiko pembatasan akun.</label><button id="pair">Mulai QR</button><button id="code">Mulai Pairing Code</button><button id="qr">Tampilkan QR/kode terbaru</button><div id="pairing"></div><button id="logout">Logout dan hapus auth sesi bridge ini</button></details><script>
const e=id=>document.getElementById(id);let token='';
async function call(path,body){token=e('key').value;const r=await fetch(path,{method:body===undefined?'GET':'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),credentials:'omit',redirect:'error',cache:'no-store'});const v=await r.json();if(!r.ok)throw Error(v.error||'Permintaan ditolak');return v}
async function act(fn){try{await fn()}catch{e('result').textContent='Permintaan ditolak atau layanan belum siap. Credential tidak ditampilkan.'}}
e('status').onclick=()=>act(async()=>{const v=await call('/status');e('result').textContent=JSON.stringify(v,null,2);e('mock').hidden=v.mode!=='MOCK'});
e('send').onclick=()=>act(async()=>{await call('/mock/messages',{id:crypto.randomUUID(),customer:'customer01',text:e('text').value});e('result').textContent='Pesan masuk antrean MOCK. Periksa balasan.'});
e('pay').onclick=()=>act(async()=>{await call('/mock/action',{action:'pay',event_id:crypto.randomUUID()});e('result').textContent='Pembayaran MOCK diproses backend.'});
e('process').onclick=()=>act(async()=>{const v=await call('/mock/action',{action:'process',event_id:crypto.randomUUID()});e('chat').textContent=JSON.stringify(v,null,2)});
e('history').onclick=()=>act(async()=>{const v=await call('/mock/replies');e('chat').textContent=v.items.map(i=>i.status+'\\n'+i.text).join('\\n\\n')});
for(const [id,code] of [['pair',false],['code',true]])e(id).onclick=()=>act(async()=>{await call('/pair',{confirmed:e('confirm').checked,pairing_code:code});e('result').textContent='Pairing dimulai. Tampilkan QR/kode terbaru.'});
e('qr').onclick=()=>act(async()=>{const v=await call('/pairing');e('pairing').replaceChildren();if(v.qr){const image=document.createElement('img');image.alt='QR pairing sensitif';image.src=v.qr;e('pairing').append(image)}if(v.code){const p=document.createElement('p');p.textContent=v.code;e('pairing').append(p)}});
e('logout').onclick=()=>act(async()=>{await call('/logout',{confirmed:e('confirm').checked});e('pairing').replaceChildren();e('result').textContent='Logout selesai. Restart bridge untuk pairing baru.'});
</script></html>`

async function body(request: IncomingMessage): Promise<Record<string, unknown>> {
  const parts: Buffer[] = []; let size = 0
  for await (const chunk of request) { const buffer = Buffer.from(chunk); size += buffer.length; if (size > 4096) throw new Error('BODY_LIMIT'); parts.push(buffer) }
  const value: unknown = JSON.parse(Buffer.concat(parts).toString('utf8'))
  if (!value || Array.isArray(value) || typeof value !== 'object') throw new Error('INVALID_BODY')
  return value as Record<string, unknown>
}

async function main() {
  const c = config()
  const instance = new SenderLease(join(root, '.private', 'whatsapp-transports.sqlite'), 'BRIDGE_INSTANCE:' + c.mode + c.storageSuffix)
  if (!instance.claim()) { instance.close(); throw new Error('BRIDGE_ALREADY_RUNNING') }
  const store = new Store(join(root, '.private', 'whatsapp-bridge', c.storageSuffix, c.mode.toLowerCase() + '.sqlite'), c.encryptionKey)
  const lease = c.mode === 'TEST' ? new SenderLease(join(root, '.private', 'whatsapp-transports.sqlite'), 'BICONNECT_REAL_TRANSPORT') : undefined
  const backend = new Backend(c, store), engine = new Engine(c, store, backend, lease)
  if (c.mode === 'MOCK') engine.state = 'MOCK_READY'
  let active = false
  const timer = setInterval(() => {
    if (active) return
    active = true
    void (async () => {
      if (!instance.claim()) throw new Error('INSTANCE_LEASE_LOST')
      if (engine.stopped) return
      if (c.mode === 'TEST') {
        testApproval(c)
        if (engine.socket && !lease?.claim()) throw new Error('LEASE_LOST')
      }
      await engine.drain()
    })().catch(() => { void engine.stop() }).finally(() => { active = false })
  }, 1000)
  const server = createServer(async (request, response) => {
    response.setHeader('Cache-Control', 'no-store'); response.setHeader('X-Content-Type-Options', 'nosniff')
    response.setHeader('Referrer-Policy', 'no-referrer'); response.setHeader('X-Frame-Options', 'DENY')
    response.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    const url = request.url ?? ''
    const json = (status: number, value: unknown) => { response.writeHead(status, { 'Content-Type': 'application/json' }); response.end(JSON.stringify(value)) }
    if (request.headers.host !== '127.0.0.1:' + c.port && request.headers.host !== 'localhost:' + c.port) { json(403, { error: 'HOST_DENIED' }); return }
    if (request.method === 'GET' && url === '/') { response.setHeader('Content-Type', 'text/html; charset=utf-8'); response.end(page); return }
    if (request.method === 'GET' && url === '/health') { json(200, { mode: c.mode, alive: true, live_commerce: false }); return }
    const actual = Buffer.from(request.headers.authorization ?? ''), expected = Buffer.from('Bearer ' + c.uiKey)
    if (actual.length !== expected.length || !timingSafeEqual(actual, expected) || request.headers.origin && request.headers.origin !== 'http://127.0.0.1:' + c.port && request.headers.origin !== 'http://localhost:' + c.port) { json(403, { error: 'AUTH_REQUIRED' }); return }
    try {
      if (request.method === 'GET' && url === '/status') { json(200, { mode: c.mode, state: engine.state, ...store.stats(), real_whatsapp_verified: false, commerce: c.mode === 'MOCK' ? 'SIMULATION' : 'DISABLED' }); return }
      if (request.method === 'POST' && url === '/shutdown') {
        const input = await body(request)
        if (input.confirmed !== true) throw new Error('CONFIRMATION_REQUIRED')
        json(200, { state: 'STOPPING' })
        setImmediate(() => { void shutdown().catch(() => { process.exitCode = 1 }) })
        return
      }
      if (request.method === 'GET' && url === '/pairing') {
        testApproval(c)
        const qr = engine.qr ? await (await import('qrcode')).toDataURL(engine.qr) : null
        json(200, { qr, code: engine.pairingCode ?? null }); return
      }
      if (request.method === 'POST' && url === '/pair') {
        const input = await body(request)
        if (input.confirmed !== true || typeof input.pairing_code !== 'boolean') throw new Error('CONFIRMATION_REQUIRED')
        testApproval(c); const { connect } = await import('./baileys.ts'); await connect(engine, input.pairing_code)
        json(200, { state: engine.state }); return
      }
      if (request.method === 'POST' && url === '/logout') {
        const input = await body(request)
        if (input.confirmed !== true || c.mode !== 'TEST') throw new Error('CONFIRMATION_REQUIRED')
        await engine.stop(true); store.db.prepare("DELETE FROM private_values WHERE id LIKE 'auth:%'").run()
        json(200, { state: engine.state }); return
      }
      if (c.mode !== 'MOCK') throw new Error('MOCK_ONLY')
      if (request.method === 'POST' && url === '/mock/messages') {
        const input = await body(request)
        if (typeof input.id !== 'string' || typeof input.customer !== 'string' || typeof input.text !== 'string') throw new Error('INPUT_DENIED')
        json(200, { accepted: engine.accept({ id: input.id, customer: input.customer, text: input.text }), mode: 'MOCK' }); return
      }
      if (request.method === 'POST' && url === '/mock/action') {
        const input = await body(request)
        if (!['pay', 'process'].includes(String(input.action)) || typeof input.event_id !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(input.event_id)) throw new Error('INPUT_DENIED')
        const raw = store.get('customer:' + store.hash('customer01')); if (!raw) throw new Error('SESSION_REQUIRED')
        const customer = JSON.parse(raw) as { id: string; token: string }
        const value = await backend.call('/sessions/' + customer.id + (input.action === 'pay' ? '/simulate-payment' : '/process'), input.action === 'pay' ? { status: 'SUCCESS', event_id: input.event_id } : {}, customer.token)
        json(200, value); return
      }
      if (request.method === 'GET' && url === '/mock/replies') {
        const rows = store.db.prepare('SELECT body,status FROM delivery ORDER BY created_at DESC LIMIT 30').all() as { body: string; status: string }[]
        json(200, { mode: 'MOCK', items: rows.map(row => ({ text: (JSON.parse(store.open(row.body)) as { text: string }).text, status: row.status })) }); return
      }
      json(404, { error: 'NOT_FOUND' })
    } catch { json(409, { error: 'REQUEST_DENIED_OR_NOT_READY' }) }
  })
  server.requestTimeout = 5000; server.headersTimeout = 5000
  server.listen(c.port, '127.0.0.1', () => console.log(JSON.stringify({ action: 'BRIDGE_READY', mode: c.mode, url: 'http://127.0.0.1:' + c.port, pairing_started: false })))
  server.on('error', () => { console.error('{"action":"BRIDGE_START_FAILED"}'); process.exitCode = 1; void shutdown() })
  let closing = false
  async function shutdown() {
    if (closing) return; closing = true; clearInterval(timer)
    await engine.stop(); server.close()
    // Allow in-flight backend work to settle before closing the store.
    for (let n = 0; active && n < 60; n++) await new Promise(resolve => setTimeout(resolve, 100))
    lease?.close(); instance.close(); store.close()
  }
  process.once('SIGINT', () => { void shutdown() }); process.once('SIGTERM', () => { void shutdown() })
}
main().catch(() => { console.error('{"action":"BRIDGE_CONFIGURATION_FAILED","secrets_redacted":true}'); process.exitCode = 1 })
