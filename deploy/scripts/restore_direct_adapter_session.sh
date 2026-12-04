#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

SERVICE=${BICONNECT_DIRECT_ADAPTER_SERVICE:-biconnect-direct-adapter.service}
SESSION_DIR=${BICONNECT_DIRECT_ADAPTER_SESSION_PATH:-/var/lib/biconnect-direct-adapter/session}
IDENTITY=${BICONNECT_SESSION_BACKUP_AGE_IDENTITY:-/etc/biconnect/session-backup.agekey}
BACKUP=${1:?Usage: restore_direct_adapter_session.sh encrypted-backup.tar.gz.age}

[[ $EUID -eq 0 ]] || { echo "Run as root to preserve session ownership." >&2; exit 1; }
command -v age >/dev/null || { echo "age is required; install and verify it before use." >&2; exit 1; }
command -v sha256sum >/dev/null || { echo "sha256sum is required." >&2; exit 1; }
systemctl is-active --quiet "$SERVICE" && {
    echo "Refusing restore while $SERVICE is active." >&2
    exit 1
}
LOCK_FILE=/var/lib/biconnect-direct-adapter/instance.lock
if [[ ! -e "$LOCK_FILE" ]]; then install -o biconnect-wa -g biconnect-wa -m 0600 /dev/null "$LOCK_FILE"; fi
[[ -f "$LOCK_FILE" && ! -L "$LOCK_FILE" ]] || { echo "Adapter instance lock is unsafe." >&2; exit 1; }
exec 9<>"$LOCK_FILE"
flock --nonblock 9 || { echo "Another adapter process holds the session lock." >&2; exit 1; }
[[ -f "$BACKUP" && ! -L "$BACKUP" ]] || { echo "Backup must be a regular file, not a symlink." >&2; exit 1; }
[[ -f "$BACKUP.sha256" && ! -L "$BACKUP.sha256" ]] || { echo "Backup checksum sidecar is missing." >&2; exit 1; }
[[ -f "$IDENTITY" && ! -L "$IDENTITY" ]] || { echo "Age identity is missing or is a symlink." >&2; exit 1; }
[[ $(stat -c '%a' "$IDENTITY") == 600 && $(stat -c '%U:%G' "$IDENTITY") == root:root ]] || {
    echo "Age identity must be root:root mode 0600." >&2
    exit 1
}
(cd -- "$(dirname -- "$BACKUP")" && sha256sum --check --status "$(basename -- "$BACKUP").sha256") || {
    echo "Backup checksum verification failed." >&2
    exit 1
}

parent=$(dirname -- "$SESSION_DIR")
[[ -d "$parent" && ! -L "$parent" ]] || { echo "Session parent directory must already exist and must not be a symlink." >&2; exit 1; }
[[ $(stat -c '%U:%G %a' "$parent") == 'biconnect-wa:biconnect-wa 700' ]] || {
    echo "Session parent must be biconnect-wa:biconnect-wa mode 0700." >&2
    exit 1
}
[[ ! -e "$SESSION_DIR" || ( -d "$SESSION_DIR" && ! -L "$SESSION_DIR" && -z $(find "$SESSION_DIR" -mindepth 1 -maxdepth 1 -print -quit) ) ]] || {
    echo "Destination must be absent or an empty real directory; no existing session will be overwritten." >&2
    exit 1
}

tmp=$(mktemp -d "$parent/.biconnect-session-restore.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
age --decrypt --identity "$IDENTITY" --output "$tmp/session.tar.gz" "$BACKUP"

while IFS= read -r entry; do
    [[ "$entry" != /* && ! "$entry" =~ (^|/)\.\.(/|$) ]] || {
        echo "Unsafe path in decrypted session archive." >&2
        exit 1
    }
done < <(tar -tzf "$tmp/session.tar.gz")
if tar -tvzf "$tmp/session.tar.gz" | awk 'substr($0, 1, 1) != "d" && substr($0, 1, 1) != "-" { found = 1 } END { exit !found }'; then
    echo "Only regular files and directories are allowed in a restored session archive." >&2
    exit 1
fi

mkdir -m 0700 "$tmp/session"
tar --extract --gzip --file "$tmp/session.tar.gz" --directory "$tmp/session" \
    --no-same-owner --no-same-permissions
[[ -f "$tmp/session/creds.json" && ! -L "$tmp/session/creds.json" ]] || {
    echo "Decrypted archive does not contain a regular creds.json; refusing restore." >&2
    exit 1
}
if find "$tmp/session" -type l -print -quit | grep -q .; then
    echo "Symlinks are not allowed in a restored session." >&2
    exit 1
fi

chown -R biconnect-wa:biconnect-wa "$tmp/session"
find "$tmp/session" -type d -exec chmod 0700 {} +
find "$tmp/session" -type f -exec chmod 0600 {} +
if [[ -d "$SESSION_DIR" ]]; then rmdir -- "$SESSION_DIR"; fi
mv -- "$tmp/session" "$SESSION_DIR"
chown biconnect-wa:biconnect-wa "$SESSION_DIR"
chmod 0700 "$SESSION_DIR"
echo "Session restored to an empty destination. Verify ownership and configuration before starting the service."
