param([Parameter(Mandatory = $true)][string]$PrivateRoot)
$ErrorActionPreference = 'Stop'
$options = @('-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10')
$name = 'HXY-MemberSync-Controlled'
$task = Get-ScheduledTask -TaskName $name -TaskPath '\'
$next = (Get-ScheduledTaskInfo -InputObject $task).NextRunTime
if ($task.State -ne 'Ready' -or $next -lt (Get-Date).AddMinutes(115)) { throw 'Wait for a clear legacy collection window.' }
ssh @options hxy 'cd /opt/hxy-zhb-collector/current && test -s /etc/credstore.encrypted/hxy-zhb-login.cred && test ! -e /root/hxy-diy-private-operations/member-sync-agent/native/owner.json'
if ($LASTEXITCODE -ne 0) { throw 'Server enrollment or pre-cutover state not ready.' }
$rootPath = (Resolve-Path -LiteralPath $PrivateRoot).Path
$leases = @()
try {
    foreach ($file in @('owner.lock','runner.lock','request.lock')) {
        $stream = [IO.File]::Open((Join-Path $rootPath $file), [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::ReadWrite)
        $leases += $stream
        $stream.Lock(0,1)
    }
    $state = Get-Content -Raw -LiteralPath (Join-Path $rootPath 'state.json') | ConvertFrom-Json
    if ($state.blocked -isnot [bool] -or $state.blocked -or (Test-Path -LiteralPath (Join-Path $rootPath 'request.json'))) { throw 'An unresolved Windows attempt needs reconciliation.' }
    $started = [DateTimeOffset]::UtcNow
    ssh @options hxy 'cd /opt/hxy-zhb-collector/current && systemctl start hxy-zhb-shadow.service'
    if ($LASTEXITCODE -ne 0) { throw 'Inspect the exact server shadow attempt; original schedule remains active.' }
    $raw = ssh @options hxy 'cd /root/hxy-diy-private-operations/member-sync-agent/native && cat last-shadow.json'
    if ($LASTEXITCODE -ne 0) { throw 'Missing shadow receipt.' }
    $result = $raw | ConvertFrom-Json
    if ($result.status -ne 'readonly_verified' -or $result.business_writes -ne 0 -or ([DateTimeOffset]$result.completed_at) -lt $started) { throw 'Shadow did not finish with new acceptance evidence.' }
    $raw
} finally {
    foreach ($lease in $leases) { $lease.Dispose() }
}
