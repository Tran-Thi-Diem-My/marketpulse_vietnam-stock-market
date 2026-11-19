param([switch]$Install)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$taskName = 'MarketPulse-VNINDEX-WebSocket'
$runnerPath = Join-Path $projectRoot 'scripts\run_vnindex_collector.ps1'
$taskAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $runnerPath + '"') -WorkingDirectory $projectRoot
$dailyTrigger = New-ScheduledTaskTrigger -Daily -At '08:55'
$userIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$loginTrigger = New-ScheduledTaskTrigger -AtLogOn -User $userIdentity
$taskPrincipal = New-ScheduledTaskPrincipal -UserId $userIdentity -LogonType Interactive -RunLevel Limited
$taskSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Hours 8) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$task = New-ScheduledTask -Action $taskAction -Trigger @($dailyTrigger, $loginTrigger) -Principal $taskPrincipal -Settings $taskSettings -Description 'VNINDEX WebSocket collector; Vietnam date/calendar gate, 08:55 start, graceful 15:05 stop. No secrets in task arguments.'
$previewPath = Join-Path $projectRoot 'configs\vnindex_task_preview.xml'
$task | Export-ScheduledTask | Set-Content -LiteralPath $previewPath -Encoding Unicode
if ($Install) {
    Register-ScheduledTask -TaskName $taskName -InputObject $task -Force | Out-Null
    Get-ScheduledTaskInfo -TaskName $taskName | Select-Object TaskName,NextRunTime,LastTaskResult
} else {
    Write-Output "Preview only: $previewPath"
    Write-Output 'Pass -Install to register the task after reviewing the collector readiness.'
}
