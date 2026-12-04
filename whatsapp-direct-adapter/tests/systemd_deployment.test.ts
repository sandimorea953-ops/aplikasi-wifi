import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const repoRoot = resolve(fileURLToPath(new URL('../..', import.meta.url)));

function read(relativePath: string): string {
  return readFileSync(resolve(repoRoot, relativePath), 'utf8');
}

function assertUnitSyntax(content: string): void {
  let section = '';
  for (const [index, rawLine] of content.split(/\r?\n/).entries()) {
    const line = rawLine.trim();
    if (!line || line.startsWith('#')) continue;
    if (line.startsWith('[') && line.endsWith(']')) {
      section = line.slice(1, -1);
      assert.ok(section.length > 0, `empty section at line ${index + 1}`);
      continue;
    }
    assert.ok(section, `directive outside a section at line ${index + 1}`);
    assert.match(line, /^[A-Za-z][A-Za-z0-9]*=.*$/, `invalid directive at line ${index + 1}`);
  }
}

test('M44 systemd adapter service is loopback-only, locked, unprivileged, and MOCK-only', () => {
  const service = read('deploy/systemd/biconnect-direct-adapter.service');
  assertUnitSyntax(service);
  for (const directive of [
    'User=biconnect-wa',
    'Group=biconnect-wa',
    'Restart=on-failure',
    'RestartSec=5',
    'StateDirectory=biconnect-direct-adapter',
    'StateDirectoryMode=0700',
    'RuntimeDirectory=biconnect-direct-adapter',
    'MemoryMax=768M',
    'CPUQuota=60%',
    'NoNewPrivileges=yes',
    'ProtectSystem=strict',
    'ProtectHome=yes',
    'UMask=0077',
    'Environment=BICONNECT_DIRECT_ADAPTER_HOST=127.0.0.1',
    'Environment=BICONNECT_DIRECT_ADAPTER_MODE=MOCK',
    'Environment=BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false',
    'Environment=BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=false',
    'Environment=BICONNECT_DIRECT_ADAPTER_AUTO_REPLY_INBOUND=false',
    'Environment=BICONNECT_API_CO_ID_PILOT_STOP_FILE=/etc/biconnect/direct-adapter.stop',
    'ExecStartPre=/usr/local/libexec/biconnect-direct-adapter-safe-config',
  ]) {
    assert.ok(service.includes(directive), `missing systemd safety directive: ${directive}`);
  }
  assert.match(service, /ExecStart=\/usr\/bin\/flock --nonblock --no-fork .*\/instance\.lock .*\/node-v24\.21\.0\/bin\/node/);
  assert.doesNotMatch(service, /0\.0\.0\.0|:::/);
});

test('M44 systemd recovery and backup units have bounded schedules and valid syntax', () => {
  const units = [
    'deploy/systemd/biconnect-direct-adapter-healthcheck.service',
    'deploy/systemd/biconnect-direct-adapter-healthcheck.timer',
    'deploy/systemd/biconnect-direct-adapter-backup.service',
  ];
  for (const unit of units) assertUnitSyntax(read(unit));
  assert.match(read(units[1]), /OnBootSec=2min/);
  assert.match(read(units[1]), /OnUnitActiveSec=1min/);
  assert.match(read(units[0]), /ExecStart=\/usr\/local\/libexec\/biconnect-direct-adapter-healthcheck/);
  assert.match(read(units[2]), /EnvironmentFile=\/etc\/biconnect\/direct-adapter-backup\.env/);
});

test('M44 session backup scripts require a stopped service and encrypted archives', () => {
  const backup = read('deploy/scripts/backup_direct_adapter_session.sh');
  const restore = read('deploy/scripts/restore_direct_adapter_session.sh');
  assert.match(backup, /systemctl is-active --quiet "\$SERVICE"/);
  assert.match(backup, /flock --nonblock 9/);
  assert.match(backup, /age --recipient "\$RECIPIENT"/);
  assert.match(backup, /sha256sum "\$archive"/);
  assert.match(restore, /systemctl is-active --quiet "\$SERVICE"/);
  assert.match(restore, /flock --nonblock 9/);
  assert.match(restore, /sha256sum --check --status/);
  assert.match(restore, /age --decrypt --identity/);
  assert.match(restore, /Destination must be absent or an empty real directory/);
  assert.match(restore, /Only regular files and directories are allowed/);
  assert.match(restore, /mktemp -d "\$parent\/\.biconnect-session-restore/);
  const installer = read('deploy/scripts/install_direct_adapter_release.sh');
  assert.match(installer, /Only regular files and directories are allowed in release archives/);
  assert.match(installer, /\/etc\/biconnect\/direct-adapter-backup\.env$/m);
  assert.match(installer, /biconnect-direct-adapter-release-rollback/);
  assert.match(installer, /deployment\/scripts\/assert_direct_adapter_safe_config\.sh/);
  assert.match(installer, /deployment\/vps\.direct-adapter-backup\.env\.example/);
  assert.match(read('deploy/systemd/biconnect-direct-adapter-backup.service'), /EnvironmentFile=\/etc\/biconnect\/direct-adapter-backup\.env/);
  assert.match(read('whatsapp-direct-adapter/scripts/build-release.mjs'), /file\.startsWith\('deploy\/'\) \? file\.slice\('deploy\/'\.length\) : file/);
});

test('M44 service preflight rejects live mode, placeholder keys, and non-loopback webhook targets', () => {
  const check = read('deploy/scripts/assert_direct_adapter_safe_config.sh');
  assert.match(check, /BICONNECT_DIRECT_ADAPTER_MODE:-\} == MOCK/);
  assert.match(check, /BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED:-\} == false/);
  assert.match(check, /REPLACE_WITH/);
  assert.match(check, /BACKEND_WEBHOOK_URL:-\} == http:\/\/127\.0\.0\.1:8792/);
  assert.match(check, /root-managed emergency-stop marker must exist/);
});

test('M44 production adapter environment stays stopped, loopback-bound, and MOCK-only', () => {
  const env = read('deploy/vps.direct-adapter.env.example');
  assert.match(env, /^BICONNECT_ENVIRONMENT=production$/m);
  assert.match(env, /^BICONNECT_DIRECT_ADAPTER_MODE=MOCK$/m);
  assert.match(env, /^BICONNECT_DIRECT_ADAPTER_HOST=127\.0\.0\.1$/m);
  assert.match(env, /^BICONNECT_EXPERIMENTAL_BAILEYS_ENABLED=false$/m);
  assert.match(env, /^BICONNECT_BAILEYS_BOT_CATALOG_AUTO_INIT=false$/m);
  assert.match(env, /^BICONNECT_BAILEYS_LIVE_OUTBOUND_AUTHORIZED=false$/m);
  assert.match(env, /^BICONNECT_DIRECT_ADAPTER_AUTO_REPLY_INBOUND=false$/m);
  assert.match(env, /^BICONNECT_DIRECT_ADAPTER_TEST_SENDER=$/m);
  assert.match(env, /^BICONNECT_DIRECT_ADAPTER_TEST_RECIPIENT=$/m);
  assert.match(env, /127\.0\.0\.1:8792\/webhooks\/direct-adapter\/inbound/);
});
