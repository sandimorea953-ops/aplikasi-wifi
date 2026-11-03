import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { pages, normalizePath } from './src/content/pages'

export default defineConfig({
  appType: 'mpa',
  plugins: [react(), tailwindcss(), {
    name: 'biconnect-static-routes',
    configureServer(server) {
      server.middlewares.use((request, _response, next) => {
        const path = normalizePath((request.url ?? '/').split('?')[0])
        if (pages.some(page => page.path === path)) request.url = '/index.html'
        next()
      })
    },
    configurePreviewServer(server) {
      server.middlewares.use((request, response, next) => {
        const path = normalizePath((request.url ?? '/').split('?')[0])
        if (pages.some(page => page.path === path)) {
          request.url = path === '/' ? '/index.html' : `${path}/index.html`
        } else if (!path.includes('.')) {
          response.statusCode = 404
          response.setHeader('Content-Type', 'text/html; charset=utf-8')
          response.end(readFileSync(resolve('dist/404.html')))
          return
        }
        next()
      })
    },
  }],
  build: { sourcemap: false },
})
