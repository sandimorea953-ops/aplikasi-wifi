#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

usage() {
    echo "Usage: $0 [--activate] release.tar.gz"
    echo "Default installs verified files and reloads systemd but does not enable or start services."
}

activate=false
if [[ ${1:-} == --activate ]]; then activate=true; shift; fi
[[ $# == 1 ]] || { usage >&2; exit 2; }
[[ -f "$1" && ! -L "$1" ]] || { echo "Release archive must be a regular non-symlink file." >&2; exit 1; }
archive=$(readlink -f -- "$1")
checksum="$archive.sha256"
NODE_BIN=${BICONNECT_NODE_BIN:-/opt/biconnect/node-v24.21.0/bin/node}
BASE=/opt/biconnect/direct-adapter

[[ $EUID -eq 0 ]] || { echo "Run as root after approved installation." >&2; exit 1; }
[[ -f "$archive" && ! -L "$archive" && -f "$checksum" && ! -L "$checksum" ]] || {
    echo "Release archive or checksum sidecar is missing or unsafe." >&2
    exit 1
}
(cd -- "$(dirname -- "$archive")" && sha256sum --check --status "$(basename -- "$checksum")") || {
    echo "Release archive checksum verification failed." >&2
    exit 1
}
[[ -x "$NODE_BIN" && $("$NODE_BIN" --version) == v24.21.0 ]] || {
    echo "Expected the separately approved Node.js v24.21.0 runtime at $NODE_BIN." >&2
    exit 1
}
command -v flock >/dev/null || { echo "flock is required." >&2; exit 1; }

[[ -d /opt/biconnect && ! -L /opt/biconnect ]] || {
    echo "Existing /opt/biconnect release root is missing or unsafe." >&2
    exit 1
}
if [[ ! -e "$BASE" ]]; then install -d -o root -g root -m 0755 "$BASE"; fi
[[ -d "$BASE" && ! -L "$BASE" ]] || { echo "Adapter deployment root is unsafe." >&2; exit 1; }
stage=$(mktemp -d "$BASE/.staging.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
while IFS= read -r entry; do
    [[ "$entry" != /* && ! "$entry" =~ (^|/)\.\.(/|$) ]] || {
        echo "Unsafe release path." >&2
        exit 1
    }
done < <(tar -tzf "$archive")
if tar -tzf "$archive" | grep -Eq '(^/|(^|/)\.\.(/|$)|[[:cntrl:]])'; then
    echo "Release contains an unsafe archive path." >&2
    exit 1
fi
if tar -tvzf "$archive" | awk 'substr($0, 1, 1) != "d" && substr($0, 1, 1) != "-" { found = 1 } END { exit !found }'; then
    echo "Only regular files and directories are allowed in release archives." >&2
    exit 1
fi
if tar -tzf "$archive" | grep -Eq '(^|/)(\.private|session|creds\.json|[^/]+\.sqlite)(/|$)'; then
    echo "Release contains a credential/session/database path." >&2
    exit 1
fi
tar --extract --gzip --file "$archive" --directory "$stage" --no-same-owner --no-same-permissions
package="$stage/biconnect-direct-adapter"
[[ -f "$package/RELEASE-MANIFEST.json" && -f "$package/dist/index.js" && -f "$package/package-lock.json" ]] || {
    echo "Release payload is incomplete." >&2
    exit 1
}
"$NODE_BIN" -e '
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const root = process.argv[1];
const manifest = JSON.parse(fs.readFileSync(path.join(root, "RELEASE-MANIFEST.json"), "utf8"));
if (!manifest || manifest.format !== 1 || typeof manifest.files !== "object") throw new Error("Invalid release manifest");
for (const [relative, expected] of Object.entries(manifest.files)) {
  if (path.isAbsolute(relative) || relative.split(/[\\/]/).includes("..")) throw new Error("Unsafe manifest path");
  const file = path.join(root, relative);
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.isSymbolicLink()) throw new Error("Manifest entry is not a regular file");
  const actual = crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
  if (actual !== expected) throw new Error(`Release file integrity mismatch: ${relative}`);
}
const lockHash = crypto.createHash("sha256").update(fs.readFileSync(path.join(root, "package-lock.json"))).digest("hex");
if (lockHash !== manifest.package_lock_sha256) throw new Error("Package lock integrity mismatch");
' "$package"
for file in \
    deployment/systemd/biconnect-direct-adapter.service \
    deployment/systemd/biconnect-direct-adapter-healthcheck.service \
    deployment/systemd/biconnect-direct-adapter-healthcheck.timer \
    deployment/systemd/biconnect-direct-adapter-backup.service \
    deployment/scripts/assert_direct_adapter_safe_config.sh \
    deployment/scripts/healthcheck_direct_adapter.sh \
    deployment/scripts/backup_direct_adapter_session.sh \
    deployment/scripts/restore_direct_adapter_session.sh \
    deployment/scripts/rollback_direct_adapter_release.sh \
    deployment/scripts/install_direct_adapter_release.sh \
    deployment/vps.direct-adapter.env.example \
    deployment/vps.direct-adapter-backup.env.example; do
    [[ -f "$package/$file" ]] || { echo "Missing deployment payload: $file" >&2; exit 1; }
done
if find "$package" -type l -print -quit | grep -q .; then
    echo "Release symlinks are forbidden." >&2
    exit 1
fi

tag=$(sed -n 's/^[[:space:]]*"release":[[:space:]]*"\([^"]*\)",\{0,1\}$/\1/p' "$package/RELEASE-MANIFEST.json" | head -n 1)
[[ "$tag" =~ ^biconnect-direct-adapter-[0-9A-Za-z._-]+$ ]] || { echo "Invalid release tag." >&2; exit 1; }
release="$BASE/releases/$tag"
[[ ! -e "$release" && ! -L "$release" ]] || { echo "Release already installed; refusing overwrite." >&2; exit 1; }
for pair in \
    "biconnect-direct-adapter.service:deployment/systemd/biconnect-direct-adapter.service" \
    "biconnect-direct-adapter-healthcheck.service:deployment/systemd/biconnect-direct-adapter-healthcheck.service" \
    "biconnect-direct-adapter-healthcheck.timer:deployment/systemd/biconnect-direct-adapter-healthcheck.timer" \
    "biconnect-direct-adapter-backup.service:deployment/systemd/biconnect-direct-adapter-backup.service"; do
    unit=${pair%%:*}
    source=${pair#*:}
    target="/etc/systemd/system/$unit"
    if [[ -e "$target" ]] && ! cmp -s "$package/$source" "$target"; then
        echo "Existing systemd unit differs; refusing overwrite: $target" >&2
        exit 1
    fi
done

getent group biconnect-wa >/dev/null || groupadd --system biconnect-wa
if ! id biconnect-wa >/dev/null 2>&1; then
    useradd --system --gid biconnect-wa --home-dir /var/lib/biconnect-direct-adapter \
        --no-create-home --shell /usr/sbin/nologin biconnect-wa
fi
[[ $(id -gn biconnect-wa) == biconnect-wa ]] || { echo "Unexpected biconnect-wa primary group." >&2; exit 1; }
install -d -o root -g root -m 0755 "$BASE/releases" "$BASE"
if [[ ! -e /var/lib/biconnect-direct-adapter ]]; then
    install -d -o biconnect-wa -g biconnect-wa -m 0700 /var/lib/biconnect-direct-adapter
fi
[[ -d /var/lib/biconnect-direct-adapter && ! -L /var/lib/biconnect-direct-adapter ]] || {
    echo "Adapter state directory is unsafe." >&2
    exit 1
}
[[ $(stat -c '%U:%G %a' /var/lib/biconnect-direct-adapter) == 'biconnect-wa:biconnect-wa 700' ]] || {
    echo "Adapter state directory must be biconnect-wa:biconnect-wa mode 0700." >&2
    exit 1
}
if [[ ! -e /var/lib/biconnect-direct-adapter/instance.lock ]]; then
    install -o biconnect-wa -g biconnect-wa -m 0600 /dev/null /var/lib/biconnect-direct-adapter/instance.lock
fi
[[ -f /var/lib/biconnect-direct-adapter/instance.lock && ! -L /var/lib/biconnect-direct-adapter/instance.lock ]] || {
    echo "Adapter single-instance lock is unsafe." >&2
    exit 1
}
[[ $(stat -c '%U:%G %a' /var/lib/biconnect-direct-adapter/instance.lock) == 'biconnect-wa:biconnect-wa 600' ]] || {
    echo "Adapter instance lock must be biconnect-wa:biconnect-wa mode 0600."
    exit 1
}
if [[ ! -e /var/backups/biconnect ]]; then install -d -o root -g root -m 0700 /var/backups/biconnect; fi
[[ -d /var/backups/biconnect && ! -L /var/backups/biconnect ]] || {
    echo "Backup directory is unsafe."
    exit 1
}
[[ $(stat -c '%U:%G %a' /var/backups/biconnect) == 'root:root 700' ]] || {
    echo "Backup directory must remain root:root mode 0700."
    exit 1
}
install -d -o root -g root -m 0755 /etc/biconnect
install -d -o root -g root -m 0755 /usr/local/libexec
install -d -o root -g root -m 0755 "$release"
cp -a --no-preserve=ownership "$package/." "$release/"
chown -R root:root "$release"
chmod -R go-w "$release"
find "$release" -type d -exec chmod 0755 {} +
find "$release" -type f -exec chmod 0644 {} +

for pair in \
    "biconnect-direct-adapter.service:deployment/systemd/biconnect-direct-adapter.service" \
    "biconnect-direct-adapter-healthcheck.service:deployment/systemd/biconnect-direct-adapter-healthcheck.service" \
    "biconnect-direct-adapter-healthcheck.timer:deployment/systemd/biconnect-direct-adapter-healthcheck.timer" \
    "biconnect-direct-adapter-backup.service:deployment/systemd/biconnect-direct-adapter-backup.service"; do
    unit=${pair%%:*}
    source=${pair#*:}
    target="/etc/systemd/system/$unit"
    install -o root -g root -m 0644 "$release/$source" "$target"
done
install -o root -g root -m 0755 "$release/deployment/scripts/assert_direct_adapter_safe_config.sh" \
    /usr/local/libexec/biconnect-direct-adapter-safe-config
install -o root -g root -m 0755 "$release/deployment/scripts/healthcheck_direct_adapter.sh" \
    /usr/local/libexec/biconnect-direct-adapter-healthcheck
install -o root -g root -m 0755 "$release/deployment/scripts/backup_direct_adapter_session.sh" \
    /usr/local/libexec/biconnect-direct-adapter-session-backup
install -o root -g root -m 0755 "$release/deployment/scripts/restore_direct_adapter_session.sh" \
    /usr/local/libexec/biconnect-direct-adapter-session-restore
install -o root -g root -m 0755 "$release/deployment/scripts/rollback_direct_adapter_release.sh" \
    /usr/local/libexec/biconnect-direct-adapter-release-rollback

if [[ ! -e /etc/biconnect/direct-adapter.env ]]; then
    install -o root -g biconnect-wa -m 0640 \
        "$release/deployment/vps.direct-adapter.env.example" /etc/biconnect/direct-adapter.env
fi
if [[ ! -e /etc/biconnect/direct-adapter.stop ]]; then
    install -o root -g biconnect-wa -m 0640 /dev/null /etc/biconnect/direct-adapter.stop
fi
if [[ ! -e /etc/biconnect/direct-adapter-backup.env ]]; then
    install -o root -g root -m 0600 \
        "$release/deployment/vps.direct-adapter-backup.env.example" \
        /etc/biconnect/direct-adapter-backup.env
fi

current="$BASE/current"
if [[ -L "$current" ]]; then
    previous=$(readlink -f "$current")
    [[ "$previous" == "$BASE/releases/"* ]] || { echo "Current symlink escapes release directory." >&2; exit 1; }
    ln -sfn "$previous" "$BASE/.previous.new"
    mv -Tf "$BASE/.previous.new" "$BASE/previous"
elif [[ -e "$current" ]]; then
    echo "Current path exists and is not a symlink; refusing replacement." >&2
    exit 1
fi
ln -s "$release" "$BASE/.current.new"
mv -Tf "$BASE/.current.new" "$current"
systemctl daemon-reload

if [[ "$activate" == true ]]; then
    if grep -q 'REPLACE_WITH' /etc/biconnect/direct-adapter.env; then
        echo "Configure strong credentials before activating; service remains stopped." >&2
        exit 1
    fi
    systemctl enable --now biconnect-direct-adapter.service
    systemctl enable --now biconnect-direct-adapter-healthcheck.timer
fi

echo "Installed $tag. Active services were not started unless --activate was explicitly supplied."
