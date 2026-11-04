# BiConnect — local operator runbook

## One local entry point

From `C:\Users\CYBORG\BiConnect`:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --mode mock --with-admin --with-whatsapp-bridge --with-scheduler
```

Requires local PostgreSQL already running/migrated, Node 24+, project dependencies and existing backend private environment. No database/volume reset or automatic migration occurs. The launcher checks ports **8000, 5176, 5174, 8787**. If an old project process owns a port, return to its terminal and use Ctrl+C after checking ownership; the launcher never kills an unknown process. A stale backend must be restarted to load new routes.

Alternatively keep the old services running and choose spare ports. At final audit 8012, 5186, 5184 and8787 were available:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py --mode mock --with-admin --with-whatsapp-bridge --with-scheduler --backend-port 8012 --simulator-port 5186 --admin-port 5184
```

For that command use simulator `http://127.0.0.1:5186`, admin `http://127.0.0.1:5184`, bridge `http://127.0.0.1:8787`. Port availability is checked again at launch; never assume it remains free. Launcher selects both Vite proxies and the bridge backend/monitor port consistently. The actual launcher was exercised on isolated spare ports with generated test-only interactive inputs and an owned PostgreSQL schema, including automatic worker fulfillment and shutdown.

Enter your chosen admin username/password interactively; no account/password default exists. The existing simulator key remains unchanged. On first bridge launch choose a separate 32–128-character bridge UI key at the private prompt. `.env.bridge.local` stores generated encryption/internal keys and the chosen UI key locally with restricted permissions; never print/share/commit it. Preserve that file with the encrypted private bridge store for restart. Do not rotate a storage key by overwriting it; old encrypted sessions would become unreadable.

Addresses:

| Service | Local address | Access |
|---|---|---|
| Customer simulator | http://127.0.0.1:5176 | Existing local simulator key |
| Admin | http://127.0.0.1:5174 | Username/password chosen at launch |
| Bridge practice UI | http://127.0.0.1:8787 | Separate bridge UI key |
| Backend | http://127.0.0.1:8000 | Endpoint-specific server authentication |

Worker starts by default and processes verified MOCK purchases within its persistent local scope. On first launch `.env.worker.local` records the scope start time; earlier orders are excluded. Preserve it across restarts. Maximum three durable attempts with backoff; failures remain visible for explicit operator review/retry in Operasi Voucher. `--without-worker` retains manual simulator fulfillment controls. Scheduler is fake-only and periodically processes existing persistent alert/notification jobs.

For a read-only startup check add `--check`. It does not prompt, install, generate a missing profile, migrate or start services. Missing private configuration is reported as a prerequisite.

## Repeatable bootstrap

If dependencies are missing, explicitly run:

```powershell
python .\backend\scripts\bootstrap_local.py --install
```

This creates the project venv if absent, installs pinned Python requirements and runs `npm ci --ignore-scripts` in the three frontends and bridge. It installs no system software and performs no DB migration. Install compatible Python/Node/Docker separately when necessary. Initial Playwright browser installation may require the documented project Playwright setup; it is not hidden in launcher startup.

## Practice a purchase

Use simulator Chat: Halo → Beli Voucher → choose an existing package → Konfirmasi. In Pengujian Operator (MOCK) choose a simulated payment status. SUCCESS is processed as a signed backend simulator event, never as customer text or screenshot proof. Worker fulfills it automatically while running; manual Alokasi/retry remains idempotent. Check Voucher Saya and Riwayat. New voucher usage is UNUSED until a verified MOCK activation fixture; real remaining usage remains unknown.

The bridge UI can also practice messages `halo`, `paket`, a package number, `konfirmasi`, then its clearly labeled payment/process MOCK controls. Do not enter real customer information in MOCK. Bridge MOCK_DELIVERED is a local simulated delivery, not WhatsApp delivery.

## Offline MAC-bound assistance

Buy a MOCK voucher. Operator fixture BOUND_OFFLINE creates an offline but still-bound session once. Customer can use Bantuan → Ajukan pemeriksaan MAC MOCK, or chat `cek status mac`, `ajukan pelepasan mac`, `status permintaan`. With several owned vouchers first select `voucher <internal-ID>`.

Admin → Permohonan MAC: review ownership, saved snapshot and current snapshot. Open operator confirmation, supply simulator capability, add a non-sensitive note, explicitly confirm and approve/reject. Approval attempts only MOCK UNBIND; an online/active/unknown/stale/ineligible session is not automatically kicked. Result becomes MOCK_COMPLETED or MANUAL_ACTION_REQUIRED. Refresh and recheck from the customer session. Quota/package/activation/expiry never reset. A failed/stale request requires reviewed new evidence/request, not editing the recorded decision.

## Restricted Baileys test pairing

Baileys is unofficial and may lose compatibility or result in account restrictions. Use a dedicated operator-owned test number, never business number 085121114667. No old session import, contact scraping or bulk sends.

1. In the private `backend/.env.bridge.local`, fill actual dedicated sender and one opted-in test recipient (international digits, no `+`), approval/consent evidence references, and timezone-aware expiry no more than one hour ahead. Names are in `whatsapp-bot/bridge/.env.example`; no fictitious values are supplied.
2. Start the same launcher with `--mode whatsapp-test --with-whatsapp-bridge` (and optional admin/scheduler). It remains unpaired; it does not initiate a WhatsApp connection automatically.
3. Open bridge UI, authenticate, read risks and explicitly confirm. Select Mulai QR or Mulai Pairing Code. Show the latest QR/code privately. Pairing-code support is conditional on the installed library/account protocol; failure is reported, not claimed successful. Never put QR/code into logs, screenshots, tickets or chat.
4. After operator pairing, only the configured recipient can receive at most ten information replies per encrypted store, subject to TTL and rate limit. Catalogue/help responses come from the signed backend boundary. Real checkout, voucher access and notifications remain disabled on this initial transport test.
5. Manual logout requires confirmation, logs out this socket and deletes only its `auth:` records. Restart to re-pair. No automated logout/re-pair loop or old exposed session reuse.

Meta sender calls and the bridge coordinate through the same private host-local lease. The initial pilot permits only one real transport on the host, even for different configured numbers, preventing misconfigured number/phone-ID mappings from bypassing exclusion. This is not a distributed/multi-host production guarantee. Encrypted TEST storage is bound to its sender/recipient pair; changing recipients cannot resend old queued messages to a previous recipient. Preserve/archive old stores through a reviewed procedure rather than editing away the scope check.

## Stop and recover

Ctrl+C stops launcher-owned backend, worker and child services. Existing unrelated processes remain untouched. After a crash restart with the same private keys and storage. A crashed bridge lease expires after 30 seconds; do not delete another process's active lease. Pending inbound jobs retain stable IDs; ambiguous outbound SENDING becomes UNKNOWN and is never blindly resent. Queue failures stop after bounded retries. Inspect status/audit before deciding further action.

Never delete Docker volumes, operational databases, encrypted inventory or private keys to fix startup. Existing guarded backup/rehearsal documentation still applies to future explicitly authorized migrations.

## Full local verification

```powershell
Set-Location .\backend
.\.venv\Scripts\python.exe scripts\run_full_acceptance.py
```

This uses isolated PostgreSQL schemas, owned runtime ports and fake providers. No real pairing or external payment test is implied by PASS.

---

## Live Pilot & WhatsApp Webhook Ingress (API.CO.ID)

### 1. Ingress Tunnel & Backend Startup
Start the backend daemon and Cloudflare HTTPS tunnel:

```powershell
.\backend\.venv\Scripts\python.exe -u .\backend\scripts\run_meta_tunnel.py start --timeout 86400
```

This boots:
- FastAPI backend on port 8792.
- Cloudflare quick tunnel (e.g. `https://<subdomain>.trycloudflare.com`).
- Automatic public verification probes (GET handshake, invalid token 403, missing signature 403, bad signature 403, valid signature 200).
- Records state to `.private/meta_public_webhook_status.json`.

### 2. CRM Webhook URL Sync
In the API.CO.ID CRM Dashboard (`https://crm.api.co.id`):
- Locate webhook `BiConnect-Native-Interactive` (ID: `cmvxo1zx2t39jjk9geiifegm2`).
- Set Callback URL to: `https://<subdomain>.trycloudflare.com/webhooks/api-co-id/native`.
- Ensure Status is **Active** (`is_active: True`) and event is `message.received`.
- Ensure legacy webhook `BiConnect-FastAPI-Webhook` (`cmvuwulte8cpyjk9g7ublj3x0`) remains **Disabled**.

### 3. Verification & Live "Halo" Test
- Verify readiness:
  ```powershell
  .\backend\.venv\Scripts\python.exe .\backend\scripts\biconnect_verify.py
  ```
- Send "Halo" from authorized tester number `62895618314660` to WhatsApp Business number `+6285121114667`.
- The backend verifies HMAC-SHA256, deduplicates the WAMID, invokes `CustomerSessionRouter`, and returns the 8-Service Main Menu via API.CO.ID REST API.
- Monitor audit logs in `.private/api_co_id_live_audit.jsonl`.

---

## 4. Prosedur Operasional Transaksi Presisi, Kelola Perangkat, dan Pengingat Otomatis

### A. Integritas Transaksi & Validasi Silang (P0 & P1)
1. **Penerbitan Voucher Resmi:**
   Sistem mewajibkan validasi silang lima dimensi (`validate_order_voucher_match()`). Paket 190 GB tidak akan pernah menerbitkan voucher 2 GB.
2. **Pemisahan Tahapan Pembayaran:**
   Status pesanan terikat dalam urutan `DRAFT` (pemilihan paket) $\rightarrow$ `WAITING_PAYMENT` (permintaan bayar QRIS) $\rightarrow$ `PAID / FULFILLED` (verifikasi pelunasan).
   Voucher resmi hanya diterbitkan setelah status transaksi `PAID`.
3. **Database Vault Transaksi:**
   Data pesanan, alokasi voucher, preferensi notifikasi, dan antrian unbind tersimpan pada `.private/customer_vault.sqlite`. Jangan menghapus berkas ini.

### B. Prosedur Operasional Kelola Perangkat & Antrian Unbind (P2 & P4)
1. **Kebijakan Unbind Ruijie Cloud:**
   Berdasarkan audit Ruijie Cloud API Reference Manual V2.0.3 (27 Mei 2026), vendor tidak menyediakan endpoint publik OpenAPI untuk pelepasan MAC address voucher secara otomatis (`UNBIND_API_NOT_VERIFIED`). Parameter `BICONNECT_RUIJIE_VOUCHER_UNBIND_ENABLED=false` wajib dipertahankan.
2. **Penanganan Permintaan Unbind:**
   Saat pelanggan meminta ganti perangkat/unbind via WhatsApp, sistem merekam tiket ke antrian admin (`device_unbind_requests`).
   Operator dapat memeriksa antrian permintaan pelepasan MAC melalui kueri SQLite:
   ```powershell
   .\backend\.venv\Scripts\python.exe -c "import sqlite3; conn = sqlite3.connect('.private/customer_vault.sqlite'); print(conn.execute('SELECT * FROM device_unbind_requests ORDER BY created_at DESC LIMIT 10').fetchall())"
   ```
   Bila diperlukan pelepasan manual pada perangkat fisik, operator membuka Ruijie Cloud Web Console $\rightarrow$ Clients $\rightarrow$ cari MAC address $\rightarrow$ lakukan Disconnect/Unbind.

### C. Pemantauan & Operasional Pengingat Otomatis (Auto Reminders)
1. **Ambang Batas Kuota 10%:**
   Evaluator otomatis memeriksa sisa kuota. Jika $\le 10\%$, notifikasi dikirimkan menggunakan template resmi `biconnect_quota_low_10`.
2. **Ambang Batas Masa Aktif H-1:**
   Jika masa berlaku voucher $\le 24$ jam (dan belum kedaluwarsa), notifikasi dikirimkan menggunakan template `biconnect_expiry_h1`.
3. **Ledger Deduplikasi:**
   Tabel `reminders_sent_ledger` memastikan setiap jenis pengingat hanya dikirimkan satu kali per siklus masa aktif voucher.
4. **Preferensi Pelanggan (Consent):**
   Pelanggan dapat mengirim pesan `STOP NOTIF` untuk berhenti menerima pengingat, atau `AKTIFKAN NOTIF` untuk mengaktifkan kembali.


