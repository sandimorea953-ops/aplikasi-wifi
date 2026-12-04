#!/usr/bin/env bash
# Offline systemd verification inside a disposable filesystem root. Never starts units.
set -euo pipefail
SCRIPTS=$(cd "$(dirname "$0")" && pwd)
ROOT=$(mktemp -d /tmp/biconnect-systemd.XXXXXX)
trap 'case "$ROOT" in /tmp/biconnect-systemd.*) rm -rf --one-file-system -- "$ROOT";; esac' EXIT
mkdir -p "$ROOT/etc/systemd/system" "$ROOT/opt/biconnect/venv/bin" "$ROOT/etc/biconnect"
cp "$SCRIPTS/../systemd/biconnect-backend.service" "$SCRIPTS/../systemd/biconnect-worker.service" "$ROOT/etc/systemd/system/"
chmod 0644 "$ROOT/etc/systemd/system/"*.service
for target in sysinit basic shutdown network-online; do printf '[Unit]\nDescription=Offline fixture\n' > "$ROOT/etc/systemd/system/$target.target"; done
for binary in python uvicorn; do printf '#!/bin/sh\nexit 0\n' > "$ROOT/opt/biconnect/venv/bin/$binary"; chmod 0755 "$ROOT/opt/biconnect/venv/bin/$binary"; done
printf 'biconnect:x:10001:10001:Fixture:/nonexistent:/usr/sbin/nologin\n' > "$ROOT/etc/passwd"
printf 'biconnect:x:10001:\n' > "$ROOT/etc/group"
systemd-analyze --root="$ROOT" --man=no --generators=no verify /etc/systemd/system/biconnect-backend.service /etc/systemd/system/biconnect-worker.service
echo 'SYSTEMD_OFFLINE_VERIFY PASS=2 FAIL=0 ERROR=0 SKIP=0 (syntax/dependencies only; services not started)'
