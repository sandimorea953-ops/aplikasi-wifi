import { createHash, createHmac, randomBytes } from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import {
  chmodSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { basename, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import * as tar from 'tar';

const adapterRoot = resolve(fileURLToPath(new URL('..', import.meta.url)));
const repositoryRoot = resolve(adapterRoot, '..');
const releaseDirectory = resolve(repositoryRoot, 'deploy/artifacts');
const packageJson = JSON.parse(readFileSync(join(adapterRoot, 'package.json'), 'utf8'));
const lockBytes = readFileSync(join(adapterRoot, 'package-lock.json'));
const lockHash = createHash('sha256').update(lockBytes).digest('hex');
const tag = `biconnect-direct-adapter-${packageJson.version}-node${process.versions.node.split('.')[0]}`;
const artifactPath = resolve(process.argv[2] ?? join(releaseDirectory, `${tag}.tar.gz`));
const sidecarPath = `${artifactPath}.sha256`;

function hashFile(path) {
  return createHash('sha256').update(readFileSync(path)).digest('hex');
}

function run(command, args, cwd, env = process.env) {
  const npmCli = process.env.npm_execpath;
  const executable = command === 'npm' && npmCli ? process.execPath : command;
  const executableArgs = command === 'npm' && npmCli ? [npmCli, ...args] : args;
  const result = spawnSync(executable, executableArgs, {
    cwd,
    env,
    encoding: 'utf8',
    stdio: 'inherit',
  });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`${command} exited with status ${result.status ?? 'unknown'}`);
  }
}

function listFiles(root, current = root) {
  return readdirSync(current, { withFileTypes: true })
    .sort((left, right) => left.name.localeCompare(right.name))
    .flatMap((entry) => {
      const path = join(current, entry.name);
      if (entry.isSymbolicLink()) throw new Error(`Release contains a symlink: ${relative(root, path)}`);
      if (entry.isDirectory()) return listFiles(root, path);
      if (!entry.isFile()) throw new Error(`Release contains a non-regular file: ${relative(root, path)}`);
      return [path];
    });
}

async function reserveLoopbackPort() {
  const listener = createServer();
  await new Promise((resolveListen, rejectListen) => {
    listener.once('error', rejectListen);
    listener.listen(0, '127.0.0.1', resolveListen);
  });
  const address = listener.address();
  if (!address || typeof address === 'string') throw new Error('Failed to reserve a loopback port');
  await new Promise((resolveClose, rejectClose) => listener.close((error) => error ? rejectClose(error) : resolveClose()));
  return address.port;
}

async function smokeTest(extractedRoot) {
  const scratch = mkdtempSync(join(tmpdir(), 'biconnect-adapter-m44-smoke-'));
  const stopFile = join(scratch, 'emergency-stop');
  writeFileSync(stopFile, 'M44 isolated smoke test\n', { mode: 0o600 });
  const port = await reserveLoopbackPort();
  const env = {
    PATH: process.env.PATH ?? '',
    SystemRoot: process.env.SystemRoot ?? '',
    WINDIR: process.env.WINDIR ?? '',
    TEMP: process.env.TEMP ?? tmpdir(),
    TMP: process.env.TMP ?? tmpdir(),
    BICONNECT_ENVIRONMENT: 'production',
    BICONNECT_DIRECT_ADAPTER_MODE: 'MOCK',
    BICONNECT_DIRECT_ADAPTER_HOST: '127.0.0.1',
    BICONNECT_DIRECT_ADAPTER_PORT: String(port),
    BICONNECT_DIRECT_ADAPTER_API_KEY: randomBytes(32).toString('base64url'),
    BICONNECT_DIRECT_ADAPTER_HMAC_SECRET: randomBytes(32).toString('hex'),
    BICONNECT_DIRECT_ADAPTER_ENCRYPTION_KEY: randomBytes(32).toString('hex'),
    BICONNECT_DIRECT_ADAPTER_DB_PATH: join(scratch, 'adapter.sqlite'),
    BICONNECT_DIRECT_ADAPTER_SESSION_PATH: join(scratch, 'session'),
    BICONNECT_API_CO_ID_PILOT_STOP_FILE: stopFile,
    BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED: 'false',
    BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT: 'false',
    BICONNECT_DIRECT_ADAPTER_AUTO_REPLY_INBOUND: 'false',
    BICONNECT_DIRECT_ADAPTER_TEST_SENDER: '',
    BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT: '',
    BICONNECT_DIRECT_ADAPTER_LOG_LEVEL: 'silent',
  };
  try {
    for (let cycle = 1; cycle <= 2; cycle += 1) {
    const child = spawn(process.execPath, [join(extractedRoot, 'dist/index.js')], {
      cwd: extractedRoot,
      env,
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    let output = '';
    child.stdout.setEncoding('utf8').on('data', (chunk) => { output += chunk; });
    child.stderr.setEncoding('utf8').on('data', (chunk) => { output += chunk; });

    try {
      const deadline = Date.now() + 10_000;
      let health;
      while (Date.now() < deadline) {
        if (child.exitCode !== null) throw new Error(`Packaged adapter cycle ${cycle} exited early: ${output}`);
        try {
          const response = await fetch(`http://127.0.0.1:${port}/health`, { signal: AbortSignal.timeout(1000) });
          if (response.ok) {
            health = await response.json();
            break;
          }
        } catch {
          await new Promise((resolveWait) => setTimeout(resolveWait, 100));
        }
      }

      if (!health || health.status !== 'ok' || health.mode !== 'MOCK' || !health.emergency_stop_active || !health.production_blocked) {
        throw new Error(`Packaged adapter cycle ${cycle} failed safe health assertions: ${JSON.stringify(health ?? null)} ${output}`);
      }

      const body = JSON.stringify({ confirmed: true });
      const timestamp = String(Math.floor(Date.now() / 1000));
      const nonce = randomBytes(16).toString('hex');
      const signature = createHmac('sha256', env.BICONNECT_DIRECT_ADAPTER_HMAC_SECRET)
        .update(`${timestamp}.${nonce}.${body}`)
        .digest('hex');
      const shutdownResponse = await fetch(`http://127.0.0.1:${port}/v1/control/shutdown`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Service-Auth': env.BICONNECT_DIRECT_ADAPTER_API_KEY,
          'X-Timestamp': timestamp,
          'X-Nonce': nonce,
          'X-Signature': signature,
        },
        body,
      });
      if (!shutdownResponse.ok) throw new Error(`Authenticated shutdown returned HTTP ${shutdownResponse.status}`);

      const exitCode = await new Promise((resolveExit, rejectExit) => {
        const timeout = setTimeout(() => rejectExit(new Error('Packaged adapter did not stop after authenticated shutdown')), 10_000);
        child.once('close', (code) => {
          clearTimeout(timeout);
          resolveExit(code);
        });
      });
      if (exitCode !== 0) throw new Error(`Packaged adapter cycle ${cycle} exited with ${exitCode}: ${output}`);
      } finally {
        if (child.exitCode === null) child.kill('SIGKILL');
      }
    }
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}

if (existsSync(artifactPath) || existsSync(sidecarPath)) {
  throw new Error(`Refusing to overwrite an existing release artifact: ${artifactPath}`);
}

const buildScratch = mkdtempSync(join(tmpdir(), 'biconnect-adapter-m44-build-'));
const packageRoot = join(buildScratch, 'package');
const extractedRoot = join(buildScratch, 'extracted');

try {
  run('npm', ['run', 'validate:runtime'], adapterRoot);
  run('npm', ['test'], adapterRoot);
  run('npm', ['run', 'build'], adapterRoot);

  mkdirSync(packageRoot, { recursive: true, mode: 0o700 });
  for (const file of ['package.json', 'package-lock.json']) {
    copyFileSync(join(adapterRoot, file), join(packageRoot, file));
  }
  const deploymentFiles = [
    'deploy/systemd/biconnect-direct-adapter.service',
    'deploy/systemd/biconnect-direct-adapter-healthcheck.service',
    'deploy/systemd/biconnect-direct-adapter-healthcheck.timer',
    'deploy/systemd/biconnect-direct-adapter-backup.service',
    'deploy/scripts/assert_direct_adapter_safe_config.sh',
    'deploy/scripts/healthcheck_direct_adapter.sh',
    'deploy/scripts/backup_direct_adapter_session.sh',
    'deploy/scripts/restore_direct_adapter_session.sh',
    'deploy/scripts/install_direct_adapter_release.sh',
    'deploy/scripts/rollback_direct_adapter_release.sh',
    'deploy/vps.direct-adapter.env.example',
    'deploy/vps.direct-adapter-backup.env.example',
  ];
  for (const file of deploymentFiles) {
    const deploymentPath = file.startsWith('deploy/') ? file.slice('deploy/'.length) : file;
    const destination = join(packageRoot, 'deployment', deploymentPath);
    mkdirSync(resolve(destination, '..'), { recursive: true, mode: 0o700 });
    copyFileSync(join(repositoryRoot, file), destination);
  }
  const distSource = join(adapterRoot, 'dist');
  if (!existsSync(distSource)) throw new Error('Build did not create the dist directory');
  for (const file of listFiles(distSource)) {
    const destination = join(packageRoot, relative(adapterRoot, file));
    mkdirSync(resolve(destination, '..'), { recursive: true, mode: 0o700 });
    copyFileSync(file, destination);
  }

  run('npm', ['ci', '--omit=dev', '--offline'], packageRoot, {
    ...process.env,
    npm_config_offline: 'true',
  });

  const releaseFiles = listFiles(packageRoot);
  const relativeFiles = releaseFiles.map((file) => relative(packageRoot, file).split(sep).join('/'));
  if (relativeFiles.some((file) => /(^|\/)(\.private|session|creds\.json|[^/]+\.sqlite)(\/|$)/i.test(file))) {
    throw new Error('Release contains a session, credential, or SQLite file');
  }
  const manifest = {
    format: 1,
    release: tag,
    node_version: process.versions.node,
    package_version: packageJson.version,
    package_lock_sha256: lockHash,
    files: Object.fromEntries(releaseFiles.map((file) => [
      relative(packageRoot, file).split(sep).join('/'),
      hashFile(file),
    ])),
  };
  writeFileSync(join(packageRoot, 'RELEASE-MANIFEST.json'), `${JSON.stringify(manifest, null, 2)}\n`, { mode: 0o644 });

  mkdirSync(resolve(artifactPath, '..'), { recursive: true });
  await tar.create({
    cwd: packageRoot,
    file: artifactPath,
    gzip: true,
    portable: true,
    mtime: new Date(0),
    prefix: 'biconnect-direct-adapter',
    sort: true,
  }, ['.']);
  chmodSync(artifactPath, 0o600);
  const archiveHash = hashFile(artifactPath);
  writeFileSync(sidecarPath, `${archiveHash}  ${basename(artifactPath)}\n`, { mode: 0o600 });

  mkdirSync(extractedRoot, { recursive: true, mode: 0o700 });
  await tar.extract({ file: artifactPath, cwd: extractedRoot, strict: true });
  const packagedRoot = join(extractedRoot, 'biconnect-direct-adapter');
  const packagedManifest = JSON.parse(readFileSync(join(packagedRoot, 'RELEASE-MANIFEST.json'), 'utf8'));
  for (const [file, digest] of Object.entries(packagedManifest.files)) {
    if (hashFile(join(packagedRoot, file)) !== digest) {
      throw new Error(`Release integrity verification failed: ${file}`);
    }
  }
  await smokeTest(packagedRoot);

  console.log(JSON.stringify({
    status: 'PASS',
    artifact: artifactPath,
    sha256: archiveHash,
    lock_sha256: lockHash,
    runtime: process.versions.node,
    production_dependencies_bundled: true,
    offline_install: true,
    mock_startup_health_shutdown_cycles: 2,
    credentials_or_sessions_included: false,
  }, null, 2));
} finally {
  rmSync(buildScratch, { recursive: true, force: true });
}
