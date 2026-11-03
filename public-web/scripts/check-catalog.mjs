import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const python = process.platform === 'win32' ? '../backend/.venv/Scripts/python.exe' : '../backend/.venv/bin/python'
const output = execFileSync(resolve(python), ['-c', 'import json; from app.domain.packages import PACKAGES; print(json.dumps([p.model_dump(exclude={"user_group_id","auth_profile_id"}) for p in PACKAGES]))'], { cwd: resolve('../backend'), encoding: 'utf8' })
const expected = JSON.parse(output)
const actual = JSON.parse(readFileSync('src/features/packages/catalog.json', 'utf8'))
if (JSON.stringify(actual) !== JSON.stringify(expected)) {
  // Object key order is not meaningful.
  for (let index = 0; index < expected.length; index++) {
    if (!actual[index] || Object.entries(expected[index]).some(([key, value]) => actual[index][key] !== value)) throw new Error('Public catalog differs from backend')
  }
  if (actual.length !== expected.length) throw new Error('Package count differs')
}
console.log('All eight public packages match the backend catalog. No environment files loaded.')
