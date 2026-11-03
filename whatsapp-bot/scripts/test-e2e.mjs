import { spawnSync } from 'node:child_process'
import { resolve } from 'node:path'
const python = resolve('../backend/.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const result = spawnSync(python, [resolve('../backend/scripts/run_bot_e2e.py'), ...process.argv.slice(2)], { stdio: 'inherit', env: process.env })
if (result.error) { console.error('Backend virtual environment unavailable.'); process.exit(1) }
process.exit(result.status ?? 1)
