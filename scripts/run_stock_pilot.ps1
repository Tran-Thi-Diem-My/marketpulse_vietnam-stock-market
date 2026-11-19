$ErrorActionPreference = 'Stop'
$pilotRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pilotPython = Join-Path $pilotRoot '.venv\Scripts\python.exe'
$pilotScript = Join-Path $pilotRoot 'scripts\run_stock_pilot.py'
if (-not (Test-Path -LiteralPath $pilotPython -PathType Leaf)) { throw 'Stock pilot .venv Python missing.' }
Set-Location -LiteralPath $pilotRoot
$pilotOutput = & $pilotPython -X utf8 $pilotScript --scheduled
$pilotExitCode = $LASTEXITCODE
$pilotLogDir = Join-Path $pilotRoot 'data\intraday\stock_pilot'
New-Item -ItemType Directory -Path $pilotLogDir -Force | Out-Null
$pilotOutput | Add-Content -LiteralPath (Join-Path $pilotLogDir 'scheduler_runs.log') -Encoding UTF8
exit $pilotExitCode
