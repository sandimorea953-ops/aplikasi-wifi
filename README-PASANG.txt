BiConnect M10 — Paket akselerasi offline, 1 November 2026

Isi paket: HANYA 3 file baru. Tidak menimpa source lama, tidak mengubah .env,
tidak membuat tunnel/webhook, tidak mengaktifkan sender, transaksi, atau Ruijie.

Buka PowerShell dan jalankan dari folder mana pun:

$zip = "$env:USERPROFILE\Downloads\BiConnect_M10_Akselerasi.zip"
$root = "C:\Users\CYBORG\BiConnect"
if (!(Test-Path $zip)) { throw "ZIP belum ada di Downloads" }
if (!(Test-Path "$root\backend\.venv\Scripts\python.exe")) { throw "Python BiConnect tidak ditemukan" }
Expand-Archive -LiteralPath $zip -DestinationPath $root -Force
& "$root\backend\.venv\Scripts\python.exe" "$root\backend\scripts\m10_fastgate.py"

Jika file ZIP disimpan bukan di Downloads, sesuaikan variabel $zip.

Hasil yang diharapkan:
  tests_pass: true
  live_envelope_gate: BLOCKED_AS_DESIGNED
  official_provider_payload_live_verified: false
  outgoing_provider_id_to_wamid_verified: false

Ini adalah gate validasi OFFLINE yang menambahkan 14 uji dummy envelope vendor.
Sama sekali bukan bukti LIVE atau izin untuk mengaktifkan webhook provider.

Target sisa pekerjaan:
1. Capture satu payload bertanda tangan asli (izin baru dan webhook sementara).
2. Validasi scope bisnis & identitas Meta melalui evidence vendor yang sah.
3. Hubungkan receipt outbound provider dengan context wamid yang terverifikasi.
4. UAT balasan interaktif di HP tester dengan izin yang baru.
5. Stabilkan hosting dan webhook untuk produksi.
