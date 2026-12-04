#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

SERVICE=${BICONNECT_DIRECT_ADAPTER_SERVICE:-biconnect-direct-adapter.service}
SESSION_DIR=${BICONNECT_DIRECT_ADAPTER_SESSION_PATH:-/var/lib/biconnect-direct-adapter/session}
BACKUP_DIR=${BICONNECT_DIRECT_ADAPTER_BACKUP_DIR:-/var/backups/biconnect/direct-adapter}
RECIPIENT=${BICONNECT_SESSION_BACKUP_AGE_RECIPIENT:-}

[[ $EUID -eq 0 ]] || { echo "Run as root to preserve session ownership." >&2; exit 1; }
[[ -n "$RECIPIENT" ]] || { echo "BICONNECT_SESSION_BACKUP_AGE_RECIPIENT is required." >&2; exit 1; }
command -v age >/dev/null || { echo "age is required; install and verify it before use." >&2; exit 1; }
systemctl is-active --quiet "$SERVICE" && {
    echo "Refusing backup while $SERVICE is active; stop it through the approved maintenance procedure first." >&2
    exit 1
}
LOCK_FILE=/var/lib/biconnect-direct-adapter/instance.lock
if [[ ! -e "$LOCK_FILE" ]]; then install -o biconnect-wa -g biconnect-wa -m 0600 /dev/null "$LOCK_FILE"; fi
[[ -f "$LOCK_FILE" && ! -L "$LOCK_FILE" ]] || { echo "Adapter instance lock is unsafe." >&2; exit 1; }
exec 9<>"$LOCK_FILE"
flock --nonblock 9 || { echo "Another adapter process holds the session lock." >&2; exit 1; }
[[ -d "$SESSION_DIR" && ! -L "$SESSION_DIR" ]] || { echo "Session directory missing or is a symlink." >&2; exit 1; }
[[ $(stat -c '%U:%G %a' "$SESSION_DIR") == 'biconnect-wa:biconnect-wa 700' ]] || {
    echo "Session directory must be biconnect-wa:biconnect-wa mode 0700." >&2
    exit 1
}
[[ -f "$SESSION_DIR/creds.json" && ! -L "$SESSION_DIR/creds.json" ]] || {
    echo "A regular creds.json is required; refusing to create an empty or ambiguous backup."
    exit 1
}
[[ $(stat -c '%U:%G %a' "$SESSION_DIR/creds.json") == 'biconnect-wa:biconnect-wa 600' ]] || {
    echo "creds.json must be biconnect-wa:biconnect-wa mode 0600." >&2
    exit 1
}
if find "$SESSION_DIR" -xdev \( -type l -o -type s -o -type p -o -type b -o -type c \) -print -quit | grep -q .; then
    echo "Session contains links or special files; refusing backup." >&2
    exit 1
fi
if find "$SESSION_DIR" -xdev \( ! -user biconnect-wa -o ! -group biconnect-wa \) -print -quit | grep -q .; then
    echo "Session files have unexpected ownership; refusing backup." >&2
    exit 1
fi
if find "$SESSION_DIR" -xdev -type d ! -perm 0700 -print -quit | grep -q . ||
    find "$SESSION_DIR" -xdev -type f ! -perm 0600 -print -quit | grep -q .; then
    echo "Session file permissions must be directories 0700 and regular files 0600." >&2
    exit 1
fi

install -d -o root -g root -m 0700 "$BACKUP_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
archive="$BACKUP_DIR/baileys-session-$stamp.tar.gz.age"
[[ ! -e "$archive" && ! -e "$archive.sha256" ]] || {
    echo "Backup path already exists; refusing to overwrite." >&2
    exit 1
}
tmp=$(mktemp "$BACKUP_DIR/.session-backup.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT

tar -C "$SESSION_DIR" --one-file-system --sort=name --mtime='UTC 1970-01-01' \
    --owner=0 --group=0 --numeric-owner -czf - . |
    age --recipient "$RECIPIENT" >"$tmp"
chmod 0600 "$tmp"
ln -- "$tmp" "$archive"
rm -- "$tmp"
trap - EXIT
sha256sum "$archive" >"$archive.sha256"
chmod 0600 "$archive.sha256"
echo "Encrypted session backup created: $archive"
