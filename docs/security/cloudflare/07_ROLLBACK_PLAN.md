# 07 — Rollback Plan & Verified Recovery Readiness

Dokumen ini mencatat posisi rollback aktual setelah **Cloudflare Stage A1a–A5** dan **Backend Stage B (`v2026.11.11-backend-security`)** selesai dideploy dan terverifikasi.

---

## 1. Peta Snapshot Cloudflare (Historical vs Post-Batch-1)

- **Snapshot pra-A1a:** [`.private/cf_pre_change_snapshot.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_pre_change_snapshot.json) (`2026-11-11T09:01:43Z`).
- **Snapshot pra-A1b (IMMUTABLE):** [`.private/cf_pre_a1b_snapshot.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_pre_a1b_snapshot.json) (`2026-11-11T11:11:17Z`, `12.514` bytes — tidak diubah selama resume Batch 1).
- **Snapshot pra-resume `A3–A5`:** [`.private/cf_pre_resume_snapshot.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_pre_resume_snapshot.json).
- **Snapshot final terverifikasi Batch 1:** [`.private/cf_post_batch1_snapshot.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_post_batch1_snapshot.json) (`2026-11-11T11:42:04Z`).

---

## 2. Rollback Cloudflare Edge (Jika Terjadi Regresi WAF / TLS / Cache)

Gunakan targeted rollback per tahap agar perubahan lain yang sehat tetap terjaga:

```powershell
# Contoh memulihkan hanya stage tertentu (misal A4 atau A5) dari snapshot pra-resume:
.\backend\.venv\Scripts\python.exe .\tools\cloudflare-security\cf_validate_and_apply.py --stage A4,A5 --rollback .\.private\cf_pre_resume_snapshot.json --confirm-production-mutation
```

Atau manual via Cloudflare Dashboard (< 2 menit) tanpa menyentuh DNS, Tunnel, Access, maupun `HSTS`:
1. **Security -> WAF -> Custom rules:** Sesuaikan/hapus `BiConnect - Block Restricted Paths on API Host` (`84344425242d41f5bf2f2cf837942e6e`), atau kembalikan ekspresi `1d5b6a4a384e4dd69c9ce8a2e6b40817` / `b534649ae83249458c5a00e95b41451d`.
2. **Caching -> Cache Rules:** Nonaktifkan `BiConnect - API & Admin API No Cache` (`17a2cfcd19e64bf2ad26c9151702f75e`).
3. **SSL/TLS -> Edge Certificates:** `Minimum TLS Version` (`TLS 1.2`) atau `Always Use HTTPS` (`On`) bila ada kebutuhan kompatibilitas darurat.

---

## 3. Rollback Backend Stage B (VPS `139.190.99.196`)

Rilis atomik aktif `/opt/biconnect/current` saat ini menunjuk ke `v2026.11.11-backend-security`, dan symlink `/opt/biconnect/previous` menunjuk langsung ke rilis sehat sebelumnya **`v2026.11.10-api-hardening`**.

```bash
sudo bash /opt/biconnect/current/deploy/scripts/rollback.sh
```

- Mengembalikan symlink `/opt/biconnect/current -> /opt/biconnect/releases/v2026.11.10-api-hardening` tanpa menyentuh database `/var/lib/biconnect/customer_vault.sqlite` atau `/etc/biconnect/biconnect.env`, me-reload Nginx/systemd, me-restart `biconnect-backend` & `biconnect-worker`, dan menjalankan [`healthcheck.sh`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/healthcheck.sh).
- Backup SQLite terbaru sebelum rilis Stage B tersedia di `/var/backups/biconnect/customer_vault_20261111_115130.sqlite.gz`.

---

## 4. Verifikasi Pasca-Rollback

Pastikan: `cf_stage_smoke.py --stage baseline` lulus (`7/7`: `/health -> 200`, `/packages -> 200`, `POST /orders -> 503` `STOP_SALE`, WhatsApp webhook unsigned `-> 403`, DOKU `-> 503`, `admin.biconnect.click/ -> 302` Access, `biconnect.click/ -> 200` tanpa HSTS).
