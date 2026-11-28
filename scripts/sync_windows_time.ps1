param([string]$OutputDirectory = (Join-Path $PSScriptRoot '../report/stock_pipeline_hardening_20261123'))
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$result = [ordered]@{started_utc=[datetime]::UtcNow.ToString('o'); status='ERROR'; source=$null; synchronized=$false}
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Administrator rights required to start Windows Time.'
    }
    Start-Service -Name W32Time
    $resync = & w32tm /resync /rediscover 2>&1
    $resyncCode = $LASTEXITCODE
    $resync | Set-Content -LiteralPath (Join-Path $OutputDirectory 'time_resync.txt') -Encoding UTF8
    $statusText = ''
    for ($attempt=0; $attempt -lt 6; $attempt++) {
        $statusText = (& w32tm /query /status /verbose 2>&1) -join "`n"
        if ($statusText -match '(?m)^Leap Indicator:\s*[012]\(' -and $statusText -match '(?m)^Last Sync Error:\s*0\b') {break}
        Start-Sleep -Seconds 2
    }
    $statusText | Set-Content -LiteralPath (Join-Path $OutputDirectory 'time_status.txt') -Encoding UTF8
    $source = & w32tm /query /source 2>&1
    $source | Set-Content -LiteralPath (Join-Path $OutputDirectory 'time_source.txt') -Encoding UTF8
    $result.source = [string]($source -join ' ')
    $result.service = [string](Get-Service W32Time).Status
    $result.synchronized = ($resyncCode -eq 0 -and $result.service -eq 'Running' -and $result.source -notmatch 'Local CMOS Clock|Free-running System Clock' -and $statusText -match '(?m)^Leap Indicator:\s*[012]\(' -and $statusText -match '(?m)^Last Sync Error:\s*0\b')
    $result.status = if ($result.synchronized) {'PASS'} else {'PARTIAL_SERVICE_STARTED_NOT_SYNC_VERIFIED'}
} catch {
    $result.error = $_.Exception.Message
} finally {
    $result.completed_utc = [datetime]::UtcNow.ToString('o')
    $result | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $OutputDirectory 'time_sync_result.json') -Encoding UTF8
}
if ($result.status -ne 'PASS') {exit 1}
