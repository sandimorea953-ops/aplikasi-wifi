#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
source "$SCRIPT_DIR/release_common.sh"
lock_release
TAG=${1:?Usage: rollback.sh deployed_release_tag}
[[ "$TAG" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die 'Invalid release tag'
STATE="$BASE/deployment-state/$TAG"
[[ -f "$STATE/status" ]] || die 'Deployment snapshot missing'
STATUS=$(cat "$STATE/status")
CURRENT=$(readlink -f "$BASE/current")
OLD=$(cat "$STATE/old-target")
if [[ "$STATUS" == ROLLED_BACK && "$CURRENT" == "$OLD" ]]; then
    echo 'Rollback already complete'
    exit 0
fi
case "$STATUS" in
    HEALTHY) [[ "$CURRENT" == "$BASE/releases/$TAG" ]] || die 'Stale rollback: current differs';;
    ROLLBACK_FAILED|ROLLBACK_IN_PROGRESS|RECOVERY_FAILED)
        [[ "$CURRENT" == "$BASE/releases/$TAG" || "$CURRENT" == "$OLD" ]] || die 'Recovery target differs';;
    *) die 'No recoverable deployment snapshot';;
esac
printf 'ROLLBACK_IN_PROGRESS\n' > "$STATE/status"
if restore_release; then
    printf 'ROLLED_BACK\n' > "$STATE/status"
    echo 'Rollback restored original links/configuration; database untouched'
else
    printf 'ROLLBACK_FAILED\n' > "$STATE/status"
    echo 'CRITICAL: rollback failed; snapshot retained; retry the same tag after fixing the failure' >&2
    exit 2
fi
