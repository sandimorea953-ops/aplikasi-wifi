import { execSync } from 'node:child_process'
import path from 'node:path'
import fs from 'node:fs'

const wasmPath = path.resolve('node_modules/esbuild-wasm/bin/esbuild')
const env = { ...process.env }
if (fs.existsSync(wasmPath)) {
  env.ESBUILD_BINARY_PATH = wasmPath
}

execSync('npx vite build && npx vite build --ssr src/prerender.tsx --outDir .ssr && node .ssr/prerender.js', { stdio: 'inherit', env })
