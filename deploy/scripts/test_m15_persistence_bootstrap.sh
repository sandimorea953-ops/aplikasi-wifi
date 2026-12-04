#!/usr/bin/env bash
# Ubuntu/WSL2 fixture test. Uses only a temporary directory and fake systemd.
set -Eeuo pipefail
SCRIPTS=$(cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(mktemp -d /tmp/biconnect-private-bootstrap-test.XXXXXX)
chmod 0711 "$ROOT"
trap 'rm -rf --one-file-system -- "$ROOT"' EXIT
export TEST_ROOT="$ROOT" SERVICE_STATE="$ROOT/services.state"
export BICONNECT_APP_USER=nobody BICONNECT_APP_GROUP=nogroup
export BICONNECT_LOGROTATE_STATE="$ROOT/logrotate.status"
touch "$BICONNECT_LOGROTATE_STATE"

mkdir -p "$ROOT/bin"
cat > "$ROOT/bin/systemctl" <<'STUB'
#!/usr/bin/env bash
set -eu
action=$1; shift
key_for() { case "$1" in biconnect-backend) echo backend;; biconnect-worker) echo worker;; logrotate.timer) echo timer;; logrotate.service) echo rotate;; esac; }
read_state() { awk -F= -v s="$1" '$1==s {print $2}' "$SERVICE_STATE"; }
case "$action" in
  is-active)
    [[ "$1" == --quiet ]] && shift
    [[ "$(read_state "$(key_for "$1")")" == active ]]
    ;;
  stop|start)
    [[ "$action" != start || "${FAKE_START_FAIL:-0}" != 1 ]] || exit 9
    for service in "$@"; do
      key=$(key_for "$service")
      [[ -n "$key" ]] || continue
      value=active; [[ "$action" == start ]] || value=inactive
      awk -F= -v k="$key" -v v="$value" 'BEGIN{OFS="="} $1==k{$2=v} {print}' "$SERVICE_STATE" > "$SERVICE_STATE.tmp"
      mv -f "$SERVICE_STATE.tmp" "$SERVICE_STATE"
    done
    ;;
  *) echo "$action $*" >> "$TEST_ROOT/systemctl.log" ;;
esac
STUB
cat > "$ROOT/bin/lsof" <<'STUB'
#!/usr/bin/env bash
[[ "${FAKE_OPEN_PRIVATE:-0}" != 1 ]] || { echo 4242; exit 0; }
exit 1
STUB
chmod 0755 "$ROOT/bin/systemctl" "$ROOT/bin/lsof"
export PATH="$ROOT/bin:$PATH"

make_fixture() {
  local base="$1"
  mkdir -p "$base/releases/safe-r2/backend" "$base/releases/safe-r2/deploy/scripts" "$base/releases/safe-r2/.private"
  chown -R "$BICONNECT_APP_USER:$BICONNECT_APP_GROUP" "$base/releases/safe-r2/.private"
  chmod 0700 "$base/releases/safe-r2/.private"
  printf 'synthetic audit alpha\n' > "$base/releases/safe-r2/.private/meta_live_pilot_audit.jsonl"
  printf 'synthetic audit beta\n' > "$base/releases/safe-r2/.private/api_co_id_live_audit.jsonl"
  printf 'synthetic rotated audit\n' > "$base/releases/safe-r2/.private/api_co_id_live_audit.jsonl.1"
  chown "$BICONNECT_APP_USER:$BICONNECT_APP_GROUP" "$base/releases/safe-r2/.private/"*
  chmod 0660 "$base/releases/safe-r2/.private/meta_live_pilot_audit.jsonl"
  chmod 0640 "$base/releases/safe-r2/.private/api_co_id_live_audit.jsonl"
  chmod 0644 "$base/releases/safe-r2/.private/api_co_id_live_audit.jsonl.1"
  cat > "$base/releases/safe-r2/deploy/scripts/healthcheck.sh" <<'HEALTH'
#!/usr/bin/env bash
set -eu
target="$BASE/shared/.private"
[[ "$(readlink "$BASE/current/.private")" == "$target" ]]
[[ "$(readlink "$BASE/current/backend/.private")" == "$target" ]]
[[ -f "$BASE/current/.private/meta_live_pilot_audit.jsonl" ]]
[[ -f "$BASE/current/.private/api_co_id_live_audit.jsonl" ]]
[[ -f "$BASE/current/.private/api_co_id_live_audit.jsonl.1" ]]
[[ "${FAKE_HEALTH_FAIL:-0}" != 1 ]]
[[ "$(awk -F= '$1=="backend" {b=$2} $1=="worker" {w=$2} END {print b ":" w}' "$SERVICE_STATE")" == active:active ]]
HEALTH
  chmod 0755 "$base/releases/safe-r2/deploy/scripts/healthcheck.sh"
  chown nobody:nogroup "$base/releases/safe-r2/.private"
  chmod 0755 "$base" "$base/releases"
  chown nobody:nogroup "$base" "$base/releases"
  ln -s "$base/releases/safe-r2" "$base/current"
  printf 'backend=active\nworker=active\ntimer=active\nrotate=inactive\n' > "$SERVICE_STATE"
}

expect_fail() { if "$@"; then echo 'Expected command to fail' >&2; exit 1; fi; }
BASE="$ROOT/base"; make_fixture "$BASE"
export BASE BICONNECT_DEPLOY_BASE="$BASE" BICONNECT_PRIVATE_BACKUP_PARENT="$ROOT/private-backups"
ORIGINAL_A=$(sha256sum "$BASE/current/.private/meta_live_pilot_audit.jsonl" | awk '{print $1}')
ORIGINAL_B=$(sha256sum "$BASE/current/.private/api_co_id_live_audit.jsonl" | awk '{print $1}')

# A manual logrotate holding its real state-file lock must block the migration.
exec 7<"$BICONNECT_LOGROTATE_STATE"
flock -n 7
expect_fail bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
flock -u 7
exec 7<&-
[[ -d "$BASE/current/.private" && ! -L "$BASE/current/.private" ]]
[[ "$(awk -F= '$1=="backend" {b=$2} $1=="worker" {w=$2} END {print b ":" w}' "$SERVICE_STATE")" == active:active ]]
[[ "$(awk -F= '$1=="timer" {print $2}' "$SERVICE_STATE")" == active ]]

# An open writer must stop before snapshot/cutover.
export FAKE_OPEN_PRIVATE=1
expect_fail bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
unset FAKE_OPEN_PRIVATE
[[ -d "$BASE/current/.private" && ! -L "$BASE/current/.private" ]]
[[ ! -e "$BASE/shared/.private" ]]
[[ "$(awk -F= '$1=="backend" {b=$2} $1=="worker" {w=$2} END {print b ":" w}' "$SERVICE_STATE")" == active:active ]]
[[ "$(awk -F= '$1=="timer" {print $2}' "$SERVICE_STATE")" == active ]]

# Failure before link publication preserves the source and restores controls.
export BICONNECT_BOOTSTRAP_TEST_MODE=1 BICONNECT_BOOTSTRAP_FAIL_AT=before-links
expect_fail bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
unset BICONNECT_BOOTSTRAP_FAIL_AT
[[ -d "$BASE/current/.private" && ! -L "$BASE/current/.private" ]]
[[ "$(stat -c '%U:%G:%a' "$BASE")" == 'nobody:nogroup:755' ]]
[[ "$(stat -c '%U:%G:%a' "$BASE/releases")" == 'nobody:nogroup:755' ]]
[[ "$(awk -F= '$1=="backend" {b=$2} $1=="worker" {w=$2} END {print b ":" w}' "$SERVICE_STATE")" == active:active ]]
[[ "$(awk -F= '$1=="timer" {print $2}' "$SERVICE_STATE")" == active ]]

# Retry may reuse only an identical shared copy and never overwrite it.
bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
STATE=$(find "$BASE/deployment-state" -mindepth 1 -maxdepth 1 -type d -name 'private-bootstrap-*' -print | sort | tail -n 1)
[[ -n "$STATE" && "$(cat "$STATE/status")" == ACTIVE ]]
[[ "$(awk -F= '$1=="timer" {print $2}' "$SERVICE_STATE")" == active ]]
[[ "$(stat -c '%U:%G:%a' "$BASE")" == 'root:nogroup:751' ]]
[[ "$(stat -c '%U:%G:%a' "$BASE/releases")" == 'root:nogroup:751' ]]
[[ "$(stat -c '%U:%G:%a' "$BASE/shared/.private")" == 'nobody:nogroup:700' ]]
runuser -u nobody -- test -x "$BASE"
runuser -u nobody -- test -x "$BASE/releases"
if runuser -u nobody -- test -w "$BASE" || runuser -u nobody -- test -w "$BASE/releases"; then
  echo 'Application account can write a deployment control directory' >&2; exit 1
fi
runuser -u nobody -- test -r "$BASE/shared/.private/api_co_id_live_audit.jsonl"
runuser -u nobody -- test -w "$BASE/shared/.private/api_co_id_live_audit.jsonl"
bash "$SCRIPTS/bootstrap_m15_persistence.sh" --verify "$STATE"

# The original tree is retained in transaction state and a mode-0700 backup.
[[ -d "$STATE/original-private" ]]
BACKUP=$(cat "$STATE/backup-path")
[[ "$(stat -c '%U:%G:%a' "$BACKUP")" == 'root:root:700' ]]
python3 "$SCRIPTS/private_tree_manifest.py" compare "$BACKUP/private-manifest.json" "$BASE/shared/.private"
[[ "$(sha256sum "$BASE/shared/.private/meta_live_pilot_audit.jsonl" | awk '{print $1}')" == "$ORIGINAL_A" ]]
[[ "$(sha256sum "$BASE/shared/.private/api_co_id_live_audit.jsonl" | awk '{print $1}')" == "$ORIGINAL_B" ]]

# New app writes are shared by root/backend paths and survive activation/rollback.
printf 'synthetic post-cutover audit\n' >> "$BASE/current/.private/api_co_id_live_audit.jsonl"
[[ "$(stat -Lc '%i' "$BASE/current/.private/api_co_id_live_audit.jsonl")" == "$(stat -Lc '%i' "$BASE/current/backend/.private/api_co_id_live_audit.jsonl")" ]]
mkdir -p "$BASE/releases/m15/backend"
ln -s "$BASE/shared/.private" "$BASE/releases/m15/.private"
ln -s "$BASE/shared/.private" "$BASE/releases/m15/backend/.private"
ln -s "$BASE/releases/m15" "$BASE/current.next"
mv -Tf "$BASE/current.next" "$BASE/current"
[[ "$(wc -l < "$BASE/current/.private/api_co_id_live_audit.jsonl")" -eq 2 ]]
ln -s "$BASE/releases/safe-r2" "$BASE/current.rollback"
mv -Tf "$BASE/current.rollback" "$BASE/current"
[[ "$(stat -Lc '%i' "$BASE/current/.private/api_co_id_live_audit.jsonl")" == "$(stat -Lc '%i' "$BASE/releases/m15/backend/.private/api_co_id_live_audit.jsonl")" ]]
[[ "$(wc -l < "$BASE/current/.private/api_co_id_live_audit.jsonl")" -eq 2 ]]
[[ -f "$BASE/current/.private/api_co_id_live_audit.jsonl.1" ]]
bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply

# A failure after cutover recovers forward; it never splits the audit tree.
BASE2="$ROOT/base-recover"; make_fixture "$BASE2"
export BICONNECT_DEPLOY_BASE="$BASE2" BICONNECT_PRIVATE_BACKUP_PARENT="$ROOT/recovery-backups"
export BICONNECT_BOOTSTRAP_FAIL_AT=after-links
expect_fail bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
unset BICONNECT_BOOTSTRAP_FAIL_AT
STATE2=$(find "$BASE2/deployment-state" -mindepth 1 -maxdepth 1 -type d -name 'private-bootstrap-*' -print | head -n 1)
[[ "$(cat "$STATE2/status")" == ACTIVE ]]
bash "$SCRIPTS/bootstrap_m15_persistence.sh" --recover "$STATE2"
[[ "$(cat "$STATE2/status")" == ACTIVE ]]
[[ "$(awk -F= '$1=="timer" {print $2}' "$SERVICE_STATE")" == active ]]

# A failed service restart keeps the shared tree and backup, then recovers forward.
BASE3="$ROOT/base-start-failure"; make_fixture "$BASE3"
export BICONNECT_DEPLOY_BASE="$BASE3" BICONNECT_PRIVATE_BACKUP_PARENT="$ROOT/start-failure-backups"
export FAKE_START_FAIL=1
expect_fail bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
unset FAKE_START_FAIL
STATE3=$(find "$BASE3/deployment-state" -mindepth 1 -maxdepth 1 -type d -name 'private-bootstrap-*' -print | head -n 1)
[[ "$(cat "$STATE3/status")" == RECOVERY_REQUIRED ]]
bash "$SCRIPTS/bootstrap_m15_persistence.sh" --recover "$STATE3"
[[ "$(cat "$STATE3/status")" == ACTIVE ]]

# A failed health probe also retains one shared audit location and is recoverable.
BASE4="$ROOT/base-health-failure"; make_fixture "$BASE4"
export BICONNECT_DEPLOY_BASE="$BASE4" BICONNECT_PRIVATE_BACKUP_PARENT="$ROOT/health-failure-backups"
export FAKE_HEALTH_FAIL=1
expect_fail bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
unset FAKE_HEALTH_FAIL
STATE4=$(find "$BASE4/deployment-state" -mindepth 1 -maxdepth 1 -type d -name 'private-bootstrap-*' -print | head -n 1)
[[ "$(cat "$STATE4/status")" == RECOVERY_REQUIRED ]]
bash "$SCRIPTS/bootstrap_m15_persistence.sh" --recover "$STATE4"
[[ "$(cat "$STATE4/status")" == ACTIVE ]]

# Symlink traversal in a private tree fails closed without dereferencing or
# replacing the source link.
BASE5="$ROOT/base-symlink"; make_fixture "$BASE5"
ln -s "$ROOT/outside-private-sentinel" "$BASE5/releases/safe-r2/.private/escape"
printf 'synthetic sentinel\n' > "$ROOT/outside-private-sentinel"
export BICONNECT_DEPLOY_BASE="$BASE5" BICONNECT_PRIVATE_BACKUP_PARENT="$ROOT/symlink-backups"
expect_fail bash "$SCRIPTS/bootstrap_m15_persistence.sh" apply
[[ -L "$BASE5/releases/safe-r2/.private/escape" ]]
[[ "$(readlink "$BASE5/releases/safe-r2/.private/escape")" == "$ROOT/outside-private-sentinel" ]]
[[ -f "$ROOT/outside-private-sentinel" ]]
[[ "$(awk -F= '$1=="backend" {b=$2} $1=="worker" {w=$2} END {print b ":" w}' "$SERVICE_STATE")" == active:active ]]

# Exercise the old unit's exact ReadWritePaths shape under real local systemd:
# the allowlisted path is current/.private, which itself resolves to shared.
if command -v systemd-run >/dev/null && systemctl is-system-running >/dev/null 2>&1; then
  SB="$ROOT/systemd-sandbox"
  mkdir -p "$SB/releases/safe-r2/backend" "$SB/shared/.private"
  chmod 0755 "$SB" "$SB/releases" "$SB/releases/safe-r2"
  chown root:nogroup "$SB/shared"
  chown -R nobody:nogroup "$SB/shared/.private"
  chmod 0750 "$SB/shared"
  chmod 0700 "$SB/shared/.private"
  ln -s "$SB/shared/.private" "$SB/releases/safe-r2/.private"
  ln -s "$SB/releases/safe-r2" "$SB/current"
  unit="biconnect-private-symlink-check-$$"
  direct_unit="biconnect-private-direct-check-$$"
  systemd-run --wait --collect --unit="$direct_unit" \
    -p User=nobody -p Group=nogroup -p ProtectSystem=strict \
    -p NoNewPrivileges=yes -p PrivateTmp=no \
    -p "ReadWritePaths=$SB/shared/.private" \
    /usr/bin/touch "$SB/shared/.private/direct-write-probe"
  [[ -f "$SB/shared/.private/direct-write-probe" ]]
  [[ "$(stat -c '%U:%G' "$SB/shared/.private/direct-write-probe")" == nobody:nogroup ]]
  echo 'SYSTEMD_DIRECT_READWRITE_PATH PASS'
  systemd-run --wait --collect --unit="$unit" \
    -p User=nobody -p Group=nogroup -p ProtectSystem=strict \
    -p NoNewPrivileges=yes -p PrivateTmp=no \
    -p "ReadWritePaths=$SB/current/.private" \
    /usr/bin/touch "$SB/current/.private/write-probe"
  [[ -f "$SB/shared/.private/write-probe" ]]
  [[ "$(stat -c '%U:%G' "$SB/shared/.private/write-probe")" == nobody:nogroup ]]
  echo 'SYSTEMD_SYMLINK_READWRITE_PATH PASS'
else
  echo 'SYSTEMD_SYMLINK_READWRITE_PATH SKIP (systemd manager unavailable)'
fi

echo 'M15_PERSISTENCE_BOOTSTRAP PASS; FAIL=0'
