# Webhook Meta: penerima lokal tanpa pengiriman

Rute existing: `GET /bot/meta/webhook` dan `POST /bot/meta/webhook`, dari
`backend/app/api/bot.py`. Launcher `backend/scripts/run_webhook_receive_only.py`
hanya memasang dua handler itu, pada `127.0.0.1:8031`, tanpa docs/admin/worker.
SQLite khusus `.private/meta-webhook.sqlite3` hanya memuat tabel inbox dengan ID
dan fingerprint; tidak menyimpan isi pesan atau mengakses database operasional.

Rahasia ada di `.private/meta-webhook.env` (diabaikan `.gitignore`, ACL akun Windows).
`BICONNECT_META_VERIFY_TOKEN` dibuat dengan `secrets.token_urlsafe(48)`.
`BICONNECT_META_APP_SECRET` harus diisi App Secret asli dari aplikasi Meta yang sama;
jangan isi access token atau Verify Token. Tanpa App Secret, POST fail closed 503.
GET tidak memerlukan App Secret. Handler signature diuji dengan secret sintetis.

Buka nilai hanya di editor lokal, jangan tempel ke chat/log:

```powershell
Set-Location C:\Users\CYBORG\BiConnect
notepad .private\meta-webhook.env
```

Setelah mengisi App Secret, mulai ulang launcher yang memakai port 8031.
Jangan hentikan backend utama atau proses lain. Untuk menjalankan ulang secara manual
setelah instance sebelumnya dihentikan, gunakan dua terminal:

```powershell
.\backend\.venv\Scripts\python.exe backend/scripts/run_webhook_receive_only.py
```

```powershell
.\.private\cloudflared.exe tunnel --url http://127.0.0.1:8031 --no-autoupdate --protocol http2
```

Setiap tunnel baru dapat menghasilkan hostname berbeda. Jangan arahkan tunnel ke
backend utama. Tunnel Quick Cloudflare tidak memerlukan login.

Tes sintetis lokal:

```powershell
.\backend\.venv\Scripts\python.exe backend/scripts/test_webhook_receive_only.py
```

`check_public_webhook.py` mengirim Verify Token melalui HTTPS ke tunnel yang tercatat
di `.private/tunnel.stderr.log`; jalankan hanya setelah menyetujui tujuan tersebut.
Script tidak mencetak token atau URL query. Hasil pemeriksaan publik tanpa rahasia
ada di `.private/webhook-public-report.json`.

Di Meta: isi Callback URL dengan hostname tunnel aktif + `/bot/meta/webhook`,
isi Verify Token dari file lokal, klik Verify and save, lalu Manage webhook fields
dan Subscribe untuk `messages`. Hal ini belum membuktikan POST Meta berhasil;
App Secret asli tetap diperlukan. Jangan gunakan tombol kirim pesan atau jalankan
worker/pilot untuk persiapan ini. Tutup tunnel setelah selesai menguji.

Tidak ada aktivasi pembayaran/Ruijie LIVE, notifikasi pelanggan, pengiriman WhatsApp,
migrasi database produksi, deployment, commit, atau push dalam prosedur ini.
