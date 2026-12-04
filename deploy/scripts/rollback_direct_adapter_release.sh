#!/usr/bin/env bash
set -Eeuo pipefail

[[ $EUID -eq 0 ]] || { echo "Run as root after approved rollback." >&2; exit 1; }
[[ $# == 1 && "$1" =~ ^biconnect-direct-adapter-[0-9A-Za-z._-]+$ ]] || {
    echo "Usage: $0 biconnect-direct-adapter-<version>-node<major>" >&2
    exit 2
}

BASE=/opt/biconnect/direct-adapter
target="$BASE/releases/$1"
current="$BASE/current"
[[ -d "$target" && ! -L "$target" ]] || { echo "Rollback release is missing or unsafe." >&2; exit 1; }
[[ -L "$current" ]] || { echo "Current adapter release is not a symlink." >&2; exit 1; }
old=$(readlink -f "$current")
[[ "$old" == "$BASE/releases/"* ]] || { echo "Current symlink escapes release directory." >&2; exit 1; }
[[ "$target" != "$old" ]] || { echo "Requested release is already active." >&2; exit 1; }

was_active=false
if systemctl is-active --quiet biconnect-direct-adapter.service; then was_active=true; fi
if [[ "$was_active" == true ]]; then systemctl stop biconnect-direct-adapter.service; fi
ln -sfn "$old" "$BASE/.previous.new"
mv -Tf "$BASE/.previous.new" "$BASE/previous"
ln -s "$target" "$BASE/.current.new"
mv -Tf "$BASE/.current.new" "$current"
if [[ "$was_active" == true ]]; then
    systemctl start biconnect-direct-adapter.service
    curl --fail --silent --show-error --max-time 10 http://127.0.0.1:8788/health >/dev/null
fi

echo "Adapter release rolled back to $1. Persistent state and session data were not removed."
