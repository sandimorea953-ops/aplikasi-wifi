import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { spawn } from 'node:child_process'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const distDir = path.resolve(__dirname, '../dist')
const repoRoot = path.resolve(__dirname, '../..')

const BACKEND_URL = process.env.BICONNECT_ADMIN_BACKEND || 'http://127.0.0.1:8795'
const backendParsed = new URL(BACKEND_URL)

let backendChild = null

async function isBackendUp(url) {
  try {
    const res = await fetch(`${url}/health`, { method: 'GET' })
    return res.status === 200
  } catch {
    return false
  }
}

async function ensureBackendDaemon() {
  if (await isBackendUp(BACKEND_URL)) {
    console.log(`[Preview] Backend daemon already active at ${BACKEND_URL}`)
    return
  }

  const pythonCandidates = [
    process.env.PYTHON_EXE,
    'C:\\Program Files\\Blender Foundation\\Blender 4.5\\4.5\\python\\bin\\python.exe',
    path.resolve(repoRoot, 'backend/.venv/Scripts/python.exe'),
    'C:\\Users\\CYBORG\\AppData\\Local\\antigravity\\python\\5a1c45aafcb841ee\\python.exe',
  ].filter(Boolean)

  const pythonExe = pythonCandidates.find((cand) => fs.existsSync(cand))
  if (!pythonExe) {
    console.warn('[Preview] No local Python runtime found. Backend daemon will not be auto-spawned.')
    return
  }

  const runnerScript = path.resolve(repoRoot, 'backend/scripts/run_simulator.py')
  const env = {
    ...process.env,
    PYTHONUNBUFFERED: '1',
    PYTHONPATH: `${path.resolve(repoRoot, 'backend')};${path.resolve(repoRoot, 'backend/app')};${path.resolve(repoRoot, 'backend/.venv/Lib/site-packages')}`,
    BICONNECT_ENVIRONMENT: 'development',
    BICONNECT_ADMIN_ENABLED: 'true',
    BICONNECT_ADMIN_SIMULATOR_ENABLED: 'true',
    BICONNECT_ADMIN_BACKEND: BACKEND_URL,
    BICONNECT_SIMULATOR_DB_PATH: path.resolve(repoRoot, '.private/staging_vault.sqlite'),
    BICONNECT_STOP_SALE_ENABLED: 'true',
    BICONNECT_AUTO_REPLENISHMENT_ENABLED: 'false',
    BICONNECT_LIVE_WRITES_DISABLED: 'true',
    BICONNECT_API_CO_ID_MODE: 'MOCK',
    BICONNECT_RUIJIE_MODE: 'mock',
    BICONNECT_DOKU_MODE: 'sandbox',
  }

  console.log(`[Preview] Starting backend daemon on ${BACKEND_URL} using ${pythonExe}...`)
  backendChild = spawn(
    pythonExe,
    ['-u', runnerScript, '--backend-port', backendParsed.port || '8795', '--backend-only'],
    {
      cwd: repoRoot,
      env,
      stdio: ['ignore', 'pipe', 'pipe'],
    }
  )

  backendChild.stdout?.on('data', (d) => {
    const text = d.toString()
    if (text.includes('Uvicorn running') || text.includes('Application startup complete')) {
      console.log('[Preview Backend Log]', text.trim())
    }
  })

  function cleanup() {
    if (backendChild && !backendChild.killed) {
      console.log('[Preview] Stopping auto-spawned backend daemon...')
      try {
        backendChild.kill('SIGTERM')
      } catch {}
      backendChild = null
    }
  }

  process.on('exit', cleanup)
  process.on('SIGINT', () => { cleanup(); process.exit(0) })
  process.on('SIGTERM', () => { cleanup(); process.exit(0) })

  // Poll until up (max 15s)
  const start = Date.now()
  while (Date.now() - start < 15000) {
    if (await isBackendUp(BACKEND_URL)) {
      console.log(`[Preview] Backend daemon successfully healthy at ${BACKEND_URL}`)
      return
    }
    await new Promise((r) => setTimeout(r, 500))
  }
  console.warn(`[Preview] Timed out waiting for backend daemon at ${BACKEND_URL}`)
}

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.gif': 'image/gif',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
}

const server = http.createServer((req, res) => {
  // Proxy /api/admin requests to the backend server
  if (req.url && (req.url.startsWith('/api/admin') || req.url.startsWith('/api/admin/'))) {
    const targetPath = req.url.replace(/^\/api\/admin/, '/admin')
    const proxyOptions = {
      hostname: backendParsed.hostname,
      port: backendParsed.port || 80,
      path: targetPath,
      method: req.method,
      headers: {
        ...req.headers,
        host: `${backendParsed.hostname}:${backendParsed.port || 80}`,
      },
    }

    const proxyReq = http.request(proxyOptions, (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 500, proxyRes.headers)
      proxyRes.pipe(res, { end: true })
    })

    proxyReq.on('error', (err) => {
      console.error(`[Preview Proxy Error] Failed to proxy ${req.method} ${req.url} to ${BACKEND_URL}:`, err.message)
      if (!res.headersSent) {
        res.writeHead(503, { 'Content-Type': 'application/json' })
        res.end(JSON.stringify({ detail: `Backend unavailable at ${BACKEND_URL}: ${err.message}` }))
      }
    })

    req.pipe(proxyReq, { end: true })
    return
  }

  const urlPath = req.url.split('?')[0]
  let filePath = path.join(distDir, urlPath === '/' ? 'index.html' : urlPath)

  if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    filePath = path.join(distDir, 'index.html')
  }

  const ext = path.extname(filePath)
  const contentType = MIME_TYPES[ext] || 'application/octet-stream'

  fs.readFile(filePath, (err, data) => {
    if (err) {
      res.writeHead(500)
      res.end('Server Error')
      return
    }
    res.writeHead(200, {
      'Content-Type': contentType,
      'Access-Control-Allow-Origin': '*',
    })
    res.end(data)
  })
})

const PORT = parseInt(process.env.PORT || '4175', 10)
const HOST = '127.0.0.1'

await ensureBackendDaemon()

server.listen(PORT, HOST, () => {
  console.log(`Static preview server listening on http://${HOST}:${PORT}`)
  console.log(`Proxying /api/admin -> ${BACKEND_URL}/admin`)
})
