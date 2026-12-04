import { execSync } from 'node:child_process'
import path from 'node:path'
import fs from 'node:fs'

const wasmPath = path.resolve('node_modules/esbuild-wasm/bin/esbuild')
const env = { ...process.env }
if (fs.existsSync(wasmPath)) {
  env.ESBUILD_BINARY_PATH = wasmPath
}

execSync('npx vite build', { stdio: 'inherit', env })
