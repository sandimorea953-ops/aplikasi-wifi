param([string]$DemoProfile='')
$ErrorActionPreference='Stop'
$profileDir=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'backend\.private\biconnect-demo'))
if ($DemoProfile) {$profileDir=[IO.Path]::GetFullPath($DemoProfile)}
$privateRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'backend\.private'))+[IO.Path]::DirectorySeparatorChar
if (-not $profileDir.StartsWith($privateRoot,[StringComparison]::OrdinalIgnoreCase)) {throw 'Demo profile must stay inside backend private storage.'}
$manifest=Join-Path $profileDir 'active.json'
if (-not (Test-Path -LiteralPath $manifest)) {throw 'No demo session record. Use Ctrl+C in its owning terminal.'}
$state=Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
if ($state.mode -ne 'BICONNECT_DEMO' -or -not $state.stop_file) {throw 'Invalid demo session record.'}
$stopPath=[IO.Path]::GetFullPath($state.stop_file)
if ([IO.Path]::GetDirectoryName($stopPath) -ne $profileDir -or [IO.Path]::GetFileName($stopPath) -notmatch '^session-[a-f0-9]{32}\.stop$') {throw 'Stop path outside the owned demo profile.'}
if (-not (Test-Path -LiteralPath $stopPath)) {[IO.File]::WriteAllText($stopPath,'operator requested graceful stop')}
Write-Output 'Graceful stop requested. Wait for BICONNECT_DEMO STOPPED in the owning terminal. No process was killed.'
