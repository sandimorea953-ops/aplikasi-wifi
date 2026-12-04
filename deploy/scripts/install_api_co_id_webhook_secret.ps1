$ErrorActionPreference = 'Stop'

$sshPath = (Get-Command ssh.exe -ErrorAction Stop).Source
$scpPath = (Get-Command scp.exe -ErrorAction Stop).Source
$receiver = Join-Path $PSScriptRoot 'receive_api_co_id_webhook_secret.py'
$remote = 'biconnectadmin@139.190.99.196'
$nonce = [guid]::NewGuid().ToString('N')
$remoteTemp = "/tmp/biconnect-webhook-secret-receiver-$nonce.py"
$remoteReceiver = '/usr/local/sbin/biconnect-receive-api-co-id-webhook-secret'
$secure = $null
$pointer = [IntPtr]::Zero
$chars = $null
$bytes = $null
$receiverInstalled = $false

if (-not (Test-Path -LiteralPath $receiver -PathType Leaf)) {
    throw 'Webhook secret receiver helper is missing.'
}

try {
    $secure = Read-Host 'Permanent API.CO.ID webhook secret for /native (hidden input)' -AsSecureString
    if ($secure.Length -lt 16 -or $secure.Length -gt 4096) { throw 'Credential length is outside the accepted range.' }
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($secure)
    $chars = New-Object char[] $secure.Length
    for ($i = 0; $i -lt $chars.Length; $i++) {
        $chars[$i] = [char][Runtime.InteropServices.Marshal]::ReadInt16($pointer, $i * 2)
        if ([char]::IsControl($chars[$i])) { throw 'Credential contains a control character.' }
    }
    $bytes = [System.Text.UTF8Encoding]::new($false, $true).GetBytes($chars)

    & $scpPath -q -o BatchMode=yes -o StrictHostKeyChecking=yes $receiver "${remote}:$remoteTemp"
    if ($LASTEXITCODE -ne 0) { throw 'Could not stage the receiver.' }
    $localHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $receiver).Hash.ToLowerInvariant()
    $remoteHash = & $sshPath -T -o BatchMode=yes -o StrictHostKeyChecking=yes $remote "sha256sum '$remoteTemp' | cut -d ' ' -f1"
    if ($LASTEXITCODE -ne 0 -or $remoteHash.Trim() -ne $localHash) { throw 'Receiver checksum verification failed.' }

    $installReceiver = "sudo -n test ! -e '$remoteReceiver' && sudo -n install -o root -g root -m 0700 '$remoteTemp' '$remoteReceiver'"
    & $sshPath -T -o BatchMode=yes -o StrictHostKeyChecking=yes $remote $installReceiver *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the protected receiver.' }
    $receiverInstalled = $true

    $processInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $processInfo.FileName = $sshPath
    $processInfo.Arguments = '-T -o BatchMode=yes -o StrictHostKeyChecking=yes ' + $remote + ' sudo -n ' + $remoteReceiver
    $processInfo.UseShellExecute = $false
    $processInfo.RedirectStandardInput = $true
    $processInfo.RedirectStandardOutput = $true
    $processInfo.RedirectStandardError = $true
    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $processInfo
    if (-not $process.Start()) { throw 'Could not start the protected credential transfer.' }
    $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $process.StandardInput.BaseStream.WriteByte(10)
    $process.StandardInput.Close()
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $stdout = $stdoutTask.GetAwaiter().GetResult()
    $null = $stderrTask.GetAwaiter().GetResult()
    if ($process.ExitCode -ne 0 -or $stdout.Trim() -ne 'WEBHOOK_SECRET_INSTALLED') {
        throw 'Secret installation failed or a value already exists; inspect protected host state before retrying.'
    }
    Write-Output 'Permanent webhook secret installed in the protected environment file; value was not displayed. No service restart or callback activation was performed.'
}
finally {
    if ($receiverInstalled) {
        & $sshPath -T -o BatchMode=yes -o StrictHostKeyChecking=yes $remote "sudo -n rm -f -- '$remoteReceiver'" *> $null
    }
    & $sshPath -T -o BatchMode=yes -o StrictHostKeyChecking=yes $remote "sudo -n rm -f -- '$remoteTemp'" *> $null
    if ($bytes) { [Array]::Clear($bytes, 0, $bytes.Length) }
    if ($chars) { [Array]::Clear($chars, 0, $chars.Length) }
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($pointer) }
    if ($secure) { $secure.Dispose() }
}
