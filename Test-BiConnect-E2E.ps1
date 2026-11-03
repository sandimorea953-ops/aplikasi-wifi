$ErrorActionPreference='Stop'
Push-Location (Join-Path $PSScriptRoot 'backend')
try {
    & '.\.venv\Scripts\python.exe' 'scripts\run_customer_purchase_e2e.py' '--all' '--m9'
    if ($LASTEXITCODE -ne 0) {throw 'Isolated PostgreSQL MOCK E2E failed. No real payment or WhatsApp was authorized.'}
} finally {Pop-Location}
