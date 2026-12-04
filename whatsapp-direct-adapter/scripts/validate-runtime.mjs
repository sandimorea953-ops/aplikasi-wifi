import { createRequire } from 'node:module';

const [major, minor] = process.versions.node.split('.').map(Number);
const supported =
  (major === 22 && minor >= 18) ||
  (major === 24 && minor >= 8);

if (!supported) {
  console.error(`Unsupported Node.js ${process.versions.node}; use Node 22.18+ LTS or 24.8+ LTS.`);
  process.exit(1);
}

const require = createRequire(new URL('../package.json', import.meta.url));
require.resolve('baileys');
require.resolve('pino');
require.resolve('qrcode');

console.log(`Node.js ${process.versions.node} and locked adapter runtime dependencies are available.`);
