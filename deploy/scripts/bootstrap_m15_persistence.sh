#!/usr/bin/env bash
# One-time, fail-closed persistence bootstrap for M15.1.
# This script is deliberately separate from deployment and must be reviewed
# against the live private-tree inventory before it is run on a host.
set -Eeuo pipefail
umask 077

SCRIPT_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
BASE=${BICONNECT_DEPLOY_BASE:-/opt/biconnect}
BACKUP_PARENT=${BICONNECT_PRIVATE_BACKUP_PARENT:-/var/backups/biconnect/private-migration}
APP_USER=${BICONNECT_APP_USER:-biconnect}
APP_GROUP=${BICONNECT_APP_GROUP:-biconnect}
LOGROTATE_STATE=${BICONNECT_LOGROTATE_STATE:-/var/lib/logrotate/status}
MODE=${1:-apply}
STATE_ARG=${2:-}
ROTATE_TIMER_WAS_ACTIVE=0
ROTATE_TIMER_STOPPED=0

die() { echo "ERROR: $*" >&2; return 1; }
safe_status() { printf '%s\n' "$1" > "$STATE/status.tmp"; mv -Tf -- "$STATE/status.tmp" "$STATE/status"; }
restore_rotation_timer() {
    if [[ "$ROTATE_TIMER_STOPPED" == 1 && "$ROTATE_TIMER_WAS_ACTIVE" == 1 ]]; then
        systemctl start logrotate.timer || return 1
        ROTATE_TIMER_STOPPED=0
    fi
}

[[ "$EUID" == 0 ]] || die 'Run as root through the approved sudo path'
[[ "$BASE" == /* && $(readlink -f -- "$BASE") == "$BASE" ]] || die 'Base must be canonical and absolute'
[[ -d "$BASE" && ! -L "$BASE" && -d "$BASE/releases" && ! -L "$BASE/releases" ]] || die 'Base and releases must be real directories'
getent passwd "$APP_USER" >/dev/null || die 'Application user missing'
getent group "$APP_GROUP" >/dev/null || die 'Application group missing'
command -v lsof >/dev/null || die 'lsof is required to confirm there are no open private files'

if [[ -L "$BASE/.deployment.lock" ]]; then die 'Deployment lock must not be a symlink'; fi
exec 9>"$BASE/.deployment.lock"
flock -n 9 || die 'Deployment or rollback currently holds the shared lock'

SHARED="$BASE/shared"
PERSISTENT="$SHARED/.private"
DEPLOY_STATE="$BASE/deployment-state"

verify_layout() {
    local root="$1"
    [[ -L "$root/.private" && $(readlink -- "$root/.private") == "$PERSISTENT" ]] || return 1
    [[ -L "$root/backend/.private" && $(readlink -- "$root/backend/.private") == "$PERSISTENT" ]] || return 1
}

verify_state_backup() {
    local state_path="$1" backup
    [[ -d "$state_path" && ! -L "$state_path" && -f "$state_path/status" ]] || die 'Bootstrap state is missing or unsafe'
    backup=$(cat "$state_path/backup-path")
    [[ "$backup" == "$BACKUP_PARENT"/* && -d "$backup/source-private" && -f "$backup/private-manifest.json" ]] || die 'Private backup is missing or outside the configured private backup root'
    python3 "$SCRIPT_DIR/private_tree_manifest.py" compare "$backup/private-manifest.json" "$backup/source-private" >/dev/null || die 'Private backup manifest validation failed'
    if [[ -d "$state_path/original-private" ]]; then
        python3 "$SCRIPT_DIR/private_tree_manifest.py" compare "$backup/private-manifest.json" "$state_path/original-private" >/dev/null || die 'Original private tree differs from the recorded snapshot'
    else
        die 'Original private tree evidence missing from bootstrap state'
    fi
}

if [[ "$MODE" == --verify || "$MODE" == --recover ]]; then
    [[ -n "$STATE_ARG" && "$STATE_ARG" == "$DEPLOY_STATE"/private-bootstrap-* ]] || die 'Supply an exact private-bootstrap state directory'
    STATE="$STATE_ARG"
    verify_state_backup "$STATE"
    ACTIVE=$(readlink -f -- "$BASE/current")
    [[ "$ACTIVE" == "$(cat "$STATE/release")" ]] || die 'Active release changed since bootstrap; inspect manually'
    if [[ "$MODE" == --recover ]]; then
        case "$(cat "$STATE/status")" in
            RECOVERY_REQUIRED|ACTIVE|PRIVATE_LINKS_PENDING|PRIVATE_LINKS_ACTIVE) ;;
            *) die 'State is not eligible for forward recovery';;
        esac
        if [[ ! -d "$PERSISTENT" || -L "$PERSISTENT" ]]; then die 'Shared private target missing or unsafe'; fi
        if [[ ! -e "$ACTIVE/.private" && ! -L "$ACTIVE/.private" ]]; then
            [[ -d "$STATE/original-private" && ! -L "$STATE/original-private" ]] || die 'Original private snapshot missing; manual recovery required'
            ln -s -- "$PERSISTENT" "$ACTIVE/.private"
        fi
        if [[ ! -e "$ACTIVE/backend/.private" && ! -L "$ACTIVE/backend/.private" ]]; then
            ln -s -- "$PERSISTENT" "$ACTIVE/backend/.private"
        fi
    fi
    verify_layout "$ACTIVE" || die 'Active release private links do not point to shared private'
    [[ -d "$PERSISTENT" && ! -L "$PERSISTENT" && $(stat -c '%U:%G:%a' "$PERSISTENT") == "$APP_USER:$APP_GROUP:700" ]] || die 'Shared private permissions/shape invalid'
    [[ -d "$SHARED" && ! -L "$SHARED" && $(stat -c '%U:%G:%a' "$SHARED") == "root:$APP_GROUP:750" ]] || die 'Shared parent permissions/shape invalid'
    if [[ "$MODE" == --verify ]]; then
        echo 'PERSISTENCE_LAYOUT_VERIFIED; application data was not read or changed'
        exit 0
    fi
    systemctl start biconnect-backend biconnect-worker
    timeout 60 bash "$ACTIVE/deploy/scripts/healthcheck.sh"
    if [[ "$(cat "$STATE/logrotate-timer-was-active")" == 1 ]]; then systemctl start logrotate.timer; fi
    safe_status ACTIVE
    echo "PERSISTENCE_RECOVERY_PASS state=$STATE"
    exit 0
fi

[[ "$MODE" == apply ]] || die 'Usage: bootstrap_m15_persistence.sh [apply | --verify STATE_DIR | --recover STATE_DIR]'
[[ -f "$LOGROTATE_STATE" && ! -L "$LOGROTATE_STATE" ]] || die 'Canonical logrotate state file is required for rotation synchronization'
[[ -L "$BASE/current" && -d "$BASE/current" ]] || die 'Current release must be an existing symlink to a directory'
RELEASE=$(readlink -f -- "$BASE/current")
[[ "$RELEASE" == "$BASE/releases/"* && -d "$RELEASE/backend" ]] || die 'Current release is outside releases or incomplete'
[[ -d "$RELEASE/.private" && ! -L "$RELEASE/.private" ]] || {
    if [[ -d "$PERSISTENT" && ! -L "$PERSISTENT" ]] && verify_layout "$RELEASE"; then
        [[ $(stat -c '%U:%G:%a' "$BASE") == "root:$APP_GROUP:751" ]] || die 'Persisted layout exists but base control permissions need recovery'
        [[ $(stat -c '%U:%G:%a' "$BASE/releases") == "root:$APP_GROUP:751" ]] || die 'Persisted layout exists but releases control permissions need recovery'
        [[ -d "$SHARED" && ! -L "$SHARED" && $(stat -c '%U:%G:%a' "$SHARED") == "root:$APP_GROUP:750" ]] || die 'Persisted shared parent permissions are invalid'
        [[ $(stat -c '%U:%G:%a' "$PERSISTENT") == "$APP_USER:$APP_GROUP:700" ]] || die 'Persisted private permissions are invalid'
        [[ -d "$DEPLOY_STATE" && ! -L "$DEPLOY_STATE" && $(stat -c '%u:%g:%a' "$DEPLOY_STATE") == "0:0:700" ]] || die 'Bootstrap state directory is missing or insecure'
        found_state=0
        for state_path in "$DEPLOY_STATE"/private-bootstrap-*; do
            [[ -d "$state_path" && ! -L "$state_path" && -f "$state_path/status" ]] || continue
            [[ $(cat "$state_path/release" 2>/dev/null || true) == "$RELEASE" && $(cat "$state_path/status") == ACTIVE ]] || continue
            verify_state_backup "$state_path"
            found_state=1
            break
        done
        [[ "$found_state" == 1 ]] || die 'Shared state has no verified ACTIVE bootstrap snapshot'
        echo 'PERSISTENCE_BOOTSTRAP_ALREADY_APPLIED; controls and private backup verified'
        exit 0
    fi
    die 'Expected a real active .private directory; no automatic merge is safe'
}
if [[ -L "$PERSISTENT" || ( -e "$PERSISTENT" && ! -d "$PERSISTENT" ) ]]; then die 'Shared private target is unsafe; never replace it'; fi
[[ ! -e "$RELEASE/backend/.private" && ! -L "$RELEASE/backend/.private" ]] || die 'backend/.private exists; review its contents and merge plan before proceeding'

for path in "$BASE" "$BASE/releases"; do
    [[ -d "$path" && ! -L "$path" ]] || die 'Control directory is not a real directory'
    mode=$(stat -c '%a' "$path")
    (( (8#$mode & 0022) == 0 )) || die 'Control directory is group/world writable'
done
for service in biconnect-backend biconnect-worker; do
    systemctl is-active --quiet "$service" || die "$service must be active before bootstrap"
done

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
STATE="$BASE/deployment-state/private-bootstrap-$STAMP-$$"
BACKUP="$BACKUP_PARENT/$STAMP-$$"
STAGING_PARENT="$SHARED/.private-stage-$STAMP-$$"
STAGING="$STAGING_PARENT/.private"
[[ ! -e "$STATE" && ! -e "$BACKUP" && ! -e "$STAGING_PARENT" ]] || die 'Unique bootstrap path collision'

if [[ -e "$DEPLOY_STATE" || -L "$DEPLOY_STATE" ]]; then
    [[ -d "$DEPLOY_STATE" && ! -L "$DEPLOY_STATE" && $(stat -c '%u:%g:%a' "$DEPLOY_STATE") == "0:0:700" ]] || die 'Existing deployment-state must be root:root mode 0700'
else
    install -d -o root -g root -m 0700 "$DEPLOY_STATE"
fi
[[ $(stat -c '%u:%g:%a' "$DEPLOY_STATE") == "0:0:700" ]] || die 'deployment-state must be root:root mode 0700'
install -d -o root -g root -m 0700 "$STATE"
if [[ -e "$BACKUP_PARENT" || -L "$BACKUP_PARENT" ]]; then
    [[ -d "$BACKUP_PARENT" && ! -L "$BACKUP_PARENT" && $(stat -c '%u:%g:%a' "$BACKUP_PARENT") == "0:0:700" ]] || die 'Existing private backup parent must be root:root mode 0700'
else
    install -d -o root -g root -m 0700 "$BACKUP_PARENT"
fi
[[ $(stat -c '%u:%g:%a' "$BACKUP_PARENT") == "0:0:700" ]] || die 'Private backup parent must be root:root mode 0700'
install -d -o root -g root -m 0700 "$BACKUP"

stat -c '%n|%u|%g|%a|%F' "$BASE" "$BASE/releases" "$RELEASE" "$RELEASE/.private" > "$STATE/metadata-before.txt"
printf '%s\n' "$RELEASE" > "$STATE/release"
printf '%s\n' "$BACKUP" > "$STATE/backup-path"
systemctl is-active --quiet logrotate.timer && ROTATE_TIMER_WAS_ACTIVE=1 || true
printf '%s\n' "$ROTATE_TIMER_WAS_ACTIVE" > "$STATE/logrotate-timer-was-active"
chmod 0600 "$STATE/metadata-before.txt" "$STATE/release" "$STATE/backup-path"
chmod 0600 "$STATE/logrotate-timer-was-active"
PERSISTENT_READY=0

LINKED=0
STAGE_ACTIVE=0
recover_on_error() {
    local rc=$?
    trap - ERR INT TERM
    if [[ "$LINKED" == 1 || -d "$STATE/original-private" ]]; then
        # Once services can run against shared state, never split audit writes
        # by putting the old directory back. Recovery is forward-only.
        if [[ ! -e "$RELEASE/.private" && ! -L "$RELEASE/.private" ]]; then ln -s -- "$PERSISTENT" "$RELEASE/.private" || true; fi
        if [[ ! -e "$RELEASE/backend/.private" && ! -L "$RELEASE/backend/.private" ]]; then ln -s -- "$PERSISTENT" "$RELEASE/backend/.private" || true; fi
        if verify_layout "$RELEASE" && systemctl start biconnect-backend biconnect-worker && timeout 60 bash "$RELEASE/deploy/scripts/healthcheck.sh" && restore_rotation_timer; then
            safe_status ACTIVE
            echo 'Bootstrap command failed after link cutover; shared state retained and old release is healthy.' >&2
        else
            safe_status RECOVERY_REQUIRED
            echo "CRITICAL: persistence links and backups retained; run --recover '$STATE' after checking the host." >&2
        fi
    else
        if [[ "$STAGE_ACTIVE" == 1 ]]; then
            systemctl start biconnect-backend biconnect-worker || true
        fi
        if [[ -f "$STATE/metadata-before.txt" ]]; then
            while IFS='|' read -r path uid gid mode kind; do
                case "$path" in
                    "$BASE"|"$BASE/releases")
                        chown "$uid:$gid" "$path" || true
                        chmod "$mode" "$path" || true
                        ;;
                esac
            done < "$STATE/metadata-before.txt"
        fi
        restore_rotation_timer || echo 'CRITICAL: logrotate timer remains stopped; restore it after confirming the service is idle.' >&2
        safe_status FAILED
        echo "Bootstrap failed before private link cutover; original private directory retained. State: $STATE" >&2
    fi
    exit "$rc"
}
trap recover_on_error ERR
trap 'false' INT TERM

# A metadata/checksum snapshot and a private backup are made before touching
# ownership or either private path. Filesystem traversal never follows links.
if [[ "$ROTATE_TIMER_WAS_ACTIVE" == 1 ]]; then
    ROTATE_TIMER_STOPPED=1
    systemctl stop logrotate.timer
fi
for attempt in $(seq 1 60); do
    if ! systemctl is-active --quiet logrotate.service; then break; fi
    [[ "$attempt" -lt 60 ]] || die 'logrotate.service did not finish after its timer was paused'
    sleep 1
done
if pgrep -x logrotate >/dev/null 2>&1; then die 'A logrotate process remains active; private migration is unsafe'; fi
# Ubuntu logrotate 3.21 locks its status file by default. Hold the same
# exclusive flock while private files are copied and their path is switched.
exec 8<"$LOGROTATE_STATE"
flock -n 8 || die 'Another logrotate invocation holds the state-file lock'
STAGE_ACTIVE=1
systemctl stop biconnect-worker biconnect-backend
systemctl is-active --quiet biconnect-backend && die 'backend did not stop'
systemctl is-active --quiet biconnect-worker && die 'worker did not stop'
if [[ -n $(lsof -t +D "$RELEASE/.private" 2>/dev/null || true) ]]; then
    die 'A process still has a file open under the active private directory'
fi

python3 "$SCRIPT_DIR/private_tree_manifest.py" write "$RELEASE/.private" "$BACKUP/private-manifest.json"
chmod 0600 "$BACKUP/private-manifest.json"
if [[ -d "$PERSISTENT" ]]; then
    [[ $(stat -c '%U:%G:%a' "$PERSISTENT") == "$APP_USER:$APP_GROUP:700" ]] || die 'Existing shared private has unexpected ownership or permissions'
    python3 "$SCRIPT_DIR/private_tree_manifest.py" compare "$BACKUP/private-manifest.json" "$PERSISTENT" >/dev/null || die 'Existing shared private differs from the active source; reconciliation required'
    PERSISTENT_READY=1
fi
cp -a -- "$RELEASE/.private" "$BACKUP/source-private"
python3 "$SCRIPT_DIR/private_tree_manifest.py" compare "$BACKUP/private-manifest.json" "$BACKUP/source-private"
sync
if find -P "$RELEASE/.private" \( ! -user "$APP_USER" -o ! -group "$APP_GROUP" \) -print -quit | grep -q .; then
    die 'Private tree ownership differs from the application account; explicit owner migration is required'
fi

if [[ ! -d "$SHARED" ]]; then
    install -d -o root -g "$APP_GROUP" -m 0750 "$SHARED"
else
    [[ ! -L "$SHARED" && $(stat -c '%U:%G:%a' "$SHARED") == "root:$APP_GROUP:750" ]] || die 'Existing shared parent has unexpected ownership or permissions'
fi
if [[ "$PERSISTENT_READY" == 0 ]]; then
    install -d -o root -g root -m 0700 "$STAGING_PARENT"
    cp -a -- "$BACKUP/source-private" "$STAGING"
    chmod 0700 "$STAGING"
    python3 "$SCRIPT_DIR/private_tree_manifest.py" compare "$BACKUP/private-manifest.json" "$STAGING"
    mv -Tn -- "$STAGING" "$PERSISTENT"
    [[ ! -e "$STAGING" && -d "$PERSISTENT" && ! -L "$PERSISTENT" ]] || die 'Shared private publication collided or failed'
    rmdir "$STAGING_PARENT"
    python3 "$SCRIPT_DIR/private_tree_manifest.py" compare "$BACKUP/private-manifest.json" "$PERSISTENT"
    sync
fi

# Only control-directory ownership changes; existing release trees are never
# recursively chowned. Application retains read/search, not write, on controls.
chown root:"$APP_GROUP" "$BASE" "$BASE/releases"
chmod 0751 "$BASE" "$BASE/releases"
if [[ "${BICONNECT_BOOTSTRAP_TEST_MODE:-0}" == 1 && "${BICONNECT_BOOTSTRAP_FAIL_AT:-}" == before-links ]]; then
    die 'Injected pre-link failure'
fi
safe_status PRIVATE_LINKS_PENDING
mv -T -- "$RELEASE/.private" "$STATE/original-private"
LINKED=1
ln -s -- "$PERSISTENT" "$RELEASE/.private"
ln -s -- "$PERSISTENT" "$RELEASE/backend/.private"
safe_status PRIVATE_LINKS_ACTIVE
verify_layout "$RELEASE" || die 'Private link verification failed'
[[ $(stat -c '%U:%G:%a' "$PERSISTENT") == "$APP_USER:$APP_GROUP:700" ]] || die 'Shared private owner/mode verification failed'
if [[ "${BICONNECT_BOOTSTRAP_TEST_MODE:-0}" == 1 ]]; then
    case "${BICONNECT_BOOTSTRAP_FAIL_AT:-}" in
        after-links) die 'Injected post-link failure';;
    esac
fi

systemctl start biconnect-backend biconnect-worker
timeout 60 bash "$RELEASE/deploy/scripts/healthcheck.sh"
restore_rotation_timer || die 'Could not restore the previously active logrotate timer'
safe_status ACTIVE
trap - ERR INT TERM
echo "PERSISTENCE_BOOTSTRAP_PASS state=$STATE backup=$BACKUP"
