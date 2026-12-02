param([Parameter(Mandatory = $true)][string]$PrivateRoot)
$ErrorActionPreference = 'Stop'
$rootPath = (Resolve-Path -LiteralPath $PrivateRoot).Path
$receiptDir = Join-Path $PSScriptRoot 'migration-attempt'
New-Item -ItemType Directory -Path $receiptDir -ErrorAction Stop | Out-Null
$statusPath = Join-Path $receiptDir 'status.json'
function Write-Phase([string]$Phase) {
    $value = @{phase=$Phase; observed_at=[DateTimeOffset]::UtcNow.ToString('o')}
    [IO.File]::WriteAllText($statusPath,($value | ConvertTo-Json),[Text.UTF8Encoding]::new($false))
}
try {
    Write-Phase 'waiting_for_server_enrollment'
    ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -o ServerAliveInterval=45 hxy 'cd /opt/hxy-zhb-collector && /usr/bin/python3 -I -B credential_enroll.py --wait'
    if ($LASTEXITCODE -ne 0) { throw 'Enrollment wait ended before the server credential was confirmed.' }
    Write-Phase 'waiting_for_legacy_window'
    do {
        $t = Get-ScheduledTask -TaskName 'HXY-MemberSync-Controlled' -TaskPath '\'
        $next = (Get-ScheduledTaskInfo -InputObject $t).NextRunTime
        if (-not $t.Settings.Enabled) { throw 'Legacy ownership changed independently.' }
        if ($t.State -eq 'Ready' -and $next -gt (Get-Date).AddMinutes(115)) { break }
        Start-Sleep -Seconds 60
    } while ($true)
    Write-Phase 'readonly_acceptance'
    $json = & (Join-Path $PSScriptRoot 'shadow-windows.ps1') -PrivateRoot $rootPath
    $accepted = ($json -join [Environment]::NewLine) | ConvertFrom-Json
    if ($accepted.status -ne 'readonly_verified' -or $accepted.business_writes -ne 0) { throw 'Read-only acceptance missing.' }
    [IO.File]::WriteAllText((Join-Path $receiptDir 'readonly.json'),($json -join [Environment]::NewLine),[Text.UTF8Encoding]::new($false))
    Write-Phase 'handoff'
    $cutover = & (Join-Path $PSScriptRoot 'handoff-windows.ps1') -PrivateRoot $rootPath -AcceptedRun $accepted.run_id
    [IO.File]::WriteAllLines((Join-Path $receiptDir 'cutover.txt'), [string[]]$cutover)
    Write-Phase 'server_timer_verified'
} catch {
    [IO.File]::WriteAllText((Join-Path $receiptDir 'failure.txt'),$_.Exception.Message,[Text.UTF8Encoding]::new($false))
    Write-Phase 'stopped_inspect_exact_attempt'
    exit 2
}
