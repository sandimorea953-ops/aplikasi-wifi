# BiConnect native webhook local diagnostics.
# Read-only checks. Does not start a worker, enable a tunnel, or send WhatsApp.
param(
    [switch]$RunTests
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backend = Join-Path $root 'backend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$required = @(
    (Join-Path $backend 'scripts\run_api_co_id_native_webhook.py'),
    (Join-Path $backend 'scripts\native_webhook_ops.py'),
    (Join-Path $backend 'app\integrations\whatsapp\api_co_id_native_webhook.py'),
    (Join-Path $backend 'app\integrations\whatsapp\api_co_id_native_pilot.py'),
    (Join-Path $backend 'app\integrations\whatsapp\native_information.py')
)
Write-Host '=== BiConnect: pemeriksaan lokal webhook ==='
Write-Host "Lokasi proyek: $root"
foreach ($path in $required) {
    $ok = Test-Path -LiteralPath $path -PathType Leaf
    $marker = if ($ok) { 'FOUND   ' } else { 'MISSING ' }
    Write-Host ($marker + (Split-Path $path -Leaf))
    if (-not $ok) { throw "File wajib tidak ditemukan: $path" }
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Python .venv tidak ditemukan' }
$git = Test-Path -LiteralPath (Join-Path $root '.git')
Write-Host "Git metadata tersedia: $git (opsional untuk diagnosis webhook)"
$listen = @(Get-NetTCPConnection -LocalPort 8792 -State Listen -ErrorAction SilentlyContinue)
Write-Host "Port 8792 listening: $($listen.Count -gt 0)"
$cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
Write-Host "cloudflared ditemukan: $($null -ne $cloudflared)"

# Syntax parse without writing .pyc files.
Write-Host '--- Python syntax ---'
$parse = 'import ast, pathlib, sys; [ast.parse(pathlib.Path(p).read_text(encoding="utf-8"), filename=p) for p in sys.argv[1:]]; print("PYTHON_SYNTAX_PASS")'
& $python -c $parse @required
if ($LASTEXITCODE -ne 0) { throw 'Python syntax check FAILED' }

# Local preflight: no provider network call (the --provider-readonly flag is intentionally omitted).
Write-Host '--- Local preflight (NO provider API calls) ---'
& $python (Join-Path $backend 'scripts\native_webhook_ops.py') preflight
if ($LASTEXITCODE -ne 0) { throw 'Local preflight FAILED; inspect terminal output' }

if ($RunTests) {
    Write-Host '--- Native webhook unit tests ---'
    Push-Location $backend
    try {
        & $python -m unittest discover -s tests -p test_native_webhook.py -v
        if ($LASTEXITCODE -ne 0) { throw 'Webhook unit tests FAILED' }
    } finally { Pop-Location }
}
Write-Host 'LOCAL_DIAGNOSTICS_DONE: no LIVE process, tunnel, provider change, or outbound initiated by this script.'
