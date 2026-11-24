import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const distDir = path.resolve(__dirname, '../dist')

const BACKEND_URL = process.env.BICONNECT_ADMIN_BACKEND || 'http://127.0.0.1:8795'
const backendParsed = new URL(BACKEND_URL)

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

server.listen(PORT, HOST, () => {
  console.log(`Static preview server listening on http://${HOST}:${PORT}`)
  console.log(`Proxying /api/admin -> ${BACKEND_URL}/admin`)
})
