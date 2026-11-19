param([switch]$Install)
$ErrorActionPreference = 'Stop'
$pilotRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pilotPython = Join-Path $pilotRoot '.venv\Scripts\python.exe'
$pilotScript = Join-Path $pilotRoot 'scripts\run_stock_pilot.py'
$pilotRunner = Join-Path $pilotRoot 'scripts\run_stock_pilot.ps1'
$pilotTaskName = 'MarketPulse-StockPilot-WebSocket'
if (-not (Test-Path -LiteralPath $pilotPython -PathType Leaf)) { throw 'Stock pilot .venv Python missing.' }
if ((Get-TimeZone).BaseUtcOffset.TotalHours -ne 7 -or (Get-TimeZone).SupportsDaylightSavingTime) { throw 'Windows timezone must match Vietnam UTC+7 for the 08:55 trigger.' }
Push-Location -LiteralPath $pilotRoot
try {
    $pilotCheckText = & $pilotPython -X utf8 $pilotScript --check-config
    if ($LASTEXITCODE -ne 0) { throw 'Stock pilot configuration preflight failed.' }
    $pilotCheck = $pilotCheckText | ConvertFrom-Json
    if ([IO.Path]::GetFullPath($pilotCheck.python_executable) -ne [IO.Path]::GetFullPath($pilotPython)) { throw 'Python executable mismatch.' }
    if ($pilotCheck.working_directory -ne $pilotRoot) { throw 'Working directory mismatch.' }
    $pilotIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $pilotAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $pilotRunner + '"') -WorkingDirectory $pilotRoot
    $pilotTriggers = @((New-ScheduledTaskTrigger -Daily -At '08:55'), (New-ScheduledTaskTrigger -AtLogOn -User $pilotIdentity))
    $pilotPrincipal = New-ScheduledTaskPrincipal -UserId $pilotIdentity -LogonType Interactive -RunLevel Limited
    $pilotSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Hours 8) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $pilotTask = New-ScheduledTask -Action $pilotAction -Trigger $pilotTriggers -Principal $pilotPrincipal -Settings $pilotSettings -Description 'VietPulse five-stock DATA pilot. 08:55-15:05 UTC+7, independent lock/files from VNINDEX, no orders or intraday regimes.'
    $pilotTask | Export-ScheduledTask | Set-Content -LiteralPath (Join-Path $pilotRoot 'configs\stock_pilot_task_preview.xml') -Encoding Unicode
    if ($Install) {
        Register-ScheduledTask -TaskName $pilotTaskName -InputObject $pilotTask -Force | Out-Null
        Get-ScheduledTaskInfo -TaskName $pilotTaskName | Select-Object TaskName,NextRunTime,LastTaskResult
    } else {
        Write-Output 'Stock pilot preflight passed. Preview saved; use -Install to register only the stock pilot task.'
    }
} finally {
    Pop-Location
}
