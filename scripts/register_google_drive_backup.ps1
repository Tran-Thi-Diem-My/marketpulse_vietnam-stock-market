param([switch]$Install)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$backupConfigPath = Join-Path $projectRoot 'configs/google_drive_backup.json'
$backupConfig = Get-Content -LiteralPath $backupConfigPath -Raw -Encoding utf8 | ConvertFrom-Json
if (-not $backupConfig.drive_root -or -not (Test-Path -LiteralPath $backupConfig.drive_root -PathType Container)) {
    throw 'Configure the signed-in Google Drive Desktop folder before creating a task.'
}
$backupPython = Join-Path $projectRoot '.venv/Scripts/pythonw.exe'
$backupScript = Join-Path $projectRoot 'scripts/backup_google_drive.py'
$backupArgs = '-X utf8 "{0}" run --config "{1}"' -f $backupScript, $backupConfigPath
$backupAction = New-ScheduledTaskAction -Execute $backupPython -Argument $backupArgs -WorkingDirectory $projectRoot
$backupTrigger = New-ScheduledTaskTrigger -Daily -At '19:00'
$backupSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 6) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 15)
$backupIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$backupPrincipal = New-ScheduledTaskPrincipal -UserId $backupIdentity -LogonType Interactive -RunLevel Limited
$backupTask = New-ScheduledTask -Action $backupAction -Trigger $backupTrigger -Settings $backupSettings -Principal $backupPrincipal -Description 'Versioned project backup to signed-in Google Drive Desktop; local verification does not confirm Google cloud sync.'
$backupTaskName = 'MarketPulseVietnam_GoogleDrive_Backup'
if ($Install) {
    if (Get-ScheduledTask -TaskName $backupTaskName -ErrorAction SilentlyContinue) {
        throw 'Task already exists; inspect it before changing the schedule.'
    }
    Register-ScheduledTask -TaskName $backupTaskName -InputObject $backupTask
} else {
    Export-ScheduledTask -InputObject $backupTask
}
