param([int]$BackendPort=8012, [int]$SimulatorPort=5186, [int]$AdminPort=5184, [int]$RunSeconds=0, [string]$DemoProfile='')
$ErrorActionPreference='Stop'
Push-Location $PSScriptRoot
try {
    $profileDir=Join-Path $PSScriptRoot 'backend\.private\biconnect-demo'
    if ($DemoProfile) {$profileDir=[IO.Path]::GetFullPath($DemoProfile)}
    $stopFile=Join-Path $profileDir ('session-'+[guid]::NewGuid().ToString('N')+'.stop')
    $arguments=@('backend\scripts\run_bot_local.py','--demo','--demo-profile',$profileDir,'--with-admin','--with-scheduler',
        '--backend-port',"$BackendPort",'--simulator-port',"$SimulatorPort",'--admin-port',"$AdminPort",'--stop-file',$stopFile)
    if ($RunSeconds -gt 0) {$arguments+=@('--run-seconds',"$RunSeconds")}
    & '.\backend\.venv\Scripts\python.exe' @arguments
    if ($LASTEXITCODE -ne 0) {throw 'DEMO startup/preflight failed. Review the safe error above; no LIVE service was enabled.'}
} finally {Pop-Location}
