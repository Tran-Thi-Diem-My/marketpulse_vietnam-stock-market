$ErrorActionPreference = 'Stop'
$trialRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$trialPython = Join-Path $trialRoot '.venv\Scripts\python.exe'
Set-Location -LiteralPath $trialRoot
$trialOutput = & $trialPython -X utf8 (Join-Path $trialRoot 'scripts\run_stock_trial.py') --scheduled
$trialExitCode = $LASTEXITCODE
$trialLogDirectory = Join-Path $trialRoot 'data\intraday\stock_trial_20'
New-Item -ItemType Directory -Force -Path $trialLogDirectory | Out-Null
$trialOutput | Add-Content -LiteralPath (Join-Path $trialLogDirectory 'scheduler_runs.log') -Encoding UTF8
exit $trialExitCode
