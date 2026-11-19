param()
$ErrorActionPreference = 'Stop'
$syncRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$syncPython = Join-Path $syncRoot '.venv\Scripts\python.exe'
$syncLogFolder = Join-Path $syncRoot 'data\eod_sync\scheduler'
New-Item -ItemType Directory -Path $syncLogFolder -Force | Out-Null
$syncLog = Join-Path $syncLogFolder ('run_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.log')
Push-Location -LiteralPath $syncRoot
try {
    ('Started ' + (Get-Date -Format o)) | Out-File -LiteralPath $syncLog -Encoding utf8
    & $syncPython -X utf8 (Join-Path $syncRoot 'scripts\sync_daily_ohlcv.py') --scheduled 2>&1 | Out-File -LiteralPath $syncLog -Append -Encoding utf8
    $syncExit = $LASTEXITCODE
    ('ExitCode ' + $syncExit) | Out-File -LiteralPath $syncLog -Append -Encoding utf8
    exit $syncExit
} finally { Pop-Location }
