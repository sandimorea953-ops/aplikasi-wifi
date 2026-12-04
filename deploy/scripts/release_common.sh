#!/usr/bin/env bash
BASE=${BICONNECT_DEPLOY_BASE:-/opt/biconnect}
ETC=${BICONNECT_DEPLOY_ETC:-/etc}
die() { echo "ERROR: $*" >&2; return 1; }
lock_release() {
    [[ "$BASE" == /* && "$ETC" == /* ]] || die 'Deployment roots must be absolute'
    [[ $(readlink -f -- "$BASE") == "$BASE" ]] || die 'Base must be canonical'
    for directory in "$BASE" "$BASE/releases" "$BASE/deployment-state"; do
        if [[ -d "$directory" ]]; then
            [[ $(stat -c '%u' "$directory") == "$EUID" ]] || die "Deployment control directory must belong to the deployer: $directory"
            mode=$(stat -c '%a' "$directory")
            (( (8#$mode & 0022) == 0 )) || die "Deployment control directory must not be group/world writable: $directory"
        fi
    done
    [[ ! -L "$BASE/.deployment.lock" ]] || die 'Lock file must not be a symlink'
    for directory in "$BASE/releases" "$BASE/deployment-state"; do
        [[ ! -L "$directory" ]] || die "Managed directory must not be a symlink: $directory"
    done
    exec 9>"$BASE/.deployment.lock"
    flock -n 9 || die 'Deployment/rollback already running'
    PATHS=("$BASE/current" "$BASE/previous"
        "$ETC/systemd/system/biconnect-backend.service"
        "$ETC/systemd/system/biconnect-worker.service"
        "$ETC/logrotate.d/biconnect"
        "$ETC/nginx/sites-available/biconnect-api.conf"
        "$ETC/nginx/sites-available/biconnect-admin.conf"
        "$ETC/nginx/sites-enabled/biconnect-api.conf"
        "$ETC/nginx/sites-enabled/biconnect-admin.conf")
    for path in "${PATHS[@]}"; do
        [[ $(readlink -f -- "$(dirname -- "$path")") == "$(dirname -- "$path")" ]] || die "Managed parent must be an existing canonical directory: $path"
        [[ ! -d "$path" || -L "$path" ]] || die "Managed path is directory: $path"
    done
}
atomic_link() {
    local tmp
    tmp=$(mktemp -d "$(dirname -- "$2")/.link.XXXXXX") || return 1
    if ! ln -s -- "$1" "$tmp/link" || ! mv -Tf -- "$tmp/link" "$2"; then
        rm -f -- "$tmp/link"
        rmdir -- "$tmp"
        return 1
    fi
    rmdir -- "$tmp"
}
install_changed() {
    cmp -s "$1" "$2" && [[ ! -L "$2" ]] && return 0
    local tmp
    tmp=$(mktemp "$(dirname -- "$2")/.config.XXXXXX") || return 1
    if ! install -m 0644 "$1" "$tmp" || ! mv -Tf -- "$tmp" "$2"; then
        rm -f -- "$tmp"
        return 1
    fi
}
snapshot() {
    mkdir "$STATE/files"
    for i in "${!PATHS[@]}"; do
        if [[ -e "${PATHS[$i]}" || -L "${PATHS[$i]}" ]]; then
            cp -a -- "${PATHS[$i]}" "$STATE/files/$i"
        fi
    done
}
restore_release() (
    local i path changed=0 old
    old=$(cat "$STATE/old-target") || exit 1
    [[ -d "$old" && "$old" == "$BASE/releases/"* ]] || exit 1
    systemctl stop biconnect-worker biconnect-backend || exit 1
    for i in "${!PATHS[@]}"; do
        path=${PATHS[$i]}
        if [[ "$path" == "$ETC/nginx/"* ]]; then
            if [[ -L "$path" || -L "$STATE/files/$i" ]]; then
                [[ -L "$path" && -L "$STATE/files/$i" && $(readlink "$path") == $(readlink "$STATE/files/$i") ]] || changed=1
            elif [[ -e "$path" || -e "$STATE/files/$i" ]]; then
                cmp -s "$path" "$STATE/files/$i" || changed=1
            fi
        fi
        if [[ -e "$STATE/files/$i" || -L "$STATE/files/$i" ]]; then
            if [[ -L "$STATE/files/$i" ]]; then
                atomic_link "$(readlink "$STATE/files/$i")" "$path" || exit 1
            else
                tmp=$(mktemp "$(dirname -- "$path")/.restore.XXXXXX") || exit 1
                cp -a -- "$STATE/files/$i" "$tmp" || { rm -f -- "$tmp"; exit 1; }
                mv -Tf -- "$tmp" "$path" || { rm -f -- "$tmp"; exit 1; }
            fi
        else
            rm -f -- "$path" || exit 1
        fi
    done
    systemctl daemon-reload || exit 1
    if [[ "$changed" == 1 ]]; then nginx -t && systemctl reload nginx || exit 1; fi
    systemctl start biconnect-backend biconnect-worker || exit 1
    timeout "${BICONNECT_DEPLOY_HEALTH_TIMEOUT:-60}" bash "$old/deploy/scripts/healthcheck.sh" || exit 1
)
