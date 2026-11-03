import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const backend = process.env.BICONNECT_ADMIN_BACKEND ?? 'http://127.0.0.1:8000'
if (!/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(backend)) throw new Error('Admin development proxy requires explicit IPv4 loopback backend')
const proxy = { '/api/admin': { target: backend, changeOrigin: false, rewrite: (path: string) => path.replace(/^\/api\/admin/, '/admin') } }
export default defineConfig({ plugins: [react(), tailwindcss()], server: { proxy }, preview: { proxy }, build: { sourcemap: false } })
