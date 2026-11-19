"""BiConnect M16.2 — Atomic Safe Deployment to Production VPS.

Release Tag: v2026.11.19-m16.2-20261119T105801Z-dd50333a47
Target: biconnectadmin@139.190.99.196
Expected SHA-256: 1c1fc9ee06981b96741ab79f6a31fec57528462760b362cd5064037e090019c6
"""
import subprocess
import sys
import time

VPS = "biconnectadmin@139.190.99.196"
TAG = "v2026.11.19-m16.2-20261119T105801Z-dd50333a47"
LOCAL_ARCHIVE = f"backend/test-output/releases/{TAG}/{TAG}.tar.gz"
EXPECTED_SHA = "1c1fc9ee06981b96741ab79f6a31fec57528462760b362cd5064037e090019c6"


def run_ssh(cmd, sudo=False):
    full_cmd = f"sudo {cmd}" if sudo else cmd
    print(f">> SSH: {full_cmd}")
    res = subprocess.run(["ssh", VPS, full_cmd], capture_output=True, text=True)
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr:
        print(f"[STDERR] {res.stderr.strip()}")
    if res.returncode != 0:
        raise RuntimeError(f"Command failed with code {res.returncode}: {full_cmd}")
    return res.stdout.strip()


def main():
    print("=== STEP 1: PRE-DEPLOY BACKUP ===")
    backup_out = run_ssh("/opt/biconnect/current/deploy/scripts/backup_sqlite.sh", sudo=True)
    run_ssh("cp /etc/biconnect/biconnect.env /var/backups/biconnect/config/biconnect.env.pre-m16.2-deploy.bak", sudo=True)
    print("Backup created successfully.")

    print("=== STEP 2: UPLOAD RELEASE TARBALL ===")
    print(f"Uploading {LOCAL_ARCHIVE} to VPS...")
    upload_res = subprocess.run(["scp", LOCAL_ARCHIVE, f"{VPS}:/tmp/{TAG}.tar.gz"], capture_output=True, text=True)
    if upload_res.returncode != 0:
        raise RuntimeError(f"SCP failed: {upload_res.stderr}")
    print("Upload completed.")

    print("=== STEP 3: VERIFY CHECKSUM ON VPS ===")
    remote_sha = run_ssh(f"sha256sum /tmp/{TAG}.tar.gz | cut -d' ' -f1")
    print(f"Remote SHA: {remote_sha}")
    assert remote_sha == EXPECTED_SHA, f"Checksum mismatch on VPS: {remote_sha} != {EXPECTED_SHA}"
    print("Checksum MATCH!")

    print("=== STEP 4: EXTRACT TO STAGING ===")
    run_ssh(f"rm -rf /tmp/m16_2_stage && mkdir -p /tmp/m16_2_stage && tar -xzf /tmp/{TAG}.tar.gz -C /tmp/m16_2_stage")
    run_ssh("chmod -R go-w /tmp/m16_2_stage")
    print("Staging extracted and permissions normalized.")

    print("=== STEP 5: ATOMIC DEPLOY VIA deploy_release.sh ===")
    deploy_out = run_ssh(f"/opt/biconnect/current/deploy/scripts/deploy_release.sh {TAG} /tmp/m16_2_stage", sudo=True)
    print(deploy_out)

    print("=== STEP 6: VERIFY POST-DEPLOY STATE ===")
    current_link = run_ssh("readlink -f /opt/biconnect/current")
    previous_link = run_ssh("readlink -f /opt/biconnect/previous")
    print(f"Current release:  {current_link}")
    print(f"Previous release: {previous_link}")
    assert TAG in current_link, "Current release does not match deployed tag!"

    # Check services
    for svc in ["biconnect-backend", "biconnect-worker", "nginx", "cloudflared"]:
        status = run_ssh(f"systemctl is-active {svc}")
        print(f"Service {svc}: {status}")
        assert status == "active", f"{svc} is not active!"

    # Check health and ready
    health = run_ssh("curl -s http://127.0.0.1:8792/health")
    print(f"Health response: {health}")
    assert '"status":"ok"' in health.replace(" ", ""), "Health check failed!"

    ready = run_ssh("curl -s http://127.0.0.1:8792/ready")
    print(f"Readiness response: {ready}")
    assert '"status":"ready"' in ready.replace(" ", ""), "Readiness check failed!"

    # Check SQLite integrity
    integrity = run_ssh("sudo sqlite3 /var/lib/biconnect/customer_vault.sqlite 'PRAGMA integrity_check;'")
    print(f"SQLite integrity: {integrity}")
    assert integrity == "ok", "Database integrity check failed!"

    # Check emergency stop file
    stop_file = run_ssh("sudo test -f /var/lib/biconnect/api-co-id-pilot.stop && echo EXISTS || echo MISSING")
    print(f"Emergency stop file: {stop_file}")
    assert stop_file == "EXISTS", "Emergency stop file missing!"

    # Check worker heartbeat
    heartbeat = run_ssh("cat /run/biconnect/worker-heartbeat.json 2>/dev/null || echo NONE")
    print(f"Worker heartbeat: {heartbeat}")

    print("=== STEP 7: CLEANUP STAGING ===")
    run_ssh(f"rm -rf /tmp/m16_2_stage /tmp/{TAG}.tar.gz")
    print("Cleanup complete.")

    print("\n>>> DEPLOYMENT OF M16.2 TO PRODUCTION VPS VERIFIED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    main()
