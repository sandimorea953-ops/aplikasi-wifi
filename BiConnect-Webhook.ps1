param(
    [ValidateSet('Preflight','Test','Standby','Capture','PilotIngress','Pilot','Shape','ExpireCaptures','HttpsStart','HttpsCheck','VerifyProvider','Stop','EmergencyStop','Rollback','FullRegression')][string]$Action='Preflight',
    [string]$EnvFile='', [string]$PermitPath='', [string]$ApprovalPath='', [string]$SessionDir='',
    [ValidateRange(1,1200)][int]$RunSeconds=600,
    [switch]$ProviderReadOnly, [switch]$ApproveIngress, [switch]$ApproveSend, [switch]$ApprovePublicSession
)
$ErrorActionPreference='Stop'
$actions=@{Preflight='preflight';Test='test';Standby='standby';Capture='capture';PilotIngress='pilot-ingress';Pilot='pilot';Shape='shape';ExpireCaptures='expire-captures';HttpsCheck='https-check';VerifyProvider='verify-provider';Stop='stop';EmergencyStop='emergency-stop';Rollback='rollback';FullRegression='full-regression'}
Push-Location $PSScriptRoot
try {
    if ($Action -eq 'HttpsStart') {
        if (-not $ApprovePublicSession -or -not $ApprovalPath -or -not $SessionDir) {throw 'Explicit public approval and fresh private session directory required.'}
        $httpsArgs=@('backend/scripts/run_native_webhook_https.py','--approve-public-session','--approval',$ApprovalPath,'--session-dir',$SessionDir)
        if ($EnvFile) {$httpsArgs+=@('--env-file',$EnvFile)}
        & '.\backend\.venv\Scripts\python.exe' @httpsArgs
        if ($LASTEXITCODE -ne 0) {throw 'Approved HTTPS session blocked; inspect safe status.'}
        return
    }
    $operatorArgs=@('backend/scripts/native_webhook_ops.py',$actions[$Action],'--run-seconds',"$RunSeconds")
    if ($EnvFile) {$operatorArgs+=@('--env-file',$EnvFile)}
    if ($PermitPath) {$operatorArgs+=@('--permit',$PermitPath)}
    if ($ApprovalPath) {$operatorArgs+=@('--approval',$ApprovalPath)}
    if ($SessionDir) {$operatorArgs+=@('--session-dir',$SessionDir)}
    if ($ProviderReadOnly) {$operatorArgs+='--provider-readonly'}
    if ($ApproveIngress) {$operatorArgs+='--approve-ingress'}
    if ($ApproveSend) {$operatorArgs+='--approve-send'}
    & '.\backend\.venv\Scripts\python.exe' @operatorArgs
    if ($LASTEXITCODE -ne 0) {throw 'Webhook action blocked/failed. Review safe status and durable audit; do not blindly retry sends.'}
} finally {Pop-Location}
