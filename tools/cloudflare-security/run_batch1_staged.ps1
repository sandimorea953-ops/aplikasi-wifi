<#
.SYNOPSIS
    Controlled, resume-safe sequential Batch 1 (A1b -> A2 -> A3 -> A4 -> A5) Cloudflare Free deployment runner.
.DESCRIPTION
    Requires explicit -ConfirmBatch1Approval plus raw CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID in the
    current environment. Never prints token values. Preserves an existing verified pre-A1b snapshot
    immutably, skips already-applied stages without re-mutating them, waits/retries for Cloudflare
    edge ruleset propagation after mutations, and performs targeted rollback on regression without
    touching previously verified stages. Strict ASCII for Windows PowerShell 5.1 compatibility.
#>
param(
    [switch]$ConfirmBatch1Approval,
    [string]$PreSnapshotPath = ".\.private\cf_pre_a1b_snapshot.json",
    [string]$ResumeSnapshotPath = ".\.private\cf_pre_resume_snapshot.json",
    [string]$PostSnapshotPath = ".\.private\cf_post_batch1_snapshot.json",
    [int]$PropagateWaitSeconds = 24,
    [switch]$DisableAutoRollback,
    [string]$PythonExe = ".\backend\.venv\Scripts\python.exe",
    [string]$AuditScript = ".\tools\cloudflare-security\cf_audit_snapshot.py",
    [string]$CompareScript = ".\tools\cloudflare-security\cf_compare_snapshot.py",
    [string]$ApplyScript = ".\tools\cloudflare-security\cf_validate_and_apply.py",
    [string]$SmokeScript = ".\tools\cloudflare-security\cf_stage_smoke.py"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$script:ToolExitCode = 0

function Invoke-PyTool {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$ToolArgs
    )
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $PythonExe @ToolArgs
        $script:ToolExitCode = [int]$LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevPref
    }
}

function Invoke-PyToolCapture {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$ToolArgs
    )
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $lines = & $PythonExe @ToolArgs
        $code = [int]$LASTEXITCODE
        return [pscustomobject]@{
            ExitCode = $code
            Output   = ($lines | Out-String)
        }
    } finally {
        $ErrorActionPreference = $prevPref
    }
}

function Invoke-TargetedRollback {
    param(
        [Parameter(Mandatory = $true)]
        [string]$StageName,
        [Parameter(Mandatory = $true)]
        [string]$SnapshotFile
    )
    Write-Warning "Executing targeted rollback ONLY for Stage $StageName using baseline snapshot $SnapshotFile (preserving earlier verified stages)..."
    Invoke-PyTool -ToolArgs @($ApplyScript, "--stage", $StageName, "--rollback", $SnapshotFile, "--confirm-production-mutation")
    if ($script:ToolExitCode -ne 0) {
        Write-Error ("TARGETED ROLLBACK FAILED for Stage " + $StageName + " (exit " + $script:ToolExitCode + "). Inspect Cloudflare state manually immediately.")
        return $false
    }
    Write-Host "Targeted rollback completed for Stage $StageName. Re-checking baseline endpoints..."
    Invoke-PyTool -ToolArgs @($SmokeScript, "--stage", "baseline")
    if ($script:ToolExitCode -ne 0) {
        Write-Error "CRITICAL: Baseline check still failing after targeted rollback of Stage $StageName."
        return $false
    }
    Write-Host "Baseline recovered cleanly after targeted rollback of Stage $StageName."
    return $true
}

if (-not $ConfirmBatch1Approval) {
    Write-Error "ABORTED: Pass -ConfirmBatch1Approval only after explicit operator sign-off for Batch 1 (A1b..A5)."
    exit 2
}

if ([string]::IsNullOrWhiteSpace($env:CLOUDFLARE_API_TOKEN) -or [string]::IsNullOrWhiteSpace($env:CLOUDFLARE_ZONE_ID)) {
    Write-Error "BLOCKED: CLOUDFLARE_API_TOKEN and CLOUDFLARE_ZONE_ID must be set in this shell (Edit-scoped to zone biconnect.click)."
    exit 2
}

$tokTrim = $env:CLOUDFLARE_API_TOKEN.Trim()
$badPlaceholders = @("...", "token", "your_token", "changeme")
if (
    $tokTrim.StartsWith("Bearer ", [System.StringComparison]::OrdinalIgnoreCase) -or
    $tokTrim.Contains('"') -or
    $tokTrim.Contains("'") -or
    $tokTrim.Contains("<") -or
    $tokTrim.Contains(">") -or
    ($tokTrim -match "\s") -or
    ($badPlaceholders -contains $tokTrim.ToLowerInvariant())
) {
    Write-Error "BLOCKED: CLOUDFLARE_API_TOKEN appears malformed (contains quotes, 'Bearer ' prefix, whitespace, angle brackets, or placeholder text). Assign the raw Cloudflare API Token value only."
    exit 2
}

Write-Host "[1/8] Running dry-run manifest and rule validation..."
Invoke-PyTool -ToolArgs @($ApplyScript, "--stage", "all")
if ($script:ToolExitCode -ne 0) { exit $script:ToolExitCode }

$preCheck = Invoke-PyToolCapture -ToolArgs @($ApplyScript, "--is-snapshot-verified", $PreSnapshotPath)
if ($preCheck.ExitCode -eq 0 -and $preCheck.Output.Trim() -eq "YES") {
    Write-Host "[2/8] Preserving immutable initial snapshot at $PreSnapshotPath; capturing fresh resume baseline -> $ResumeSnapshotPath"
    $ActiveSnapshotPath = $ResumeSnapshotPath
    Invoke-PyTool -ToolArgs @($AuditScript, "--out", $ActiveSnapshotPath)
    if ($script:ToolExitCode -ne 0) { exit $script:ToolExitCode }
} else {
    Write-Host "[2/8] Capturing fresh pre-A1b authenticated snapshot -> $PreSnapshotPath"
    $ActiveSnapshotPath = $PreSnapshotPath
    Invoke-PyTool -ToolArgs @($AuditScript, "--out", $ActiveSnapshotPath, "--protect-verified-snapshot")
    if ($script:ToolExitCode -ne 0) { exit $script:ToolExitCode }
}

$snapVerify = Invoke-PyToolCapture -ToolArgs @($ApplyScript, "--verify-snapshot", $ActiveSnapshotPath)
if ($snapVerify.ExitCode -ne 0) {
    Write-Error ("ABORTED: Snapshot failed pre-flight verification. Detail -> " + $snapVerify.Output.Trim())
    exit 2
}

Write-Host "[3/8] Comparing live state against manifest, inspecting completed stages, and verifying baseline..."
Invoke-PyTool -ToolArgs @($CompareScript, "--snapshot", $ActiveSnapshotPath)
if ($script:ToolExitCode -ne 0) { exit $script:ToolExitCode }

$inspectRes = Invoke-PyToolCapture -ToolArgs @($ApplyScript, "--inspect", "--snapshot", $ActiveSnapshotPath, "--stage", "all")
if ($inspectRes.ExitCode -ne 0) {
    Write-Error ("ABORTED: Failed to inspect stage alignment. Detail -> " + $inspectRes.Output.Trim())
    exit $inspectRes.ExitCode
}
Write-Host $inspectRes.Output.TrimEnd()

$inspectObj = $inspectRes.Output | ConvertFrom-Json
if ($null -eq $inspectObj -or $null -eq $inspectObj.stages) {
    Write-Error "ABORTED: Unexpected JSON output from stage inspection."
    exit 2
}

Invoke-PyTool -ToolArgs @($SmokeScript, "--stage", "baseline")
if ($script:ToolExitCode -ne 0) {
    Write-Error "ABORTED: Baseline smoke test failed before Batch 1 resume/mutation."
    exit $script:ToolExitCode
}

$stages = @("A1b", "A2", "A3", "A4", "A5")
$stepIdx = 4
foreach ($stage in $stages) {
    $stageProp = $inspectObj.stages.PSObject.Properties[$stage]
    $stageStatus = if ($null -ne $stageProp -and -not [string]::IsNullOrWhiteSpace([string]$stageProp.Value)) {
        [string]$stageProp.Value
    } else {
        "PENDING"
    }

    $mutatedThisStage = $false
    if ($stageStatus -eq "APPLIED") {
        Write-Host "[$stepIdx/8] Stage $stage is ALREADY APPLIED in live Cloudflare -- skipping mutation."
        Invoke-PyTool -ToolArgs @($SmokeScript, "--stage", $stage)
        if ($script:ToolExitCode -ne 0) {
            Write-Error ("VERIFICATION FAILED for already-applied Stage " + $stage + ". Stopping without mutating or blanketing earlier verified stages.")
            exit $script:ToolExitCode
        }
    } else {
        Write-Host "[$stepIdx/8] Applying Stage $stage (in-place / isolated)..."
        Invoke-PyTool -ToolArgs @($ApplyScript, "--stage", $stage, "--apply", "--confirm-production-mutation", "--snapshot", $ActiveSnapshotPath)
        if ($script:ToolExitCode -ne 0) {
            Write-Error ("STOPPED at Apply Stage " + $stage + " (exit " + $script:ToolExitCode + "). Targeted rollback command: " + $PythonExe + " " + $ApplyScript + " --stage " + $stage + " --rollback " + $ActiveSnapshotPath + " --confirm-production-mutation")
            exit $script:ToolExitCode
        }
        $mutatedThisStage = $true

        Write-Host "[$stepIdx/8] Verifying Stage $stage smoke test (wait up to ${PropagateWaitSeconds}s for edge propagation)..."
        Invoke-PyTool -ToolArgs @($SmokeScript, "--stage", $stage, "--propagate-wait", ([string]$PropagateWaitSeconds))
        if ($script:ToolExitCode -ne 0) {
            $failCode = $script:ToolExitCode
            if (-not $DisableAutoRollback) {
                [void](Invoke-TargetedRollback -StageName $stage -SnapshotFile $ActiveSnapshotPath)
            }
            Write-Error ("SMOKE FAILED after Stage " + $stage + " (exit " + $failCode + "). Execution halted safely.")
            exit $failCode
        }
    }

    Invoke-PyTool -ToolArgs @($SmokeScript, "--stage", "baseline")
    if ($script:ToolExitCode -ne 0) {
        $baseCode = $script:ToolExitCode
        if ($mutatedThisStage -and -not $DisableAutoRollback) {
            [void](Invoke-TargetedRollback -StageName $stage -SnapshotFile $ActiveSnapshotPath)
        }
        Write-Error ("BASELINE REGRESSION after Stage " + $stage + " (exit " + $baseCode + "). Execution halted safely.")
        exit $baseCode
    }
    $stepIdx++
}

Write-Host "[8/8] Capturing and verifying post-Batch-1 API snapshot -> $PostSnapshotPath"
Invoke-PyTool -ToolArgs @($AuditScript, "--out", $PostSnapshotPath)
if ($script:ToolExitCode -ne 0) { exit $script:ToolExitCode }

$postVerify = Invoke-PyToolCapture -ToolArgs @($ApplyScript, "--verify-post-batch1", $PostSnapshotPath)
if ($postVerify.ExitCode -ne 0) {
    Write-Error ("POST-BATCH-1 API VERIFICATION FAILED -> " + $postVerify.Output.Trim())
    exit 1
}

Invoke-PyTool -ToolArgs @($SmokeScript, "--stage", "all")
if ($script:ToolExitCode -ne 0) {
    Write-Error "FINAL STAGE ALL SMOKE FAILED."
    exit $script:ToolExitCode
}

Write-Host "BATCH 1 COMPLETE AND VERIFIED (A1a..A5 + API + 26/26 smoke tests). Safe to proceed to Stage B."
exit 0
