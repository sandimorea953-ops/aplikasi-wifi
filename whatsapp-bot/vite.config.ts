import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
const target = process.env.BICONNECT_SIMULATOR_BACKEND || 'http://127.0.0.1:8000'
if (!/^http:\/\/127\.0\.0\.1:\d{2,5}$/.test(target)) throw new Error('Backend proxy must use loopback')
const proxy = { '/api/bot': { target, rewrite: (path: string) => path.replace(/^\/api\/bot/, '/bot') } }
export default defineConfig({ plugins: [react(), tailwindcss()], server: { proxy }, preview: { proxy }, build: { sourcemap: false } })
