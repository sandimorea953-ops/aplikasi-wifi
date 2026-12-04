$ErrorActionPreference = 'Stop'

$sshPath = (Get-Command ssh.exe -ErrorAction Stop).Source
$scpPath = (Get-Command scp.exe -ErrorAction Stop).Source
$receiver = Join-Path $PSScriptRoot 'receive_capture_secret.py'
$remote = 'biconnectadmin@139.190.99.196'
$tempName = '/tmp/biconnect-capture-secret-receiver-' + [guid]::NewGuid().ToString('N') + '.py'
$remoteReceiver = '/usr/local/sbin/biconnect-receive-capture-secret'

if (-not (Test-Path -LiteralPath $receiver -PathType Leaf)) {
    throw 'Credential receiver helper is missing.'
}

$secret = Read-Host 'Paste the API.CO.ID diagnostic webhook secret (input is hidden)' -AsSecureString
if ($secret.Length -lt 16 -or $secret.Length -gt 4096) {
    $secret.Dispose()
    throw 'Credential length is outside the accepted range.'
}

$pointer = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($secret)
$chars = New-Object char[] $secret.Length
$bytes = $null
try {
    for ($i = 0; $i -lt $chars.Length; $i++) {
        $chars[$i] = [char][Runtime.InteropServices.Marshal]::ReadInt16($pointer, $i * 2)
        if ([char]::IsControl($chars[$i])) {
            throw 'Credential contains a control character.'
        }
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
    $process.StandardInput.BaseStream.WriteByte(10)
    $process.StandardInput.Close()
    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $stdout = $stdoutTask.GetAwaiter().GetResult()
    $null = $stderrTask.GetAwaiter().GetResult()
    if ($process.ExitCode -ne 0 -or $stdout.Trim() -ne 'CAPTURE_SECRET_INSTALLED') {
        throw 'Credential transfer failed; no secret was displayed. Check protected host state before retrying.'
    }
    Write-Output 'Provider diagnostic secret installed at the protected VPS path; value was not displayed.'
}
finally {
    if ($bytes) { [Array]::Clear($bytes, 0, $bytes.Length) }
    if ($chars) { [Array]::Clear($chars, 0, $chars.Length) }
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($pointer) }
    $secret.Dispose()
}
