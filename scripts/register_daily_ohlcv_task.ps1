param([switch]$Install)
$ErrorActionPreference = 'Stop'
$syncRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$syncTaskName = 'MarketPulse-DailyOHLCV-Sync'
$syncConfig = Get-Content -LiteralPath (Join-Path $syncRoot 'configs\daily_ohlcv_sync.json') -Raw | ConvertFrom-Json
if ((Get-TimeZone).BaseUtcOffset.TotalHours -ne 7 -or (Get-TimeZone).SupportsDaylightSavingTime) { throw 'Windows timezone must be UTC+7 without daylight saving.' }
$syncPython = Join-Path $syncRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $syncPython)) { throw 'Project virtualenv is missing.' }
$syncRunner = Join-Path $syncRoot 'scripts\run_daily_ohlcv_sync.vbs'
$syncIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$syncAction = New-ScheduledTaskAction -Execute (Join-Path $env:WINDIR 'System32\wscript.exe') -Argument ('//B //Nologo "' + $syncRunner + '"') -WorkingDirectory $syncRoot
$syncTriggers = @((New-ScheduledTaskTrigger -Daily -At $syncConfig.scheduled_time_vietnam), (New-ScheduledTaskTrigger -AtLogOn -User $syncIdentity))
$syncPrincipal = New-ScheduledTaskPrincipal -UserId $syncIdentity -LogonType Interactive -RunLevel Limited
$syncSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount $syncConfig.retry_count -RestartInterval (New-TimeSpan -Minutes $syncConfig.retry_minutes) -ExecutionTimeLimit (New-TimeSpan -Hours 3) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$syncTask = New-ScheduledTask -Action $syncAction -Trigger $syncTriggers -Principal $syncPrincipal -Settings $syncSettings -Description 'SSI daily OHLCV incremental sync, 16:30 Vietnam and logon catch-up; immutable releases, strict completeness, four delayed retries. Independent of Dashboard and WebSocket. Runs while Windows user is logged on.'
$syncPreview = Join-Path $syncRoot 'configs\daily_ohlcv_task_preview.xml'
$syncTask | Export-ScheduledTask | Set-Content -LiteralPath $syncPreview -Encoding Unicode
if ($Install) {
    Register-ScheduledTask -TaskName $syncTaskName -InputObject $syncTask -Force | Out-Null
    Get-ScheduledTaskInfo -TaskName $syncTaskName | Select-Object TaskName, NextRunTime, LastTaskResult
} else { Write-Output ('Task preview: ' + $syncPreview) }
