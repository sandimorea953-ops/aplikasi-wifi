param(
    [switch]$UseExistingEnv,
    [string]$EnvFile = (Join-Path $PSScriptRoot '..\..\backend\.env')
)

$ErrorActionPreference = 'Stop'
$sshPath = (Get-Command ssh.exe -ErrorAction Stop).Source
$scpPath = (Get-Command scp.exe -ErrorAction Stop).Source
$receiver = Join-Path $PSScriptRoot 'receive_api_co_id_api_key.py'
$remote = 'biconnectadmin@139.190.99.196'
$tempName = '/tmp/biconnect-api-key-receiver-' + [guid]::NewGuid().ToString('N') + '.py'
$remoteReceiver = '/usr/local/sbin/biconnect-receive-api-co-id-key'

if (-not (Test-Path -LiteralPath $receiver -PathType Leaf)) {
    throw 'Credential receiver helper is missing.'
}

$secure = $null
$pointer = [IntPtr]::Zero
$chars = $null
$bytes = $null
$keyText = $null
try {
    if ($UseExistingEnv) {
        if (-not (Test-Path -LiteralPath $EnvFile -PathType Leaf)) {
            throw 'Configured environment file is unavailable.'
        }
        $keyLines = @([IO.File]::ReadAllLines((Resolve-Path -LiteralPath $EnvFile)) | Where-Object { $_ -match '^BICONNECT_API_CO_ID_API_KEY=' })
        if ($keyLines.Count -ne 1) { throw 'Expected exactly one API key setting.' }
        $keyText = $keyLines[0].Substring('BICONNECT_API_CO_ID_API_KEY='.Length).Trim()
        if ($keyText.Length -ge 2 -and (($keyText[0] -eq '"' -and $keyText[-1] -eq '"') -or ($keyText[0] -eq "'" -and $keyText[-1] -eq "'"))) {
            $keyText = $keyText.Substring(1, $keyText.Length - 2)
        }
        $chars = $keyText.ToCharArray()
    }
    else {
        $secure = Read-Host 'API.CO.ID API key (hidden input)' -AsSecureString
        if ($secure.Length -lt 16 -or $secure.Length -gt 4096) { throw 'Credential length is outside the accepted range.' }
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($secure)
        $chars = New-Object char[] $secure.Length
        for ($i = 0; $i -lt $chars.Length; $i++) {
            $chars[$i] = [char][Runtime.InteropServices.Marshal]::ReadInt16($pointer, $i * 2)
        }
    }
    if ($chars.Length -lt 16 -or $chars.Length -gt 4096 -or [string]::new($chars) -notmatch '^[A-Za-z0-9._-]+$') {
        throw 'Credential format is invalid.'
    }
    $bytes = [System.Text.UTF8Encoding]::new($false, $true).GetBytes($chars)

    & $scpPath -q -o BatchMode=yes -o StrictHostKeyChecking=yes $receiver "${remote}:$tempName"
    if ($LASTEXITCODE -ne 0) { throw 'Could not stage the credential receiver.' }
    $installCommand = "sudo -n install -o root -g root -m 0700 '$tempName' '$remoteReceiver' && sudo -n rm -f '$tempName'"
    & $sshPath -T -o BatchMode=yes -o StrictHostKeyChecking=yes $remote $installCommand *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the protected credential receiver.' }

    $psi = [System.Diagnostics.ProcessStartInfo]::new()
    $psi.FileName = $sshPath
    $psi.Arguments = '-T -o BatchMode=yes -o StrictHostKeyChecking=yes ' + $remote + ' sudo -n ' + $remoteReceiver
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $psi
    if (-not $process.Start()) { throw 'Could not start the protected credential transfer.' }
    $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $process.StandardInput.Close()
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $null = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $stdout = $stdoutTask.GetAwaiter().GetResult()
    if ($process.ExitCode -ne 0 -or $stdout.Trim() -ne 'API_CO_ID_KEY_INSTALLED') {
        throw 'Credential transfer failed or target already exists; inspect protected host state before retrying.'
    }
    Write-Output 'API.CO.ID API key installed at the protected VPS path; value was not displayed.'
}
finally {
    if ($bytes) { [Array]::Clear($bytes, 0, $bytes.Length) }
    if ($chars) { [Array]::Clear($chars, 0, $chars.Length) }
    if ($keyText) { $keyText = $null }
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($pointer) }
    if ($secure) { $secure.Dispose() }
}
