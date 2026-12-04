#!/usr/bin/env bash
# Isolated command-stub integration tests, no services or host configuration touched.
set -euo pipefail
umask 022
SCRIPTS=$(cd "$(dirname "$0")" && pwd)
ROOT=$(mktemp -d)
trap 'rm -rf -- "$ROOT"' EXIT
export BICONNECT_DEPLOY_BASE="$ROOT/base" BICONNECT_DEPLOY_ETC="$ROOT/etc"
export BASE="$BICONNECT_DEPLOY_BASE" ETC="$BICONNECT_DEPLOY_ETC" LOG="$ROOT/commands"
mkdir -p "$ROOT/bin" "$BASE/releases/old/backend" "$BASE/releases/old/deploy/scripts" "$BASE/venv/bin" "$BASE/shared/.private" "$ETC"/{biconnect,systemd/system,logrotate.d,nginx/sites-available,nginx/sites-enabled}
chmod 0755 "$ROOT" "$BASE" "$BASE/releases"
export PATH="$ROOT/bin:$PATH"
# Ownership, rsync and service manager are simulated; Linux flock is real.
cat > "$ROOT/bin/chown" <<'STUB'
#!/bin/bash
[[ "${FAIL_AT:-}" != permission ]] || exit 13
STUB
cat > "$ROOT/bin/install" <<'STUB'
#!/bin/bash
if [[ "${FAIL_AT:-}" == install && ! -f "$BASE/failed-once" ]]; then touch "$BASE/failed-once"; exit 13; fi
exec /usr/bin/install "$@"
STUB
cat > "$ROOT/bin/mv" <<'STUB'
#!/bin/bash
if [[ "${FAIL_AT:-}" == activation && "${@: -1}" == "$BASE/current" && ! -f "$BASE/failed-once" ]]; then touch "$BASE/failed-once"; exit 13; fi
exec /usr/bin/mv "$@"
STUB
cat > "$ROOT/bin/stat" <<'STUB'
#!/bin/bash
if [[ "${@: -1}" == "$BASE/shared/.private" && "$2" == '%a' ]]; then echo 700; elif [[ "$2" == '%U:%G' ]]; then echo biconnect:biconnect; else /usr/bin/stat "$@"; fi
STUB
cat > "$ROOT/bin/rsync" <<'STUB'
#!/bin/bash
[[ "${FAIL_AT:-}" != rsync ]] || exit 7
[[ " $* " == *"--exclude=__pycache__"* && " $* " == *"--exclude=*.pyc"* && " $* " == *"--exclude=*.pyo"* ]] || exit 15
args=("$@")
source="${args[${#args[@]}-2]}"
destination="${args[${#args[@]}-1]}"
cp -R "${source}." "$destination"
find "$destination" -type d -name '__pycache__' -prune -exec rm -rf -- {} +
find "$destination" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete
STUB
cat > "$ROOT/bin/systemctl" <<'STUB'
#!/bin/bash
echo "$*" >> "$LOG"
failure="${FAIL_AT:-}"
if [[ "$1" == start && "$failure" == start-backend && " $* " == *" biconnect-backend "* ]]; then failure=start; fi
if [[ "$1" == start && "$failure" == start-worker && " $* " == *" biconnect-worker "* ]]; then failure=start; fi
if [[ "$failure" == "$1" && ! -f "$BASE/failed-once" ]]; then touch "$BASE/failed-once"; exit 8; fi
STUB
cat > "$ROOT/bin/nginx" <<'STUB'
#!/bin/bash
echo "nginx $*" >> "$LOG"
if [[ "${FAIL_AT:-}" == nginx && ! -f "$BASE/failed-once" ]]; then touch "$BASE/failed-once"; exit 9; fi
STUB
cat > "$BASE/venv/bin/python" <<'STUB'
#!/bin/bash
echo "python $*" >> "$LOG"
[[ "${FAIL_AT:-}" != dependency ]] || exit 11
[[ "${FAIL_AT:-}" != compile || "$*" != *compileall* ]] || exit 12
[[ "${FAIL_AT:-}" != manifest || "$*" != *verify_release_manifest.py* ]] || exit 14
STUB
chmod +x "$ROOT/bin/"* "$BASE/venv/bin/python"
printf 'pinned==1\n' > "$BASE/releases/old/backend/requirements.txt"
printf '#!/bin/bash\nexit 0\n' > "$BASE/releases/old/deploy/scripts/healthcheck.sh"
printf 'BICONNECT_STOP_SALE_ENABLED=true\nBICONNECT_API_CO_ID_MODE=MOCK\nBICONNECT_RUIJIE_MODE=mock\n' > "$ETC/biconnect/biconnect.env"
ln -s "$BASE/releases/old" "$BASE/current"
mkdir "$BASE/releases/older"
printf 'preserve\n' > "$BASE/releases/older/sentinel"
ln -s "$BASE/releases/older" "$BASE/previous"
SOURCE="$ROOT/source"
mkdir -p "$SOURCE/backend/"{app,scripts} "$SOURCE/deploy/"{scripts,systemd,logrotate,nginx}
cp "$BASE/releases/old/backend/requirements.txt" "$SOURCE/backend/requirements.txt"
touch "$SOURCE/backend/scripts/run_biconnect_worker.py" "$SOURCE/backend/app/main.py"
mkdir -p "$SOURCE/backend/app/__pycache__"
printf 'synthetic bytecode\n' > "$SOURCE/backend/app/__pycache__/main.cpython-312.pyc"
printf 'synthetic bytecode\n' > "$SOURCE/backend/app/ignored.cpython-312.pyc"
printf '{}\n' > "$SOURCE/MANIFEST.json"
cp "$SCRIPTS/rollback.sh" "$SCRIPTS/release_common.sh" "$SOURCE/deploy/scripts/"
cp "$BASE/releases/old/deploy/scripts/healthcheck.sh" "$SOURCE/deploy/scripts/healthcheck.sh"
for unit in biconnect-backend biconnect-worker; do
 echo new > "$SOURCE/deploy/systemd/$unit.service"
 echo original > "$ETC/systemd/system/$unit.service"
done
echo policy > "$SOURCE/deploy/logrotate/biconnect"
echo api > "$SOURCE/deploy/nginx/biconnect-api.conf"
cp "$SOURCE/deploy/nginx/biconnect-api.conf" "$ETC/nginx/sites-available/biconnect-api.conf"
ln -s "$ETC/nginx/sites-available/biconnect-api.conf" "$ETC/nginx/sites-enabled/biconnect-api.conf"
# A managed config symlink must be replaced, never followed to its outside target.
echo original > "$ROOT/outside-sentinel"
rm "$ETC/systemd/system/biconnect-backend.service"
ln -s "$ROOT/outside-sentinel" "$ETC/systemd/system/biconnect-backend.service"
# Baseline copies include all configuration files, metadata and symbolic links.
cp -a "$ETC" "$ROOT/original-etc"
cp -a "$BASE/releases/old" "$ROOT/original-old"
pass=0
check() { "$@"; pass=$((pass+1)); }
expect_fail() { if "$@"; then echo 'Expected failure' >&2; exit 1; fi; }
check expect_fail bash "$SCRIPTS/deploy_release.sh" ../bad "$SOURCE"
chmod 0777 "$BASE/releases"
check expect_fail bash "$SCRIPTS/deploy_release.sh" unsafe-mode "$SOURCE"
chmod 0755 "$BASE/releases"
rm "$BASE/.deployment.lock"
ln -s "$ROOT/outside-sentinel" "$BASE/.deployment.lock"
check expect_fail bash "$SCRIPTS/deploy_release.sh" unsafe-lock "$SOURCE"
rm "$BASE/.deployment.lock"
mv "$ETC/logrotate.d" "$ROOT/logrotate-original"
ln -s "$ROOT/logrotate-original" "$ETC/logrotate.d"
check expect_fail bash "$SCRIPTS/deploy_release.sh" unsafe-parent "$SOURCE"
rm "$ETC/logrotate.d"
mv "$ROOT/logrotate-original" "$ETC/logrotate.d"
# Real advisory lock must reject another deployment before it can stage anything.
lock_rejects() (
 exec 8>"$BASE/.deployment.lock"
 flock -n 8
 expect_fail bash "$SCRIPTS/deploy_release.sh" locked "$SOURCE"
)
check lock_rejects
check test ! -e "$BASE/deployment-state/locked"
mv "$ETC/biconnect/biconnect.env" "$ROOT/saved.env"
check expect_fail bash "$SCRIPTS/deploy_release.sh" missing-env "$SOURCE"
mv "$ROOT/saved.env" "$ETC/biconnect/biconnect.env"
check test ! -e "$BASE/deployment-state/missing-env"
echo different > "$SOURCE/backend/requirements.txt"
check expect_fail bash "$SCRIPTS/deploy_release.sh" deps "$SOURCE"
cp "$BASE/releases/old/backend/requirements.txt" "$SOURCE/backend/requirements.txt"
for point in dependency rsync manifest artifact compile source-symlink permission stop activation install start-backend start-worker daemon-reload nginx reload health health-timeout; do
 rm -f "$BASE/failed-once"
 export FAIL_AT="$point"
 if [[ "$point" == source-symlink ]]; then ln -s /does-not-exist "$SOURCE/backend/app/escape.py"; fi
 if [[ "$point" == health-timeout ]]; then
   export BICONNECT_DEPLOY_HEALTH_TIMEOUT=1
   printf '#!/bin/bash\nsleep 3\n' > "$SOURCE/deploy/scripts/healthcheck.sh"
 fi
 if [[ "$point" == artifact ]]; then mv "$SOURCE/backend/scripts/run_biconnect_worker.py" "$ROOT/saved-worker.py"; fi
 if [[ "$point" == nginx || "$point" == reload ]]; then echo changed > "$SOURCE/deploy/nginx/biconnect-api.conf"; fi
 if [[ "$point" == health ]]; then printf '#!/bin/bash\nexit 6\n' > "$SOURCE/deploy/scripts/healthcheck.sh"; fi
 check expect_fail bash "$SCRIPTS/deploy_release.sh" "fail-$point" "$SOURCE"
 if [[ "$point" == artifact ]]; then mv "$ROOT/saved-worker.py" "$SOURCE/backend/scripts/run_biconnect_worker.py"; fi
 if [[ "$point" == source-symlink ]]; then rm "$SOURCE/backend/app/escape.py"; fi
 unset BICONNECT_DEPLOY_HEALTH_TIMEOUT
 if [[ "$point" == dependency ]]; then
   check test ! -e "$BASE/deployment-state/fail-$point"
 else
   check test "$(cat "$BASE/deployment-state/fail-$point/status")" = FAILED
 fi
 check test -z "$(find "$BASE/releases" -maxdepth 1 -name '.staging-*' -print -quit)"
 check test -z "$(find "$ETC" -name '.config.*' -o -name '.restore.*' -o -name '.link.*')"
 check test "$(cat "$BASE/releases/older/sentinel")" = preserve
 check test "$(cat "$ROOT/outside-sentinel")" = original
 check diff -r --no-dereference "$ROOT/original-etc" "$ETC"
 check diff -r --no-dereference "$ROOT/original-old" "$BASE/releases/old"
 check test "$(readlink "$BASE/current")" = "$BASE/releases/old"
 check test "$(cat "$ETC/systemd/system/biconnect-backend.service")" = original
 check test ! -e "$ETC/logrotate.d/biconnect"
 check test "$(readlink "$BASE/previous")" = "$BASE/releases/older"
done
unset FAIL_AT
cp "$BASE/releases/old/deploy/scripts/healthcheck.sh" "$SOURCE/deploy/scripts/healthcheck.sh"
cp "$ETC/nginx/sites-available/biconnect-api.conf" "$SOURCE/deploy/nginx/biconnect-api.conf"
: > "$LOG"
check bash "$SCRIPTS/deploy_release.sh" good "$SOURCE"
check test "$(readlink "$BASE/current")" = "$BASE/releases/good"
check test "$(readlink "$BASE/previous")" = "$BASE/releases/old"
check expect_fail grep -q 'reload nginx' "$LOG"
check expect_fail grep -q 'pip install' "$LOG"
check expect_fail bash "$SCRIPTS/deploy_release.sh" good "$SOURCE"
check test "$(cat "$BASE/releases/good/backend/requirements.txt")" = pinned==1
check test -z "$(find "$BASE/releases/good" \( -type d -name '__pycache__' -o -type f \( -name '*.pyc' -o -name '*.pyo' \) \) -print -quit)"
check diff -r --no-dereference "$ROOT/original-old" "$BASE/releases/old"
# Failure during manual rollback must remain retryable even after current moved back.
rm -f "$BASE/failed-once"
export FAIL_AT=start-worker
check expect_fail bash "$SCRIPTS/rollback.sh" good
check test "$(cat "$BASE/deployment-state/good/status")" = ROLLBACK_FAILED
unset FAIL_AT
check bash "$SCRIPTS/rollback.sh" good
check test "$(readlink "$BASE/current")" = "$BASE/releases/old"
check test "$(cat "$ETC/systemd/system/biconnect-worker.service")" = original
check test "$(readlink "$BASE/previous")" = "$BASE/releases/older"
check bash "$SCRIPTS/rollback.sh" good
check test "$(cat "$ROOT/outside-sentinel")" = original
check diff -r --no-dereference "$ROOT/original-etc" "$ETC"
check diff -r --no-dereference "$ROOT/original-old" "$BASE/releases/old"
echo "PASS=$pass FAIL=0 SKIP=0 (command-stub checks; real Linux flock/symlinks; systemd/nginx/ownership simulated)"
