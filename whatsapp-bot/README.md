# BiConnect WhatsApp Local Simulator

React/TypeScript UI untuk FastAPI `/bot`. Tidak terhubung WhatsApp sungguhan.

Dari root workspace:

```powershell
.\backend\.venv\Scripts\python.exe .\backend\scripts\run_bot_local.py
```

Buka http://127.0.0.1:5176. Setup, pengamanan, API, antrean perpanjangan, dan pengujian: [WHATSAPP_SIMULATOR.md](../docs/WHATSAPP_SIMULATOR.md).

`npm run dev` hanya menjalankan UI/proxy. `npm test` memakai backend dan PostgreSQL schema terisolasi (memerlukan konfigurasi DB development backend). Tidak menggunakan data transaksi lama.

Milestone12 menambahkan panel Login Ulang / Pemulihan Sesi Voucher MOCK yang terhubung ke voucher dan ownership lama, tanpa reset quota/expiry. Panduan: [SESSION_RECOVERY.md](../docs/SESSION_RECOVERY.md). Launcher sama; production selalu nonaktif.

## Entry point pelanggan terbaru

UI memakai [pembelian voucher Milestone12](../docs/VOUCHER_PURCHASE.md), bukan pemilihan username. Launcher sama, tetapi restart backend/UI lama dan mulai percakapan baru setelah migration0007. Periksa stok atau gunakan fallback Ruijie MOCK; jangan memakai API sesi LEGACY sebagai alur pembelian baru.
