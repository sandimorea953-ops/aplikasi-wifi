#!/usr/bin/env bash
# ==============================================================================
# BiConnect Ubuntu 24.04 LTS VPS Idempotent Bootstrap Script
# Target: Biznet Gio NEO Lite (2 vCPU, 4 GB RAM, 60 GB SSD)
# Run as root ONLY after VPS provisioning & operator SSH authorization.
# ==============================================================================
set -euo pipefail

APP_USER="biconnect"
BASE_DIR="/opt/biconnect"
DATA_DIR="/var/lib/biconnect"
ETC_DIR="/etc/biconnect"
LOG_DIR="/var/log/biconnect"
BACKUP_DIR="/var/backups/biconnect"

echo "[1/7] Installing system prerequisites..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq \
    python3 \
    python3-venv \
    python3-pip \
    rsync \
    sqlite3 \
    nginx \
    logrotate \
    ufw \
    fail2ban \
    curl \
    ca-certificates \
    gnupg

echo "[2/7] Creating dedicated least-privilege application user '${APP_USER}'..."
if ! id -u "${APP_USER}" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "${BASE_DIR}" --shell /usr/sbin/nologin "${APP_USER}"
fi

echo "[3/7] Creating directory hierarchy and strict permissions..."
mkdir -p "${BASE_DIR}/releases" "${DATA_DIR}" "${ETC_DIR}" "${LOG_DIR}" "${BACKUP_DIR}"
chown -R "${APP_USER}:${APP_USER}" "${BASE_DIR}" "${DATA_DIR}" "${LOG_DIR}"
chmod 0750 "${DATA_DIR}" "${LOG_DIR}"
# Allow traverse-only for nginx (www-data) to reach admin-dashboard/dist without listing /opt/biconnect
chmod 0751 "${BASE_DIR}" "${BASE_DIR}/releases"
chown root:root "${ETC_DIR}" "${BACKUP_DIR}"
chmod 0700 "${ETC_DIR}" "${BACKUP_DIR}"

echo "[4/7] Creating isolated Python virtual environment..."
if [ ! -d "${BASE_DIR}/venv" ]; then
    python3 -m venv "${BASE_DIR}/venv"
    chown -R "${APP_USER}:${APP_USER}" "${BASE_DIR}/venv"
fi

echo "[5/7] Configuring UFW firewall (Inbound deny all except SSH; web traffic enters via Cloudflare Tunnel)..."
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
# Disable direct port 8792/8793 exposure; services bind to 127.0.0.1 only
ufw --force enable

echo "[6/7] Applying hardened SSH drop-in (Ed25519 key auth only, no password auth)..."
mkdir -p /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/99-biconnect-hardening.conf <<'EOF'
PasswordAuthentication no
PermitRootLogin prohibit-password
PubkeyAuthentication yes
X11Forwarding no
MaxAuthTries 3
EOF
sshd -t && systemctl reload ssh || true

echo "[7/7] Enabling Fail2ban SSH protection..."
systemctl enable --now fail2ban

echo "=================================================================="
echo "VPS Bootstrap Complete."
echo "Next manual steps:"
echo "  1. Create root-owned /etc/biconnect/biconnect.env (chmod 0600)."
echo "  2. Install cloudflared and configure Named Tunnel (/etc/cloudflared/config.yml)."
echo "  3. Deploy release tarball with deploy/scripts/deploy_release.sh."
echo "=================================================================="
