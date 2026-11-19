param([switch]$Install)
$ErrorActionPreference = 'Stop'
$trialRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$trialPython = Join-Path $trialRoot '.venv\Scripts\python.exe'
$trialRunner = Join-Path $trialRoot 'scripts\run_stock_trial.ps1'
$trialTaskName = 'MarketPulse-StockBreadth20-WebSocket'
if ((Get-TimeZone).BaseUtcOffset.TotalHours -ne 7 -or (Get-TimeZone).SupportsDaylightSavingTime) { throw 'Windows timezone must be UTC+7 without daylight saving.' }
Push-Location -LiteralPath $trialRoot
try {
    $trialCheckText = & $trialPython -X utf8 (Join-Path $trialRoot 'scripts\run_stock_trial.py') --check-config
    if ($LASTEXITCODE -ne 0) { throw 'Twenty-stock preflight failed.' }
    $trialCheck = $trialCheckText | ConvertFrom-Json
    if ($trialCheck.symbol_count -ne 20 -or $trialCheck.topic_count -ne 60) { throw 'Trial universe/topic count mismatch.' }
    if ([IO.Path]::GetFullPath($trialCheck.python_executable) -ne [IO.Path]::GetFullPath($trialPython)) { throw 'Wrong Python executable.' }
    if ($trialCheck.working_directory -ne $trialRoot) { throw 'Wrong working directory.' }
    $trialIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $trialAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $trialRunner + '"') -WorkingDirectory $trialRoot
    $trialTriggers = @((New-ScheduledTaskTrigger -Daily -At '08:55'), (New-ScheduledTaskTrigger -AtLogOn -User $trialIdentity))
    $trialPrincipal = New-ScheduledTaskPrincipal -UserId $trialIdentity -LogonType Interactive -RunLevel Limited
    $trialSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Hours 8) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $trialTask = New-ScheduledTask -Action $trialAction -Trigger $trialTriggers -Principal $trialPrincipal -Settings $trialSettings -Description 'MarketPulse explicit 20-stock HOSE trial, 60 topics, incremental A-D pilot only, 08:55-15:05 UTC+7, isolated from VNINDEX and original five-stock data.'
    $trialTask | Export-ScheduledTask | Set-Content -LiteralPath (Join-Path $trialRoot 'configs\stock_trial20_task_preview.xml') -Encoding Unicode
    if ($Install) {
        Register-ScheduledTask -TaskName $trialTaskName -InputObject $trialTask -Force | Out-Null
        Get-ScheduledTaskInfo -TaskName $trialTaskName | Select-Object TaskName, NextRunTime, LastTaskResult
    } else {
        Write-Output 'Twenty-stock preflight passed; task preview saved.'
    }
} finally {
    Pop-Location
}
