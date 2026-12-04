import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const blenderPython = 'C:/Program Files/Blender Foundation/Blender 4.5/4.5/python/bin/python.exe'
const defaultPython = process.platform === 'win32'
  ? (existsSync(blenderPython) ? blenderPython : '../backend/.venv/Scripts/python.exe')
  : '../backend/.venv/bin/python'
const python = process.env.PYTHON_BIN || defaultPython

const backendCwd = resolve('../backend')
const sitePackages = resolve('../backend/.venv/Lib/site-packages')
const env = { ...process.env, PYTHONPATH: `${backendCwd};${sitePackages}` }

const output = execFileSync(
  python,
  ['-c', 'import json; from app.domain.packages import project_website_catalog; print(json.dumps(project_website_catalog()))'],
  { cwd: backendCwd, encoding: 'utf8', env }
)
const expected = JSON.parse(output)
const actual = JSON.parse(readFileSync('src/features/packages/catalog.json', 'utf8'))
if (JSON.stringify(actual) !== JSON.stringify(expected)) {
  // Object key order is not meaningful.
  for (let index = 0; index < expected.length; index++) {
    if (!actual[index] || Object.entries(expected[index]).some(([key, value]) => actual[index][key] !== value)) throw new Error('Public catalog differs from backend')
  }
  if (actual.length !== expected.length) throw new Error('Package count differs')
}
console.log(`All ${actual.length} public packages match the backend catalog. No environment files loaded.`)
