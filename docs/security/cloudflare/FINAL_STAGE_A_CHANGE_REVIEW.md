# FINAL STAGE A CHANGE REVIEW — BiConnect Cloudflare Free

**Status Gerbang:** **`APPROVAL_REQUIRED` (Batch 1: Stage `A1b–A5`; Batch 2 Terpisah: Backend `Stage B`)**  
**Progress Selesai:** **Stage A1a (`Always Use HTTPS`) SUDAH AKTIF & LULUS SMOKE TEST (`1/1 PASS`, jangan diulang).**  
**Target Zona:** `biconnect.click` (`zone_id: ddbe76ed710e937b0a33375d6f94699c`, plan `Free Website`)  
**Kebijakan Eksekusi:** **BELUM ADA MUTASI `A1b–A5` MAUPUN `STAGE B`.** Token Read-only saat ini **dilarang** dipakai untuk `--apply`. Stage B backend ([`api_security.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/core/api_security.py) + [`meta_webhook.py`](file:///C:/Users/CYBORG/BiConnect/backend/app/api/meta_webhook.py#L318-L369)), HSTS, SSL `strict`, dan Rate Limiting tetap tidak disentuh.

---

## 1. Final Safety Review atas Skrip Deployment & Rollback

Pemeriksaan baris demi baris terhadap [`cf_validate_and_apply.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_validate_and_apply.py) menemukan dan menutup empat celah nyata sebelum gerbang approval:

1. **Drift Lock Pra-Mutasi ([`_check_drift_before_apply`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_validate_and_apply.py#L166-L236)):**
   - Sebelum `PATCH`/`PUT` apa pun, skrip memverifikasi `cloudflare_api.available == True`, `zone_id` cocok, setting target live masih sama persis dengan `--snapshot`, rule non-BiConnect live masih sama persis dengan `--snapshot`, dan tidak ada duplikat rule bernama sama. Bila ada perubahan Cloudflare setelah snapshot diambil, eksekusi langsung berhenti (`DriftDetectedError`, exit `3`).
2. **Anti-Hapus, Anti-Duplikasi, & In-Place Update ([`_upsert_single_rule_in_place`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_validate_and_apply.py#L239-L263)):**
   - Penerapan per tahap (`--stage A2|A3|A4|A5`) memperbarui atau menambahkan **tepat satu** rule target sambil menyalin utuh rule lain (baik non-BiConnect maupun rule `BiConnect - *` tahap lain), mempertahankan `id` eksisting (`1d5b6a4a384e4dd69c9ce8a2e6b40817` & `b534649ae83249458c5a00e95b41451d`), serta mengecek kuota total `<= 5` sebelum `PUT`.
3. **Sanitasi Field Read-Only saat Apply & Rollback ([`_sanitize_rule_for_put`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_validate_and_apply.py#L111-L115)):**
   - Membuang atribut read-only (`last_updated`, `version`) dari respons `GET` saat `PUT` agar apply maupun `--rollback` tidak gagal validasi schema Cloudflare API, termasuk otomatis mengembalikan fase yang awalnya `http_error: 404` (`http_request_cache_settings`) menjadi `{"rules": []}` saat rollback.
4. **Blokir Setting Terlarang & Guard Token Read-Only:**
   - [`validate_manifest`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_validate_and_apply.py#L59-L108) menolak `ssl`, `security_header`/HSTS, atau Rate Limiting aktif. HTTP `401`/`403` saat mutasi ditangkap bersih (exit `4`) tanpa mencetak token atau header otorisasi.

---

## 2. Kondisi Backup & Snapshot

- **Snapshot baseline awal:** [`.private/cf_pre_change_snapshot.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_pre_change_snapshot.json) (`11.400` bytes, `09:01:43Z` pre-A1a) dan [`.private/cf_stage_a1a_after.json`](file:///C:/Users/CYBORG/BiConnect/.private/cf_stage_a1a_after.json) (`09:50Z` post-A1a public probes).
- **Wajib sebelum eksekusi Batch `A1b–A5`:** Ambil snapshot segar ke `.private/cf_pre_a1b_snapshot.json` dari terminal bertoken Anda agar `always_use_https: "on"` dari Stage A1a tercatat pada acuan drift & rollback:
  ```powershell
  .\backend\.venv\Scripts\python.exe .\tools\cloudflare-security\cf_audit_snapshot.py --out .\.private\cf_pre_a1b_snapshot.json
  ```

---

## 3. Rencana Penerapan Bertahap (`A1b` s.d. `A5`), Smoke Test & Rollback Per Tahap

**Stage A1a sudah APPLIED & VERIFIED (`1/1 PASS`, jangan diulang).** Urutan batch berikut membutuhkan approval eksplisit + `--confirm-production-mutation` + token Edit (jangan pakai `--stage all` untuk deployment pertama; jalankan smoke test setelah tiap tahap):

| Tahap | Perubahan Tepat | Risiko | Perintah Apply Terkendali | Smoke Test Khusus ([`cf_stage_smoke.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_stage_smoke.py)) | Rollback Khusus Tahap |
| --- | --- | --- | --- | --- | --- |
| **A1b** | `min_tls_version`: `"1.0"` -> `"1.2"` *(tetap `ssl: "full"`, HSTS `off`)* | Rendah (memblokir TLS 1.0/1.1 usang; klien webhook/browser pakai TLS 1.2+) | `cf_validate_and_apply.py --stage A1b --apply --confirm-production-mutation --snapshot .\.private\cf_pre_a1b_snapshot.json` | `cf_stage_smoke.py --stage A1b` + `--stage baseline` | `cf_validate_and_apply.py --stage A1b --rollback .\.private\cf_pre_a1b_snapshot.json --confirm-production-mutation` |
| **A2** | Update **in-place** `BiConnect - Block Sensitive Files` (`id: 1d5b6a4a...`) ke `{api, admin}` + `lower(...)` | Rendah (`0` duplikat, `0` false positive) | `cf_validate_and_apply.py --stage A2 --apply --confirm-production-mutation --snapshot .\.private\cf_pre_a1b_snapshot.json` | `cf_stage_smoke.py --stage A2` + `--stage baseline` | `cf_validate_and_apply.py --stage A2 --rollback .\.private\cf_pre_a1b_snapshot.json --confirm-production-mutation` |
| **A3** | Update **in-place** `BiConnect - Block Unsafe Methods` (`id: b534649a...`) ke `{api, admin}` (`TRACE`/`TRACK`/`CONNECT`) | Rendah (`GET`/`POST`/`HEAD`/`OPTIONS` aman) | `cf_validate_and_apply.py --stage A3 --apply --confirm-production-mutation --snapshot .\.private\cf_pre_a1b_snapshot.json` | `cf_stage_smoke.py --stage A3` + `--stage baseline` | `cf_validate_and_apply.py --stage A3 --rollback .\.private\cf_pre_a1b_snapshot.json --confirm-production-mutation` |
| **A4** | Tambah WAF #3/5 `BiConnect - Block Restricted Paths on API Host` (khusus `api.biconnect.click`) | Rendah (`0` konflik di 37 route WhatsApp, DOKU/Midtrans, Voucher, Ruijie, Admin) | `cf_validate_and_apply.py --stage A4 --apply --confirm-production-mutation --snapshot .\.private\cf_pre_a1b_snapshot.json` | `cf_stage_smoke.py --stage A4` + `--stage baseline` | `cf_validate_and_apply.py --stage A4 --rollback .\.private\cf_pre_a1b_snapshot.json --confirm-production-mutation` |
| **A5** | Tambah Cache Rule `BiConnect - API & Admin API No Cache` (`cache: false`) | Rendah (aset SPA `/assets/*.js` & `biconnect.click/*` tidak tersentuh) | `cf_validate_and_apply.py --stage A5 --apply --confirm-production-mutation --snapshot .\.private\cf_pre_a1b_snapshot.json` | `cf_stage_smoke.py --stage A5` + `--stage baseline` | `cf_validate_and_apply.py --stage A5 --rollback .\.private\cf_pre_a1b_snapshot.json --confirm-production-mutation` |

**Rollback penuh batch `A1b–A5` (mempertahankan A1a aktif):**
```powershell
.\backend\.venv\Scripts\python.exe .\tools\cloudflare-security\cf_validate_and_apply.py --stage all --rollback .\.private\cf_pre_a1b_snapshot.json --confirm-production-mutation
```

---

## 4. Permission Minimum Cloudflare untuk Token Deployment (Scoped ke Zone `biconnect.click`)

Token Read-only audit saat ini tidak boleh dipakai untuk `--apply`/`--rollback`. Buat token deployment sementara berizin minimum pada **Zone: Specific zone -> `biconnect.click`**:
- `Zone -> Zone: Read`
- `Zone -> Zone Settings: Edit` *(untuk `always_use_https` & `min_tls_version`)*
- `Zone -> Zone WAF: Edit` *(atau `Firewall Services: Edit` — untuk fase `http_request_firewall_custom`)*
- `Zone -> Cache Rules: Edit` *(untuk fase `http_request_cache_settings`)*
- *(Opsional hanya untuk audit log pasca-apply: `Zone -> Analytics: Read` / `Logs: Read`; jangan beri `DNS:Edit`, `Access:Edit`, `Tunnel:Edit`, atau `Account:Edit`)*

---

## 5. Bukti Pengujian Terkini (Pra-Approval `A1b–A5` & `Stage B`)

- Full Backend Suite (`Set-Location backend; .\.venv\Scripts\python.exe -m unittest discover -s tests -v`) -> **`Ran 1037 tests in 260.374s — OK (skipped=220)`** (`817 PASS`, `0 FAIL`, `220 SKIP` PostgreSQL integration tests karena `BICONNECT_TEST_DATABASE_URL` tidak tersedia & Docker Desktop mati).
- [`test_rules_compatibility.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/test_rules_compatibility.py) -> **`Ran 13 tests in 0.029s — OK`** *(termasuk uji `@SECLEVEL=0` Stage A1b, manifest allowlist, abort drift pasca-snapshot, sanitasi `PUT`, rollback `404`, guard `403`, dan `0` konflik di 37 route)*.
- [`cf_validate_and_apply.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_validate_and_apply.py) `--stage all` (`--dry-run`) -> **`LOCAL MANIFEST VALIDATION PASSED (3 WAF rules, 1 cache rule). DRY-RUN ONLY`**.
- [`cf_stage_smoke.py`](file:///C:/Users/CYBORG/BiConnect/tools/cloudflare-security/cf_stage_smoke.py) live production -> **`--stage A1a` (`1/1 PASS`)** & **`--stage baseline` (`7/7 PASS`)**; pre-deploy `--stage A1b` (`2/3 FAIL` `@SECLEVEL=0`), `--stage A2` (`3/4 FAIL`), `--stage A3` (`1/4 FAIL`), `--stage A4` (`5/5 FAIL`).
- [`dry_run_ubuntu_vps.py`](file:///C:/Users/CYBORG/BiConnect/deploy/scripts/dry_run_ubuntu_vps.py) (`14/14 CHECKS PASSED`), `admin-dashboard` (`35/35 pass`, `typecheck` exit `0`), `public-web` (`4/4 pass`, `typecheck` exit `0`).
