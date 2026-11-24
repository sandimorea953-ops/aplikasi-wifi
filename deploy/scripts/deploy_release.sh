#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
source "$SCRIPT_DIR/release_common.sh"
lock_release
TAG=${1:?Usage: deploy_release.sh release_tag source_dir}
SOURCE=${2:?Usage: deploy_release.sh release_tag source_dir}
[[ "$TAG" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die 'Invalid release tag'
TARGET="$BASE/releases/$TAG"
STATE="$BASE/deployment-state/$TAG"
[[ ! -e "$TARGET" && ! -L "$TARGET" && ! -e "$STATE" && ! -L "$STATE" ]] || die 'Release/state exists; use a new tag'
[[ -f "$ETC/biconnect/biconnect.env" ]] || die 'Environment file missing'
[[ -L "$BASE/current" && -d "$BASE/current" ]] || die 'Existing healthy release required'
OLD=$(readlink -f "$BASE/current")
[[ "$OLD" == "$BASE/releases/"* ]] || die 'Current release escapes releases directory'
cmp -s "$SOURCE/backend/requirements.txt" "$OLD/backend/requirements.txt" || die 'Dependency change requires separately provisioned venv; shared venv untouched'
"$BASE/venv/bin/python" -m pip check
"$BASE/venv/bin/python" "$SCRIPT_DIR/verify_runtime_dependencies.py" "$SOURCE/backend/requirements.txt"
mkdir -p "$BASE/releases" "$BASE/deployment-state"
mkdir -m 0700 "$STATE"
printf '%s\n' "$OLD" > "$STATE/old-target"
snapshot
CHANGED=0
STAGE=""
cleanup_stage() {
    # Only this invocation's canonical staging directory; never follow symlinks.
    if [[ -n "$STAGE" && -d "$STAGE" && ! -L "$STAGE" ]]; then
        case "$STAGE" in "$BASE/releases/.staging-$TAG."*) rm -rf --one-file-system -- "$STAGE";; *) return 1;; esac
    fi
}
recover() {
    local rc=$?
    trap - ERR INT TERM
    if [[ "$CHANGED" == 1 ]]; then
        if ! restore_release; then
            printf "RECOVERY_FAILED\n" > "$STATE/status"
            echo "CRITICAL: recovery failed; retain $STATE for manual recovery" >&2
            exit "$rc"
        fi
    fi
    cleanup_stage || echo 'Staging cleanup failed; manual inspection required' >&2
    printf 'FAILED\n' > "$STATE/status"
    echo "Deployment failed ($rc); state retained at $STATE" >&2
    exit "$rc"
}
trap recover ERR
trap 'false' INT TERM
STAGE=$(mktemp -d "$BASE/releases/.staging-$TAG.XXXXXX")
rsync -a --exclude='.git' --exclude='.venv' --exclude='venv' --exclude='node_modules' --exclude='*.bak*' --exclude='*.log' --exclude='*.sqlite*' --exclude='.private' --exclude='.env*' --exclude='scratch' --exclude='__pycache__' --exclude='*.pyc' --exclude='*.pyo' "$SOURCE/" "$STAGE/"
[[ -z $(find -P "$STAGE" -type l -print -quit) ]] || die 'Source bundle symlinks are forbidden'
"$BASE/venv/bin/python" "$SCRIPT_DIR/verify_release_manifest.py" "$STAGE" "$TAG"
for file in MANIFEST.json backend/app/main.py backend/requirements.txt backend/scripts/run_biconnect_worker.py deploy/scripts/healthcheck.sh deploy/scripts/release_common.sh deploy/scripts/rollback.sh deploy/systemd/biconnect-backend.service deploy/systemd/biconnect-worker.service deploy/logrotate/biconnect; do
    [[ -f "$STAGE/$file" ]] || die "Missing artifact: $file"
done
cmp -s "$STAGE/backend/requirements.txt" "$OLD/backend/requirements.txt"
"$BASE/venv/bin/python" -m compileall -q "$STAGE/backend/app" "$STAGE/backend/scripts/run_biconnect_worker.py"
[[ -d "$BASE/shared/.private" && ! -L "$BASE/shared/.private" ]] || die 'Provision persistent shared/.private first'
[[ $(stat -c '%a' "$BASE/shared/.private") == 700 ]] || die 'shared/.private requires 0700'
[[ $(stat -c '%U:%G' "$BASE/shared/.private") == biconnect:biconnect ]] || die 'shared/.private requires biconnect:biconnect'
find "$BASE/shared/.private" -maxdepth 1 -name "*.sqlite*" -exec chown biconnect:biconnect {} + -exec chmod 0660 {} + 2>/dev/null || true
chown -R root:biconnect "$STAGE"
chmod -R go-w "$STAGE"
ln -s "$BASE/shared/.private" "$STAGE/.private"
ln -s "$BASE/shared/.private" "$STAGE/backend/.private"
chmod 0751 "$STAGE"
chmod 0750 "$STAGE/backend"
if [[ -d "$STAGE/admin-dashboard/dist" ]]; then
    chmod 0755 "$STAGE/admin-dashboard"
    chmod -R u+rwX,go=rX "$STAGE/admin-dashboard/dist"
fi
mv -Tn "$STAGE" "$TARGET"
[[ ! -d "$STAGE" ]] || die "Release target appeared during staging; refusing overwrite"
CHANGED=1
systemctl stop biconnect-worker biconnect-backend
atomic_link "$TARGET" "$BASE/current"
for unit in biconnect-backend biconnect-worker; do
    install_changed "$TARGET/deploy/systemd/$unit.service" "$ETC/systemd/system/$unit.service"
done
install_changed "$TARGET/deploy/logrotate/biconnect" "$ETC/logrotate.d/biconnect"
NGINX_CHANGED=0
for name in api admin; do
    [[ "$name" != admin || -d "$TARGET/admin-dashboard/dist" ]] || continue
    src="$TARGET/deploy/nginx/biconnect-$name.conf"
    [[ -f "$src" ]] || continue
    dst="$ETC/nginx/sites-available/biconnect-$name.conf"
    link="$ETC/nginx/sites-enabled/biconnect-$name.conf"
    if ! cmp -s "$src" "$dst"; then install_changed "$src" "$dst"; NGINX_CHANGED=1; fi
    if [[ ! -L "$link" || $(readlink "$link") != "$dst" ]]; then atomic_link "$dst" "$link"; NGINX_CHANGED=1; fi
done
if [[ "$NGINX_CHANGED" == 1 ]]; then nginx -t; systemctl reload nginx; fi
systemctl daemon-reload
systemctl start biconnect-backend
systemctl start biconnect-worker
timeout "${BICONNECT_DEPLOY_HEALTH_TIMEOUT:-60}" bash "$TARGET/deploy/scripts/healthcheck.sh"
atomic_link "$OLD" "$BASE/previous"
printf 'HEALTHY\n' > "$STATE/status"
trap - ERR INT TERM
echo "Release $TAG healthy; rollback with rollback.sh $TAG"
