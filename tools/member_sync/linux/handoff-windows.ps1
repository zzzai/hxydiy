param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$')]
    [string]$AcceptedRun,
    [Parameter(Mandatory = $true)]
    [string]$PrivateRoot
)
$ErrorActionPreference = 'Stop'
$taskName = 'HXY-MemberSync-Controlled'
$agentPath = '/root/hxy-diy-private-operations/member-sync-agent/native'
$program = '/opt/hxy-zhb-collector/current/linux/coordinator.py'
$options = @('-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10')
$rootPath = (Resolve-Path -LiteralPath $PrivateRoot).Path
$folder = Join-Path $rootPath ("server-handoff-" + $AcceptedRun)
if (Test-Path -LiteralPath $folder) { throw 'Inspect existing handoff before retrying.' }
$task = Get-ScheduledTask -TaskName $taskName -TaskPath '\'
if ($task.State -ne 'Ready' -or -not $task.Settings.Enabled) { throw 'Windows task must be enabled and idle.' }
$proof = ssh @options hxy "cd /opt/hxy-zhb-collector/current && /usr/bin/python3 -I -B $program check --accepted-run $AcceptedRun"
if ($LASTEXITCODE -ne 0 -or (($proof | ConvertFrom-Json).status -ne 'ready_for_handoff')) { throw 'Server acceptance or timer state not verified.' }
$receiver = Join-Path $rootPath 'server-receipt-client'
New-Item -ItemType Directory -Path $receiver -Force | Out-Null
$manifest = ssh @options hxy 'cd /opt/hxy-zhb-collector/current && cat release-sha256.json'
if ($LASTEXITCODE -ne 0) { throw 'Server release index unavailable.' }
$entries = $manifest | ConvertFrom-Json
foreach ($member in @('linux/receive_windows.py','notify.ps1','check-private-root.ps1')) {
    $dest = Join-Path $receiver (Split-Path -Leaf $member)
    scp -q @options ("hxy:/opt/hxy-zhb-collector/current/" + $member) $dest
    if ($LASTEXITCODE -ne 0 -or (Get-FileHash -Algorithm SHA256 -LiteralPath $dest).Hash.ToLowerInvariant() -ne $entries.$member) { throw 'Receipt client integrity failed.' }
}
$clientTaskName = 'HXY-MemberSync-ServerReceipts'
if (Get-ScheduledTask -TaskName $clientTaskName -TaskPath '\' -ErrorAction SilentlyContinue) {throw 'Inspect existing receipt task.'}
$python = (Get-Command pythonw.exe -ErrorAction Stop).Source
$clientFile = Join-Path $receiver 'receive_windows.py'
$action = New-ScheduledTaskAction -Execute $python -Argument ('-I -B "{0}" --root "{1}"' -f $clientFile,$rootPath) -WorkingDirectory $receiver
$triggers = @((New-ScheduledTaskTrigger -Daily -At '08:30'), (New-ScheduledTaskTrigger -AtLogOn -User $task.Principal.UserId))
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
$leases = @()
try {
    foreach ($file in @('owner.lock','runner.lock','request.lock')) {
        $path = Join-Path $rootPath $file
        $stream = [IO.File]::Open($path, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::ReadWrite)
        $leases += $stream
        $stream.Lock(0,1)
    }
    $state = Get-Content -Raw -LiteralPath (Join-Path $rootPath 'state.json') | ConvertFrom-Json
    if ($state.blocked -isnot [bool] -or $state.blocked -or (Test-Path -LiteralPath (Join-Path $rootPath 'request.json'))) { throw 'Windows has an unresolved request.' }
    if ((Get-ScheduledTask -TaskName $taskName -TaskPath '\').State -ne 'Ready') { throw 'Windows task started before handoff.' }
    New-Item -ItemType Directory -Path $folder | Out-Null
    Export-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-File -LiteralPath (Join-Path $folder 'old-task.xml') -Encoding Unicode
    Disable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
    $after = Get-ScheduledTask -TaskName $taskName -TaskPath '\'
    if ($after.State -ne 'Disabled' -or $after.Settings.Enabled) { throw 'Windows disable not confirmed.' }
    $receipt = [ordered]@{name=$taskName; disabled=$true; idle=$true; blocked=$false; checked_at=[DateTimeOffset]::UtcNow.ToString('o')}
    $file = Join-Path $folder 'windows-disabled.json'
    [IO.File]::WriteAllText($file, ($receipt | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    $path = "$agentPath/runs/$AcceptedRun/windows-handoff.json"
    scp -q @options $file "hxy:$path"
    if ($LASTEXITCODE -ne 0) { throw 'Windows disabled. Verify receipt delivery before activating or restoring.' }
    ssh @options hxy "cd /opt/hxy-zhb-collector/current && /usr/bin/python3 -I -B $program activate --accepted-run $AcceptedRun --windows-receipt $path && systemctl enable --now hxy-zhb-sync.timer && /usr/bin/python3 -I -B $program timer-status"
    if ($LASTEXITCODE -ne 0) { throw 'Windows disabled. Reconcile server ownership and timer before retrying.' }
    Register-ScheduledTask -TaskName $clientTaskName -TaskPath '\' -Action $action -Trigger $triggers -Settings $settings -Principal $task.Principal -Description 'Receive verified server receipts and failure notifications only.' | Out-Null
} finally {
    foreach ($lease in $leases) { $lease.Dispose() }
}
