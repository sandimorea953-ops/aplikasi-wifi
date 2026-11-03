import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

let count = 0
function scan(directory) {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name)
    if (entry.isDirectory()) { scan(path); continue }
    if (/\.env($|\.)|\.map$|\.py$|\.pem$/.test(entry.name)) throw new Error('Unexpected private/source file in public output')
    if (!/\.(html|js|css|svg|xml|txt|json)$/.test(entry.name)) continue
    const data = readFileSync(path, 'utf8')
    if (/(?:SB-)?Mid-server-|postgresql(?:\+psycopg)?:\/\/|BICONNECT_(?:ORDER_API_KEY|MIDTRANS_SERVER_KEY|DATABASE_URL)|-----BEGIN [A-Z ]*PRIVATE KEY-----|Authorization:\s*Basic\s+[A-Za-z0-9+/=]{16,}/.test(data)) throw new Error('Potential private credential in public output; value omitted')
    count++
  }
}
scan('dist')
console.log(`Scanned ${count} public text artifacts: no known credential patterns or private files. Local secrets were not read.`)
