$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$collectorPython = Join-Path $projectRoot '.venv\Scripts\python.exe'
$collectorScript = Join-Path $projectRoot 'scripts\collect_vnindex_websocket.py'
Set-Location -LiteralPath $projectRoot
# Uses the same credentials and working directory even when VS Code is closed.
& $collectorPython -X utf8 $collectorScript --scheduled
exit $LASTEXITCODE
